ALTER TABLE r041.release_event ADD COLUMN activated_at timestamptz NOT NULL DEFAULT clock_timestamp();

CREATE FUNCTION r043.register_subject() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    INSERT INTO r043.identity(organization,kind,source_key) VALUES (NEW.organization,NEW.kind,NEW.subject)
        ON CONFLICT DO NOTHING;
    RETURN NEW;
END $$;
CREATE TRIGGER register_core_subject AFTER INSERT ON r042.revision
FOR EACH ROW EXECUTE FUNCTION r043.register_subject();

DO $$
DECLARE table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['observation','institution','unit','campus','direction','profile','standard',
        'implementation','campaign','offering','org_edge','pool_offer','plan_content','taxonomy','classification'] LOOP
        EXECUTE format('ALTER TABLE r043.%I ADD FOREIGN KEY(organization,revision) REFERENCES r042.revision',table_name);
    END LOOP;
    ALTER TABLE r043.plan_content ADD FOREIGN KEY(organization,plan_revision) REFERENCES r042.plan;
    FOR table_name IN SELECT tablename FROM pg_tables WHERE schemaname='r043' LOOP
        EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON r043.%I
                        FOR EACH ROW EXECUTE FUNCTION r041.immutable()',table_name);
    END LOOP;
END $$;

CREATE FUNCTION r043.load_plan_rows(org text, rev text, header jsonb, raw bytea, lines int[]) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE item record; datum jsonb; assignment jsonb; forms text[]; created int:=0; identity_id uuid;
BEGIN
    INSERT INTO r043.block SELECT org,rev,x.code,x.label
        FROM jsonb_to_recordset(coalesce(header->'blocks','[]')) x(code text,label text);
    INSERT INTO r043.choice_group SELECT org,rev,x.code,x.block,x.required_count
        FROM jsonb_to_recordset(coalesce(header->'choices','[]')) x(code text,block text,required_count int);
    FOR item IN SELECT source_line,body FROM regexp_split_to_table(convert_from(raw,'UTF8'),chr(10))
         WITH ORDINALITY AS r(body,source_line) WHERE source_line=ANY(lines) ORDER BY source_line LOOP
        datum:=item.body::jsonb;
        IF datum->>'curriculum_key' IS DISTINCT FROM header->>'plan_key' THEN
            RAISE EXCEPTION 'item belongs to another curriculum' USING ERRCODE='23514';
        END IF;
        INSERT INTO r043.identity(organization,kind,source_key)
            VALUES(org,'discipline_occurrence',datum->>'external_key') ON CONFLICT DO NOTHING;
        SELECT i.id INTO STRICT identity_id FROM r043.identity i WHERE
         (i.organization,i.kind,i.source_key)=(org,'discipline_occurrence',datum->>'external_key');
        assignment:=header->'assignments'->(datum->>'external_key');
        forms:=CASE WHEN datum ? 'control_forms' THEN ARRAY(SELECT jsonb_array_elements_text(datum->'control_forms'))
                    WHEN datum->>'assessment_type' IS NOT NULL THEN ARRAY[datum->>'assessment_type'] END;
        INSERT INTO r043.plan_item VALUES(org,rev,datum->>'external_key',item.source_line,identity_id,
            datum->>'discipline',(datum->>'semester')::int,(datum->>'course')::int,(datum->>'hours')::numeric,
            (datum->>'credits')::numeric,forms,datum->>'assessment_type',datum->>'chair',(datum->>'semester_weeks')::int,
            (datum->>'audited_hours')::numeric,(datum->>'audited_hours_semester')::numeric,(datum->>'lectures')::numeric,
            (datum->>'labs')::numeric,(datum->>'practices')::numeric,(datum->>'self_study')::numeric,
            (datum->>'total_hours')::numeric,(datum->>'total_credits')::numeric,(datum->>'total_lectures')::numeric,
            (datum->>'total_labs')::numeric,(datum->>'total_practices')::numeric,(datum->>'total_self_study')::numeric,
            assignment->>'block',assignment->>'choice_group');
        created:=created+1;
    END LOOP;
    IF created<>cardinality(lines) OR EXISTS (
        SELECT 1 FROM r043.choice_group g WHERE (g.organization,g.revision)=(org,rev)
        AND g.required_count>(SELECT count(*) FROM r043.plan_item i WHERE (i.organization,i.revision,i.choice_group,i.block)
            =(g.organization,g.revision,g.code,g.block))
    ) OR EXISTS (
        SELECT 1 FROM r043.plan_item i JOIN r043.choice_group g
        ON (g.organization,g.revision,g.code)=(i.organization,i.revision,i.choice_group)
        WHERE (i.organization,i.revision)=(org,rev) AND i.block IS DISTINCT FROM g.block
    ) THEN RAISE EXCEPTION 'incomplete plan or invalid choice group' USING ERRCODE='23514'; END IF;
