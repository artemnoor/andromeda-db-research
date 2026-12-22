-- Load after shared.sql, in the disposable lab only.
SET search_path=adm,pg_catalog;
REVOKE EXECUTE ON FUNCTION ingest,seal,finish FROM dispatcher;
CREATE TABLE policy5 (
    c int PRIMARY KEY REFERENCES cycle, mode text NOT NULL CHECK(mode IN ('deferred_v1','count_score_first_v1')),
    expected_quotas int NOT NULL CHECK(expected_quotas>=0),
    expected_epochs int NOT NULL CHECK(expected_epochs>=0),
    CHECK((mode='deferred_v1')=(expected_quotas=0))
);
CREATE TABLE quota5 (
    c int REFERENCES cycle, q int, lo int NOT NULL CHECK(lo>=0),
    hi int NOT NULL CHECK(hi>=lo), PRIMARY KEY(c,q)
);
-- One assignment consumes one physical seat and counts in every linked constraint.
CREATE TABLE counts5 (
    c int,q int,p int,t int REFERENCES track,
    PRIMARY KEY(c,q,p,t), FOREIGN KEY(c,q) REFERENCES quota5,
    FOREIGN KEY(c,p) REFERENCES entrant
);
CREATE TABLE boundary5 (
    c int REFERENCES cycle, src text REFERENCES required_source, epoch int CHECK(epoch>0),
    last_seq int NOT NULL CHECK(last_seq>=0), PRIMARY KEY(c,src,epoch)
);
CREATE TABLE change5 (
    c int, eid text CHECK(eid<>''), p int NOT NULL, parents text[] NOT NULL,
    effective timestamptz NOT NULL, consent boolean NOT NULL, prefs int[] NOT NULL,
    PRIMARY KEY(c,eid), FOREIGN KEY(c,p) REFERENCES entrant
);
CREATE TABLE envelope5 (
    c int, src text, epoch int, seq int CHECK(seq>0), local_v int NOT NULL CHECK(local_v>0),
    eid text NOT NULL, PRIMARY KEY(c,src,epoch,seq), UNIQUE(c,src,epoch,local_v),
    FOREIGN KEY(c,src,epoch) REFERENCES boundary5, FOREIGN KEY(c,eid) REFERENCES change5
);
CREATE TABLE resolution5 (
    c int PRIMARY KEY REFERENCES cycle, policy text NOT NULL,
    result jsonb NOT NULL, CHECK(result->>'status'='unique')
);
-- A manifest is a trusted fixture. Epoch/version never decides between channels.
CREATE FUNCTION record5(reviewed boolean,k int, ch text, ep int, n int, version int, token text, who int,
    prev text[], at_time timestamptz, agreed boolean, choices int[])
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE
    gate cycle%ROWTYPE;
    bound int;
    issue text;
    same_body boolean;
