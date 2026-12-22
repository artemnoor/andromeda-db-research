-- Separate schema in the disposable ADM lab. Permissions are scoped to this lab.
CREATE EXTENSION btree_gist;
CREATE SCHEMA allocation;
SET search_path=allocation,pg_catalog;
CREATE TABLE batch (
    c int PRIMARY KEY, rev int NOT NULL DEFAULT 0, closed boolean NOT NULL DEFAULT false
);
CREATE TABLE applicant (
    c int REFERENCES batch, p int, consent boolean, prefs int[],
    vc int NOT NULL DEFAULT 0, vp int NOT NULL DEFAULT 0, PRIMARY KEY(c,p)
);
CREATE TABLE fund (c int REFERENCES batch, f int, cap int NOT NULL CHECK(cap>=0), PRIMARY KEY(c,f));
CREATE TABLE course (
    c int,t int,f int NOT NULL,cap int NOT NULL CHECK(cap>=0),
    PRIMARY KEY(c,t), FOREIGN KEY(c,f) REFERENCES fund
);
CREATE TABLE basis (
    c int REFERENCES batch,b int, cap int NOT NULL CHECK(cap>=0), PRIMARY KEY(c,b)
);
CREATE TABLE offer (
    c int,p int,t int,b int,score int NOT NULL CHECK(score>=0),cost int NOT NULL CHECK(cost>=0),
    PRIMARY KEY(c,p,t,b),FOREIGN KEY(c,p) REFERENCES applicant,
    FOREIGN KEY(c,t) REFERENCES course,FOREIGN KEY(c,b) REFERENCES basis
);
CREATE TABLE bound (
    c int REFERENCES batch,q int,lo int NOT NULL CHECK(lo>=0),hi int NOT NULL CHECK(hi>=lo),
    PRIMARY KEY(c,q)
);
CREATE TABLE member (
    c int,q int,p int,t int,b int, PRIMARY KEY(c,q,p,t,b),
    FOREIGN KEY(c,q) REFERENCES bound,FOREIGN KEY(c,p,t,b) REFERENCES offer
);
CREATE VIEW eligible AS
SELECT o.*,s.f,(a.prefs[1]=o.t)::int AS first_choice
FROM offer o JOIN applicant a USING(c,p) JOIN course s USING(c,t)
WHERE a.consent AND o.t=ANY(a.prefs);

-- Identity decisions are explicit fixtures, not guesses based on matching payloads.
CREATE TABLE binding (
    c int REFERENCES batch, src text, kind text CHECK(kind IN ('application','event')),
    external_id text CHECK(length(external_id)>0), valid tstzrange NOT NULL,
    target int NOT NULL, evidence text NOT NULL CHECK(length(evidence)>0),
    CHECK(NOT isempty(valid) AND lower_inc(valid) AND NOT upper_inc(valid)),
    EXCLUDE USING gist(c WITH =,src WITH =,kind WITH =,external_id WITH =,valid WITH &&),
    PRIMARY KEY(c,src,kind,external_id,valid)
);
-- Frozen sets of candidate links, submitted for a specific interval.
CREATE TABLE claim (
    c int REFERENCES batch,src text,kind text CHECK(kind IN ('application','event')),
    external_id text,valid tstzrange,target int,ref text CHECK(length(ref)>0),
    verified boolean NOT NULL,
    PRIMARY KEY(c,src,kind,external_id,valid,ref)
);
CREATE FUNCTION reconcile(k int,ch text,entity text,xid text,period tstzrange)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE locked boolean; dest int; candidates int; refs text;
BEGIN
    SELECT closed INTO STRICT locked FROM batch WHERE c=k FOR UPDATE;
    IF locked THEN RETURN 'closed'; END IF;
    SELECT count(DISTINCT target),min(target),string_agg(ref,',' ORDER BY ref COLLATE "C")
        INTO candidates,dest,refs FROM claim
        WHERE c=k AND src=ch AND kind=entity AND external_id=xid AND valid=period AND verified;
    IF candidates=0 THEN RETURN 'no_evidence'; END IF;
    IF candidates>1 OR EXISTS(SELECT FROM claim WHERE c=k AND src=ch AND kind=entity
        AND external_id=xid AND valid && period AND verified AND target<>dest)
        THEN RETURN 'ambiguous'; END IF;
    IF entity='application' AND NOT EXISTS(SELECT FROM applicant WHERE c=k AND p=dest)
        THEN RETURN 'missing_target'; END IF;
    IF EXISTS(SELECT FROM binding WHERE c=k AND src=ch AND kind=entity AND
        external_id=xid AND valid=period AND target=dest) THEN RETURN 'duplicate'; END IF;
    INSERT INTO binding VALUES(k,ch,entity,xid,period,dest,refs);
    RETURN 'linked';
