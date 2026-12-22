-- Loaded last, on the disposable ADM schema. Fixed inputs are sealed by role.
SET search_path=allocation,pg_catalog;
REVOKE EXECUTE ON FUNCTION commit7 FROM planner6;
REVOKE EXECUTE ON FUNCTION return7 FROM registrar7;
REVOKE EXECUTE ON FUNCTION fix7 FROM correction7;
ALTER FUNCTION proof7(int) RENAME TO relaxed7;

-- A tight lower bound forces every eligible member of that bound.
-- If forced triples already fill the total fund, no other map can be optimal.
CREATE FUNCTION proof7(k int) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,allocation AS $$
DECLARE answer jsonb; forced jsonb; capacity bigint; n bigint;
BEGIN
    answer:=relaxed7(k);
    IF answer->>'status'<>'unproven' THEN RETURN answer; END IF;
    SELECT sum(cap) INTO capacity FROM fund WHERE c=k;
    WITH links AS (
        SELECT m.q,m.p,m.t,m.b,a.lo,count(*) OVER(PARTITION BY m.q) AS available
        FROM member m JOIN bound a USING(c,q) JOIN eligible USING(c,p,t,b) WHERE m.c=k
    ), mandatory AS (SELECT DISTINCT p,t,b FROM links WHERE lo=available)
    SELECT count(*),jsonb_object_agg(p,jsonb_build_array(t,b)) INTO n,forced FROM mandatory;
    IF n>capacity OR n>(SELECT count(*) FROM jsonb_each(forced)) THEN
        RETURN '{"status":"infeasible","method":"mandatory"}';
    END IF;
    IF n=capacity AND n>0 THEN
        RETURN jsonb_build_object('status','candidate','method','mandatory','plan',forced);
    END IF;
    -- Two interchangeable winners at a single homogeneous boundary prove ambiguity.
    IF (SELECT count(*) FROM course WHERE c=k)=1
       AND (SELECT count(*) FROM basis WHERE c=k)=1
       AND (SELECT min(cap) FROM course WHERE c=k)>=capacity
       AND (SELECT min(cap) FROM basis WHERE c=k)>=capacity
       AND (SELECT count(*) FROM eligible WHERE c=k)>capacity AND capacity>0
       AND (SELECT count(DISTINCT (score,first_choice,cost)) FROM eligible WHERE c=k)=1
    THEN
        -- IDs select test witnesses only. No witness is used as a winner.
        -- Two feasible full maps with identical objectives prove ambiguity.
        IF (WITH ordered AS (
              SELECT p,t,b,row_number() OVER(ORDER BY p) AS pos FROM eligible WHERE c=k
            ), witnesses AS (
              SELECT skip FROM generate_series(1,least(capacity+1,32)) skip
              WHERE NOT EXISTS(
                SELECT FROM bound a WHERE a.c=k AND
                  (SELECT count(*) FROM ordered o JOIN member m USING(p,t,b)
                   WHERE m.c=k AND m.q=a.q AND o.pos<=capacity+1 AND o.pos<>skip)
                       NOT BETWEEN a.lo AND a.hi)
              LIMIT 2
            ) SELECT count(*) FROM witnesses)=2 THEN
            RETURN '{"status":"ambiguous","method":"exchange"}';
        END IF;
    END IF;
    RETURN answer;
END $$;

CREATE TABLE manifest8(
    c int REFERENCES batch,src text,last_seq int NOT NULL CHECK(last_seq>=0),
    PRIMARY KEY(c,src)
);
CREATE TABLE request8(
    successor int PRIMARY KEY REFERENCES batch,parent int UNIQUE NOT NULL REFERENCES certificate7,
    kind text NOT NULL CHECK(kind IN ('application','event','withdrawal')),src text NOT NULL,xid text NOT NULL,
    period tstzrange NOT NULL,previous int NOT NULL,replacement int NOT NULL,
    reason text NOT NULL CHECK(length(trim(reason))>0),CHECK(successor>parent AND previous<>replacement)
);
CREATE TABLE outcome8(
    c int PRIMARY KEY REFERENCES certificate7,previous int UNIQUE REFERENCES certificate7,
    amount int NOT NULL CHECK(amount>=0),digest text NOT NULL
);
CREATE TABLE notice8(
    code text PRIMARY KEY, parent_code text REFERENCES notice8, kind text NOT NULL,
    amount int NOT NULL CHECK(amount>=0),digest text NOT NULL
);
CREATE TABLE sent8(code text PRIMARY KEY REFERENCES notice8,digest text NOT NULL);
CREATE VIEW current8 AS
SELECT * FROM outcome8 o WHERE NOT EXISTS(SELECT FROM outcome8 r WHERE r.previous=o.c);
CREATE VIEW queue8 AS SELECT o.* FROM notice8 o LEFT JOIN sent8 s USING(code) WHERE s.code IS NULL;
CREATE INDEX packet8_application ON packet(c,src,app,moment);
CREATE INDEX packet8_event ON packet(c,src,ev,moment);

