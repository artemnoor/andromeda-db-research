CREATE SCHEMA r041;
CREATE SCHEMA a041;
CREATE ROLE s041_owner NOLOGIN;
CREATE ROLE s041_import NOLOGIN;
CREATE ROLE s041_editor NOLOGIN;
CREATE ROLE s041_review NOLOGIN;
CREATE ROLE s041_publish NOLOGIN;
CREATE ROLE s041_reader NOLOGIN;
REVOKE ALL ON SCHEMA public, proto, lab FROM PUBLIC;
CREATE TABLE r041.organization (id text PRIMARY KEY);
CREATE TABLE r041.access (
    actor name NOT NULL, organization text REFERENCES r041.organization NOT NULL,
    capability text NOT NULL CHECK (capability IN ('ingest','edit','review','publish','read','project')),
    validity tstzrange NOT NULL DEFAULT tstzrange(NULL,NULL) CHECK (NOT isempty(validity)),
    PRIMARY KEY (actor,organization,capability)
);
CREATE FUNCTION r041.authorize(org text, action text) RETURNS void
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION 'runtime requires a fresh read committed snapshot' USING ERRCODE='25001';
    END IF;
    -- Serialize grants/revokes and emission for this organization until commit.
    PERFORM pg_advisory_xact_lock_shared(hashtextextended('a041-access:' || org,0));
    IF NOT EXISTS (SELECT 1 FROM r041.access WHERE actor=session_user AND organization=org
                  AND capability=action AND validity @> clock_timestamp()) THEN
        RAISE insufficient_privilege USING MESSAGE='organization capability is required';
    END IF;
END $$;
CREATE FUNCTION r041.lock_grants() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP='UPDATE' AND OLD.organization <> NEW.organization THEN
        RAISE EXCEPTION 'move grants by revoke and grant';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('a041-access:' ||
            CASE WHEN TG_OP='DELETE' THEN OLD.organization ELSE NEW.organization END,0));
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER access_lock BEFORE INSERT OR UPDATE OR DELETE ON r041.access
FOR EACH ROW EXECUTE FUNCTION r041.lock_grants();
CREATE FUNCTION r041.immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable runtime record' USING ERRCODE='55000';
END $$;
CREATE FUNCTION r041.digest(payload jsonb) RETURNS text
LANGUAGE sql IMMUTABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
    SELECT encode(sha256(convert_to(payload::text,'UTF8')),'hex')
$$;
CREATE TABLE r041.evidence (
    id text PRIMARY KEY, organization text REFERENCES r041.organization NOT NULL,
    edition text NOT NULL, source_uri text NOT NULL, payload bytea NOT NULL,
    importer name NOT NULL DEFAULT session_user,
    digest text GENERATED ALWAYS AS (encode(sha256(payload),'hex')) STORED,
    UNIQUE (organization,id), UNIQUE (organization,edition,digest)
);
CREATE TRIGGER evidence_immutable BEFORE UPDATE OR DELETE ON r041.evidence
FOR EACH ROW EXECUTE FUNCTION r041.immutable();
CREATE FUNCTION a041.ingest_evidence(org text, eid text, edition text, uri text, payload bytea, expected text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE actual text;
BEGIN
    PERFORM r041.authorize(org,'ingest');
    INSERT INTO r041.evidence(id,organization,edition,source_uri,payload) VALUES (eid,org,edition,uri,payload)
        ON CONFLICT (id) DO NOTHING;
    SELECT digest INTO actual FROM r041.evidence e WHERE e.id=eid AND e.organization=org
        AND e.edition=ingest_evidence.edition AND e.source_uri=uri;
    IF actual IS NULL OR actual IS DISTINCT FROM expected OR encode(sha256(payload),'hex') IS DISTINCT FROM actual THEN
        RAISE EXCEPTION 'evidence identity or digest mismatch' USING ERRCODE='23514';
    END IF;
    RETURN actual;
END $$;
