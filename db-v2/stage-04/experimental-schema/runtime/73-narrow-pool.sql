-- Exact reported capacity is an assertion about one located row, not a union.
CREATE TABLE r042.pool_row_anchor (
    organization text, edition text, checksum text, subject text,
    canonical_digest text NOT NULL CHECK(canonical_digest ~ '^[0-9a-f]{64}$'),
    quantity int NOT NULL CHECK(quantity>=0),
    locator text NOT NULL CHECK(locator ~ '^page [1-9][0-9]* / table [1-9][0-9]* / row [1-9][0-9]*$'),
    PRIMARY KEY (organization,edition,checksum,subject),
    FOREIGN KEY (organization,edition,checksum) REFERENCES r041.proof_anchor
);
CREATE TRIGGER anchor_immutable BEFORE UPDATE OR DELETE ON r042.pool_row_anchor
FOR EACH ROW EXECUTE FUNCTION r041.immutable();

CREATE TABLE r042.pool_attestation (
    organization text, revision text, observed int NOT NULL CHECK(observed>=0),
    locator text NOT NULL CHECK(btrim(locator)<>''), reviewer name NOT NULL,
    PRIMARY KEY (organization,revision), FOREIGN KEY (organization,revision) REFERENCES r042.pool
);
CREATE TRIGGER attestation_immutable BEFORE UPDATE OR DELETE ON r042.pool_attestation
FOR EACH ROW EXECUTE FUNCTION r041.immutable();

CREATE FUNCTION a041.attest_pool(org text, rev text, expected int, location text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE item record;
BEGIN
    PERFORM r041.authorize(org,'review');
    SELECT s.quantity,o.digest,o.edition,o.importer,c.subject,c.digest canonical_digest INTO STRICT item
        FROM r042.pool s JOIN r042.revision r ON (r.organization,r.id)=(s.organization,s.revision)
        JOIN r041.evidence o ON (o.organization,o.id)=(r.organization,r.official_evidence)
        JOIN r042.canonical c ON (c.organization,c.id)=(r.organization,r.id)
        WHERE (s.organization,s.revision,r.provenance)=(org,rev,'bundle');
    IF item.importer=session_user THEN RAISE insufficient_privilege; END IF;
    IF item.quantity IS NULL OR item.quantity IS DISTINCT FROM expected OR NOT EXISTS (
        SELECT 1 FROM r041.proof_anchor a JOIN r042.pool_row_anchor b USING(organization,edition,checksum)
        WHERE (a.organization,a.edition,a.checksum,b.subject,b.canonical_digest,b.quantity,b.locator)
            =(org,item.edition,item.digest,item.subject,item.canonical_digest,expected,location)
          AND a.expires_at>clock_timestamp()) THEN
        RAISE EXCEPTION 'no matching trusted narrow evidence' USING ERRCODE='23514';
    END IF;
    INSERT INTO r042.pool_attestation VALUES (org,rev,expected,location,session_user) ON CONFLICT DO NOTHING;
    IF NOT EXISTS (SELECT 1 FROM r042.pool_attestation a WHERE
        (a.organization,a.revision,a.locator,a.reviewer)=(org,rev,location,session_user)) THEN
        RAISE EXCEPTION 'conflicting narrow attestation' USING ERRCODE='23514';
    END IF;
END $$;

CREATE FUNCTION a041.narrow_pool(org text, ver text, requested_subject text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE live jsonb; found jsonb;
BEGIN
    PERFORM r041.authorize(org,'read');
    live:=r042.snapshot(org,ver,0,100,'');
    IF live->>'status'<>'ok' THEN RETURN live; END IF;
    SELECT jsonb_build_object('status','exact','value',a.observed,'unit','places','coverage','single_official_row',
             'source_uri',o.source_uri,'source_digest',o.digest,'locator',a.locator,
             'scope',(x->'canonical')-'quantity'::text) INTO found
    FROM jsonb_array_elements(live->'items') x JOIN r042.pool_attestation a ON (a.organization,a.revision)=(org,x->>'revision')
      JOIN r042.revision r ON (r.organization,r.id)=(a.organization,a.revision)
      JOIN r041.evidence o ON (o.organization,o.id)=(r.organization,r.official_evidence)
      JOIN r041.proof_anchor f ON (f.organization,f.edition,f.checksum)=(o.organization,o.edition,o.digest)
    WHERE x->>'subject'=requested_subject AND f.expires_at>clock_timestamp();
    RETURN coalesce(found,jsonb_build_object('status','indeterminate','value',NULL));
END $$;
