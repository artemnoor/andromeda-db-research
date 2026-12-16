CREATE VIEW r043.refs AS
 SELECT organization,revision,'institution'::text kind,institution subject,NULL::text exact_revision FROM r043.unit
 UNION ALL SELECT organization,revision,'institution',institution,NULL FROM r043.campus
 UNION ALL SELECT organization,revision,'institution',institution,NULL FROM r043.direction
 UNION ALL SELECT x.organization,x.revision,t.kind,t.subject,NULL FROM r043.profile x
   CROSS JOIN LATERAL (VALUES ('direction',x.direction),('program',x.program)) t(kind,subject)
 UNION ALL SELECT organization,revision,'direction',direction,NULL FROM r043.standard
 UNION ALL SELECT x.organization,x.revision,t.kind,t.subject,NULL FROM r043.implementation x
   CROSS JOIN LATERAL (VALUES ('program',x.program),('profile',x.profile),('campus',x.campus),('standard',x.standard)) t(kind,subject)
   WHERE t.subject IS NOT NULL
 UNION ALL SELECT organization,revision,'institution',institution,NULL FROM r043.joint_party
 UNION ALL SELECT organization,revision,'institution',institution,NULL FROM r043.campaign
 UNION ALL SELECT x.organization,x.revision,t.kind,t.subject,NULL FROM r043.offering x
   CROSS JOIN LATERAL (VALUES ('campaign',x.campaign),('direction',x.direction),('implementation',x.implementation)) t(kind,subject)
   WHERE t.subject IS NOT NULL
 UNION ALL SELECT organization,revision,'unit',unit,NULL FROM r043.offering_unit
 UNION ALL SELECT x.organization,x.revision,t.kind,t.subject,NULL FROM r043.org_edge x
   CROSS JOIN LATERAL (VALUES (x.subject_kind,x.subject_key),(x.target_kind,x.target_key)) t(kind,subject)
   WHERE t.subject IS NOT NULL
 UNION ALL SELECT x.organization,x.revision,t.kind,t.subject,NULL FROM r043.pool_offer x
   CROSS JOIN LATERAL (VALUES ('pool',x.pool),('offering',x.offering)) t(kind,subject)
 UNION ALL SELECT organization,revision,'plan',plan_key,plan_revision FROM r043.plan_content
 UNION ALL SELECT organization,revision,'implementation',implementation,NULL FROM r043.plan_content
 UNION ALL SELECT c.organization,c.revision,'plan_content',r.subject,c.content_revision FROM r043.classification c
   JOIN r042.revision r ON (r.organization,r.id)=(c.organization,c.content_revision)
 UNION ALL SELECT organization,revision,'taxonomy',taxonomy_subject,taxonomy_revision FROM r043.classification
 UNION ALL SELECT organization,revision,'direction',direction,NULL FROM r042.program
 UNION ALL SELECT organization,revision,'unit',department,NULL FROM r042.program WHERE department IS NOT NULL
 UNION ALL SELECT organization,revision,'campaign',campaign,NULL FROM r042.admission_rule
 UNION ALL SELECT organization,revision,'direction',direction,NULL FROM r042.admission_rule
 UNION ALL SELECT organization,revision,'program',program,NULL FROM r042.plan
 UNION ALL SELECT organization,revision,'direction',direction,NULL FROM r042.tuition
 UNION ALL SELECT organization,revision,'campaign',campaign,NULL FROM r042.pool;

