-- Loaded in a disposable cluster after debit.sql. All fixture inputs except
-- application revisions, corrections and resource movements are sealed by role.
SET search_path=allocation,pg_catalog;
REVOKE EXECUTE ON FUNCTION publish FROM planner6;

-- Optional blocks for an upper bound. Only constraints wholly inside a block
-- are needed here. Global feasibility is checked separately by publish().
CREATE TABLE block7 (
    c int,p int,g int NOT NULL, PRIMARY KEY(c,p),
    FOREIGN KEY(c,p) REFERENCES applicant
);
CREATE VIEW edges7 AS
SELECT e.*,coalesce(z.g,0) AS g FROM eligible e LEFT JOIN block7 z USING(c,p);

CREATE FUNCTION proof7(k int) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,allocation SET enable_nestloop=off AS $$
DECLARE
    n int; cap bigint; result jsonb; split boolean;
BEGIN
    SELECT coalesce(max(cnt),0) INTO n FROM
      (SELECT count(*) cnt FROM edges7 WHERE c=k GROUP BY g) r;
    IF n>16 THEN
        -- Relax every constraint except one debit per person and total fund.
        -- A strict boundary AND a unique best triple for each selected person
        -- certify uniqueness if the resulting map passes the physical checks.
        SELECT coalesce(sum(f.cap),0) INTO cap FROM fund f WHERE c=k;
        WITH choices AS (
            SELECT *,rank() OVER(PARTITION BY p ORDER BY score DESC,first_choice DESC,cost) r
            FROM eligible WHERE c=k
        ), best AS (
            SELECT p,score,first_choice,cost,count(*) ways,min(t) t,min(b) b
            FROM choices WHERE r=1 GROUP BY p,score,first_choice,cost
        ), ordered AS (
            SELECT *,rank() OVER(ORDER BY score DESC,first_choice DESC,cost) pos,
                count(*) OVER(PARTITION BY score,first_choice,cost) peers FROM best
        )
        SELECT CASE WHEN bool_or(ways>1 OR pos+peers-1>cap) THEN
            '{"method":"fund_bound","status":"unproven"}'::jsonb
          ELSE jsonb_build_object('method','fund_bound','status','candidate',
               'plan',coalesce(jsonb_object_agg(p,jsonb_build_array(t,b)),'{}')) END
        INTO result FROM ordered WHERE pos<=cap;
        RETURN result;
    END IF;
    SELECT EXISTS(SELECT FROM block7 WHERE c=k) INTO split;
    IF EXISTS(SELECT FROM member m LEFT JOIN block7 z USING(c,p)
              WHERE m.c=k GROUP BY q HAVING count(DISTINCT coalesce(z.g,0))>1)
        THEN RETURN '{"method":"blocks","status":"unproven"}'; END IF;
    -- Empty groups with a positive lower bound cannot be satisfied.
    IF EXISTS(SELECT FROM bound a WHERE a.c=k AND a.lo>0 AND NOT EXISTS
        (SELECT FROM member m WHERE m.c=k AND m.q=a.q)) THEN
        RETURN '{"method":"exact","status":"infeasible"}'; END IF;
    WITH RECURSIVE opts AS MATERIALIZED (
        SELECT g,p,t,b,score,first_choice,cost FROM edges7 WHERE c=k
    ), persons AS (
        SELECT g,p,row_number() OVER(PARTITION BY g ORDER BY p) idx
        FROM (SELECT DISTINCT g,p FROM opts) d
    ), sizes AS (
        SELECT z.g,count(u.p) AS len FROM (SELECT DISTINCT coalesce(b.g,0) g FROM applicant a LEFT JOIN block7 b USING(c,p) WHERE a.c=k) z LEFT JOIN persons u USING(g) GROUP BY z.g
    ), search(g,i,plan,places,total,firsts,expense) AS (
        SELECT g,0,'{}'::jsonb,0,0::bigint,0,0::bigint FROM sizes
        UNION ALL
        SELECT s.g,i+1,plan || CASE WHEN o.t IS NULL THEN '{}'::jsonb ELSE
            jsonb_build_object(u.p,jsonb_build_array(o.t,o.b)) END,
            places+(o.t IS NOT NULL)::int,total+coalesce(o.score,0),
            firsts+coalesce(o.first_choice,0),expense+coalesce(o.cost,0)
        FROM search s JOIN persons u ON u.g=s.g AND u.idx=i+1
        JOIN (SELECT * FROM opts UNION ALL SELECT g,p,NULL,NULL,NULL,NULL,NULL FROM persons) o
            ON o.g=u.g AND o.p=u.p
    ), restrictions AS MATERIALIZED (
        SELECT coalesce(z.g,0) g,q,lo,hi,m.p,m.t,m.b
        FROM member m JOIN bound USING(c,q) LEFT JOIN block7 z USING(c,p) WHERE m.c=k
    ), finals AS MATERIALIZED (
        SELECT row_number() OVER() AS candidate,s.g,plan,ARRAY[places,total,firsts,-expense] merit
        FROM search s JOIN sizes h ON h.g=s.g AND h.len=s.i
    ), rejected AS MATERIALIZED (
        SELECT s.candidate FROM finals s JOIN restrictions r USING(g)
        GROUP BY s.candidate,q,lo,hi
        HAVING count(*) FILTER(WHERE s.plan->r.p::text=jsonb_build_array(r.t,r.b))
                    NOT BETWEEN lo AND hi
    ), valid AS (
        SELECT s.g,plan,merit FROM finals s
        WHERE NOT EXISTS(SELECT FROM rejected x WHERE x.candidate=s.candidate)
          AND NOT EXISTS(SELECT FROM jsonb_each(plan) j JOIN course a
                ON a.c=k AND a.t=(j.value->>0)::int GROUP BY a.t,a.cap HAVING count(*)>a.cap)
          AND NOT EXISTS(SELECT FROM jsonb_each(plan) j JOIN basis a
                ON a.c=k AND a.b=(j.value->>1)::int GROUP BY a.b,a.cap HAVING count(*)>a.cap)
          AND NOT EXISTS(SELECT FROM jsonb_each(plan) j JOIN course a
                ON a.c=k AND a.t=(j.value->>0)::int JOIN fund f USING(c,f)
                GROUP BY f.f,f.cap HAVING count(*)>f.cap)
    ), ranked AS (
        SELECT *,rank() OVER(PARTITION BY g ORDER BY merit DESC) pos FROM valid
    ), winners AS (
        SELECT g,plan FROM ranked WHERE pos=1
    )
    SELECT jsonb_build_object('method',CASE WHEN split THEN 'blocks' ELSE 'exact' END,
      'status',CASE WHEN EXISTS(SELECT g FROM sizes EXCEPT SELECT g FROM winners)
                       THEN 'infeasible'
                    WHEN EXISTS(SELECT g FROM winners GROUP BY g HAVING count(*)>1)
                       THEN CASE WHEN split THEN 'unproven' ELSE 'ambiguous' END
                    ELSE 'candidate' END,
      'plan',coalesce((SELECT jsonb_object_agg(j.key,j.value)
        FROM winners w CROSS JOIN LATERAL jsonb_each(w.plan) j),'{}'::jsonb))
    INTO result;
    RETURN result;
