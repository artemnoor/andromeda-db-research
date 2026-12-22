-- Extension of the disposable adm lab. Input catalog and plan frozen at bootstrap.
SET search_path=adm,pg_catalog;
CREATE TABLE cycle (
    id int PRIMARY KEY, cutoff timestamptz NOT NULL,
    closed boolean NOT NULL DEFAULT false, disputed boolean NOT NULL DEFAULT false
);
CREATE TABLE capacity (
    pool int PRIMARY KEY CHECK(pool IN (1,2)), seats int NOT NULL CHECK(seats>0)
);
CREATE TABLE track (
    id int PRIMARY KEY REFERENCES profile, pool int NOT NULL REFERENCES capacity,
    ceiling int NOT NULL CHECK(ceiling>0)
);
CREATE TABLE enabled (
    profile int REFERENCES track, route int CHECK(route=1), priority int,
    subject text, channel text,
    PRIMARY KEY(profile,route,priority,subject,channel),
    FOREIGN KEY(profile,route,priority,subject,channel) REFERENCES alternative
);
CREATE TABLE entrant (
    c int REFERENCES cycle, p int CHECK(p>0), bonus int NOT NULL CHECK(bonus BETWEEN 0 AND 10),
    advantage boolean NOT NULL, PRIMARY KEY(c,p)
);
CREATE TABLE mark (
    c int, p int, subject text, channel text, points int NOT NULL CHECK(points BETWEEN 0 AND 100),
    PRIMARY KEY(c,p,subject,channel), FOREIGN KEY(c,p) REFERENCES entrant
);
CREATE TABLE required_source (src text PRIMARY KEY);
INSERT INTO required_source VALUES('desk'),('portal'),('mail');
CREATE TABLE stream (
    c int REFERENCES cycle, src text REFERENCES required_source,
    last_seq int CHECK(last_seq>=0), PRIMARY KEY(c,src)
);
-- One coordinated application version, potentially delivered via several channels.
CREATE TABLE intent (
    c int, p int, v int CHECK(v>0), effective timestamptz NOT NULL,
    consent boolean NOT NULL, prefs int[] NOT NULL,
    PRIMARY KEY(c,p,v), FOREIGN KEY(c,p) REFERENCES entrant
);
CREATE TABLE delivery (
    c int, src text, seq int CHECK(seq>0), p int NOT NULL, v int NOT NULL,
    PRIMARY KEY(c,src,seq), FOREIGN KEY(c,src) REFERENCES stream,
    FOREIGN KEY(c,p,v) REFERENCES intent
);
CREATE TABLE incident (
    c int REFERENCES cycle, src text NOT NULL, seq int, reason text NOT NULL,
    body jsonb NOT NULL
);
CREATE FUNCTION ingest(k int, ch text, n int, who int, ver int, moment timestamptz,
                       agrees boolean, choices int[])
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE
    gate cycle%ROWTYPE;
    bound int;
    seen intent%ROWTYPE;
    problem text;
BEGIN
    SELECT * INTO STRICT gate FROM cycle WHERE id=k FOR UPDATE;
    SELECT last_seq INTO STRICT bound FROM stream WHERE c=k AND src=ch;
    SELECT i.* INTO seen FROM delivery d JOIN intent i USING(c,p,v)
        WHERE d.c=k AND src=ch AND seq=n;
    IF FOUND THEN
        IF (seen.p,seen.v,seen.effective,seen.consent,seen.prefs) IS NOT DISTINCT FROM
           (who,ver,moment,agrees,choices) THEN RETURN 'duplicate'; END IF;
        problem:='position_conflict';
    ELSIF bound IS NOT NULL AND n>bound THEN problem:='outside_seal';
    ELSIF moment>=gate.cutoff THEN problem:='outside_window';
    ELSIF array_ndims(choices) IS DISTINCT FROM 1 OR array_lower(choices,1)<>1 OR
        cardinality(choices)<>(SELECT count(*) FROM track WHERE id=ANY(choices))
        THEN problem:='invalid_priorities';
    ELSIF EXISTS (SELECT FROM intent i WHERE c=k AND p=who AND v=ver AND
        (i.effective,i.consent,i.prefs) IS DISTINCT FROM (moment,agrees,choices))
        THEN problem:='version_conflict';
    END IF;
    IF gate.closed THEN problem:='review_after_close'; END IF;
    IF problem IS NOT NULL THEN
        INSERT INTO incident VALUES(k,ch,n,problem,jsonb_build_array(who,ver,moment,agrees,choices));
        IF NOT gate.closed THEN UPDATE cycle SET disputed=true WHERE id=k; END IF;
        RETURN problem;
    END IF;
    INSERT INTO intent VALUES(k,who,ver,moment,agrees,choices) ON CONFLICT DO NOTHING;
    INSERT INTO delivery VALUES(k,ch,n,who,ver);
    RETURN 'accepted';