BEGIN
    SELECT * INTO STRICT gate FROM cycle WHERE id=k FOR UPDATE;
    IF prev IS NULL OR array_ndims(prev)>1 THEN RAISE EXCEPTION 'invalid_parents'; END IF;
    prev:=ARRAY(SELECT x FROM unnest(prev) x ORDER BY x COLLATE "C");
    SELECT last_seq INTO bound FROM boundary5 WHERE c=k AND src=ch AND epoch=ep;
    SELECT (p,parents,effective,consent,prefs) IS NOT DISTINCT FROM
        (who,prev,at_time,agreed,choices) INTO same_body FROM change5 WHERE c=k AND eid=token;
    IF same_body AND EXISTS(SELECT FROM envelope5 WHERE c=k AND src=ch AND epoch=ep
        AND seq=n AND local_v=version AND eid=token) THEN RETURN 'duplicate'; END IF;
    IF gate.closed THEN issue:='review_after_close';
    ELSIF bound IS NULL OR n NOT BETWEEN 1 AND bound THEN issue:='outside_manifest';
    ELSIF at_time>=gate.cutoff THEN issue:='outside_window';
    ELSIF same_body IS FALSE THEN issue:='identity_conflict';
    ELSIF EXISTS(SELECT FROM envelope5 WHERE c=k AND src=ch AND epoch=ep
        AND (seq=n OR local_v=version)) THEN issue:='source_conflict';
    ELSIF cardinality(prev)>1 AND NOT reviewed AND same_body IS NOT TRUE THEN issue:='merge_denied';
    ELSIF cardinality(prev)<>(SELECT count(DISTINCT x) FROM unnest(prev) x)
        OR array_ndims(prev)>1 OR token=ANY(prev)
        OR array_ndims(choices) IS DISTINCT FROM 1 OR array_lower(choices,1)<>1 OR
        cardinality(choices)<>(SELECT count(*) FROM track WHERE id=ANY(choices))
        THEN issue:='invalid_payload';
    END IF;
    IF issue IS NOT NULL THEN
        INSERT INTO incident VALUES(k,ch,n,issue,
          jsonb_build_array(ep,version,token,who,prev,at_time,agreed,choices));
        IF NOT gate.closed THEN UPDATE cycle SET disputed=true WHERE id=k; END IF;
        RETURN issue;
    END IF;
    INSERT INTO change5 VALUES(k,token,who,prev,at_time,agreed,choices) ON CONFLICT DO NOTHING;
    INSERT INTO envelope5 VALUES(k,ch,ep,n,version,token);
    RETURN 'accepted';
END $$;

CREATE FUNCTION receive5(k int, ch text, ep int, n int, version int, token text, who int,
    prev text[], at_time timestamptz, agreed boolean, choices int[])
RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
    SELECT record5(false,k,ch,ep,n,version,token,who,prev,at_time,agreed,choices)
$$;
CREATE FUNCTION merge5(k int, ch text, ep int, n int, version int, token text, who int,
    prev text[], at_time timestamptz, agreed boolean, choices int[])
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
BEGIN
    IF ch IS DISTINCT FROM 'desk' OR coalesce(cardinality(prev),0)<2
        THEN RAISE EXCEPTION 'invalid_review'; END IF;
    RETURN record5(true,k,ch,ep,n,version,token,who,prev,at_time,agreed,choices);
END $$;

CREATE VIEW head5 AS
SELECT a.* FROM change5 a WHERE NOT EXISTS(
    SELECT FROM change5 b WHERE a.c=b.c AND a.p=b.p AND a.eid=ANY(b.parents)
);
-- v=1 is a projection slot, never a source version. Legacy intake is mutually exclusive.
CREATE OR REPLACE VIEW latest AS
SELECT * FROM (SELECT DISTINCT ON(c,p) * FROM intent ORDER BY c,p,v DESC) old
UNION ALL SELECT c,p,1,effective,consent,prefs FROM head5;