END $$;

-- A physical stock and an entitlement may span several distinct competitions.
CREATE TABLE resource7 (
    id int PRIMARY KEY, category text NOT NULL CHECK(category IN ('seat','right')),
    owner_id int, capacity int NOT NULL CHECK(capacity>0),
    reusable boolean NOT NULL, used int NOT NULL DEFAULT 0 CHECK(used BETWEEN 0 AND capacity),
    epoch bigint NOT NULL DEFAULT 0,
    CHECK((category='right')=(owner_id IS NOT NULL)),
    CHECK(category<>'seat' OR reusable)
);
CREATE TABLE identity7 (
    c int,p int,person int NOT NULL,PRIMARY KEY(c,p),FOREIGN KEY(c,p) REFERENCES applicant
);
CREATE TABLE need7 (
    c int,p int,t int,b int,r int REFERENCES resource7,
    PRIMARY KEY(c,p,t,b,r),FOREIGN KEY(c,p,t,b) REFERENCES offer
);
CREATE TABLE certificate7 (
    c int PRIMARY KEY REFERENCES receipt, stamp jsonb NOT NULL,
    method text NOT NULL, plan jsonb NOT NULL
);
CREATE TABLE movement7 (
    c int,p int,r int REFERENCES resource7,delta int CHECK(delta IN(-1,1)),epoch bigint NOT NULL,
    PRIMARY KEY(c,p,r,delta),FOREIGN KEY(c,p) REFERENCES debit
);
CREATE TABLE refund7 (
    c int,p int,request text UNIQUE NOT NULL,reason text NOT NULL CHECK(length(reason)>0),
    PRIMARY KEY(c,p),FOREIGN KEY(c,p) REFERENCES debit
);
CREATE VIEW active7 AS
SELECT d.* FROM debit d LEFT JOIN refund7 f USING(c,p) WHERE f.p IS NULL;
CREATE VIEW demand7 AS
SELECT d.c,d.p,m.r FROM debit d JOIN need7 m USING(c,p,t,b);
CREATE FUNCTION stamp7(k int) RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,allocation AS $$
    SELECT jsonb_build_object('revision',rev,'resources',coalesce((
        SELECT jsonb_object_agg(id,epoch) FROM resource7
        WHERE id IN (SELECT r FROM need7 WHERE c=k)),'{}'))
    FROM batch WHERE c=k