END $$;

CREATE FUNCTION seal(k int,ch text,n int) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE bound int;
BEGIN
    PERFORM FROM cycle WHERE id=k FOR UPDATE;
    SELECT last_seq INTO STRICT bound FROM stream WHERE c=k AND src=ch;
    IF bound=n THEN RETURN 'duplicate'; END IF;
    IF n IS NULL OR n<0 OR bound IS NOT NULL OR EXISTS
        (SELECT FROM delivery WHERE c=k AND src=ch AND seq>n) THEN
        INSERT INTO incident VALUES(k,ch,n,'seal_conflict',jsonb_build_array(bound));
        UPDATE cycle SET disputed=true WHERE id=k AND NOT closed;
        RETURN 'seal_conflict';
    END IF;
    UPDATE stream SET last_seq=n WHERE c=k AND src=ch;
    RETURN 'sealed';
END $$;

CREATE VIEW latest AS
SELECT DISTINCT ON(c,p) * FROM intent ORDER BY c,p,v DESC;
-- Exactly one best passing value per slot. Distinct slots in the fixture use disjoint subjects.
CREATE VIEW scored AS
WITH slot_score AS (
    SELECT i.c,i.p,i.consent,t.id,t.pool,t.ceiling,f.ord::int AS pref,s.priority,
           max(m.points) FILTER(WHERE m.points BETWEEN a.lo AND a.hi) AS value,
           count(m.points) AS attempts
    FROM latest i CROSS JOIN LATERAL unnest(i.prefs) WITH ORDINALITY AS f(id,ord)
    JOIN track t ON t.id=f.id JOIN slot s ON s.profile=t.id AND s.route=1
    JOIN enabled e USING(profile,route,priority)
    JOIN alternative a USING(profile,route,priority,subject,channel)
    LEFT JOIN mark m ON m.c=i.c AND m.p=i.p AND m.subject=e.subject AND m.channel=e.channel
    GROUP BY i.c,i.p,i.consent,t.id,t.pool,t.ceiling,f.ord,s.priority
), folded AS (
    SELECT c,p,id,pool,ceiling,pref,consent,array_agg(value ORDER BY priority) AS scores,
           sum(value)::int AS exams, bool_and(attempts>0) AS complete,
           count(value)=3 AND count(*)=3 AS passed
    FROM slot_score GROUP BY c,p,id,pool,ceiling,pref,consent
)
SELECT f.*,CASE WHEN NOT complete THEN 'missing' WHEN NOT passed THEN 'below'
                WHEN NOT consent THEN 'no_consent' ELSE 'eligible' END AS status,
       CASE WHEN passed THEN ARRAY[exams+bonus,exams,
            scores[pool],scores[3-pool],scores[3],advantage::int] END AS merit
FROM folded f JOIN entrant USING(c,p);

-- Synchronous deferred acceptance. Each rejection advances one preference.
CREATE FUNCTION allocate(k int, require_consent boolean)
RETURNS TABLE(person int, chosen int, priority int, rounds int)
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,adm AS $$
DECLARE
    cursor_by_person jsonb:='{}';
    rejected jsonb;
    ambiguous boolean;
    step int:=0;
    limit_steps int;