CREATE FUNCTION ready5(k int) RETURNS text LANGUAGE plpgsql STABLE
SET search_path=pg_catalog,adm AS $$
BEGIN
    IF NOT EXISTS(SELECT FROM policy5 WHERE c=k
        AND expected_quotas=(SELECT count(*) FROM quota5 WHERE c=k)
        AND expected_epochs=(SELECT count(*) FROM boundary5 WHERE c=k))
        THEN RETURN 'incomplete_policy'; END IF;
    IF EXISTS(SELECT FROM cycle WHERE id=k AND disputed) THEN RETURN 'disputed'; END IF;
    IF EXISTS(SELECT FROM boundary5 WHERE c=k) THEN
        IF EXISTS(SELECT FROM intent WHERE c=k) THEN RETURN 'mixed_input'; END IF;
        IF EXISTS(SELECT src FROM required_source EXCEPT SELECT src FROM boundary5 WHERE c=k)
            THEN RETURN 'missing_source'; END IF;
        IF EXISTS(SELECT FROM boundary5 b WHERE c=k AND last_seq<>(
            SELECT count(*) FROM envelope5 e WHERE e.c=k AND e.src=b.src AND e.epoch=b.epoch))
            THEN RETURN 'delivery_gap'; END IF;
        IF EXISTS(SELECT FROM change5 a CROSS JOIN LATERAL unnest(a.parents) x
            LEFT JOIN change5 b ON a.c=b.c AND x=b.eid
            WHERE a.c=k AND b.p IS DISTINCT FROM a.p) THEN RETURN 'bad_parent'; END IF;
        IF EXISTS(WITH RECURSIVE reach(child,ancestor) AS (
            SELECT eid,unnest(parents) FROM change5 WHERE c=k
            UNION SELECT r.child,unnest(b.parents) FROM reach r JOIN change5 b
                ON b.c=k AND b.eid=r.ancestor)
            SELECT FROM reach WHERE child=ancestor) THEN RETURN 'cycle'; END IF;
        IF EXISTS(SELECT FROM change5 a JOIN change5 b ON a.c=b.c AND b.eid=ANY(a.parents)
            WHERE a.c=k AND a.effective<b.effective) THEN RETURN 'time_conflict'; END IF;
        IF EXISTS(SELECT FROM head5 WHERE c=k GROUP BY p HAVING count(*)>1)
            THEN RETURN 'fork'; END IF;
    ELSE
        IF EXISTS(SELECT src FROM required_source EXCEPT SELECT src FROM stream WHERE c=k)
            OR EXISTS(SELECT FROM stream s WHERE s.c=k AND last_seq IS DISTINCT FROM
            (SELECT count(*) FROM delivery d WHERE d.c=k AND d.src=s.src))
            THEN RETURN 'legacy_gap'; END IF;
        IF EXISTS(SELECT FROM intent WHERE c=k GROUP BY p HAVING max(v)<>count(*))
            THEN RETURN 'version_gap'; END IF;
        IF EXISTS(SELECT FROM intent a JOIN intent b USING(c,p)
            WHERE a.c=k AND a.v=b.v+1 AND a.effective<b.effective) THEN RETURN 'time_conflict'; END IF;
    END IF;
    IF EXISTS(SELECT FROM scored WHERE c=k AND consent AND NOT complete)
        THEN RETURN 'incomplete_scores'; END IF;
    RETURN 'ready';
END $$;

-- Bounded reference solver for simultaneous count constraints. Each person has
-- one option per eligible preference plus skipping. Compare only complete plans.
CREATE FUNCTION exact5(k int) RETURNS jsonb LANGUAGE plpgsql STABLE
SET search_path=pg_catalog,adm AS $$
DECLARE answer jsonb;
BEGIN
    IF (SELECT count(*) FROM scored WHERE c=k AND status='eligible')>14
        THEN RETURN '{"status":"quota_budget"}'; END IF;
    WITH RECURSIVE options AS MATERIALIZED (
        SELECT p,id,pref,merit[1] AS points FROM scored WHERE c=k AND status='eligible'
    ), people AS (SELECT p,row_number() OVER(ORDER BY p) AS rn FROM
        (SELECT DISTINCT p FROM options) d),
    plans(i,selection,total,firsts) AS (
        SELECT 0,'{}'::jsonb,0,0
        UNION ALL
        SELECT i+1,selection || CASE WHEN o.id IS NULL THEN '{}'::jsonb
            ELSE jsonb_build_object(u.p,o.id) END,
            total+coalesce(o.points,0),firsts+coalesce((o.pref=1)::int,0)
        FROM plans JOIN people u ON u.rn=i+1 JOIN
            (SELECT * FROM options UNION ALL SELECT p,NULL,NULL,NULL FROM people) o ON u.p=o.p
    ), feasible AS (
        SELECT selection,total,firsts,(SELECT count(*) FROM jsonb_each(selection)) AS places
        FROM plans WHERE i=(SELECT count(*) FROM people)
          AND NOT EXISTS (SELECT FROM jsonb_each_text(selection) j JOIN track ON id=j.value::int
            GROUP BY id,ceiling HAVING count(*)>ceiling)
          AND NOT EXISTS (SELECT FROM jsonb_each_text(selection) j JOIN track ON id=j.value::int
            JOIN capacity USING(pool) GROUP BY pool,seats HAVING count(*)>seats)
          AND NOT EXISTS (SELECT FROM quota5 a WHERE a.c=k AND
            (SELECT count(*) FROM counts5 b WHERE b.c=k AND b.q=a.q AND
                (selection->>b.p::text)::int=b.t) NOT BETWEEN a.lo AND a.hi)
    ), ranked AS (
        SELECT *,rank() OVER(ORDER BY places DESC,total DESC,firsts DESC) AS pos FROM feasible
    )
    SELECT jsonb_build_object('feasible',count(*),'optima',count(*) FILTER(WHERE pos=1),
        'status',CASE WHEN count(*)=0 THEN 'infeasible'
            WHEN count(*) FILTER(WHERE pos=1)>1 THEN 'ambiguous' ELSE 'unique' END,
        'plan',CASE WHEN count(*) FILTER(WHERE pos=1)=1
            THEN (jsonb_agg(selection) FILTER(WHERE pos=1))->0 END) INTO answer FROM ranked;
    RETURN answer;
