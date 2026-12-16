CREATE TABLE r041.seat_corpus (
    organization text NOT NULL, id text PRIMARY KEY, evidence text NOT NULL, scope lab.admission_scope NOT NULL,
    FOREIGN KEY (organization,evidence) REFERENCES r041.evidence(organization,id),
    CHECK ((scope).organization=organization AND lab.valid_scope(scope))
);
CREATE TRIGGER corpus_immutable BEFORE UPDATE OR DELETE ON r041.seat_corpus
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.distribution (
    corpus text REFERENCES r041.seat_corpus, id text, target text NOT NULL, quantity bigint CHECK (quantity >= 0),
    beneficiaries text[] NOT NULL CHECK (array_position(beneficiaries,NULL) IS NULL),
    kind text NOT NULL CHECK (kind IN ('pool','dedicated','observed')),
    PRIMARY KEY (corpus,id)
);
CREATE TABLE r041.distribution_relation (
    corpus text, left_id text, right_id text, relation text NOT NULL CHECK (relation IN ('disjoint','equal','subset')),
    FOREIGN KEY (corpus,left_id) REFERENCES r041.distribution,
    FOREIGN KEY (corpus,right_id) REFERENCES r041.distribution,
    PRIMARY KEY(corpus,left_id,right_id), CHECK(left_id<>right_id)
);
CREATE TRIGGER distribution_immutable BEFORE UPDATE OR DELETE ON r041.distribution
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TRIGGER relation_immutable BEFORE UPDATE OR DELETE ON r041.distribution_relation
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.proof_anchor (
    organization text REFERENCES r041.organization NOT NULL, edition text NOT NULL,
    checksum text NOT NULL CHECK(checksum ~ '^[0-9a-f]{64}$'),
    expires_at timestamptz NOT NULL DEFAULT (clock_timestamp()+interval '30 days'),
    PRIMARY KEY (organization,edition,checksum)
);
CREATE TRIGGER anchor_immutable BEFORE UPDATE OR DELETE ON r041.proof_anchor
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.seat_approval (
    corpus text PRIMARY KEY REFERENCES r041.seat_corpus, source_digest text NOT NULL,
    reviewer name NOT NULL, confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER approval_immutable BEFORE UPDATE OR DELETE ON r041.seat_approval
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.corpus_revocation (
    corpus text PRIMARY KEY REFERENCES r041.seat_corpus, reviewer name NOT NULL
);
CREATE TABLE r041.corpus_head (
    scope_family jsonb PRIMARY KEY, corpus text NOT NULL UNIQUE REFERENCES r041.seat_corpus
);
CREATE FUNCTION r041.scope_document(scope lab.admission_scope) RETURNS jsonb
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp
SET DateStyle='ISO, YMD' SET TimeZone='UTC' AS $$
    SELECT to_jsonb(scope)
$$;
CREATE FUNCTION r041.scope_family(scope lab.admission_scope) RETURNS jsonb
LANGUAGE sql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
    SELECT r041.scope_document(scope)-ARRAY['corpus_version','allocation_version']
$$;
CREATE FUNCTION a041.load_corpus(org text, cid text, eid text, scope lab.admission_scope)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE doc jsonb;
BEGIN
    PERFORM r041.authorize(org,'ingest');
    SELECT convert_from(payload,'UTF8')::jsonb INTO STRICT doc FROM r041.evidence
        WHERE id=eid AND organization=org;
    IF jsonb_typeof(doc->'distributions') IS DISTINCT FROM 'array'
       OR jsonb_typeof(doc->'relations') IS DISTINCT FROM 'array'
       OR doc->'scope' IS DISTINCT FROM r041.scope_document(scope) THEN
        RAISE EXCEPTION 'corpus scope and collection arrays must be declared in the evidence payload';
    END IF;
    INSERT INTO r041.seat_corpus VALUES (org,cid,eid,scope) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN
        IF NOT EXISTS (SELECT 1 FROM r041.seat_corpus c
            WHERE (c.organization,c.id,c.evidence,c.scope) IS NOT DISTINCT FROM (org,cid,eid,scope)) THEN
            RAISE EXCEPTION 'corpus replay conflict';
        END IF;
        RETURN;
    END IF;
    INSERT INTO r041.distribution
        SELECT cid,d.id,d.target,d.quantity,coalesce(d.beneficiaries,'{}'),d.kind
        FROM jsonb_to_recordset(doc->'distributions') d(id text,target text,quantity bigint,beneficiaries text[],kind text);
    IF EXISTS (SELECT 1 FROM r041.distribution d WHERE d.corpus=cid
               AND (NOT d.target=ANY((scope).targets) OR NOT d.beneficiaries <@ (scope).targets)) THEN
        RAISE EXCEPTION 'distribution outside scope';
    END IF;
    INSERT INTO r041.distribution_relation
        SELECT cid,l,r,relation FROM jsonb_to_recordset(doc->'relations') rr(l text,r text,relation text);
    IF EXISTS (SELECT 1 FROM r041.distribution_relation rr
               JOIN r041.distribution l ON (l.corpus,l.id)=(rr.corpus,rr.left_id)
               JOIN r041.distribution r ON (r.corpus,r.id)=(rr.corpus,rr.right_id)
               WHERE rr.corpus=cid AND ((l.kind<>r.kind AND (l.kind='observed' OR r.kind='observed')) OR
               (rr.relation='equal' AND l.quantity<>r.quantity) OR
               (rr.relation='subset' AND l.quantity>r.quantity))) THEN
        RAISE EXCEPTION 'contradictory set evidence';
    END IF;
    IF EXISTS (
        WITH RECURSIVE arrow(a,b) AS (
            SELECT d.id,d.id FROM r041.distribution d WHERE d.corpus=cid
            UNION ALL SELECT l.left_id,l.right_id FROM r041.distribution_relation l
                WHERE l.corpus=cid AND l.relation IN ('subset','equal')
            UNION ALL SELECT l.right_id,l.left_id FROM r041.distribution_relation l
                WHERE l.corpus=cid AND l.relation='equal'
        ), reach(a,b) AS (
            SELECT a,b FROM arrow UNION SELECT r.a,e.b FROM reach r JOIN arrow e ON r.b=e.a
        )
        SELECT 1 FROM reach s JOIN reach t ON s.a=t.a
            JOIN r041.distribution d ON d.corpus=cid AND d.id=s.a AND d.quantity>0
            JOIN r041.distribution_relation forbidden ON forbidden.corpus=cid AND forbidden.relation='disjoint'
                 AND (forbidden.left_id,forbidden.right_id)=(s.b,t.b)
        UNION ALL
        SELECT 1 FROM r041.distribution_relation disjoint
            JOIN reach l ON l.a=disjoint.left_id JOIN reach r ON r.a=disjoint.right_id AND l.b=r.b
            JOIN r041.distribution dl ON dl.corpus=cid AND dl.id=l.a
            JOIN r041.distribution dr ON dr.corpus=cid AND dr.id=r.a
            JOIN r041.distribution parent ON parent.corpus=cid AND parent.id=l.b
            WHERE disjoint.corpus=cid AND disjoint.relation='disjoint'
                  AND dl.quantity::numeric+dr.quantity::numeric>parent.quantity
    ) THEN RAISE EXCEPTION 'contradictory transitive set evidence'; END IF;
END $$;
CREATE FUNCTION a041.confirm_corpus(org text, cid text, expected text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual_checksum text; imported_by name; source_edition text; catalogue jsonb;
        covered_targets text[]; family jsonb; active_corpus text;
BEGIN
    PERFORM r041.authorize(org,'review');
    SELECT e.digest,e.importer,e.edition,convert_from(e.payload,'UTF8')::jsonb,(c.scope).targets,r041.scope_family(c.scope)
        INTO STRICT actual_checksum,imported_by,source_edition,catalogue,covered_targets,family FROM r041.seat_corpus c
        JOIN r041.evidence e ON (e.id,e.organization)=(c.evidence,c.organization)
        WHERE c.id=cid AND c.organization=org;
    PERFORM pg_advisory_xact_lock(hashtextextended('seat corpus '||family::text,0));
    IF imported_by=session_user THEN RAISE insufficient_privilege USING MESSAGE='independent proof review required'; END IF;
    IF actual_checksum IS DISTINCT FROM expected OR NOT EXISTS
        (SELECT 1 FROM r041.proof_anchor p WHERE (p.organization,p.edition,p.checksum)=(org,source_edition,actual_checksum)
                                         AND p.expires_at>clock_timestamp())
        OR jsonb_typeof(catalogue->'coverage') IS DISTINCT FROM 'object'
        OR EXISTS (
           SELECT 1 FROM unnest(covered_targets) t(id)
           WHERE catalogue->'coverage'->t.id IS DISTINCT FROM to_jsonb(
                (SELECT count(*) FROM r041.distribution d WHERE d.corpus=cid
                  AND (d.target=t.id OR t.id=ANY(d.beneficiaries)))))
        OR NOT EXISTS (SELECT 1 FROM r041.distribution d WHERE d.corpus=cid) THEN
        RAISE EXCEPTION 'missing trusted source anchor, census or correct checksum';
    END IF;
    IF EXISTS (SELECT 1 FROM r041.corpus_revocation r WHERE r.corpus=cid) THEN
        RAISE EXCEPTION 'corpus has been revoked';
    END IF;
    SELECT h.corpus INTO active_corpus FROM r041.corpus_head h WHERE h.scope_family=family;
    IF EXISTS (SELECT 1 FROM r041.seat_approval a WHERE a.corpus=cid) THEN
        IF active_corpus IS DISTINCT FROM cid THEN RAISE EXCEPTION 'corpus already superseded'; END IF;
        RETURN;
    END IF;
    INSERT INTO r041.seat_approval(corpus,source_digest,reviewer)
       VALUES (cid,actual_checksum,session_user) ON CONFLICT DO NOTHING;
    INSERT INTO r041.corpus_head VALUES (family,cid)
        ON CONFLICT (scope_family) DO UPDATE SET corpus=excluded.corpus;
END $$;
CREATE FUNCTION a041.revoke_corpus(org text, cid text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE family jsonb;
BEGIN
    PERFORM r041.authorize(org,'review');
    SELECT r041.scope_family(c.scope) INTO family FROM r041.seat_corpus c WHERE c.id=cid AND c.organization=org;
    IF NOT FOUND THEN RAISE EXCEPTION 'corpus outside scope'; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('seat corpus '||family::text,0));
    INSERT INTO r041.corpus_revocation VALUES (cid,session_user) ON CONFLICT DO NOTHING;
    DELETE FROM r041.corpus_head WHERE scope_family=family AND corpus=cid;
END $$;
CREATE FUNCTION a041.calculate_seats(org text, cid text, scope lab.admission_scope, query_kind text,
                                    target_ids text[], as_of date, rule text DEFAULT 'seat-aggregation-v3')
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE authoritative boolean; selection text[]; expected_kind text; approval r041.seat_approval;
        low numeric; high numeric; missing integer; n integer; total numeric;
        has_unproved_overlap boolean; equivalent_size numeric;
BEGIN
    PERFORM r041.authorize(org,'read');
    IF rule IS DISTINCT FROM 'seat-aggregation-v3' OR query_kind IS NULL
       OR query_kind NOT IN ('pool_capacity','accessible_competition_capacity','dedicated_allocation',
         'sum_dedicated_allocations','aggregate_capacity','observed_enrollment','single_allocation')
       OR cardinality(target_ids) IS NULL OR cardinality(target_ids)=0 OR array_position(target_ids,NULL) IS NOT NULL
       OR cardinality(target_ids)<>(SELECT count(DISTINCT id) FROM unnest(target_ids) t(id))
       OR as_of IS NULL OR NOT coalesce(lab.valid_scope(scope),false)
       OR NOT as_of <@ (scope).effective_period THEN
        RAISE EXCEPTION 'invalid seat request';
    END IF;
    PERFORM 1 FROM r041.seat_corpus c WHERE c.id=cid AND c.organization=org
        AND c.scope=calculate_seats.scope;
    IF NOT FOUND THEN RAISE EXCEPTION 'scope or corpus mismatch'; END IF;
    PERFORM pg_advisory_xact_lock_shared(hashtextextended('seat corpus '||r041.scope_family(scope)::text,0));
    IF EXISTS (SELECT 1 FROM r041.corpus_revocation r WHERE r.corpus=cid) THEN
        RETURN jsonb_build_object('status','indeterminate','value',NULL,'reason','revoked');
    END IF;
    -- Proper containment can impose global capacity constraints that pairwise checks do not prove.
    IF EXISTS (SELECT 1 FROM r041.distribution_relation r WHERE r.corpus=cid AND r.relation='subset') THEN
        RETURN jsonb_build_object('status','indeterminate','value',NULL,'reason','subset_consistency_unproven');
    END IF;
    IF query_kind NOT IN ('single_allocation','pool_capacity')
       AND ARRAY(SELECT DISTINCT x COLLATE "C" FROM unnest(target_ids) AS t(x) ORDER BY 1)
           IS DISTINCT FROM (scope).targets THEN
        RAISE EXCEPTION 'proof target mismatch';
    END IF;
    IF query_kind='single_allocation' AND cardinality(target_ids)<>1 THEN
        RAISE EXCEPTION 'single allocation required';
    END IF;
    expected_kind := CASE query_kind
        WHEN 'pool_capacity' THEN 'pool' WHEN 'accessible_competition_capacity' THEN 'pool'
        WHEN 'dedicated_allocation' THEN 'dedicated' WHEN 'sum_dedicated_allocations' THEN 'dedicated'
        WHEN 'observed_enrollment' THEN 'observed' END;
    SELECT array_agg(d.id),count(*),max(d.quantity),sum(d.quantity),
           count(*) FILTER(WHERE d.quantity IS NULL)
        INTO selection,n,low,high,missing FROM r041.distribution d
        WHERE d.corpus=cid AND (expected_kind IS NULL OR d.kind=expected_kind)
        AND (query_kind <> 'aggregate_capacity' OR d.kind IN ('pool','dedicated'))
        AND CASE
            WHEN query_kind IN ('single_allocation','pool_capacity') THEN d.id=ANY(target_ids)
            WHEN query_kind='accessible_competition_capacity' OR (query_kind='aggregate_capacity' AND d.kind='pool')
                THEN d.beneficiaries && target_ids
            ELSE d.target=ANY(target_ids) OR d.beneficiaries && target_ids
        END;
    IF n=0 OR missing>0 OR (query_kind='dedicated_allocation' AND n<>1)
       OR (query_kind='pool_capacity' AND n<>cardinality(target_ids)) THEN
        RETURN jsonb_build_object('status','indeterminate','value',NULL);
    END IF;
    IF query_kind NOT IN ('single_allocation','pool_capacity') AND EXISTS (
        SELECT 1 FROM unnest(target_ids) t(id) WHERE NOT EXISTS (
            SELECT 1 FROM r041.distribution d WHERE d.corpus=cid AND d.id=ANY(selection)
                AND CASE WHEN query_kind='accessible_competition_capacity'
                              OR (query_kind='aggregate_capacity' AND d.kind='pool')
                         THEN t.id=ANY(d.beneficiaries) ELSE d.target=t.id OR t.id=ANY(d.beneficiaries) END)) THEN
        RETURN jsonb_build_object('status','indeterminate','value',NULL);
    END IF;
    SELECT a.* INTO approval FROM r041.seat_approval a JOIN r041.corpus_head h ON h.corpus=a.corpus
        JOIN r041.seat_corpus c ON c.id=a.corpus JOIN r041.evidence e ON e.id=c.evidence
        JOIN r041.proof_anchor p ON (p.organization,p.edition,p.checksum)=(org,e.edition,a.source_digest)
        WHERE a.corpus=cid AND p.expires_at>clock_timestamp();
    authoritative:=FOUND;
    SELECT EXISTS (
        SELECT 1 FROM unnest(selection) l(id) CROSS JOIN unnest(selection) r(id)
        WHERE l.id<r.id AND NOT EXISTS (SELECT 1 FROM r041.distribution_relation x WHERE x.corpus=cid
            AND x.relation='disjoint' AND ((x.left_id,x.right_id)=(l.id,r.id) OR (x.left_id,x.right_id)=(r.id,l.id))))
        INTO has_unproved_overlap;
    SELECT max(d.quantity) INTO equivalent_size FROM r041.distribution d WHERE d.corpus=cid AND d.id=ANY(selection)
        AND NOT EXISTS (SELECT 1 FROM unnest(selection) other(id) WHERE other.id<>d.id
            AND NOT EXISTS (SELECT 1 FROM r041.distribution_relation x WHERE x.corpus=cid AND x.relation='equal'
                AND ((x.left_id,x.right_id)=(other.id,d.id) OR (x.left_id,x.right_id)=(d.id,other.id))));
    total := CASE WHEN n=1 OR NOT has_unproved_overlap THEN high ELSE equivalent_size END;
    IF authoritative AND total IS NOT NULL THEN
        RETURN jsonb_build_object('status','exact','value',total,'rule',rule,
            'completeness_proof_ref',cid,'corpus_checksum',approval.source_digest,
            'completeness_proof_digest',r041.digest(jsonb_build_array(cid,approval.source_digest,
                 r041.scope_document(scope),approval.reviewer,extract(epoch FROM approval.confirmed_at))),
            'included_allocations',to_jsonb(ARRAY(SELECT x FROM unnest(selection) t(x) ORDER BY x COLLATE "C")));
    END IF;
    RETURN jsonb_build_object('status','partial_lower_bound','value',NULL,'lower_bound',low,
                              'upper_bound',CASE WHEN authoritative THEN high END,'rule',rule);
END $$;