BEGIN
    SELECT 1+coalesce(sum(cardinality(prefs)),0) INTO limit_steps FROM latest WHERE c=k;
    LOOP
        step:=step+1;
        IF step>limit_steps THEN RAISE EXCEPTION 'nonconvergence'; END IF;
        WITH offers AS (
            SELECT DISTINCT ON (p) p,id,pool,ceiling,pref,merit
            FROM scored WHERE c=k AND passed AND (consent OR NOT require_consent)
                AND pref>coalesce((cursor_by_person->>p::text)::int,0)
            ORDER BY p,pref
        ), local_rank AS (
            SELECT *,rank() OVER(PARTITION BY id ORDER BY merit DESC) AS r,
                   count(*) OVER(PARTITION BY id,merit) AS peers FROM offers
        ), shared_rank AS (
            SELECT *,rank() OVER(PARTITION BY pool ORDER BY merit DESC) AS pos,
                   count(*) OVER(PARTITION BY pool,merit) AS equals_n
            FROM local_rank JOIN capacity USING(pool) WHERE r<=ceiling
        ), decisions AS (
            SELECT p,pref,r>ceiling AS lost,r<=ceiling AND r+peers-1>ceiling AS tie FROM local_rank
            UNION ALL
            SELECT p,pref,pos>seats,pos<=seats AND pos+equals_n-1>seats FROM shared_rank
        )
        SELECT jsonb_object_agg(p,pref) FILTER(WHERE lost),bool_or(tie)
            INTO rejected,ambiguous FROM decisions;
        IF ambiguous THEN RAISE EXCEPTION 'unresolved_tie'; END IF;
        EXIT WHEN rejected IS NULL;
        cursor_by_person:=cursor_by_person || rejected;
    END LOOP;
    RETURN QUERY SELECT DISTINCT ON (p) p,id,pref,step FROM scored
        WHERE c=k AND passed AND (consent OR NOT require_consent)
          AND pref>coalesce((cursor_by_person->>p::text)::int,0)
        ORDER BY p,pref;
END $$;

CREATE TABLE placement (
    c int, p int, track_id int NOT NULL REFERENCES track, pref int NOT NULL,
    iterations int NOT NULL, merit int[] NOT NULL, PRIMARY KEY(c,p),
    FOREIGN KEY(c,p) REFERENCES entrant
);
CREATE FUNCTION finish(k int, as_of timestamptz) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE g cycle%ROWTYPE;
BEGIN
    SELECT * INTO STRICT g FROM cycle WHERE id=k FOR UPDATE;
    IF g.closed THEN RETURN 'duplicate'; END IF;
    IF as_of IS NULL OR as_of<g.cutoff THEN RETURN 'early'; END IF;
    IF g.disputed THEN RETURN 'disputed'; END IF;
    IF EXISTS (SELECT src FROM required_source EXCEPT SELECT src FROM stream WHERE c=k)
        THEN RETURN 'missing_source'; END IF;
    IF NOT EXISTS (SELECT FROM stream WHERE c=k) OR EXISTS
        (SELECT FROM stream WHERE c=k AND last_seq IS NULL) THEN RETURN 'unsealed'; END IF;
    IF EXISTS (SELECT FROM stream s WHERE s.c=k AND s.last_seq<>
        (SELECT count(*) FROM delivery d WHERE d.c=k AND d.src=s.src)) THEN RETURN 'gap'; END IF;
    IF EXISTS (SELECT FROM intent WHERE c=k GROUP BY p HAVING count(*)<>max(v))
        THEN RETURN 'version_gap'; END IF;
    IF EXISTS (SELECT FROM intent a JOIN intent b USING(c,p)
        WHERE a.c=k AND a.v=b.v+1 AND a.effective<b.effective) THEN RETURN 'time_conflict'; END IF;
    IF EXISTS (SELECT FROM scored WHERE c=k AND consent AND NOT complete)
        THEN RETURN 'incomplete_scores'; END IF;
    INSERT INTO placement SELECT k,person,chosen,priority,rounds,s.merit
        FROM allocate(k,true) JOIN scored s ON s.c=k AND s.p=person AND s.id=chosen;
    IF EXISTS (SELECT FROM placement JOIN track ON id=track_id WHERE c=k
               GROUP BY track_id,ceiling HAVING count(*)>ceiling)
       OR EXISTS (SELECT FROM placement JOIN track ON id=track_id JOIN capacity USING(pool)
                  WHERE c=k GROUP BY pool,seats HAVING count(*)>seats)
       THEN RAISE EXCEPTION 'overbook'; END IF;
    UPDATE cycle SET closed=true WHERE id=k;
    RETURN 'closed';
END $$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['capacity','track','enabled','entrant','mark','required_source',
                             'intent','delivery','incident','placement'] LOOP
        EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                        FOR EACH STATEMENT EXECUTE FUNCTION immutable()',t);
    END LOOP;
END $$;
CREATE ROLE dispatcher NOLOGIN;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA adm FROM PUBLIC;
GRANT USAGE ON SCHEMA adm TO dispatcher;
GRANT EXECUTE ON FUNCTION ingest,seal,finish TO dispatcher;
