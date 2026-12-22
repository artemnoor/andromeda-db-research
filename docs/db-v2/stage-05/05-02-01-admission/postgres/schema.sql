CREATE SCHEMA adm;
SET search_path = adm, pg_catalog;
CREATE TABLE source (
    file text PRIMARY KEY, digest text NOT NULL CHECK(digest ~ '^[0-9a-f]{64}$')
);
CREATE TABLE profile (
    id int PRIMARY KEY, code text NOT NULL, title text NOT NULL, original text NOT NULL,
    evidence text NOT NULL REFERENCES source
);
CREATE TABLE slot (
    profile int REFERENCES profile, route int CHECK(route BETWEEN 1 AND 6),
    priority int CHECK(priority > 0), PRIMARY KEY(profile,route,priority)
);
CREATE TABLE alternative (
    profile int, route int, priority int, subject text, channel text,
    lo int NOT NULL CHECK(lo BETWEEN 0 AND hi), hi int NOT NULL,
    evidence text NOT NULL REFERENCES source, approved boolean NOT NULL DEFAULT false,
    PRIMARY KEY(profile,route,priority,subject,channel),
    FOREIGN KEY(profile,route,priority) REFERENCES slot
);
-- One explicitly reviewed, single-slot slice in this lab.
CREATE TABLE edition (
    id int PRIMARY KEY, profile int NOT NULL CHECK(profile=15),
    route int NOT NULL CHECK(route IN (4,6)), priority int NOT NULL CHECK(priority=1),
    subject text NOT NULL, channel text NOT NULL,
    minimum int NOT NULL CHECK(minimum BETWEEN 0 AND 100), basis text NOT NULL,
    FOREIGN KEY(profile,route,priority,subject,channel) REFERENCES alternative
);
CREATE TABLE contest (
    id int PRIMARY KEY, initial int NOT NULL REFERENCES edition,
    main int NOT NULL CHECK(main>=0), reserve int NOT NULL CHECK(reserve>=0),
    cutoff timestamptz NOT NULL
);
CREATE TABLE head (
    id int PRIMARY KEY REFERENCES contest, rev int NOT NULL DEFAULT 0
);
CREATE TYPE operation AS ENUM
    ('score','cancel','withdraw','move','publish','close','use_right','refresh');
CREATE TABLE journal (
    id int REFERENCES contest, rev int CHECK(rev>0), request text NOT NULL,
    op operation NOT NULL, person int, val int, instant timestamptz NOT NULL,
    edition int NOT NULL REFERENCES edition, main int NOT NULL CHECK(main>=0),
    reserve int NOT NULL CHECK(reserve>=0), engine text NOT NULL CHECK(engine='rank_v1'),
    PRIMARY KEY(id,rev), UNIQUE(id,request),
    CHECK(person IS NULL OR person>0),
    CHECK((op IN ('score','withdraw','cancel','use_right'))=(person IS NOT NULL)),
    CHECK((op IN ('score','publish','move','use_right'))=(val IS NOT NULL)),
    CHECK(op<>'score' OR val BETWEEN 0 AND 100),
    CHECK(op<>'move' OR val IN (-1,1)),
    CHECK(op<>'use_right' OR val>0)
);
CREATE UNIQUE INDEX one_use ON journal(id,person) WHERE op='use_right';
-- Optional receipt before calculation. The clock is a fixture supplied by the test.
CREATE TABLE receipt (
    id int REFERENCES contest, request text, person int NOT NULL CHECK(person>0),
    instant timestamptz NOT NULL, PRIMARY KEY(id,request)
);
CREATE FUNCTION register_withdrawal(c int, key text, who int, at_time timestamptz)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE n int;
BEGIN
    SELECT rev INTO STRICT n FROM head WHERE id=c FOR UPDATE;
    IF EXISTS (SELECT FROM receipt WHERE id=c AND request=key
               AND person=who AND instant=at_time) THEN RETURN; END IF;
    IF at_time >= (SELECT cutoff FROM contest WHERE id=c)
       OR EXISTS (SELECT FROM journal WHERE id=c AND
                  (request=key OR instant>at_time OR op='close'))
       OR NOT EXISTS (SELECT FROM outcome WHERE id=c AND rev=n AND person=who
                      AND reason NOT IN ('cancelled','withdrawn'))
       OR EXISTS (SELECT FROM receipt WHERE id=c AND person=who)
       THEN RAISE EXCEPTION 'receipt_rejected'; END IF;
    INSERT INTO receipt VALUES(c,key,who,at_time);
