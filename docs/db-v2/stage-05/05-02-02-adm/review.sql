-- Disposable contract fixture only. Closed group of streams, one seat per stream.
-- A trusted test fixture supplies the decisions, membership and certificate verdict.
CREATE SCHEMA adm_test;
SET search_path = adm_test, pg_catalog;
CREATE TABLE stream (
    id int PRIMARY KEY,
    grp int NOT NULL,
    rev bigint NOT NULL DEFAULT 0,
    holder int,
    last_release text NOT NULL,
    head text NOT NULL
);
CREATE TABLE review (
    id int PRIMARY KEY, grp int NOT NULL, state text NOT NULL
        CHECK (state IN ('prepared','blocked','rejected','superseded','applied'))
);
CREATE UNIQUE INDEX one_prepared ON review(grp) WHERE state='prepared';
CREATE TABLE proposal (
    review_id int REFERENCES review, stream_id int REFERENCES stream,
    expected bigint NOT NULL, holder int NOT NULL,
    PRIMARY KEY (review_id,stream_id)
);
CREATE TABLE transition (
    seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_id int NOT NULL REFERENCES review,
    state text NOT NULL, decision text NOT NULL CHECK (btrim(decision)<>'')
);
CREATE TABLE event (
    code text PRIMARY KEY, stream_id int NOT NULL REFERENCES stream,
    parent text, operation text NOT NULL CHECK (operation IN ('initial','withdrawal','application')),
    seats int NOT NULL CHECK (seats IN (0,1)),
    UNIQUE(stream_id,code), UNIQUE NULLS NOT DISTINCT (stream_id,parent),
    FOREIGN KEY(stream_id,parent) REFERENCES event(stream_id,code),
    CHECK ((parent IS NULL) = (operation='initial') AND code IS DISTINCT FROM parent)
);
ALTER TABLE stream ADD FOREIGN KEY (id,head) REFERENCES event(stream_id,code) DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE stream ADD FOREIGN KEY (id,last_release) REFERENCES event(stream_id,code) DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE withdrawal (
    key text PRIMARY KEY, stream_id int NOT NULL REFERENCES stream,
    who int NOT NULL, expected_head text NOT NULL, decision text NOT NULL CHECK (btrim(decision)<>'')
);

-- Every command obtains the same locks in the same order. No group edits in this fixture.
CREATE FUNCTION lock_group(g int) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM FROM stream WHERE grp=g ORDER BY id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'missing_group'; END IF;
END $$;

CREATE FUNCTION prepare_case(k int, g int, why text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM lock_group(g);
    INSERT INTO review VALUES(k,g,'prepared');
    INSERT INTO proposal SELECT k,id,rev,id+100 FROM stream WHERE grp=g;
    INSERT INTO transition(review_id,state,decision) VALUES(k,'prepared',why);
END $$;

CREATE FUNCTION resolve_case(k int, verdict text, why text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE g int; x record; result text; label text;
BEGIN
    SELECT grp INTO STRICT g FROM review WHERE id=k;
    PERFORM lock_group(g);
    IF (SELECT state FROM review WHERE id=k) NOT IN ('prepared','blocked') THEN RETURN 'closed'; END IF;
    IF verdict IN ('rejected','superseded') THEN result:=verdict;
    ELSIF (SELECT state FROM review WHERE id=k)='blocked' THEN RETURN 'blocked';
    ELSIF verdict IS DISTINCT FROM 'certified'
        OR EXISTS(SELECT FROM stream s FULL JOIN (SELECT * FROM proposal WHERE review_id=k) p
            ON s.id=p.stream_id WHERE (s.grp=g OR p.review_id=k)
            AND (s.grp IS DISTINCT FROM g OR s.rev IS DISTINCT FROM p.expected))
        THEN result:='blocked';
    ELSE
        FOR x IN SELECT s.id,s.head,p.holder FROM stream s JOIN proposal p ON s.id=p.stream_id
                 WHERE p.review_id=k ORDER BY s.id LOOP
            label:='r'||k||'s'||x.id;
            INSERT INTO event VALUES(label,x.id,x.head,'application',1);
            UPDATE stream SET rev=rev+1, holder=x.holder, last_release=label, head=label WHERE id=x.id;
        END LOOP;
        result:='applied';
    END IF;
    UPDATE review SET state=result WHERE id=k;
    INSERT INTO transition(review_id,state,decision) VALUES(k,result,why);
    RETURN result;
END $$;

CREATE FUNCTION withdraw_once(k text, s int, person int, expected text, why text)
RETURNS text LANGUAGE plpgsql AS $$
DECLARE g int; prior withdrawal%ROWTYPE; t stream%ROWTYPE;
BEGIN
    SELECT grp INTO STRICT g FROM stream WHERE id=s;
    PERFORM lock_group(g);
    INSERT INTO withdrawal VALUES(k,s,person,expected,why) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN
        SELECT * INTO STRICT prior FROM withdrawal WHERE key=k;
        IF (prior.stream_id,prior.who,prior.expected_head,prior.decision)
            IS DISTINCT FROM (s,person,expected,why) THEN RETURN 'conflict'; END IF;
        RETURN 'duplicate';
    END IF;
    SELECT * INTO STRICT t FROM stream WHERE id=s;
    IF t.head IS DISTINCT FROM expected OR t.holder IS DISTINCT FROM person
        THEN RAISE EXCEPTION 'stale_assignment'; END IF;
    INSERT INTO event VALUES('w'||k,s,t.head,'withdrawal',0);
    UPDATE stream SET rev=rev+1,holder=NULL,head='w'||k WHERE id=s;
    WITH stale AS (
        UPDATE review SET state='blocked' WHERE grp=g AND state='prepared' RETURNING id
    ) INSERT INTO transition(review_id,state,decision) SELECT id,'blocked',why FROM stale;
    RETURN 'released';
END $$;