CREATE FUNCTION r043.check_release() RETURNS trigger LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE a record;
BEGIN
    IF (NEW.channel,NEW.policy_version) IS DISTINCT FROM ('academic','043-core') THEN RETURN NEW; END IF;
    IF EXISTS (
        SELECT 1 FROM r042.publication p JOIN r043.refs x ON (x.organization,x.revision)=(p.organization,p.revision)
        JOIN r041.publication_component src ON (src.organization,src.id)=(p.organization,p.component)
        WHERE p.organization=NEW.organization AND p.component=ANY(NEW.components) AND NOT EXISTS (
            SELECT 1 FROM r042.publication dst JOIN r042.revision r ON (r.organization,r.id)=(dst.organization,dst.revision)
            WHERE dst.organization=p.organization AND dst.component=ANY(src.dependencies)
              AND (r.kind,r.subject)=(x.kind,x.subject) AND (x.exact_revision IS NULL OR r.id=x.exact_revision)
        )
    ) THEN RAISE EXCEPTION 'manifest does not pin the required typed dependency' USING ERRCODE='23514'; END IF;

    IF EXISTS (
        WITH RECURSIVE edges AS (
            SELECT x.subject_key,x.target_key,x.valid_period FROM r043.org_edge x JOIN r042.publication p
            ON (p.organization,p.revision)=(x.organization,x.revision)
            WHERE x.organization=NEW.organization AND p.component=ANY(NEW.components)
                AND x.relation_kind='administrative_subordination' AND x.target_key IS NOT NULL
        ), walk(origin,endpoint,period,visited,cycle) AS (
            SELECT subject_key,target_key,valid_period,ARRAY[subject_key,target_key],false FROM edges
            UNION ALL
            SELECT w.origin,e.target_key,w.period*e.valid_period,w.visited||e.target_key,e.target_key=w.origin
            FROM walk w JOIN edges e ON e.subject_key=w.endpoint
            WHERE NOT w.cycle AND w.period && e.valid_period AND (e.target_key=w.origin OR NOT e.target_key=ANY(w.visited))
        ) SELECT 1 FROM walk WHERE cycle
    ) THEN RAISE EXCEPTION 'administrative cycle in an effective interval' USING ERRCODE='23514'; END IF;

    FOR a IN
        WITH selected AS (
            SELECT r.id,r.kind,r.subject FROM r042.publication p JOIN r042.revision r ON (r.organization,r.id)=(p.organization,p.revision)
            WHERE p.organization=NEW.organization AND p.component=ANY(NEW.components)
        )
        SELECT 'profile' reason FROM selected s JOIN r043.profile x ON (x.organization,x.revision)=(NEW.organization,s.id)
            JOIN selected q ON (q.kind,q.subject)=('program',x.program)
            JOIN r042.program p ON (p.organization,p.revision)=(x.organization,q.id) WHERE p.direction<>x.direction
        UNION ALL
        SELECT 'program primary unit' FROM selected s
            JOIN r042.program p ON (p.organization,p.revision)=(NEW.organization,s.id)
            WHERE p.department IS NOT NULL AND NOT EXISTS (
                 SELECT 1 FROM selected link JOIN r043.org_edge e ON (e.organization,e.revision)=(p.organization,link.id)
                 WHERE (e.relation_kind,e.subject_key,e.target_key)=('program_delivery',s.subject,p.department))
        UNION ALL
        SELECT 'implementation profile/standard'
            FROM selected s JOIN r043.implementation x ON (x.organization,x.revision)=(NEW.organization,s.id)
            JOIN selected q ON (q.kind,q.subject)=('program',x.program)
            JOIN r042.program p ON (p.organization,p.revision)=(x.organization,q.id)
            LEFT JOIN selected profile ON (profile.kind,profile.subject)=('profile',x.profile)
            LEFT JOIN r043.profile pr ON (pr.organization,pr.revision)=(x.organization,profile.id)
            LEFT JOIN selected std ON (std.kind,std.subject)=('standard',x.standard)
            LEFT JOIN r043.standard st ON (st.organization,st.revision)=(x.organization,std.id)
            WHERE (x.profile IS NOT NULL AND pr.program IS DISTINCT FROM x.program)
               OR (x.standard IS NOT NULL AND st.direction IS DISTINCT FROM p.direction)
        UNION ALL
        SELECT 'offering' FROM selected s JOIN r043.offering x ON (x.organization,x.revision)=(NEW.organization,s.id)
            JOIN selected t ON (t.kind,t.subject)=('campaign',x.campaign)
            JOIN r043.campaign c ON (c.organization,c.revision)=(x.organization,t.id)
            JOIN selected u ON (u.kind,u.subject)=('implementation',x.implementation)
            JOIN r043.implementation i ON (i.organization,i.revision)=(x.organization,u.id)
            JOIN selected q ON (q.kind,q.subject)=('program',i.program)
            JOIN r042.program p ON (p.organization,p.revision)=(x.organization,q.id)
            WHERE x.direction<>p.direction OR (i.cohort IS NOT NULL AND i.cohort<>c.cohort)
               OR (x.observed_program IS NOT NULL AND x.observed_program<>i.program)
        UNION ALL
        SELECT 'pool offering' FROM selected s JOIN r043.pool_offer x ON (x.organization,x.revision)=(NEW.organization,s.id)
            JOIN selected os ON (os.kind,os.subject)=('offering',x.offering)
            JOIN r043.offering o ON (o.organization,o.revision)=(x.organization,os.id)
            JOIN selected ps ON (ps.kind,ps.subject)=('pool',x.pool)
            JOIN r042.pool p ON (p.organization,p.revision)=(x.organization,ps.id)
            JOIN selected ds ON (ds.kind,ds.subject)=('direction',o.direction)
            JOIN r043.direction dir ON (dir.organization,dir.revision)=(x.organization,ds.id)
            WHERE (p.campaign,p.direction) IS DISTINCT FROM (o.campaign,dir.code)
        UNION ALL
        SELECT 'plan content' FROM selected s JOIN r043.plan_content x ON (x.organization,x.revision)=(NEW.organization,s.id)
            JOIN r042.plan p ON (p.organization,p.revision)=(x.organization,x.plan_revision)
            JOIN selected i ON (i.kind,i.subject)=('implementation',x.implementation)
            JOIN r043.implementation impl ON (impl.organization,impl.revision)=(x.organization,i.id)
            WHERE p.program<>impl.program OR (p.cohort IS NOT NULL AND impl.cohort IS NOT NULL AND p.cohort<>impl.cohort)
               OR EXISTS (SELECT 1 FROM r043.plan_item pi WHERE (pi.organization,pi.revision)=(x.organization,x.revision)
                          AND pi.semester>p.semesters)
        UNION ALL
        SELECT 'classification duplicates'
           FROM selected s JOIN r043.classification c ON (c.organization,c.revision)=(NEW.organization,s.id)
           GROUP BY c.content_revision,c.plan_source_key,c.taxonomy_revision HAVING count(*)>1
    LOOP
        RAISE EXCEPTION 'incompatible academic components: %',a.reason USING ERRCODE='23514';
    END LOOP;
    RETURN NEW;
