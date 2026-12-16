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
CREATE TABLE r041.seat_approval (
    corpus text PRIMARY KEY REFERENCES r041.seat_corpus, source_digest text NOT NULL,
    reviewer name NOT NULL, confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TRIGGER approval_immutable BEFORE UPDATE OR DELETE ON r041.seat_approval
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TABLE r041.corpus_revocation (
    corpus text PRIMARY KEY REFERENCES r041.seat_corpus, reviewer name NOT NULL
);
CREATE FUNCTION a041.load_corpus(org text, cid text, eid text, scope lab.admission_scope)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE doc jsonb;
BEGIN
    PERFORM r041.authorize(org,'ingest');
    SELECT convert_from(payload,'UTF8')::jsonb INTO STRICT doc FROM r041.evidence
        WHERE id=eid AND organization=org;
    IF jsonb_typeof(doc->'distributions') IS DISTINCT FROM 'array'
       OR jsonb_typeof(doc->'relations') IS DISTINCT FROM 'array'
       OR doc->'scope' IS DISTINCT FROM to_jsonb(scope) THEN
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
               WHERE rr.corpus=cid AND (l.kind<>r.kind OR
               (rr.relation='equal' AND l.quantity<>r.quantity) OR
               (rr.relation='subset' AND l.quantity>r.quantity))) THEN
        RAISE EXCEPTION 'contradictory set evidence';
    END IF;
END $$;
CREATE FUNCTION a041.confirm_corpus(org text, cid text, expected text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE checksum text; imported_by name;
BEGIN
    PERFORM r041.authorize(org,'review');
    SELECT e.digest,e.importer INTO STRICT checksum,imported_by FROM r041.seat_corpus c
        JOIN r041.evidence e ON (e.id,e.organization)=(c.evidence,c.organization)
        WHERE c.id=cid AND c.organization=org FOR UPDATE OF c;
    IF imported_by=session_user THEN RAISE insufficient_privilege USING MESSAGE='independent proof review required'; END IF;
    IF checksum IS DISTINCT FROM expected OR NOT EXISTS
        (SELECT 1 FROM r041.distribution d WHERE d.corpus=cid) THEN
        RAISE EXCEPTION 'missing distribution evidence or checksum mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM r041.corpus_revocation r WHERE r.corpus=cid) THEN
        RAISE EXCEPTION 'corpus has been revoked';
    END IF;
    INSERT INTO r041.seat_approval(corpus,source_digest,reviewer)
       VALUES (cid,checksum,session_user) ON CONFLICT DO NOTHING;
END $$;
CREATE FUNCTION a041.revoke_corpus(org text, cid text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM r041.authorize(org,'review');
    PERFORM 1 FROM r041.seat_corpus c WHERE c.id=cid AND c.organization=org FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'corpus outside scope'; END IF;
    INSERT INTO r041.corpus_revocation VALUES (cid,session_user) ON CONFLICT DO NOTHING;
END $$;
CREATE FUNCTION a041.calculate_seats(org text, cid text, scope lab.admission_scope, query_kind text,
                                    target_ids text[], as_of date, rule text DEFAULT 'seat-aggregation-v3')
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE authoritative boolean; selection text[]; expected_kind text; approval r041.seat_approval;
        low numeric; high numeric; missing integer; n integer; total numeric;
        has_unproved_overlap boolean; superset numeric;
BEGIN
    PERFORM r041.authorize(org,'read');
    IF rule IS DISTINCT FROM 'seat-aggregation-v3' OR query_kind IS NULL
       OR query_kind NOT IN ('pool_capacity','accessible_competition_capacity','dedicated_allocation',
         'sum_dedicated_allocations','aggregate_capacity','observed_enrollment','single_allocation')
       OR cardinality(target_ids) IS NULL OR cardinality(target_ids)=0 OR array_position(target_ids,NULL) IS NOT NULL
       OR as_of IS NULL OR NOT coalesce(lab.valid_scope(scope),false)
       OR NOT as_of <@ (scope).effective_period THEN
        RAISE EXCEPTION 'invalid seat request';
    END IF;
    PERFORM 1 FROM r041.seat_corpus c WHERE c.id=cid AND c.organization=org
        AND c.scope=calculate_seats.scope FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'scope or corpus mismatch'; END IF;
    IF EXISTS (SELECT 1 FROM r041.corpus_revocation r WHERE r.corpus=cid) THEN
        RETURN jsonb_build_object('status','indeterminate','value',NULL,'reason','revoked');
    END IF;
    IF query_kind NOT IN ('single_allocation','pool_capacity')
       AND ARRAY(SELECT DISTINCT x COLLATE "C" FROM unnest(target_ids) AS t(x) ORDER BY 1)
           IS DISTINCT FROM (scope).targets THEN
        RAISE EXCEPTION 'proof target mismatch';
    END IF;
    IF query_kind IN ('single_allocation','pool_capacity') AND cardinality(target_ids)<>1 THEN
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
    IF n=0 OR missing>0 OR (query_kind='dedicated_allocation' AND n<>1) THEN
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
    SELECT * INTO approval FROM r041.seat_approval a WHERE a.corpus=cid;
    authoritative:=FOUND;
    SELECT EXISTS (
        SELECT 1 FROM unnest(selection) l(id) CROSS JOIN unnest(selection) r(id)
        WHERE l.id<r.id AND NOT EXISTS (SELECT 1 FROM r041.distribution_relation x WHERE x.corpus=cid
            AND x.relation='disjoint' AND ((x.left_id,x.right_id)=(l.id,r.id) OR (x.left_id,x.right_id)=(r.id,l.id))))
        INTO has_unproved_overlap;
    SELECT max(d.quantity) INTO superset FROM r041.distribution d WHERE d.corpus=cid AND d.id=ANY(selection)
        AND NOT EXISTS (SELECT 1 FROM unnest(selection) other(id) WHERE other.id<>d.id
            AND NOT EXISTS (SELECT 1 FROM r041.distribution_relation x WHERE x.corpus=cid AND
                ((x.left_id,x.right_id)=(other.id,d.id) AND x.relation IN ('subset','equal'))
                OR (x.corpus=cid AND (x.left_id,x.right_id)=(d.id,other.id) AND x.relation='equal')));
    total := CASE WHEN n=1 OR NOT has_unproved_overlap THEN high ELSE superset END;
    IF authoritative AND total IS NOT NULL THEN
        RETURN jsonb_build_object('status','exact','value',total,'rule',rule,
            'completeness_proof_ref',cid,'corpus_checksum',approval.source_digest,
            'completeness_proof_digest',r041.digest(jsonb_build_array(cid,approval.source_digest,
                 to_jsonb(scope),approval.reviewer,extract(epoch FROM approval.confirmed_at))),
            'included_allocations',to_jsonb(ARRAY(SELECT x FROM unnest(selection) t(x) ORDER BY x COLLATE "C")));
    END IF;
    RETURN jsonb_build_object('status','partial_lower_bound','value',NULL,'lower_bound',low,
                              'upper_bound',CASE WHEN authoritative THEN high END,'rule',rule);
END $$;