END $$;

CREATE FUNCTION orders5(ids int[]) RETURNS SETOF int[] LANGUAGE sql IMMUTABLE AS $$
    WITH RECURSIVE seq(a) AS (
        SELECT ARRAY[]::int[] UNION ALL
        SELECT a||x FROM seq CROSS JOIN unnest(ids) x WHERE NOT x=ANY(a)
    ) SELECT a FROM seq WHERE cardinality(a)=cardinality(ids)
$$;
CREATE FUNCTION strict5(k int,a int[],b int[]) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,adm AS $$
DECLARE
    rejected jsonb:='{}';
    selected jsonb;
    changes jsonb;
BEGIN
    LOOP
        WITH offers AS (
            SELECT DISTINCT ON(p) p,id,pool,ceiling,pref,merit,
                array_position(CASE pool WHEN 1 THEN a ELSE b END,p) AS tie
            FROM scored WHERE c=k AND status='eligible'
                AND pref>coalesce((rejected->>p::text)::int,0)
            ORDER BY p,pref
        ), local_rank AS (
            SELECT *,row_number() OVER(PARTITION BY id ORDER BY merit DESC,tie) AS r FROM offers
        ), winners AS (
            SELECT *,row_number() OVER(PARTITION BY pool ORDER BY merit DESC,tie) AS pos
            FROM local_rank JOIN capacity USING(pool) WHERE r<=ceiling
        )
        SELECT coalesce(jsonb_object_agg(o.p,o.id) FILTER(WHERE w.p IS NOT NULL),'{}'),
               jsonb_object_agg(o.p,o.pref) FILTER(WHERE w.p IS NULL)
        INTO selected,changes FROM offers o LEFT JOIN winners w ON o.p=w.p AND w.pos<=w.seats;
        EXIT WHEN changes IS NULL;
        rejected:=rejected||changes;
    END LOOP;
    RETURN selected;
END $$;

CREATE FUNCTION ties5(k int) RETURNS jsonb LANGUAGE plpgsql STABLE
SET search_path=pg_catalog,adm AS $$
DECLARE
    ids1 int[];
    ids2 int[];
    answer jsonb;
BEGIN
    WITH participants AS (
        SELECT DISTINCT p,pool,merit FROM scored WHERE c=k AND status='eligible'
    ), grouped AS (
        SELECT *,count(*) OVER(PARTITION BY pool,merit) AS peers FROM participants
    ) SELECT coalesce(array_agg(p ORDER BY p) FILTER(WHERE pool=1),'{}'),
             coalesce(array_agg(p ORDER BY p) FILTER(WHERE pool=2),'{}')
        INTO ids1,ids2 FROM grouped WHERE peers>1;
    IF greatest(cardinality(ids1),cardinality(ids2))>3 THEN
        RETURN '{"status":"tie_budget"}'; END IF;
    WITH results AS MATERIALIZED (
        SELECT strict5(k,a,b) AS plan FROM orders5(ids1) a CROSS JOIN orders5(ids2) b
    )
    SELECT jsonb_build_object('branches',count(*),'outcomes',count(DISTINCT plan),
        'status',CASE WHEN count(DISTINCT plan)=1 THEN 'unique' ELSE 'ambiguous' END,
        'plan',CASE WHEN count(DISTINCT plan)=1 THEN (jsonb_agg(plan))->0 END)
        INTO answer FROM results;
    RETURN answer;
