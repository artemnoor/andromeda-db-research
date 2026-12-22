CREATE SCHEMA curriculum_experiment;

CREATE TABLE curriculum_experiment.receipt (
    org uuid, document text, revision text, fingerprint text NOT NULL,
    result jsonb NOT NULL, PRIMARY KEY (org, document, revision));
CREATE TABLE curriculum_experiment.anchor (
    org uuid, kind text, handle text, entity uuid NOT NULL,
    PRIMARY KEY (org, kind, handle));
CREATE TABLE curriculum_experiment.head (
    org uuid, edition text, document text NOT NULL, value jsonb NOT NULL,
    PRIMARY KEY (org, edition));

CREATE FUNCTION curriculum_experiment.prior(
    token text, owner_org uuid, source_key text, revision_key text
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM gov.require_permission(token,'ingest',owner_org,'ingestion',
        'curriculum_document',source_key,'not_applicable','raw');
    PERFORM pg_advisory_xact_lock(hashtextextended('curriculum:' || owner_org::text,0));
    RETURN (SELECT jsonb_build_object('fingerprint',fingerprint,'result',result)
        FROM curriculum_experiment.receipt
        WHERE org=owner_org AND document=source_key AND revision=revision_key);
END;
$$;

CREATE FUNCTION curriculum_experiment.heads(
    token text, owner_org uuid, source_key text, keys text[]
) RETURNS TABLE(edition text, document text, value jsonb)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM gov.require_permission(token,'ingest',owner_org,'ingestion',
        'curriculum_document',source_key,'not_applicable','raw');
    RETURN QUERY SELECT h.edition,h.document,h.value FROM curriculum_experiment.head AS h
        WHERE h.org=owner_org AND (h.document=source_key OR h.edition=ANY(keys));
END;
$$;

CREATE FUNCTION curriculum_experiment.anchor_value(
    token text, owner_org uuid, anchor_kind text, anchor_key text, new_entity uuid
) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM gov.require_permission(token,'edit',owner_org,'academic',
        anchor_kind,anchor_key,'not_applicable','canonical');
    IF new_entity IS NOT NULL THEN
        INSERT INTO curriculum_experiment.anchor VALUES (owner_org,anchor_kind,anchor_key,new_entity);
    END IF;
    RETURN (SELECT entity FROM curriculum_experiment.anchor
        WHERE org=owner_org AND kind=anchor_kind AND handle=anchor_key);
END;
$$;

CREATE FUNCTION curriculum_experiment.seal(
    token text, owner_org uuid, source_key text, revision_key text, basis text, output jsonb
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    PERFORM gov.require_permission(token,'edit',owner_org,'ingestion',
        'curriculum_document',source_key,'not_applicable','canonical');
    INSERT INTO curriculum_experiment.receipt VALUES (owner_org,source_key,revision_key,basis,output);
    INSERT INTO curriculum_experiment.head
        SELECT owner_org,key,source_key,value FROM jsonb_each(output->'revisions')
        ON CONFLICT (org,edition) DO UPDATE SET value=excluded.value
        WHERE curriculum_experiment.head.document=excluded.document;
END;
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA curriculum_experiment FROM PUBLIC;
