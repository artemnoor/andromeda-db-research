CREATE TABLE r041.subject (
    organization text REFERENCES r041.organization NOT NULL, id text NOT NULL,
    PRIMARY KEY (organization,id)
);
CREATE TABLE r041.predicate (
    id text PRIMARY KEY, value_kind text NOT NULL CHECK (value_kind IN ('text','number','boolean'))
);
CREATE TABLE r041.fact_version (
    organization text NOT NULL, subject text NOT NULL, predicate text REFERENCES r041.predicate NOT NULL,
    version text NOT NULL, effective daterange, value jsonb NOT NULL,
    evidence text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (organization,subject,predicate,version),
    FOREIGN KEY (organization,subject) REFERENCES r041.subject,
    FOREIGN KEY (organization,evidence) REFERENCES r041.evidence(organization,id),
    CHECK (effective IS NULL OR NOT isempty(effective))
);
CREATE TABLE r041.receipt (
    organization text, subject text, predicate text, version text,
    digest text NOT NULL, accepted_at timestamptz NOT NULL DEFAULT clock_timestamp(), actor name NOT NULL,
    predecessor text,
    PRIMARY KEY (organization,subject,predicate,version),
    FOREIGN KEY (organization,subject,predicate,version) REFERENCES r041.fact_version,
    FOREIGN KEY (organization,subject,predicate,predecessor) REFERENCES r041.receipt
);
CREATE TRIGGER fact_immutable BEFORE UPDATE OR DELETE ON r041.fact_version
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE TRIGGER receipt_immutable BEFORE UPDATE OR DELETE ON r041.receipt
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE FUNCTION a041.import_fact(org text, subj text, pred text, ver text, period daterange,
                                  body jsonb, source text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE kind text;
BEGIN
    PERFORM r041.authorize(org,'ingest');
    SELECT value_kind INTO STRICT kind FROM r041.predicate WHERE id=pred;
    IF body IS NULL OR jsonb_typeof(body) <> (CASE kind WHEN 'text' THEN 'string' ELSE kind END) THEN
        RAISE EXCEPTION 'canonical value type mismatch' USING ERRCODE='23514';
    END IF;
    INSERT INTO r041.fact_version(organization,subject,predicate,version,effective,value,evidence)
        VALUES (org,subj,pred,ver,period,body,source)
        ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r041.fact_version f WHERE (f.organization,f.subject,f.predicate,f.version)
          =(org,subj,pred,ver) AND f.effective IS NOT DISTINCT FROM period AND f.value=body AND f.evidence=source) THEN
        RAISE EXCEPTION 'canonical version replay conflict' USING ERRCODE='23514';
    END IF;
END $$;
CREATE FUNCTION a041.accept_fact(org text, subj text, pred text, ver text, expected text, previous text DEFAULT NULL)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual text; period daterange; accepted_version text; latest_overlap text;
BEGIN
    PERFORM r041.authorize(org,'edit');
    PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('fact',org,subj,pred)::text,0));
    SELECT r041.digest(f.value),f.effective INTO STRICT actual,period FROM r041.fact_version f
        JOIN r041.predicate p ON p.id=f.predicate
        WHERE (f.organization,f.subject,f.predicate,f.version)=(org,subj,pred,ver)
        AND jsonb_typeof(f.value)=CASE p.value_kind WHEN 'text' THEN 'string' ELSE p.value_kind END;
    IF expected IS DISTINCT FROM actual THEN
        RAISE EXCEPTION 'canonical digest mismatch' USING ERRCODE='23514';
    END IF;
    SELECT predecessor INTO accepted_version FROM r041.receipt r
        WHERE (r.organization,r.subject,r.predicate,r.version)=(org,subj,pred,ver);
    IF FOUND THEN
        IF accepted_version IS DISTINCT FROM previous THEN
            RAISE EXCEPTION 'fact replay changed predecessor' USING ERRCODE='23514';
        END IF;
        RETURN actual;
    END IF;
    SELECT r.version INTO latest_overlap FROM r041.receipt r JOIN r041.fact_version f
       USING (organization,subject,predicate,version)
       WHERE (r.organization,r.subject,r.predicate)=(org,subj,pred) AND f.effective && period
       ORDER BY r.accepted_at DESC,r.version DESC LIMIT 1;
    IF latest_overlap IS DISTINCT FROM previous THEN
        RAISE EXCEPTION 'overlapping accepted fact requires current predecessor' USING ERRCODE='23514';
    END IF;
    IF previous IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM r041.fact_version f WHERE (f.organization,f.subject,f.predicate,f.version)=(org,subj,pred,previous)
                            AND f.effective @> period) THEN
        RAISE EXCEPTION 'correction spans beyond its predecessor period' USING ERRCODE='23514';
    END IF;
    INSERT INTO r041.receipt(organization,subject,predicate,version,digest,actor,predecessor)
        VALUES (org,subj,pred,ver,actual,session_user,previous);
    RETURN actual;
END $$;
CREATE FUNCTION a041.fact_at(org text, subj text, pred text, valid_on date, knowledge_at timestamptz)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF valid_on IS NULL OR knowledge_at IS NULL THEN RAISE EXCEPTION 'both temporal axes required'; END IF;
    PERFORM r041.authorize(org,'read');
    RETURN (SELECT f.value FROM r041.fact_version f JOIN r041.receipt r
        USING (organization,subject,predicate,version)
        WHERE (f.organization,f.subject,f.predicate)=(org,subj,pred)
          AND f.effective @> valid_on AND f.recorded_at <= knowledge_at AND r.accepted_at <= knowledge_at
        ORDER BY r.accepted_at DESC,f.version DESC LIMIT 1);
END $$;
CREATE FUNCTION a041.latest_fact(org text, subj text, pred text, valid_on date)
RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT a041.fact_at(org,subj,pred,valid_on,statement_timestamp())
$$;