END $$;
CREATE TABLE outcome (
    id int, rev int, person int, score int, reason text NOT NULL,
    PRIMARY KEY(id,rev,person), FOREIGN KEY(id,rev) REFERENCES journal,
    CHECK(reason IN ('withdrawn','cancelled','below','selected','waiting','tie'))
);
-- No current pointer, clock or mutable scores in historical evaluation.
CREATE FUNCTION rank_v1(c int, n int)
RETURNS TABLE(person int, score int, reason text)
LANGUAGE sql STABLE SET search_path=pg_catalog,adm AS $$
WITH facts AS (
    SELECT DISTINCT ON (j.person) j.person, j.val AS score
    FROM journal j WHERE id=c AND rev<=n AND op IN ('score','cancel')
    ORDER BY j.person,rev DESC
), marked AS (
    SELECT f.*, j.main, CASE
      WHEN EXISTS (SELECT FROM journal w WHERE w.id=c AND w.rev<=n
        AND w.op='withdraw' AND w.person=f.person) THEN 'withdrawn'
      WHEN score IS NULL THEN 'cancelled'
      WHEN score<e.minimum THEN 'below' END AS stop
    FROM facts f JOIN journal j ON j.id=c AND j.rev=n JOIN edition e ON e.id=j.edition
), ranked AS (
    SELECT *, rank() OVER (PARTITION BY stop ORDER BY score DESC) AS pos,
           count(*) OVER (PARTITION BY stop,score) AS peers FROM marked
)
SELECT person,score,coalesce(stop, CASE WHEN pos>main THEN 'waiting'
    WHEN pos+peers-1>main THEN 'tie' ELSE 'selected' END) FROM ranked
$$;

CREATE FUNCTION submit(c int, expected int, key text, kind operation,
                       who int, arg int, at_time timestamptz)
RETURNS int LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE
    n int;
    prev journal%ROWTYPE;
    cfg contest%ROWTYPE;
    old journal%ROWTYPE;
    pending receipt%ROWTYPE;
BEGIN
    SELECT rev INTO STRICT n FROM head WHERE id=c FOR UPDATE;
    SELECT * INTO old FROM journal WHERE id=c AND request=key;
    IF FOUND THEN
        IF (old.op,old.person,old.val,old.instant) IS DISTINCT FROM
           (kind,who,arg,at_time) THEN
            RAISE EXCEPTION 'request_conflict';
        END IF;
        RETURN old.rev;
    END IF;
    IF expected IS DISTINCT FROM n THEN RAISE EXCEPTION 'stale'; END IF;
    SELECT r.* INTO pending FROM receipt r WHERE r.id=c AND NOT EXISTS
        (SELECT FROM journal j WHERE j.id=r.id AND j.request=r.request)
        ORDER BY r.instant,r.request COLLATE "C" LIMIT 1;
    IF FOUND AND (kind,key,who,at_time) IS DISTINCT FROM
        ('withdraw'::operation,pending.request,pending.person,pending.instant)
        THEN RAISE EXCEPTION 'pending_receipt'; END IF;
    SELECT * INTO STRICT cfg FROM contest WHERE id=c;
    IF n=0 THEN
        prev.main:=cfg.main;
        prev.reserve:=cfg.reserve;
        prev.edition:=cfg.initial;
    ELSE
        SELECT * INTO STRICT prev FROM journal WHERE id=c AND rev=n;
        IF prev.op='close' THEN RAISE EXCEPTION 'closed'; END IF;
        IF at_time<prev.instant THEN RAISE EXCEPTION 'late'; END IF;
    END IF;
    IF (kind='close')<>(at_time>=cfg.cutoff) THEN RAISE EXCEPTION 'cutoff'; END IF;
    IF kind='close' AND EXISTS (SELECT FROM outcome WHERE id=c AND rev=n AND reason='tie')
        THEN RAISE EXCEPTION 'unresolved_tie'; END IF;
    IF kind='publish' THEN prev.edition:=arg; END IF;
    IF NOT EXISTS (SELECT FROM edition e JOIN alternative a
        USING(profile,route,priority,subject,channel)
        WHERE e.id=prev.edition AND a.approved AND e.minimum<=a.hi)
        THEN RAISE EXCEPTION 'unapproved'; END IF;
    IF kind IN ('cancel','withdraw','use_right') AND NOT EXISTS (
        SELECT FROM outcome WHERE id=c AND rev=n AND person=who
        AND reason NOT IN ('cancelled','withdrawn'))
        THEN RAISE EXCEPTION 'inactive'; END IF;
    IF kind='move' THEN
        -- Positive means from reserve into main. Never remove an occupied or disputed place.
        IF prev.reserve<arg OR prev.main+arg < (SELECT count(*) FROM outcome
            WHERE id=c AND rev=n AND reason IN ('selected','tie')) THEN
            RAISE EXCEPTION 'unavailable';
        END IF;
        prev.main:=prev.main+arg;
        prev.reserve:=prev.reserve-arg;
    END IF;
    INSERT INTO journal VALUES(c,n+1,key,kind,who,arg,at_time,prev.edition,
                               prev.main,prev.reserve,'rank_v1');
    INSERT INTO outcome SELECT c,n+1,r.* FROM rank_v1(c,n+1) r;
    UPDATE head SET rev=n+1 WHERE id=c;
    RETURN n+1;
END $$;

CREATE FUNCTION immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'immutable'; END $$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['source','profile','slot','alternative','edition',
                             'contest','journal','outcome','receipt'] LOOP
        EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                        FOR EACH STATEMENT EXECUTE FUNCTION immutable()',t);
    END LOOP;
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA adm FROM PUBLIC;
GRANT USAGE ON SCHEMA adm TO writer;
GRANT EXECUTE ON FUNCTION submit TO writer;
GRANT EXECUTE ON FUNCTION register_withdrawal TO writer;