END $$;
CREATE TRIGGER validate_extended_academic_release BEFORE INSERT ON r041.release
FOR EACH ROW EXECUTE FUNCTION r043.check_release();

CREATE FUNCTION r043.authorize_sides(org text, ver text, caller name) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $$
DECLARE side text;
BEGIN
    FOR side IN SELECT DISTINCT j.access_scope FROM r041.release r JOIN r042.publication p
        ON p.organization=r.organization AND p.component=ANY(r.components)
        JOIN r043.joint_party j ON (j.organization,j.revision)=(p.organization,p.revision)
        WHERE (r.organization,r.channel,r.version)=(org,'academic',ver) ORDER BY 1
    LOOP
        PERFORM pg_advisory_xact_lock_shared(hashtextextended('a041-access:' || side,0));
        IF NOT EXISTS (SELECT 1 FROM r041.access a WHERE (a.actor,a.organization,a.capability)=(caller,side,'read')
                AND a.validity @> clock_timestamp()) THEN RAISE insufficient_privilege; END IF;
    END LOOP;
END $$;

CREATE FUNCTION a041.historical_academic(org text, ver text, knowledge_at timestamptz, valid_on date DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE result jsonb;
BEGIN
    PERFORM r041.authorize(org,'read');
    IF knowledge_at IS NULL OR knowledge_at>clock_timestamp() THEN
        RAISE EXCEPTION 'knowledge time must be known and not future' USING ERRCODE='22023';
    END IF;
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(jsonb_build_array('release',org,'academic')::text,0));
    PERFORM r043.authorize_sides(org,ver,session_user);
    SELECT jsonb_build_object('status','ok','version',ver,'manifest',snap.digest,
             'items',coalesce(jsonb_agg(r042.checked_item(org,p.revision) ORDER BY p.component COLLATE "C"),'[]'::jsonb))
      INTO result
      FROM r041.release snap JOIN r042.publication p ON p.organization=snap.organization AND p.component=ANY(snap.components)
      JOIN r042.revision rev ON (rev.organization,rev.id)=(p.organization,p.revision)
      JOIN r042.receipt receipt ON (receipt.organization,receipt.revision)=(p.organization,p.revision)
      LEFT JOIN r043.observation o ON (o.organization,o.revision)=(p.organization,p.revision)
      WHERE (snap.organization,snap.channel,snap.version)=(org,'academic',ver)
        AND rev.recorded_at<=knowledge_at AND receipt.accepted_at<=knowledge_at
        AND (valid_on IS NULL OR o.valid_period @> valid_on)
        AND EXISTS (SELECT 1 FROM r041.release_event a WHERE (a.organization,a.channel,a.version)=(org,'academic',ver)
                    AND a.activated_at<=knowledge_at)
        AND NOT EXISTS (SELECT 1 FROM r041.release_revoked a WHERE (a.organization,a.channel,a.version)=(org,'academic',ver))
      GROUP BY snap.digest;
    RETURN coalesce(result,jsonb_build_object('status','unknown'));