-- The three lab channels are mandatory, including a positive confirmation of zero.
CREATE FUNCTION channels8(k int) RETURNS boolean LANGUAGE sql STABLE
SET search_path=pg_catalog,allocation AS $$
    SELECT NOT EXISTS(SELECT src FROM adm.required_source EXCEPT SELECT src FROM manifest8 WHERE c=k)
       AND NOT EXISTS(SELECT src FROM manifest8 WHERE c=k EXCEPT SELECT src FROM adm.required_source)
       AND NOT EXISTS(SELECT FROM packet a WHERE a.c=k AND NOT EXISTS
            (SELECT FROM manifest8 m WHERE m.c=k AND m.src=a.src AND a.seq<=m.last_seq))
       AND NOT EXISTS(SELECT FROM manifest8 m WHERE m.c=k AND m.last_seq<>
            (SELECT count(*) FROM packet a WHERE a.c=k AND a.src=m.src))
$$;

-- Rebuild the proposed successor from immutable inputs, including the corrected
-- slice of a time interval. Nothing is transferred to a new person in place.
CREATE FUNCTION draft8(k int,z int,domain text,ch text,key text,part tstzrange,
                         old_id int,new_id int,why text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE a record; item record; result text; existing request8%ROWTYPE; n int;
BEGIN
    PERFORM FROM batch WHERE c=k FOR UPDATE;
    SELECT * INTO existing FROM request8 WHERE parent=k;
    IF FOUND THEN
        IF (existing.successor,existing.kind,existing.src,existing.xid,existing.period,
            existing.previous,existing.replacement,existing.reason) IS NOT DISTINCT FROM
            (z,domain,ch,key,part,old_id,new_id,why) THEN RETURN 'duplicate'; END IF;
        RETURN 'conflict';
    END IF;
    IF NOT EXISTS(SELECT FROM current8 WHERE c=k) OR NOT channels8(k) OR readiness(k)<>'ready'
        THEN RETURN 'not_current'; END IF;
    IF domain='withdrawal' THEN
        IF k>=z OR EXISTS(SELECT FROM batch WHERE c=z) OR NOT EXISTS
            (SELECT FROM active7 WHERE c=k AND p=old_id) THEN RETURN 'invalid_return'; END IF;
    ELSIF k>=z OR EXISTS(SELECT FROM batch WHERE c=z) OR domain NOT IN ('event','application')
       OR old_id=new_id OR new_id<=0 OR isempty(part) OR NOT lower_inc(part) OR upper_inc(part)
       OR NOT EXISTS(SELECT FROM binding WHERE c=k AND src=ch AND kind=domain
         AND external_id=key AND valid @> part AND target=old_id)
       OR NOT EXISTS(SELECT FROM packet WHERE c=k AND src=ch AND moment <@ part
         AND CASE domain WHEN 'event' THEN ev ELSE app END=key)
       OR (domain='application' AND NOT EXISTS(SELECT FROM applicant WHERE c=k AND p=new_id))
       THEN RETURN 'invalid_correction'; END IF;
    IF EXISTS(SELECT p FROM applicant WHERE c=k EXCEPT SELECT p FROM baseline7 WHERE c=k)
       THEN RETURN 'missing_base'; END IF;
    INSERT INTO batch(c) VALUES(z);
    INSERT INTO request8 VALUES(z,k,domain,ch,key,part,old_id,new_id,why);
    INSERT INTO applicant SELECT z,p,consent,prefs,0,0 FROM baseline7 WHERE c=k;
    INSERT INTO baseline7 SELECT z,p,consent,prefs FROM baseline7 WHERE c=k;
    INSERT INTO fund SELECT z,f,cap FROM fund WHERE c=k;
    INSERT INTO course SELECT z,t,f,cap FROM course WHERE c=k;
    INSERT INTO basis SELECT z,b,cap FROM basis WHERE c=k;
    INSERT INTO offer SELECT z,p,t,b,score,cost FROM offer WHERE c=k;
    INSERT INTO bound SELECT z,q,lo,hi FROM bound WHERE c=k;
    INSERT INTO member SELECT z,q,p,t,b FROM member WHERE c=k;
    INSERT INTO block7 SELECT z,p,g FROM block7 WHERE c=k;
    INSERT INTO identity7 SELECT z,p,person FROM identity7 WHERE c=k;
    INSERT INTO need7 SELECT z,p,t,b,r FROM need7 WHERE c=k;
    INSERT INTO manifest8 SELECT z,src,last_seq+(domain='withdrawal' AND src='desk')::int
        FROM manifest8 WHERE c=k;
    FOR a IN SELECT * FROM binding WHERE c=k LOOP
        IF a.src=ch AND a.kind=domain AND a.external_id=key AND a.valid @> part THEN
            INSERT INTO original_binding7 SELECT z,ch,domain,key,piece,old_id,a.evidence
                FROM unnest(tstzmultirange(a.valid)-tstzmultirange(part)) piece;
            INSERT INTO original_binding7 VALUES(z,ch,domain,key,part,new_id,why);
        ELSE
            INSERT INTO original_binding7 VALUES(z,a.src,a.kind,a.external_id,a.valid,a.target,a.evidence);
        END IF;
    END LOOP;
    FOR item IN SELECT d.* FROM packet d JOIN ack s USING(c,src,seq)
                JOIN original_apply7 e ON e.c=d.c AND e.e=s.e WHERE d.c=k
                ORDER BY e.rev,d.src COLLATE "C",d.seq LOOP
        result:=patch(z,item.src,item.seq,item.app,item.ev,item.moment,item.body);
        IF result NOT IN ('applied','mirror') THEN RAISE EXCEPTION 'replay_rejected %',result; END IF;
    END LOOP;
    IF domain='withdrawal' THEN
        SELECT last_seq INTO n FROM manifest8 WHERE c=z AND src='desk';
        INSERT INTO original_binding7 VALUES(z,'desk','application',key,part,old_id,why),
                                           (z,'desk','event',key,part,new_id,why);
        result:=patch(z,'desk',n,key,key,lower(part),
            jsonb_build_object('consent',false,'vc',(SELECT vc FROM applicant WHERE c=z AND p=old_id)));
        IF result<>'applied' OR return7(k,old_id,format('withdraw-%s',z),why)<>'returned'
            THEN RAISE EXCEPTION 'withdrawal_rejected'; END IF;
        INSERT INTO notice8 SELECT 'w'||z,'r'||k,'withdrawal',count(*),
            encode(sha256(convert_to(jsonb_build_array('withdrawal',k,z,count(*))::text,'UTF8')),'hex')
            FROM active7 WHERE c=k;
    END IF;
    RETURN 'prepared';
END $$;

CREATE FUNCTION revise8(k int,z int,domain text,ch text,key text,part tstzrange,
                        old_id int,new_id int,why text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
BEGIN
    IF domain IS NULL OR domain NOT IN ('event','application') THEN RETURN 'invalid_correction'; END IF;
    RETURN draft8(k,z,domain,ch,key,part,old_id,new_id,why);
END $$;
CREATE FUNCTION withdraw8(k int,z int,who int,moment timestamptz,why text)
RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
    SELECT draft8(k,z,'withdrawal','desk','withdraw-'||z,tstzrange(moment,NULL,'[)'),who,-z,why)
$$;
CREATE VIEW quota_gap8 AS
SELECT o.c,a.q,a.lo-count(d.p) deficit FROM current8 o JOIN bound a ON o.c=a.c
LEFT JOIN member m ON m.c=a.c AND m.q=a.q LEFT JOIN active7 d
    ON d.c=m.c AND d.p=m.p AND d.t=m.t AND d.b=m.b
GROUP BY o.c,a.q,a.lo HAVING count(d.p)<a.lo;

CREATE FUNCTION activate8(k int,expected jsonb,proposed jsonb,goal bigint[])
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE old_id int; r record; result text;
BEGIN
    SELECT parent INTO old_id FROM request8 WHERE successor=k;
    PERFORM FROM batch WHERE c IN (old_id,k) ORDER BY c FOR UPDATE;
    IF NOT EXISTS(SELECT FROM batch WHERE c=k) THEN RETURN 'unknown'; END IF;
    IF old_id IS DISTINCT FROM (SELECT parent FROM request8 WHERE successor=k) THEN RETURN 'stale'; END IF;
    IF EXISTS(SELECT FROM outcome8 WHERE c=k) THEN RETURN 'closed'; END IF;
    PERFORM FROM resource7 WHERE id IN (SELECT r0.r FROM need7 r0 WHERE r0.c IN (old_id,k))
        ORDER BY id FOR UPDATE;
    IF expected IS DISTINCT FROM stamp7(k) THEN RETURN 'stale'; END IF;
    IF NOT channels8(k) THEN RETURN 'input_gap'; END IF;
    IF readiness(k)<>'ready' THEN RETURN readiness(k); END IF;
    IF old_id IS NOT NULL THEN
        IF NOT EXISTS(SELECT FROM current8 WHERE c=old_id) OR readiness(old_id)<>'ready'
            THEN RETURN 'source_changed'; END IF;
        IF EXISTS(SELECT FROM demand7 d JOIN resource7 s ON d.r=s.id
                  WHERE d.c=old_id AND NOT s.reusable)
            THEN RETURN 'right_review'; END IF;
    END IF;
    BEGIN
        FOR r IN SELECT p FROM active7 WHERE c=old_id ORDER BY p LOOP
            IF return7(old_id,r.p,format('supersede-%s-%s',k,r.p),'review')<>'returned'
                THEN RAISE EXCEPTION 'invalid_return'; END IF;
        END LOOP;
        result:=commit7(k,stamp7(k),proposed,goal);
        IF result<>'published' THEN RAISE EXCEPTION USING ERRCODE='P8001',MESSAGE=result; END IF;
        INSERT INTO outcome8 SELECT k,old_id,(SELECT count(*) FROM debit WHERE c=k),
            encode(sha256(convert_to(jsonb_build_array(k,old_id,method,stamp,plan,goal)::text,'UTF8')),'hex')
            FROM certificate7 WHERE c=k;
        INSERT INTO notice8 SELECT 'r'||k,CASE WHEN kind='withdrawal' THEN 'w'||k ELSE 'r'||old_id END,
          coalesce(kind,'initial'),o.amount,o.digest FROM outcome8 o LEFT JOIN request8 ON successor=o.c WHERE o.c=k;
    EXCEPTION WHEN SQLSTATE 'P8001' THEN RETURN SQLERRM;
    END;
    RETURN 'published';
END $$;

CREATE FUNCTION confirm8(k text,h text) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,allocation AS $$
BEGIN
    IF NOT EXISTS(SELECT FROM notice8 WHERE code=k AND digest=h) THEN RETURN 'mismatch'; END IF;
    INSERT INTO sent8 VALUES(k,h) ON CONFLICT DO NOTHING;
    IF FOUND THEN RETURN 'ack'; END IF;
    RETURN 'duplicate';
END $$;
CREATE ROLE release8 NOLOGIN;
CREATE ROLE relay8 NOLOGIN;
GRANT USAGE ON SCHEMA allocation TO release8,relay8;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA allocation FROM PUBLIC;
GRANT EXECUTE ON FUNCTION activate8,stamp7 TO release8;
GRANT EXECUTE ON FUNCTION revise8 TO correction7;
GRANT EXECUTE ON FUNCTION withdraw8 TO registrar7;
GRANT SELECT ON queue8 TO relay8;
GRANT EXECUTE ON FUNCTION confirm8 TO relay8;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['request8','outcome8','notice8','sent8','manifest8'] LOOP
        EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                         FOR EACH STATEMENT EXECUTE FUNCTION adm.immutable()',t);
    END LOOP;
END $$;