EXCEPTION WHEN exclusion_violation THEN RETURN 'overlap';
END $$;
CREATE TABLE packet (
    c int REFERENCES batch,src text,seq int CHECK(seq>0),app text NOT NULL,ev text NOT NULL,
    moment timestamptz NOT NULL,body jsonb NOT NULL,PRIMARY KEY(c,src,seq)
);
CREATE TABLE applied (
    c int,e int,p int NOT NULL,body jsonb NOT NULL,moment timestamptz NOT NULL,rev int NOT NULL,
    PRIMARY KEY(c,e), UNIQUE(c,rev), FOREIGN KEY(c,p) REFERENCES applicant
);
CREATE TABLE ack (
    c int,src text,seq int,e int NOT NULL,
    PRIMARY KEY(c,src,seq), FOREIGN KEY(c,src,seq) REFERENCES packet,
    FOREIGN KEY(c,e) REFERENCES applied
);
CREATE TABLE dispute (
    c int REFERENCES batch,src text,seq int,reason text NOT NULL,details jsonb NOT NULL,
    PRIMARY KEY(c,src,seq,reason)
);
CREATE FUNCTION patch(k int,ch text,n int,app_id text,event_id text,at_time timestamptz,msg jsonb)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE
    gate batch%ROWTYPE; old packet%ROWTYPE; prior applied%ROWTYPE; a applicant%ROWTYPE;
    who int; token int; err text; v int[]; base_c int; base_p int; seen boolean;
BEGIN
    SELECT * INTO STRICT gate FROM batch WHERE c=k FOR UPDATE;
    SELECT * INTO old FROM packet WHERE c=k AND src=ch AND seq=n;
    seen:=FOUND;
    IF seen AND (old.app,old.ev,old.moment,old.body) IS DISTINCT FROM
        (app_id,event_id,at_time,msg) THEN err:='packet_conflict';
    ELSIF EXISTS(SELECT FROM ack WHERE c=k AND src=ch AND seq=n) THEN RETURN 'duplicate';
    ELSIF gate.closed THEN err:='review_after_close';
    END IF;
    IF err IS NOT NULL THEN
        INSERT INTO dispute VALUES(k,ch,n,err,jsonb_build_array(app_id,event_id,at_time,msg))
            ON CONFLICT DO NOTHING;
        RETURN err;
    END IF;
    IF NOT seen THEN
        INSERT INTO packet VALUES(k,ch,n,app_id,event_id,at_time,msg);
    END IF;
    SELECT target INTO who FROM binding WHERE c=k AND src=ch AND kind='application'
        AND external_id=app_id AND valid @> at_time;
    SELECT target INTO token FROM binding WHERE c=k AND src=ch AND kind='event'
        AND external_id=event_id AND valid @> at_time;
    SELECT * INTO a FROM applicant WHERE c=k AND p=who;
    IF NOT FOUND OR token IS NULL THEN RETURN 'unmapped'; END IF;
    SELECT * INTO prior FROM applied WHERE c=k AND e=token;
    IF FOUND THEN
        IF (prior.p,prior.body,prior.moment) IS DISTINCT FROM (who,msg,at_time) THEN
            INSERT INTO dispute VALUES(k,ch,n,'event_conflict',msg) ON CONFLICT DO NOTHING;
            RETURN 'event_conflict';
        END IF;
        INSERT INTO ack VALUES(k,ch,n,token);
        RETURN 'mirror';
    END IF;
    -- The processor first validates the entire packet, then changes both fields atomically.
    IF jsonb_typeof(msg)<>'object' OR NOT (msg ?| ARRAY['consent','prefs']) THEN RETURN 'invalid'; END IF;
    IF msg-ARRAY['consent','prefs','vc','vp']<>'{}' OR
       (msg?'consent')<>(msg?'vc') OR (msg?'prefs')<>(msg?'vp') THEN RETURN 'invalid'; END IF;
    IF msg?'consent' THEN
        IF jsonb_typeof(msg->'consent') NOT IN ('boolean','null')
           OR jsonb_typeof(msg->'vc')<>'number' OR (msg->>'vc')!~'^[0-9]{1,9}$'
           THEN RETURN 'invalid'; END IF;
        base_c:=(msg->>'vc')::int;
    END IF;
    IF msg?'prefs' THEN
        IF jsonb_typeof(msg->'prefs') NOT IN ('array','null')
           OR jsonb_typeof(msg->'vp')<>'number' OR (msg->>'vp')!~'^[0-9]{1,9}$'
           THEN RETURN 'invalid'; END IF;
        base_p:=(msg->>'vp')::int;
        IF jsonb_typeof(msg->'prefs')='array' THEN
            IF EXISTS (SELECT FROM jsonb_array_elements(msg->'prefs') x
               WHERE jsonb_typeof(x)<>'number' OR x::text!~'^[0-9]{1,9}$') THEN RETURN 'invalid'; END IF;
            v:=ARRAY(SELECT value::int FROM jsonb_array_elements_text(msg->'prefs') WITH ORDINALITY
                     ORDER BY ordinality);
            IF cardinality(v)=0 OR cardinality(v)<>(SELECT count(*) FROM course WHERE c=k AND t=ANY(v))
                THEN RETURN 'invalid'; END IF;
        END IF;
    END IF;
    IF base_c<a.vc OR base_p<a.vp THEN RETURN 'field_conflict'; END IF;
    IF base_c>a.vc OR base_p>a.vp THEN RETURN 'waiting_parent'; END IF;
    UPDATE applicant SET
        consent=CASE WHEN msg?'consent' THEN (msg->>'consent')::boolean ELSE consent END,
        prefs=CASE WHEN msg?'prefs' THEN v ELSE prefs END,
        vc=vc+(msg?'consent')::int,vp=vp+(msg?'prefs')::int WHERE c=k AND p=who;
    UPDATE batch SET rev=rev+1 WHERE c=k;
    INSERT INTO applied VALUES(k,token,who,msg,at_time,gate.rev+1);
    INSERT INTO ack VALUES(k,ch,n,token);
    RETURN 'applied';