END $$;

CREATE FUNCTION a041.academic_comparison(org text, ver text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE snapshot jsonb; result jsonb;
BEGIN
    PERFORM r041.authorize(org,'read');
    snapshot:=r042.snapshot(org,ver,0,1,'');
    IF snapshot->>'status'<>'ok' THEN RETURN snapshot; END IF;
    WITH authorized AS (
        SELECT p.revision FROM r041.projection q JOIN r042.publication p
        ON p.organization=q.organization AND p.component=ANY(q.components)
        WHERE (q.organization,q.channel,q.version)=(org,'academic',ver)
    ), counts AS (
        SELECT impl.program,t.taxonomy_key,t.taxonomy_version,d.category,count(*) AS reviewed_occurrences,
               count(i.credits) AS known_credit_items,sum(i.credits) AS credits_on_reviewed_rows
        FROM authorized a JOIN r043.classification c ON (c.organization,c.revision)=(org,a.revision)
        JOIN r043.classification_decision d ON (d.organization,d.revision)=(c.organization,c.revision)
        JOIN r043.taxonomy t ON (t.organization,t.revision)=(c.organization,c.taxonomy_revision)
        JOIN r043.plan_item i ON (i.organization,i.revision,i.source_key)=(c.organization,c.content_revision,c.plan_source_key)
        JOIN r043.plan_content pc ON (pc.organization,pc.revision)=(i.organization,i.revision)
        JOIN authorized ai ON true
        JOIN r043.implementation impl ON (impl.organization,impl.revision)=(pc.organization,ai.revision)
        JOIN r042.revision r ON (r.organization,r.id,r.subject)=(impl.organization,impl.revision,pc.implementation)
        GROUP BY impl.program,t.taxonomy_key,t.taxonomy_version,d.category
    ) SELECT jsonb_agg(to_jsonb(counts) ORDER BY program COLLATE "C",taxonomy_key COLLATE "C",
                     taxonomy_version COLLATE "C",category COLLATE "C") INTO result FROM counts;
    RETURN jsonb_build_object('status','ok','coverage','reviewed_rows_only','statistics',coalesce(result,'[]'::jsonb));
END $$;