$$;
CREATE FUNCTION lock7(k int) RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,allocation AS $$
BEGIN
    PERFORM FROM batch WHERE c=k FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'missing_batch'; END IF;
    PERFORM FROM resource7 WHERE id IN (SELECT r FROM need7 WHERE c=k)
        ORDER BY id FOR UPDATE;
END $$;

CREATE FUNCTION commit7(k int,expected jsonb,proposed jsonb,goal bigint[])
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE proof jsonb; actual jsonb; state text;
BEGIN
    PERFORM lock7(k);
    IF (SELECT closed FROM batch WHERE c=k) THEN RETURN 'closed'; END IF;
    IF expected IS DISTINCT FROM stamp7(k) THEN RETURN 'stale'; END IF;
    IF EXISTS(SELECT FROM review7 WHERE c=k AND pending) THEN RETURN 'review'; END IF;
    state:=readiness(k);
    IF state<>'ready' THEN RETURN state; END IF;
    proof:=proof7(k);
    IF proof->>'status'<>'candidate' THEN RETURN proof->>'status'; END IF;
    SELECT coalesce(jsonb_object_agg(p,jsonb_build_array(t,b)),'{}') INTO actual
        FROM jsonb_to_recordset(proposed) AS x(p int,t int,b int);
    IF actual IS DISTINCT FROM proof->'plan' THEN RETURN 'not_certified'; END IF;
    -- In a resource-backed scope every selected triple needs exactly one seat.
    IF EXISTS(SELECT FROM identity7 WHERE c=k) AND EXISTS(
        SELECT FROM jsonb_to_recordset(proposed) AS x(p int,t int,b int)
        WHERE (SELECT count(*) FROM need7 m JOIN resource7 s ON m.r=s.id
               WHERE m.c=k AND m.p=x.p AND m.t=x.t AND m.b=x.b AND s.category='seat')<>1)
        THEN RETURN 'missing_seat'; END IF;
    IF EXISTS(SELECT FROM jsonb_to_recordset(proposed) AS x(p int,t int,b int)
        JOIN need7 m USING(p,t,b) JOIN resource7 s ON m.r=s.id
        LEFT JOIN identity7 i ON i.c=k AND i.p=x.p
        WHERE m.c=k AND s.category='right' AND i.person IS DISTINCT FROM s.owner_id)
        THEN RETURN 'wrong_owner'; END IF;
    IF EXISTS(SELECT FROM jsonb_to_recordset(proposed) AS x(p int,t int,b int)
        JOIN need7 m USING(p,t,b) JOIN resource7 s ON m.r=s.id WHERE m.c=k
        GROUP BY s.id,s.capacity,s.used HAVING count(*)>s.capacity-s.used)
        THEN RETURN 'resource_busy'; END IF;
    state:=publish(k,(expected->>'revision')::int,proposed,goal,'independent-sql-v1');
    IF state<>'published' THEN RAISE EXCEPTION 'publication_failed'; END IF;
    INSERT INTO certificate7 VALUES(k,expected,proof->>'method',actual);
    UPDATE resource7 s SET used=used+d.qty,epoch=epoch+1
        FROM (SELECT r,count(*) qty FROM demand7 WHERE c=k GROUP BY r) d WHERE d.r=s.id;
    INSERT INTO movement7 SELECT k,d.p,d.r,1,s.epoch FROM demand7 d
        JOIN resource7 s ON s.id=d.r WHERE d.c=k;
    RETURN 'published';