END $$;

CREATE FUNCTION a041.extract_academic(org text, rev text, family text, doc text, slot int,
                                     original text, lines int[], source_certainty text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET DateStyle TO 'ISO, YMD' AS $$
DECLARE item jsonb; raw bytea; key text; period daterange; n int; input_hash text; max_lines int;
BEGIN
    PERFORM r041.authorize(org,'ingest');
    SELECT split_part(convert_from(e.payload,'UTF8'),chr(10),slot)::jsonb INTO STRICT item
        FROM r041.evidence e WHERE (e.organization,e.id)=(org,doc);
    SELECT e.payload INTO STRICT raw FROM r041.evidence e WHERE (e.organization,e.id)=(org,original);
    max_lines:=cardinality(string_to_array(convert_from(raw,'UTF8'),chr(10)));
    IF lines IS NULL OR cardinality(lines)=0 OR array_position(lines,NULL) IS NOT NULL OR
       EXISTS(SELECT 1 FROM unnest(lines) x(n) WHERE x.n<1 OR x.n>max_lines) THEN
        RAISE EXCEPTION 'source locator missing' USING ERRCODE='23514';
    END IF;
    key:=item->>'external_key';
    period:=(item->>'valid_period')::daterange;
    INSERT INTO r042.revision VALUES(org,rev,family,key,doc,slot,NULL,source_certainty) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN
        IF NOT EXISTS (SELECT 1 FROM r042.revision r JOIN r043.observation o ON (o.organization,o.revision)=(r.organization,r.id)
          WHERE (r.organization,r.id,r.kind,r.subject,r.evidence,r.line_number,r.provenance,o.original_evidence,o.source_lines)
               =(org,rev,family,key,doc,slot,source_certainty,original,lines)) THEN
            RAISE EXCEPTION 'extended revision replay changed source' USING ERRCODE='23514';
        END IF;
        RETURN key;
    END IF;
    INSERT INTO r043.observation VALUES(org,rev,period,original,lines);
    CASE family
    WHEN 'institution' THEN INSERT INTO r043.institution VALUES(org,rev,item->>'label',item->>'official_site',item->>'city');
    WHEN 'unit' THEN INSERT INTO r043.unit VALUES(org,rev,item->>'institution',item->>'code',item->>'label',
        item->>'address',item->>'source_type',item->>'faculty_observed');
    WHEN 'campus' THEN INSERT INTO r043.campus VALUES(org,rev,item->>'institution',item->>'source_label',
        item->>'official_name',item->>'city');
    WHEN 'direction' THEN INSERT INTO r043.direction VALUES(org,rev,item->>'institution',item->>'code',item->>'label',
        item->>'level_observed',item->>'classifier_version');
    WHEN 'profile' THEN INSERT INTO r043.profile VALUES(org,rev,item->>'direction',item->>'code',item->>'label',item->>'program');
    WHEN 'standard' THEN INSERT INTO r043.standard VALUES(org,rev,item->>'direction',item->>'document_edition',
        item->>'label',item->>'availability');
    WHEN 'implementation' THEN
        INSERT INTO r043.implementation VALUES(org,rev,item->>'program',item->>'profile',item->>'campus',item->>'form',
            item->>'language',item->>'duration_text',(item->>'cohort')::int,item->>'standard',item->>'agreement_edition');
        INSERT INTO r043.joint_party SELECT org,rev,x.institution,x.access_scope,x.role
            FROM jsonb_to_recordset(coalesce(item->'parties','[]')) x(institution text,access_scope text,role text);
        IF item ? 'parties' OR item->>'agreement_edition' IS NOT NULL THEN
            SELECT count(DISTINCT access_scope) INTO n FROM r043.joint_party j WHERE (j.organization,j.revision)=(org,rev);
            IF n<2 OR item->>'agreement_edition' IS NULL OR NOT EXISTS (
                 SELECT 1 FROM r043.joint_party j WHERE (j.organization,j.revision,j.role)=(org,rev,'awarding')
            ) THEN RAISE EXCEPTION 'joint implementation lacks documented parties' USING ERRCODE='23514'; END IF;
        END IF;
    WHEN 'campaign' THEN INSERT INTO r043.campaign VALUES(org,rev,item->>'institution',(item->>'cohort')::int,item->>'label');
    WHEN 'offering' THEN
        INSERT INTO r043.offering VALUES(org,rev,item->>'campaign',item->>'implementation',item->>'direction',
             item->>'observed_program',item->>'source_match_status');
        INSERT INTO r043.offering_unit SELECT org,rev,x FROM jsonb_array_elements_text(coalesce(item->'units','[]')) t(x);
    WHEN 'org_edge' THEN INSERT INTO r043.org_edge VALUES(org,rev,item->>'subject_kind',item->>'subject_key',
        item->>'relation_kind',item->>'target_kind',item->>'target_key',period);
    WHEN 'pool_offer' THEN INSERT INTO r043.pool_offer VALUES(org,rev,item->>'pool',item->>'offering');
    WHEN 'plan_content' THEN
        INSERT INTO r043.plan_content VALUES(org,rev,item->>'plan_revision',item->>'plan_key',item->>'implementation',
            item->>'plan_document_status');
        PERFORM r043.load_plan_rows(org,rev,item,raw,lines);
    WHEN 'taxonomy' THEN
        INSERT INTO r043.taxonomy VALUES(org,rev,item->>'taxonomy',item->>'version',(item->>'cardinality')::int);
        INSERT INTO r043.category SELECT org,rev,x.code,x.parent
            FROM jsonb_to_recordset(item->'categories') x(code text,parent text);
        IF (SELECT count(*) FROM r043.category c WHERE (c.organization,c.revision)=(org,rev))<>(item->>'cardinality')::int
           OR EXISTS (
             WITH RECURSIVE tree(code,parent) AS (
                 SELECT c.code,c.parent FROM r043.category c WHERE (c.organization,c.revision)=(org,rev)
                 UNION SELECT t.code,c.parent FROM tree t JOIN r043.category c ON c.code=t.parent
                     WHERE (c.organization,c.revision)=(org,rev))
             SELECT 1 FROM tree WHERE code=parent
           ) THEN RAISE EXCEPTION 'invalid taxonomy roster or cycle' USING ERRCODE='23514'; END IF;
    WHEN 'classification' THEN
        SELECT r041.digest(jsonb_build_array(i.source_key,i.label,i.hours,i.credits,i.control_forms)) INTO STRICT input_hash
          FROM r043.plan_item i WHERE (i.organization,i.revision,i.source_key)=(org,item->>'content_revision',item->>'plan_source_key');
        IF input_hash IS DISTINCT FROM item->>'input_digest' OR item ? 'approved_category' THEN
            RAISE EXCEPTION 'classification input or approval claims invalid' USING ERRCODE='23514';
        END IF;
        INSERT INTO r043.classification VALUES(org,rev,item->>'content_revision',item->>'plan_source_key',
            item->>'taxonomy_revision',item->>'taxonomy_subject',item->>'category',item->>'method',item->>'method_version',
            (item->>'confidence')::numeric,input_hash);
    ELSE RAISE EXCEPTION 'unsupported academic family' USING ERRCODE='22023';
    END CASE;
    RETURN key;
END $$;

CREATE FUNCTION a041.approve_classification(org text, rev text, category text, rationale text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'review');
    PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('typed-review',org,rev)::text,0));
    IF EXISTS (SELECT 1 FROM r042.review x WHERE (x.organization,x.revision)=(org,rev)) THEN
        RAISE EXCEPTION 'reviewed classification is immutable' USING ERRCODE='23514';
    END IF;
    INSERT INTO r043.classification_decision
        SELECT org,rev,c.taxonomy_revision,category,session_user,rationale
        FROM r043.classification c JOIN r042.revision r ON (r.organization,r.id)=(c.organization,c.revision)
        JOIN r041.evidence e ON (e.organization,e.id)=(r.organization,r.evidence)
        WHERE (c.organization,c.revision)=(org,rev) AND e.importer<>session_user;
    IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
END $$;
