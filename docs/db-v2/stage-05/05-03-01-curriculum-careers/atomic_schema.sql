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
        WHERE h.org=owner_org AND h.document=source_key;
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
DECLARE
    terminal ing.ingestion_run;
    revision_count integer;
    digest_key text := 'curr:' || prv.text_digest('[' || to_json(source_key)::text || ',' || to_json(revision_key)::text || ']');
BEGIN
    PERFORM gov.require_permission(token,'edit',owner_org,'ingestion',
        'curriculum_document',source_key,'not_applicable','canonical');
    IF jsonb_typeof(output->'revisions') IS DISTINCT FROM 'object' OR output->'revisions' = '{}'::jsonb THEN
        RAISE EXCEPTION 'missing_curriculum_revisions' USING ERRCODE='23514';
    END IF;
    SELECT r.* INTO terminal
        FROM ing.ingestion_run r JOIN ing.run_command c ON (c.run_id=r.id AND c.transaction_id=ing._transaction_key())
        WHERE r.organization_id=owner_org AND r.run_key=digest_key AND r.source_revision=revision_key
          AND r.payload_digest=basis AND r.status='succeeded' AND r.result=output->'receipt';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'curriculum_receipt_without_committed_run_effects' USING ERRCODE='23514';
    END IF;
    SELECT count(DISTINCT value->>'version_id') INTO revision_count FROM jsonb_each(output->'revisions');
    IF revision_count IS DISTINCT FROM (terminal.counts->>'canonical_total')::integer OR
       (terminal.counts->>'quarantine')::integer IS DISTINCT FROM (output->>'quarantine')::integer OR
       EXISTS (SELECT 1 FROM jsonb_each(output->'revisions') AS v
               WHERE v.key IS DISTINCT FROM v.value->>'source_key' OR NOT EXISTS (
                   SELECT 1 FROM ing.run_effect e WHERE e.transaction_id=ing._transaction_key()
                   AND e.relation_name='ext.revision' AND e.row_key->>'version_id'=v.value->>'version_id')) THEN
        RAISE EXCEPTION 'curriculum_receipt_effect_mismatch' USING ERRCODE='23514';
    END IF;
    INSERT INTO curriculum_experiment.head
        SELECT owner_org,key,source_key,value FROM jsonb_each(output->'revisions')
        ON CONFLICT (org,edition) DO UPDATE SET value=excluded.value
        WHERE curriculum_experiment.head.document=excluded.document;
    GET DIAGNOSTICS revision_count = ROW_COUNT;
    IF revision_count IS DISTINCT FROM (terminal.counts->>'canonical_total')::integer THEN
        RAISE EXCEPTION 'curriculum_edition_conflict' USING ERRCODE='23514';
    END IF;
    INSERT INTO curriculum_experiment.receipt VALUES (owner_org,source_key,revision_key,basis,output);
END;
$$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA curriculum_experiment FROM PUBLIC;
