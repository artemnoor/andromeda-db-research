CREATE FUNCTION r042.evaluate_node(org text, rev text, node_path int[], active_on date, category text,
                                         scores jsonb, conditions jsonb) RETURNS text
LANGUAGE plpgsql STABLE SET search_path=pg_catalog,pg_temp AS $$
DECLARE node r042.rule_node; best int; forced int; waived boolean; variants int; pending boolean;
        yes int; no int; uncertain int; needed int; points int;
BEGIN
    SELECT n.* INTO STRICT node FROM r042.rule_node n WHERE (n.organization,n.revision,n.path)=(org,rev,node_path);
    IF node.op='exam' THEN
        SELECT max(e.priority) INTO best FROM r042.rule_exception e
            WHERE (e.organization,e.revision,e.target)=(org,rev,node_path)
              AND e.category IN ('*',evaluate_node.category) AND e.period @> active_on
              AND (e.condition_key IS NULL OR conditions->e.condition_key='true'::jsonb);
        SELECT EXISTS(SELECT 1 FROM r042.rule_exception e WHERE (e.organization,e.revision,e.target)=(org,rev,node_path)
            AND e.category IN ('*',evaluate_node.category) AND e.period @> active_on
            AND e.condition_key IS NOT NULL AND (conditions->e.condition_key IS NULL OR conditions->e.condition_key='null')
            AND (best IS NULL OR e.priority>=best)) INTO pending;
        IF pending THEN RETURN 'unknown'; END IF;
        IF best IS NOT NULL THEN
            SELECT count(DISTINCT (e.waiver,e.minimum)),bool_or(e.waiver),min(e.minimum)
                INTO variants,waived,forced FROM r042.rule_exception e
                WHERE (e.organization,e.revision,e.target)=(org,rev,node_path) AND e.priority=best
                  AND e.category IN ('*',evaluate_node.category) AND e.period @> active_on
                  AND (e.condition_key IS NULL OR conditions->e.condition_key='true'::jsonb);
            IF variants<>1 THEN RETURN 'unknown'; END IF;
            IF waived THEN RETURN 'pass'; END IF;
        END IF;
        points:=(scores->>node.exam)::int;
        RETURN CASE WHEN points IS NULL THEN 'unknown'
                    WHEN points>=coalesce(forced,node.score) THEN 'pass' ELSE 'fail' END;
    END IF;
    SELECT count(*) FILTER(WHERE s='pass'),count(*) FILTER(WHERE s='fail'),count(*) FILTER(WHERE s='unknown')
        INTO yes,no,uncertain FROM (SELECT r042.evaluate_node(org,rev,n.path,active_on,category,scores,conditions) s
             FROM r042.rule_node n WHERE (n.organization,n.revision,n.parent)=(org,rev,node_path)) children;
    needed:=CASE WHEN node.op='AND' THEN yes+no+uncertain ELSE node.minimum END;
    RETURN CASE WHEN yes>=needed THEN 'pass' WHEN yes+uncertain<needed THEN 'fail' ELSE 'unknown' END;
END $$;

CREATE FUNCTION a041.evaluate_typed_rule(org text, ver text, requested_subject text, active_on date,
                                    category text, scores jsonb, conditions jsonb, accomplishments text[]) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE rev text; current_rule r042.admission_rule; snap jsonb; award int; status text;
BEGIN
    PERFORM r041.authorize(org,'read');
    IF jsonb_typeof(scores) IS DISTINCT FROM 'object' OR jsonb_typeof(conditions) IS DISTINCT FROM 'object'
       OR EXISTS (SELECT 1 FROM jsonb_each(scores) p WHERE jsonb_typeof(p.value) NOT IN ('number','null'))
       OR r042.score_values_invalid(scores) THEN RAISE EXCEPTION 'invalid applicant scores' USING ERRCODE='22023'; END IF;
    snap:=r042.snapshot(org,ver,0,100,'');
    IF snap->>'status'<>'ok' THEN RETURN snap; END IF;
    SELECT x->>'revision' INTO rev FROM jsonb_array_elements(snap->'items') x
        WHERE x->>'kind'='rule' AND x->>'subject'=requested_subject;
    IF rev IS NULL THEN RETURN jsonb_build_object('status','unknown'); END IF;
    SELECT r.* INTO STRICT current_rule FROM r042.admission_rule r WHERE (r.organization,r.revision)=(org,rev);
    IF category IS NULL OR active_on IS NULL OR current_rule.effective IS NULL THEN
        RETURN jsonb_build_object('status','unknown','reason','applicability_unproven');
    END IF;
    IF NOT current_rule.effective @> active_on OR current_rule.applicant_category NOT IN ('*',category) THEN
        RETURN jsonb_build_object('status','not_applicable');
    END IF;
    IF accomplishments IS NOT NULL THEN
        SELECT coalesce(sum(a.points),0) INTO award FROM r042.achievement a
          WHERE (a.organization,a.revision)=(org,rev) AND a.id=ANY(accomplishments);
    END IF;
    status:=r042.evaluate_node(org,rev,'{}',active_on,category,scores,conditions);
    RETURN jsonb_build_object('status',status,'achievement_points',award,'rule_revision',rev);
END $$;

CREATE FUNCTION r042.score_values_invalid(scores jsonb) RETURNS boolean LANGUAGE sql IMMUTABLE
SET search_path=pg_catalog,pg_temp AS $$
    SELECT EXISTS (SELECT 1 FROM jsonb_each(scores) p WHERE CASE WHEN jsonb_typeof(p.value)='number'
          THEN (p.value::numeric NOT BETWEEN 0 AND 100 OR p.value::numeric<>trunc(p.value::numeric))
          ELSE false END)
$$;