END $$;

CREATE FUNCTION return7(k int,who int,key text,why text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE old refund7%ROWTYPE;
BEGIN
    PERFORM lock7(k);
    SELECT * INTO old FROM refund7 WHERE c=k AND p=who;
    IF FOUND THEN
        IF (old.request,old.reason) IS NOT DISTINCT FROM (key,why) THEN RETURN 'duplicate'; END IF;
        RETURN 'already_returned';
    END IF;
    IF NOT EXISTS(SELECT FROM certificate7 WHERE c=k) OR NOT EXISTS
        (SELECT FROM demand7 d JOIN resource7 s ON s.id=d.r
         WHERE d.c=k AND d.p=who AND category='seat') THEN RETURN 'no_seat'; END IF;
    INSERT INTO refund7 VALUES(k,who,key,why);
    UPDATE resource7 s SET used=used-1,epoch=epoch+1 FROM demand7 d
        WHERE d.r=s.id AND d.c=k AND d.p=who AND s.reusable;
    INSERT INTO movement7 SELECT k,who,s.id,-1,s.epoch FROM demand7 d JOIN resource7 s ON d.r=s.id
        WHERE d.c=k AND d.p=who AND s.reusable;
    RETURN 'returned';
END $$;
-- Affected event IDs come from every acknowledged delivery, not only the first.
REVOKE EXECUTE ON FUNCTION reconcile FROM resolver6;
ALTER TABLE binding RENAME TO original_binding7;
CREATE TABLE baseline7 (
    c int,p int,consent boolean,prefs int[],PRIMARY KEY(c,p),
    FOREIGN KEY(c,p) REFERENCES applicant
);
CREATE TABLE revision7 (
    c int,src text,external_id text,valid tstzrange,rev int,
    before_id int NOT NULL,after_id int NOT NULL,reason text NOT NULL,
    PRIMARY KEY(c,rev),FOREIGN KEY(c,after_id) REFERENCES applicant,
    CHECK(before_id<>after_id AND length(reason)>0)
);
CREATE VIEW binding AS
SELECT a.c,a.src,a.kind,a.external_id,a.valid,coalesce(r.after_id,a.target) target,a.evidence
FROM original_binding7 a LEFT JOIN LATERAL (
    SELECT after_id FROM revision7 r WHERE r.c=a.c AND r.src=a.src AND
        r.external_id=a.external_id AND r.valid=a.valid AND a.kind='application'
        ORDER BY rev DESC LIMIT 1
) r ON true;
CREATE TABLE review7 (
    c int REFERENCES batch,request text,body jsonb NOT NULL,outcome text NOT NULL,
    impacted int[] NOT NULL,pending boolean NOT NULL,PRIMARY KEY(c,request)
);
CREATE VIEW routed7 AS
SELECT d.c,d.e,count(DISTINCT b.target) AS owners,min(b.target) AS person
FROM packet d0 JOIN ack d USING(c,src,seq)
JOIN binding b ON b.c=d.c AND b.src=d.src AND b.kind='application'
    AND b.external_id=d0.app AND b.valid @> d0.moment GROUP BY d.c,d.e;
-- Keep the original application of each event. Corrected reads use the current route.
ALTER TABLE applied RENAME TO original_apply7;
CREATE VIEW applied AS
SELECT a.c,a.e,coalesce(r.person,a.p) p,a.body,a.moment,a.rev
FROM original_apply7 a LEFT JOIN routed7 r USING(c,e);
CREATE FUNCTION insert_apply7() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,allocation AS $$
BEGIN
    INSERT INTO original_apply7 VALUES(NEW.c,NEW.e,NEW.p,NEW.body,NEW.moment,NEW.rev);
    RETURN NEW;
END $$;
CREATE TRIGGER route_insert INSTEAD OF INSERT ON applied FOR EACH ROW EXECUTE FUNCTION insert_apply7();

CREATE FUNCTION fix7(k int,key text,ch text,xid text,at_time timestamptz,prev int,
                     dest int,expected int,why text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,allocation AS $$
DECLARE g batch%ROWTYPE; link record; prev_request review7%ROWTYPE; payload jsonb;
        events int[]; op record; status text; n int;
BEGIN
    SELECT * INTO STRICT g FROM batch WHERE c=k FOR UPDATE;
    payload:=jsonb_build_array(ch,xid,extract(epoch from at_time),prev,dest,expected,why);
    SELECT * INTO prev_request FROM review7 WHERE c=k AND request=key;
    IF FOUND THEN
        IF prev_request.body<>payload THEN RETURN 'request_conflict'; END IF;
        RETURN prev_request.outcome;
    END IF;
    SELECT * INTO link FROM binding WHERE c=k AND src=ch AND kind='application'
        AND external_id=xid AND valid @> at_time;
    IF NOT FOUND THEN RETURN 'missing_link'; END IF;
    IF prev IS DISTINCT FROM link.target OR expected IS DISTINCT FROM g.rev THEN RETURN 'stale'; END IF;
    IF dest=prev OR NOT EXISTS(SELECT FROM applicant WHERE c=k AND p=dest)
        THEN RETURN 'invalid_target'; END IF;
    SELECT coalesce(array_agg(DISTINCT a.e ORDER BY a.e),'{}') INTO events FROM packet r
        JOIN ack a USING(c,src,seq) WHERE r.c=k AND r.src=ch AND r.app=xid AND link.valid @> r.moment;
    IF g.closed THEN status:='review_after_close';
    ELSIF EXISTS(SELECT FROM review7 WHERE c=k AND pending) THEN status:='review';
    ELSE
        BEGIN
            INSERT INTO revision7 VALUES(k,ch,xid,link.valid,g.rev+1,prev,dest,why);
            IF EXISTS(SELECT FROM routed7 WHERE c=k AND owners<>1)
                THEN RAISE EXCEPTION 'split_mirror'; END IF;
            UPDATE applicant a SET consent=b.consent,prefs=b.prefs,vc=0,vp=0
                FROM baseline7 b WHERE a.c=k AND b.c=k AND a.p=b.p;
            GET DIAGNOSTICS n=ROW_COUNT;
            IF n<>(SELECT count(*) FROM applicant WHERE c=k) THEN RAISE EXCEPTION 'missing_base'; END IF;
            FOR op IN SELECT * FROM applied WHERE c=k ORDER BY rev LOOP
                UPDATE applicant SET
                    consent=CASE WHEN op.body?'consent' THEN (op.body->>'consent')::boolean ELSE consent END,
                    prefs=CASE WHEN NOT (op.body?'prefs') THEN prefs
                        WHEN jsonb_typeof(op.body->'prefs')='null' THEN NULL
                        ELSE ARRAY(SELECT value::int FROM jsonb_array_elements_text(op.body->'prefs')
                                   WITH ORDINALITY ORDER BY ordinality) END,
                    vc=vc+(op.body?'consent')::int,vp=vp+(op.body?'prefs')::int
                    WHERE c=k AND p=op.p AND vc=coalesce((op.body->>'vc')::int,vc)
                        AND vp=coalesce((op.body->>'vp')::int,vp);
                IF NOT FOUND THEN RAISE EXCEPTION 'field_dependency'; END IF;
            END LOOP;
            UPDATE batch SET rev=rev+1 WHERE c=k;
            status:='corrected';
        EXCEPTION WHEN raise_exception THEN
            IF SQLERRM NOT IN ('split_mirror','missing_base','field_dependency') THEN RAISE; END IF;
            status:=SQLERRM;
        END;
    END IF;
    INSERT INTO review7 VALUES(k,key,payload,status,events,status<>'corrected');
    RETURN status;
END $$;

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['block7','identity7','need7','certificate7','movement7',
                              'refund7','baseline7','revision7','review7'] LOOP
        EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                         FOR EACH STATEMENT EXECUTE FUNCTION adm.immutable()',t);
    END LOOP;
END $$;
CREATE ROLE correction7 NOLOGIN;
CREATE ROLE registrar7 NOLOGIN;
GRANT USAGE ON SCHEMA allocation TO correction7,registrar7;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA allocation FROM PUBLIC;
GRANT EXECUTE ON FUNCTION commit7,stamp7 TO planner6;
GRANT EXECUTE ON FUNCTION fix7 TO correction7;
GRANT EXECUTE ON FUNCTION return7 TO registrar7;