END $$;
CREATE FUNCTION readiness(k int) RETURNS text LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,allocation AS $$
    SELECT CASE
       WHEN EXISTS(SELECT FROM dispute WHERE c=k) THEN 'dispute'
       WHEN EXISTS(SELECT FROM packet r WHERE c=k AND NOT EXISTS
            (SELECT FROM ack x WHERE x.c=k AND x.src=r.src AND x.seq=r.seq)) THEN 'pending'
       WHEN EXISTS(SELECT FROM applicant WHERE c=k AND
            (consent IS NULL OR (consent AND prefs IS NULL))) THEN 'incomplete'
       ELSE 'ready' END
$$;

CREATE TABLE debit (
    c int,p int,t int NOT NULL,b int NOT NULL,PRIMARY KEY(c,p),
    FOREIGN KEY(c,p,t,b) REFERENCES offer
);
CREATE TABLE receipt (
    c int PRIMARY KEY REFERENCES batch,rev int NOT NULL,objective bigint[] NOT NULL,
    engine text NOT NULL,published_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE FUNCTION publish(k int,expected int,plan jsonb,goal bigint[],solver text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE gate batch%ROWTYPE; state text; actual bigint[];
BEGIN
    SELECT * INTO STRICT gate FROM batch WHERE c=k FOR UPDATE;
    IF gate.closed THEN RETURN 'closed'; END IF;
    IF expected IS DISTINCT FROM gate.rev THEN RETURN 'stale'; END IF;
    state:=readiness(k);
    IF state<>'ready' THEN RETURN state; END IF;
    IF jsonb_typeof(plan) IS DISTINCT FROM 'array' THEN RAISE EXCEPTION 'invalid_plan'; END IF;
    INSERT INTO debit SELECT k,p,t,b FROM jsonb_to_recordset(plan) AS x(p int,t int,b int);
    SELECT ARRAY[count(*),coalesce(sum(score),0),coalesce(sum(first_choice),0),coalesce(sum(cost),0)]
        INTO actual FROM debit JOIN eligible USING(c,p,t,b) WHERE c=k;
    IF actual[1]<>jsonb_array_length(plan) OR actual IS DISTINCT FROM goal OR
        EXISTS(SELECT FROM debit JOIN course USING(c,t) WHERE c=k GROUP BY t,cap HAVING count(*)>cap) OR
        EXISTS(SELECT FROM debit JOIN basis USING(c,b) WHERE c=k GROUP BY b,cap HAVING count(*)>cap) OR
        EXISTS(SELECT FROM debit JOIN course USING(c,t) JOIN fund f USING(c,f)
            WHERE c=k GROUP BY f.f,f.cap HAVING count(*)>f.cap) OR
        EXISTS(WITH used AS (SELECT q,count(*) AS qty FROM debit JOIN member USING(c,p,t,b)
            WHERE c=k GROUP BY q) SELECT FROM bound LEFT JOIN used USING(q)
            WHERE c=k AND coalesce(qty,0) NOT BETWEEN lo AND hi)
        THEN RAISE EXCEPTION 'invalid_plan'; END IF;
    INSERT INTO receipt(c,rev,objective,engine) VALUES(k,expected,actual,solver);
    UPDATE batch SET closed=true WHERE c=k;
    RETURN 'published';
END $$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['claim','binding','packet','applied','ack','dispute','debit','receipt',
        'fund','course','basis','offer','member','bound'] LOOP
        EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                        FOR EACH STATEMENT EXECUTE FUNCTION adm.immutable()',t);
    END LOOP;
END $$;
CREATE ROLE intake6 NOLOGIN;
CREATE ROLE resolver6 NOLOGIN;
CREATE ROLE planner6 NOLOGIN;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA allocation FROM PUBLIC;
GRANT USAGE ON SCHEMA allocation TO intake6,planner6,resolver6;
GRANT EXECUTE ON FUNCTION reconcile TO resolver6;
GRANT EXECUTE ON FUNCTION patch TO intake6;
GRANT EXECUTE ON FUNCTION publish TO planner6;
GRANT SELECT ON batch,eligible,fund,course,basis,bound,member TO planner6;
GRANT EXECUTE ON FUNCTION readiness TO planner6;
