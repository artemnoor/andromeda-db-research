CREATE SCHEMA r042;
CREATE TABLE r042.revision (
    organization text REFERENCES r041.organization NOT NULL, id text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('program','tuition','plan','rule','pool','institution','unit','campus','direction','profile','standard','implementation','campaign','offering','org_edge','pool_offer','plan_content','taxonomy','classification')),
    subject text NOT NULL, evidence text NOT NULL, line_number int NOT NULL CHECK(line_number>0),
    official_evidence text, provenance text NOT NULL CHECK(provenance IN ('bundle','experimental') OR (provenance='derived_experiment' AND kind='classification')),
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (organization,id),
    FOREIGN KEY (organization,evidence) REFERENCES r041.evidence(organization,id),
    FOREIGN KEY (organization,official_evidence) REFERENCES r041.evidence(organization,id)
);
CREATE TABLE r042.program (
    organization text, revision text, direction text NOT NULL, department text, label text NOT NULL,
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.tuition (
    organization text, revision text, direction text NOT NULL, amount bigint NOT NULL CHECK(amount>=0),
    currency text NOT NULL CHECK(currency ~ '^[A-Z]{3}$'), academic_year text NOT NULL, category text NOT NULL,
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.plan (
    organization text, revision text, program text NOT NULL, source_status text NOT NULL,
    semesters int CHECK(semesters>0), cohort int, edition text,
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.admission_rule (
    organization text, revision text, campaign text NOT NULL, direction text NOT NULL, applicant_category text NOT NULL,
    effective daterange CHECK(NOT isempty(effective)),
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.rule_node (
    organization text, revision text, path int[], parent int[], op text NOT NULL CHECK(op IN ('AND','OR','AT_LEAST','exam')),
    minimum int, exam text, score int CHECK(score BETWEEN 0 AND 100), priority text,
    PRIMARY KEY(organization,revision,path),
    FOREIGN KEY (organization,revision) REFERENCES r042.admission_rule,
    FOREIGN KEY (organization,revision,parent) REFERENCES r042.rule_node DEFERRABLE INITIALLY DEFERRED,
    CHECK((op='exam')=(exam IS NOT NULL AND score IS NOT NULL)),
    CHECK((op IN ('OR','AT_LEAST'))=(minimum IS NOT NULL)),
    CHECK(minimum>0)
);
CREATE TABLE r042.pool (
    organization text, revision text, campaign text NOT NULL, direction text NOT NULL,
    funding text NOT NULL, quota text NOT NULL, scope_level text NOT NULL, quantity int CHECK(quantity>=0),
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.rule_exception (
    organization text, revision text, id text, target int[] NOT NULL,
    category text NOT NULL, priority int NOT NULL, period daterange NOT NULL CHECK(NOT isempty(period)),
    condition_key text, waiver boolean NOT NULL, minimum int CHECK(minimum BETWEEN 0 AND 100),
    PRIMARY KEY (organization,revision,id),
    FOREIGN KEY (organization,revision,target) REFERENCES r042.rule_node,
    CHECK (waiver=(minimum IS NULL))
);
CREATE TABLE r042.achievement (
    organization text, revision text, id text, points int NOT NULL CHECK(points>=0),
    PRIMARY KEY(organization,revision,id), FOREIGN KEY (organization,revision) REFERENCES r042.admission_rule
);
CREATE TABLE r042.receipt (
    organization text, revision text, digest text NOT NULL,
    editor name NOT NULL, reviewer name NOT NULL CHECK(editor<>reviewer),
    decision text NOT NULL CHECK(btrim(decision)<>''), accepted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.review (
    organization text, revision text, digest text NOT NULL,
    reviewer name NOT NULL, decision text NOT NULL CHECK (btrim(decision)<>''),
    PRIMARY KEY(organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.revision
);
CREATE TABLE r042.publication (
    organization text, component text, revision text NOT NULL,
    PRIMARY KEY(organization,component), UNIQUE(organization,revision),
    FOREIGN KEY (organization,component) REFERENCES r041.publication_component(organization,id),
    FOREIGN KEY (organization,revision) REFERENCES r042.receipt
);
DO $$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY['revision','program','tuition','plan','admission_rule','rule_node','pool',
        'rule_exception','achievement','receipt','review','publication']
    LOOP
        EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON r042.%I
                        FOR EACH ROW EXECUTE FUNCTION r041.immutable()',relation);
    END LOOP;
END $$;

CREATE FUNCTION r042.observe_node(org text, rev text, value jsonb, path int[], parent int[]) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE child record; operator text;
BEGIN
    operator:=coalesce(value->>'operator','exam');
    INSERT INTO r042.rule_node VALUES
      (org,rev,path,parent,operator,
       CASE WHEN operator IN ('OR','AT_LEAST') THEN coalesce((value->>'min_count')::int,1) END,
       value#>>'{exam,exam_key}',(value#>>'{exam,minimum_score}')::int,value#>>'{exam,tiebreak_rank}');
    IF operator<>'exam' THEN
        IF jsonb_typeof(value->'children') IS DISTINCT FROM 'array'
           OR jsonb_array_length(value->'children')<1
           OR coalesce((value->>'min_count')::int,1)>jsonb_array_length(value->'children') THEN
            RAISE EXCEPTION 'invalid requirement topology' USING ERRCODE='23514';
        END IF;
        FOR child IN SELECT item,pos::int FROM jsonb_array_elements(value->'children') WITH ORDINALITY t(item,pos)
        LOOP
            PERFORM r042.observe_node(org,rev,child.item,path||child.pos,path);
        END LOOP;
    END IF;
END $$;

CREATE FUNCTION a041.extract_typed(org text, rev text, family text, doc text, line int,
                                  official text DEFAULT NULL, provenance text DEFAULT 'bundle') RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE row_data jsonb; source_bytes bytea; object_key text;
BEGIN
    PERFORM r041.authorize(org,'ingest');
    SELECT payload INTO STRICT source_bytes FROM r041.evidence e WHERE (e.organization,e.id)=(org,doc);
    row_data:=split_part(convert_from(source_bytes,'UTF8'),chr(10),line)::jsonb;
    IF official IS NOT NULL AND family IN ('rule','pool') AND NOT EXISTS (
        SELECT 1 FROM r041.evidence e WHERE (e.organization,e.id,e.digest)=(org,official,row_data->>'source_sha256')
    ) THEN RAISE EXCEPTION 'official edition hash mismatch' USING ERRCODE='23514'; END IF;
    object_key:=row_data->>'external_key';
    INSERT INTO r042.revision VALUES (org,rev,family,object_key,doc,line,official,provenance)
        ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN
        IF NOT EXISTS (SELECT 1 FROM r042.revision r WHERE
            (r.organization,r.id,r.kind,r.subject,r.evidence,r.line_number,r.official_evidence,r.provenance)
              IS NOT DISTINCT FROM (org,rev,family,object_key,doc,line,official,provenance)) THEN
            RAISE EXCEPTION 'typed revision replay changed source' USING ERRCODE='23514';
        END IF;
        RETURN object_key;
    END IF;
    CASE family
    WHEN 'program' THEN INSERT INTO r042.program VALUES
        (org,rev,row_data->>'direction_key',row_data->>'department_key',row_data->>'name');
    WHEN 'tuition' THEN INSERT INTO r042.tuition VALUES
        (org,rev,row_data->>'direction_key',(row_data->>'annual_amount_rub')::bigint,
           row_data->>'currency',row_data->>'study_year_label',row_data->>'study_level_or_table_category');
    WHEN 'plan' THEN INSERT INTO r042.plan VALUES
        (org,rev,row_data->>'program_key',row_data->>'status',(row_data->>'semester_count')::int,
           (row_data->>'start_year')::int,row_data->>'source_version');
    WHEN 'rule' THEN
        INSERT INTO r042.admission_rule VALUES
            (org,rev,row_data->>'campaign_key',row_data->>'direction_key',row_data->>'applicant_category_text',
             (row_data->>'effective_period')::daterange);
        PERFORM r042.observe_node(org,rev,row_data->'requirement_tree','{}',NULL);
        INSERT INTO r042.rule_exception
            SELECT org,rev,x.id,x.target,x.category,x.priority,x.period,x.condition_key,x.waiver,x.minimum
            FROM jsonb_to_recordset(coalesce(row_data->'typed_exceptions','[]')) x(
                id text,target int[],category text,priority int,period daterange,condition_key text,waiver boolean,minimum int);
        IF EXISTS (SELECT 1 FROM r042.rule_exception x JOIN r042.rule_node n
            ON (n.organization,n.revision,n.path)=(x.organization,x.revision,x.target)
            WHERE (x.organization,x.revision)=(org,rev) AND (n.op<>'exam' OR x.minimum>n.score)) THEN
            RAISE EXCEPTION 'exception requires an exam and cannot increase its minimum' USING ERRCODE='23514';
        END IF;
        INSERT INTO r042.achievement SELECT org,rev,x.id,x.points
            FROM jsonb_to_recordset(coalesce(row_data->'typed_achievements','[]')) x(id text,points int);
    WHEN 'pool' THEN INSERT INTO r042.pool VALUES
        (org,rev,row_data->>'linked_campaign_key',row_data->>'direction_code',row_data->>'funding_type',
           row_data->>'quota_type',row_data->>'scope_level',(row_data->>'places')::int);
    END CASE;
    RETURN object_key;
END $$;

CREATE FUNCTION r042.period_text(period daterange) RETURNS text
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp SET DateStyle TO 'ISO, YMD' AS $$
    SELECT period::text
$$;

CREATE VIEW r042.canonical AS
 SELECT r.*,e.digest source_digest,o.digest official_digest,v.payload,
        r041.digest(jsonb_build_array(r.kind,r.subject,r.id,e.digest,r.line_number,o.digest,v.payload)) digest
 FROM r042.revision r JOIN r041.evidence e ON (e.organization,e.id)=(r.organization,r.evidence)
 LEFT JOIN r041.evidence o ON (o.organization,o.id)=(r.organization,r.official_evidence)
 JOIN (
     SELECT p.organization,p.revision,to_jsonb(p)-ARRAY['organization','revision'] payload FROM r042.program p
     UNION ALL SELECT t.organization,t.revision,to_jsonb(t)-ARRAY['organization','revision'] FROM r042.tuition t
     UNION ALL SELECT x.organization,x.revision,to_jsonb(x)-ARRAY['organization','revision'] FROM r042.plan x
     UNION ALL SELECT a.organization,a.revision,to_jsonb(a)-ARRAY['organization','revision'] ||
         jsonb_build_object('effective',r042.period_text(a.effective),'nodes',(SELECT jsonb_agg(to_jsonb(n)-ARRAY['organization','revision'] ORDER BY n.path)
                                     FROM r042.rule_node n WHERE (n.organization,n.revision)=(a.organization,a.revision)),
             'exceptions',(SELECT jsonb_agg(to_jsonb(x)-ARRAY['organization','revision'] ||
                        jsonb_build_object('period',r042.period_text(x.period)) ORDER BY x.id COLLATE "C")
                       FROM r042.rule_exception x WHERE (x.organization,x.revision)=(a.organization,a.revision)),
             'achievements',(SELECT jsonb_agg(to_jsonb(x)-ARRAY['organization','revision'] ORDER BY x.id COLLATE "C")
                       FROM r042.achievement x WHERE (x.organization,x.revision)=(a.organization,a.revision)))
         FROM r042.admission_rule a
     UNION ALL SELECT s.organization,s.revision,to_jsonb(s)-ARRAY['organization','revision'] FROM r042.pool s
     UNION ALL SELECT k.organization,k.revision,k.value ||
          jsonb_build_object('valid_period',r043.render_period(o.valid_period),'original_source_digest',e.digest,
                             'original_source_lines',to_jsonb(o.source_lines))
       FROM r043.payload k JOIN r043.observation o USING(organization,revision)
       JOIN r041.evidence e ON (e.organization,e.id)=(o.organization,o.original_evidence)
 ) v ON (v.organization,v.revision)=(r.organization,r.id);

CREATE FUNCTION a041.inspect_typed(org text, rev text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'review');
    RETURN (SELECT to_jsonb(c) FROM r042.canonical c WHERE (c.organization,c.id)=(org,rev));
END $$;
CREATE FUNCTION a041.review_typed(org text, rev text, expected text, rationale text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual text; author name;
BEGIN
    PERFORM r041.authorize(org,'review');
    PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('typed-review',org,rev)::text,0));
    SELECT c.digest,e.importer INTO STRICT actual,author FROM r042.canonical c
        JOIN r041.evidence e ON (e.organization,e.id)=(c.organization,c.evidence)
        WHERE (c.organization,c.id)=(org,rev);
    IF author=session_user THEN RAISE insufficient_privilege; END IF;
    IF actual IS DISTINCT FROM expected THEN RAISE EXCEPTION 'typed digest mismatch' USING ERRCODE='23514'; END IF;
    INSERT INTO r042.review VALUES(org,rev,actual,session_user,rationale) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r042.review v WHERE (v.organization,v.revision,v.digest,v.reviewer,v.decision)
        =(org,rev,actual,session_user,rationale)) THEN RAISE EXCEPTION 'review replay conflict'; END IF;
    RETURN actual;
END $$;
CREATE FUNCTION a041.accept_typed(org text, rev text, expected text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE observed r042.review;
BEGIN
    PERFORM r041.authorize(org,'edit');
    SELECT v.* INTO STRICT observed FROM r042.review v JOIN r042.canonical c
        ON (c.organization,c.id,c.digest)=(v.organization,v.revision,v.digest)
        WHERE (v.organization,v.revision)=(org,rev);
    IF observed.digest IS DISTINCT FROM expected THEN RAISE EXCEPTION 'receipt digest mismatch' USING ERRCODE='23514'; END IF;
    INSERT INTO r042.receipt(organization,revision,digest,editor,reviewer,decision)
        VALUES(org,rev,observed.digest,session_user,observed.reviewer,observed.decision) ON CONFLICT DO NOTHING;
    RETURN observed.digest;
END $$;

CREATE FUNCTION a041.stage_typed(org text, rev text, deps text[]) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE item r042.canonical; key text;
BEGIN
    PERFORM r041.authorize(org,'edit');
    SELECT c.* INTO STRICT item FROM r042.canonical c JOIN r042.receipt r
        ON (r.organization,r.revision,r.digest)=(c.organization,c.id,c.digest)
        WHERE (c.organization,c.id)=(org,rev);
    key:='typed/'||rev;
    INSERT INTO r041.publication_component VALUES(org,key,item.kind,'typed-042',item.evidence,deps,item.digest)
        ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r041.publication_component c WHERE
       (c.organization,c.id,c.kind,c.version,c.evidence,c.dependencies,c.canonical_digest)
       =(org,key,item.kind,'typed-042',item.evidence,deps,item.digest)) THEN
        RAISE EXCEPTION 'publication component conflict' USING ERRCODE='23514';
    END IF;
    INSERT INTO r042.publication VALUES(org,key,rev) ON CONFLICT DO NOTHING;
    RETURN key;
END $$;

CREATE FUNCTION r042.release_guard() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF NEW.channel<>'academic' THEN RETURN NEW; END IF;
    IF EXISTS (SELECT 1 FROM unnest(NEW.components) t(id) WHERE NOT EXISTS (
         SELECT 1 FROM r042.publication p WHERE (p.organization,p.component)=(NEW.organization,t.id))) THEN
        RAISE EXCEPTION 'academic release requires canonical typed receipts' USING ERRCODE='23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM r042.publication p JOIN r042.revision c ON (c.organization,c.id)=(p.organization,p.revision)
        WHERE p.organization=NEW.organization AND p.component=ANY(NEW.components)
        GROUP BY c.kind,c.subject HAVING count(*)>1
    ) THEN RAISE EXCEPTION 'conflicting versions in a release' USING ERRCODE='23514'; END IF;
    IF (SELECT count(DISTINCT r.provenance) FILTER (WHERE r.provenance<>'derived_experiment') FROM r042.publication p JOIN r042.revision r
            ON (r.organization,r.id)=(p.organization,p.revision)
        WHERE p.organization=NEW.organization AND p.component=ANY(NEW.components))>1
        THEN RAISE EXCEPTION 'release mixes real and experimental observations' USING ERRCODE='23514'; END IF;
    IF EXISTS (
        WITH selected AS MATERIALIZED (
            SELECT r.id,r.kind,r.subject FROM r042.publication p JOIN r042.revision r
              ON (r.organization,r.id)=(p.organization,p.revision)
            WHERE p.organization=NEW.organization AND p.component=ANY(NEW.components)
        ), required AS (
            SELECT 'program' AS kind,x.program AS subject FROM selected s JOIN r042.plan x
                ON (x.organization,x.revision)=(NEW.organization,s.id)
            UNION ALL
            SELECT 'direction',x.direction FROM selected s JOIN r042.admission_rule x
                ON (x.organization,x.revision)=(NEW.organization,s.id)
            UNION ALL
            SELECT 'direction',x.direction FROM selected s JOIN r042.tuition x
                ON (x.organization,x.revision)=(NEW.organization,s.id)
        )
        SELECT 1 FROM required r WHERE NOT EXISTS (
            SELECT 1 FROM selected p JOIN r042.program x ON (x.organization,x.revision)=(NEW.organization,p.id)
            WHERE CASE WHEN r.kind='program' THEN r.subject=p.subject ELSE r.subject=x.direction END
        )
    ) THEN RAISE EXCEPTION 'typed dependency incompatible with academic release' USING ERRCODE='23514'; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER academic_release_guard BEFORE INSERT ON r041.release FOR EACH ROW EXECUTE FUNCTION r042.release_guard();

CREATE FUNCTION r042.checked_item(org text, version_id text) RETURNS jsonb
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp SET jit TO off SET TimeZone TO 'UTC' AS $$
DECLARE item r042.canonical; opaque uuid;
BEGIN
    SELECT c.* INTO STRICT item FROM r042.canonical c WHERE (c.organization,c.id)=(org,version_id);
    IF NOT EXISTS (SELECT 1 FROM r042.receipt r WHERE (r.organization,r.revision,r.digest)=(org,version_id,item.digest)) THEN
        RAISE EXCEPTION 'published canonical value does not match receipt' USING ERRCODE='23514';
    END IF;
    SELECT i.id INTO STRICT opaque FROM r043.identity i WHERE (i.organization,i.kind,i.source_key)=(org,item.kind,item.subject);
    RETURN jsonb_build_object('kind',item.kind,'subject',item.subject,'revision',item.id,
        'canonical',item.payload,'digest',item.digest,'identity',opaque,'source_digest',item.source_digest,
        'official_digest',item.official_digest,'source_line',item.line_number,'provenance',item.provenance,
        'recorded_at',item.recorded_at)
        || CASE WHEN item.kind='pool' THEN jsonb_build_object('quantity_status','source_observation') ELSE '{}'::jsonb END;
END $$;

CREATE FUNCTION r042.snapshot(org text, ver text, offset_rows int, page_size int, term text, caller name DEFAULT session_user)
RETURNS jsonb LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE active text; items jsonb;
BEGIN
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(jsonb_build_array('release',org,'academic')::text,0));
    SELECT h.version INTO active FROM r041.release_head h JOIN r041.release r USING (organization,channel,version)
        JOIN r041.policy_head p ON (p.organization,p.channel,p.version)=(r.organization,r.channel,r.policy_version)
        WHERE (h.organization,h.channel)=(org,'academic');
    IF active IS NULL OR ver IS DISTINCT FROM active THEN RETURN jsonb_build_object('status','stale'); END IF;
    PERFORM r043.authorize_sides(org,ver,caller);
    IF NOT EXISTS (SELECT 1 FROM r041.projection p WHERE (p.organization,p.channel,p.version)=(org,'academic',ver))
       THEN RETURN jsonb_build_object('status','not_ready'); END IF;
    WITH selected AS MATERIALIZED (
        SELECT p.component,p.revision FROM r041.projection q JOIN r042.publication p
            ON p.organization=q.organization AND p.component=ANY(q.components)
        WHERE (q.organization,q.channel,q.version)=(org,'academic',ver)
        ORDER BY p.component COLLATE "C"
    ), documents AS MATERIALIZED (
        SELECT s.component,r042.checked_item(org,s.revision) item FROM selected s
        ORDER BY s.component COLLATE "C"
        LIMIT CASE WHEN term='' THEN offset_rows::bigint+page_size ELSE NULL END
    )
    SELECT jsonb_agg(item ORDER BY component COLLATE "C") INTO items
    FROM (SELECT * FROM documents WHERE term='' OR strpos(lower((item->'canonical')::text),lower(term))>0
          ORDER BY component COLLATE "C" OFFSET offset_rows LIMIT page_size) page;
    RETURN jsonb_build_object('status','ok','version',ver,'items',coalesce(items,'[]'::jsonb));
END $$;
CREATE FUNCTION a041.read_typed(org text, ver text, offset_rows int DEFAULT 0, page_size int DEFAULT 25, term text DEFAULT '')
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'read');
    IF offset_rows IS NULL OR offset_rows<0 OR page_size IS NULL OR page_size NOT BETWEEN 1 AND 100 OR term IS NULL
       THEN RAISE EXCEPTION 'invalid page' USING ERRCODE='22023'; END IF;
    RETURN r042.snapshot(org,ver,offset_rows,page_size,term);
END $$;