END $$;

CREATE FUNCTION solve5(k int) RETURNS jsonb LANGUAGE plpgsql STABLE
SET search_path=pg_catalog,adm AS $$
DECLARE state text:=ready5(k);
BEGIN
    IF state<>'ready' THEN RETURN jsonb_build_object('status',state); END IF;
    IF EXISTS(SELECT FROM policy5 WHERE c=k AND mode='count_score_first_v1')
        THEN RETURN exact5(k); END IF;
    RETURN ties5(k);
END $$;

CREATE FUNCTION close5(k int,as_of timestamptz) RETURNS text LANGUAGE plpgsql
SECURITY DEFINER SET search_path=pg_catalog,adm AS $$
DECLARE g cycle%ROWTYPE; ans jsonb; plan jsonb;
BEGIN
    SELECT * INTO STRICT g FROM cycle WHERE id=k FOR UPDATE;
    IF g.closed THEN RETURN 'duplicate'; END IF;
    IF as_of IS NULL OR as_of<g.cutoff THEN RETURN 'early'; END IF;
    ans:=solve5(k);
    IF ans->>'status'<>'unique' THEN RETURN ans->>'status'; END IF;
    plan:=ans->'plan';
    INSERT INTO placement SELECT k,p,id,pref,0,merit FROM scored
        WHERE c=k AND status='eligible' AND (plan->>p::text)::int=id;
    IF (SELECT count(*) FROM placement WHERE c=k)<>(SELECT count(*) FROM jsonb_each(plan))
       OR EXISTS(SELECT FROM placement JOIN track ON id=track_id WHERE c=k
           GROUP BY id,ceiling HAVING count(*)>ceiling)
       OR EXISTS(SELECT FROM placement JOIN track ON id=track_id JOIN capacity USING(pool)
           WHERE c=k GROUP BY pool,seats HAVING count(*)>seats)
       OR EXISTS(SELECT FROM quota5 a WHERE a.c=k AND (SELECT count(*) FROM counts5 b
           JOIN placement z ON z.c=b.c AND z.p=b.p AND z.track_id=b.t
           WHERE b.c=k AND b.q=a.q) NOT BETWEEN a.lo AND a.hi)
       THEN RAISE EXCEPTION 'invalid_plan'; END IF;
    INSERT INTO resolution5 VALUES(k,CASE WHEN ans?'branches' THEN 'deferred_v1'
        ELSE 'count_score_first_v1' END,ans);
    UPDATE cycle SET closed=true WHERE id=k;
    RETURN 'closed';
END $$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['policy5','quota5','counts5','boundary5','change5','envelope5','resolution5'] LOOP
        EXECUTE format('CREATE TRIGGER frozen BEFORE UPDATE OR DELETE OR TRUNCATE ON %I
                        FOR EACH STATEMENT EXECUTE FUNCTION immutable()',t);
    END LOOP;
END $$;
CREATE ROLE collector5 NOLOGIN;
CREATE ROLE reviewer5 NOLOGIN;
CREATE ROLE finalizer5 NOLOGIN;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA adm FROM PUBLIC;
GRANT USAGE ON SCHEMA adm TO collector5,reviewer5,finalizer5;
GRANT EXECUTE ON FUNCTION receive5 TO collector5;
GRANT EXECUTE ON FUNCTION merge5 TO reviewer5;
GRANT EXECUTE ON FUNCTION close5 TO finalizer5;
