-- Stage 03.1 isolated logical-mechanism prototype.
-- PROTOTYPE ONLY: NOT the final Andromeda DB 2.0 physical schema and NOT a migration.
-- Target runs on local isolated PostgreSQL 16.12 (see prototypes/README.md and raw-results).

CREATE SCHEMA proto;

-- Shared canonical component registry / canonical immutable rows for manifest closure.
CREATE TABLE proto.component_registry (
    component_id text PRIMARY KEY,
    schema_version text NOT NULL,
    required_in_release boolean NOT NULL DEFAULT false,
    publication_policy text NOT NULL DEFAULT 'canonical_release'
);
INSERT INTO proto.component_registry(component_id, schema_version, required_in_release) VALUES
    ('core.organization', 'v1', true),
    ('adm.seat_allocation', 'v1', true),
    ('adm.seat_aggregate', 'v1', false),
    ('prv.completeness_proof', 'v1', false),
    ('cur.plan_component', 'v1', false),
    ('adm.tuition_statement', 'v1', false);

CREATE TABLE proto.canonical_row (
    component_id text NOT NULL REFERENCES proto.component_registry(component_id),
    row_version_ref text NOT NULL,
    content_digest text NOT NULL CHECK (length(content_digest) = 64),
    status text NOT NULL CHECK (status IN ('accepted', 'immutable', 'published')),
    PRIMARY KEY (component_id, row_version_ref),
    UNIQUE (component_id, row_version_ref, content_digest)
);

-- 1. External identifier: scoped natural key + period overlap classification (NOT one UNIQUE).
CREATE TABLE proto.external_identifier (
    id text PRIMARY KEY,
    scheme text NOT NULL,
    issuer text NOT NULL,
    entity_type text NOT NULL,
    value text NOT NULL,
    organization_scope text NOT NULL,
    entity_ref text NOT NULL,
    valid_from date,
    valid_to date,
    valid_from_open boolean NOT NULL DEFAULT false,
    valid_to_open boolean NOT NULL DEFAULT false,
    period_unknown boolean NOT NULL DEFAULT false,
    content_digest text NOT NULL CHECK (length(content_digest) = 64),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'revoked', 'conflict')),
    resolution_kind text CHECK (resolution_kind IN
        ('new_scope','idempotent_duplicate','disjoint','reuse_after_period','overlap_conflict',
         'review_required_unknown_period','editorial_overlap_allowed')),
    resolution_decision_ref text,
    CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to),
    CHECK (NOT valid_from_open OR valid_from IS NULL),
    CHECK (NOT valid_to_open OR valid_to IS NULL),
    CHECK (NOT period_unknown OR (valid_from IS NULL AND valid_to IS NULL AND NOT valid_from_open AND NOT valid_to_open)),
    CHECK (period_unknown OR valid_from IS NOT NULL OR valid_from_open),
    CHECK (period_unknown OR valid_to IS NOT NULL OR valid_to_open),
    CHECK (resolution_kind <> 'editorial_overlap_allowed' OR resolution_decision_ref IS NOT NULL)
);

CREATE OR REPLACE FUNCTION proto.period_relation(
    a_from date, a_to date, a_fo boolean, a_to_o boolean,
    b_from date, b_to date, b_fo boolean, b_to_o boolean
) RETURNS text AS $$
DECLARE
    empty_a boolean;
    empty_b boolean;
BEGIN
    -- unknown boundary means cannot prove disjoint/overlap
    IF (a_from IS NULL AND NOT a_fo) OR (a_to IS NULL AND NOT a_to_o)
       OR (b_from IS NULL AND NOT b_fo) OR (b_to IS NULL AND NOT b_to_o) THEN
        RETURN 'unknown';
    END IF;
    empty_a := a_from IS NOT NULL AND a_to IS NOT NULL AND a_from = a_to;
    empty_b := b_from IS NOT NULL AND b_to IS NOT NULL AND b_from = b_to;
    IF empty_a OR empty_b THEN
        RETURN 'disjoint';
    END IF;
    IF a_to IS NOT NULL AND b_from IS NOT NULL AND a_to <= b_from THEN
        RETURN 'disjoint';
    END IF;
    IF b_to IS NOT NULL AND a_from IS NOT NULL AND b_to <= a_from THEN
        RETURN 'disjoint';
    END IF;
    IF a_from IS NOT DISTINCT FROM b_from AND a_to IS NOT DISTINCT FROM b_to
       AND NOT a_fo AND NOT a_to_o AND NOT b_fo AND NOT b_to_o THEN
        RETURN 'equal';
    END IF;
    RETURN 'overlap';
END;
$$ LANGUAGE plpgsql IMMUTABLE;

CREATE OR REPLACE FUNCTION proto.check_external_identifier_overlap() RETURNS trigger AS $$
DECLARE
    ex record;
    rel text;
    saw_reuse boolean := false;
    saw_overlap boolean := false;
    scope_key text;
BEGIN
    scope_key := 'extid:' || NEW.scheme || ':' || NEW.issuer || ':' || NEW.entity_type || ':' ||
                 NEW.value || ':' || NEW.organization_scope;
    PERFORM pg_advisory_xact_lock(hashtextextended(scope_key, 0));
    IF NEW.resolution_kind = 'editorial_overlap_allowed' THEN
        IF NEW.resolution_decision_ref IS NULL THEN
            RAISE EXCEPTION 'missing_overlap_decision';
        END IF;
        -- editorial decision explicitly allows overlap
        RETURN NEW;
    END IF;
    FOR ex IN
        SELECT * FROM proto.external_identifier
         WHERE scheme = NEW.scheme AND issuer = NEW.issuer AND entity_type = NEW.entity_type
           AND value = NEW.value AND organization_scope = NEW.organization_scope
           AND status = 'active' AND id <> NEW.id
         ORDER BY id
    LOOP
        IF NEW.period_unknown OR ex.period_unknown THEN
            IF NEW.resolution_decision_ref IS NOT NULL THEN
                NEW.resolution_kind := 'editorial_overlap_allowed';
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'overlap_unknown_review_required';
        END IF;
        rel := proto.period_relation(NEW.valid_from, NEW.valid_to, NEW.valid_from_open, NEW.valid_to_open,
                                     ex.valid_from, ex.valid_to, ex.valid_from_open, ex.valid_to_open);
        IF rel = 'unknown' THEN
            IF NEW.resolution_decision_ref IS NOT NULL THEN
                NEW.resolution_kind := 'editorial_overlap_allowed';
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'overlap_unknown_review_required';
        ELSIF rel IN ('equal', 'overlap') THEN
            IF NEW.resolution_decision_ref IS NOT NULL THEN
                NEW.resolution_kind := 'editorial_overlap_allowed';
                RETURN NEW;
            END IF;
            IF ex.entity_ref <> NEW.entity_ref THEN
                RAISE EXCEPTION 'overlap_different_entity_conflict';
            END IF;
            RAISE EXCEPTION 'overlap_conflict';
        ELSE
            IF ex.entity_ref <> NEW.entity_ref THEN
                saw_reuse := true;
            END IF;
        END IF;
    END LOOP;
    IF NEW.resolution_kind IS NULL THEN
        IF saw_reuse THEN
            NEW.resolution_kind := 'reuse_after_period';
        ELSIF EXISTS (SELECT 1 FROM proto.external_identifier
                       WHERE scheme = NEW.scheme AND issuer = NEW.issuer AND entity_type = NEW.entity_type
                         AND value = NEW.value AND organization_scope = NEW.organization_scope) THEN
            NEW.resolution_kind := 'disjoint';
        ELSE
            NEW.resolution_kind := 'new_scope';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_external_identifier_overlap
BEFORE INSERT ON proto.external_identifier
FOR EACH ROW EXECUTE FUNCTION proto.check_external_identifier_overlap();

CREATE OR REPLACE FUNCTION proto.register_external_identifier(
    p_id text, p_scheme text, p_issuer text, p_entity_type text, p_value text,
    p_org_scope text, p_entity_ref text, p_valid_from date, p_valid_to date,
    p_from_open boolean, p_to_open boolean, p_period_unknown boolean,
    p_digest text, p_decision_ref text DEFAULT NULL
) RETURNS text AS $$
DECLARE
    existed text;
    outcome text;
BEGIN
    SELECT id INTO existed FROM proto.external_identifier WHERE id = p_id;
    IF existed IS NOT NULL THEN
        IF EXISTS (SELECT 1 FROM proto.external_identifier WHERE id = p_id AND content_digest = p_digest) THEN
            RETURN 'replay';
        END IF;
        RAISE EXCEPTION 'duplicate_identity_id_conflict';
    END IF;
    -- exact period/content duplicate for same scope returns replay
    SELECT id INTO existed FROM proto.external_identifier
     WHERE scheme = p_scheme AND issuer = p_issuer AND entity_type = p_entity_type
       AND value = p_value AND organization_scope = p_org_scope
       AND content_digest = p_digest AND status = 'active'
       AND valid_from IS NOT DISTINCT FROM p_valid_from
       AND valid_to IS NOT DISTINCT FROM p_valid_to
       AND valid_from_open = p_from_open AND valid_to_open = p_to_open
       AND period_unknown = p_period_unknown;
    IF existed IS NOT NULL THEN
        RETURN 'replay';
    END IF;
    INSERT INTO proto.external_identifier(
        id, scheme, issuer, entity_type, value, organization_scope, entity_ref,
        valid_from, valid_to, valid_from_open, valid_to_open, period_unknown,
        content_digest, status, resolution_kind, resolution_decision_ref
    ) VALUES (
        p_id, p_scheme, p_issuer, p_entity_type, p_value, p_org_scope, p_entity_ref,
        p_valid_from, p_valid_to, p_from_open, p_to_open, p_period_unknown,
        p_digest, 'active', NULL, p_decision_ref
    ) RETURNING resolution_kind INTO outcome;
    RETURN COALESCE(outcome, 'created');
END;
$$ LANGUAGE plpgsql;

-- 2. Bitemporal assertion with explicit unknown semantics (NULL != infinity without open flag).
CREATE TABLE proto.accepted_assertion (
    id text PRIMARY KEY,
    subject_ref text NOT NULL,
    predicate text NOT NULL,
    value_int integer,
    value_text text,
    value_status text NOT NULL CHECK (value_status IN ('known','unknown','not_stated','not_applicable','withheld')),
    valid_from date,
    valid_to date,
    valid_from_open boolean NOT NULL DEFAULT false,
    valid_to_open boolean NOT NULL DEFAULT false,
    period_unknown boolean NOT NULL DEFAULT false,
    recorded_at timestamptz NOT NULL,
    supersedes_ref text REFERENCES proto.accepted_assertion(id),
    retracted_at timestamptz,
    CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to),
    CHECK (NOT valid_from_open OR valid_from IS NULL),
    CHECK (NOT valid_to_open OR valid_to IS NULL),
    CHECK (NOT period_unknown OR (valid_from IS NULL AND valid_to IS NULL AND NOT valid_from_open AND NOT valid_to_open)),
    CHECK (value_status <> 'known' AND value_int IS NULL AND value_text IS NULL
           OR value_status = 'known' AND num_nonnulls(value_int, value_text) = 1)
);

-- Returns 'true' definite containment, 'false' definite exclusion, 'unknown' when period/boundary unknown.
CREATE OR REPLACE FUNCTION proto.assertion_covers(
    p_from date, p_to date, p_fo boolean, p_to_o boolean, p_period_unknown boolean, p_day date
) RETURNS text AS $$
BEGIN
    IF p_period_unknown THEN
        RETURN 'unknown';
    END IF;
    IF (p_from IS NULL AND NOT p_fo) OR (p_to IS NULL AND NOT p_to_o) THEN
        RETURN 'unknown';
    END IF;
    IF p_from IS NOT NULL AND p_to IS NOT NULL AND p_from = p_to THEN
        RETURN 'false';
    END IF;
    IF p_from IS NOT NULL AND p_day < p_from THEN
        RETURN 'false';
    END IF;
    IF p_to IS NOT NULL AND NOT (p_day < p_to) THEN
        RETURN 'false';
    END IF;
    RETURN 'true';
END;
$$ LANGUAGE plpgsql IMMUTABLE;

CREATE OR REPLACE FUNCTION proto.bitemporal_value(
    p_subject text, p_predicate text, p_valid_at date, p_known_at timestamptz
) RETURNS text AS $$
DECLARE
    rec record;
    cov text;
    vals text[] := ARRAY[]::text[];
    unknown_period boolean := false;
    known_unknown boolean := false;
BEGIN
    FOR rec IN
        SELECT * FROM proto.accepted_assertion a
         WHERE subject_ref = p_subject AND predicate = p_predicate
           AND recorded_at <= p_known_at
         ORDER BY recorded_at, id
    LOOP
        -- retracted at/before known_at is excluded even if status fields old
        IF rec.retracted_at IS NOT NULL AND rec.retracted_at <= p_known_at THEN
            CONTINUE;
        END IF;
        -- superseded by a newer accepted/active visible version
        IF EXISTS (
            SELECT 1 FROM proto.accepted_assertion n
             WHERE n.supersedes_ref = rec.id AND n.recorded_at <= p_known_at
               AND n.value_status = 'known'
               AND (n.retracted_at IS NULL OR n.retracted_at > p_known_at)
        ) THEN
            CONTINUE;
        END IF;
        IF rec.value_status <> 'known' THEN
            CONTINUE;
        END IF;
        cov := proto.assertion_covers(rec.valid_from, rec.valid_to, rec.valid_from_open,
                                      rec.valid_to_open, rec.period_unknown, p_valid_at);
        IF cov = 'true' THEN
            vals := array_append(vals, COALESCE(rec.value_text, rec.value_int::text));
        ELSIF cov = 'unknown' THEN
            unknown_period := true;
        END IF;
    END LOOP;
    IF EXISTS (SELECT 1 FROM proto.accepted_assertion a
                WHERE subject_ref = p_subject AND predicate = p_predicate
                  AND recorded_at <= p_known_at AND value_status = 'known'
                  AND (period_unknown OR valid_from IS NULL AND NOT valid_from_open
                       OR valid_to IS NULL AND NOT valid_to_open)
                  AND (retracted_at IS NULL OR retracted_at > p_known_at)) THEN
        known_unknown := true;
    END IF;
    IF array_length(vals, 1) IS NULL THEN
        IF unknown_period OR known_unknown THEN
            RETURN 'unknown:valid_period_unknown';
        END IF;
        RETURN 'unknown:no_known_valid_assertion';
    END IF;
    IF (SELECT count(DISTINCT v) FROM unnest(vals) v) > 1 THEN
        RETURN 'contradictory';
    END IF;
    RETURN 'known:' || vals[1];
END;
$$ LANGUAGE plpgsql;

-- Canonical version + accepted_fact receipt (no stored accepted_value column).
CREATE TABLE proto.canonical_version (
    canonical_target_ref text NOT NULL,
    canonical_version_ref text NOT NULL,
    predicate text NOT NULL,
    value_type text NOT NULL,
    value_json jsonb NOT NULL,
    schema_version text NOT NULL,
    canonicalization_version text NOT NULL,
    value_digest text NOT NULL CHECK (value_digest = encode(sha256(convert_to(value_json::text, 'UTF8')), 'hex')),
    PRIMARY KEY (canonical_target_ref, canonical_version_ref)
);

CREATE TABLE proto.accepted_fact_receipt (
    id text PRIMARY KEY,
    claim_refs text[] NOT NULL CHECK (cardinality(claim_refs) >= 1),
    subject_ref text NOT NULL,
    predicate text NOT NULL,
    scope_refs text[] NOT NULL CHECK (cardinality(scope_refs) >= 1),
    valid_period_start date,
    valid_period_end date,
    decision_ref text NOT NULL,
    release_ref text,
    status text NOT NULL CHECK (status IN ('accepted','retracted','superseded','stale')),
    canonical_target_ref text NOT NULL,
    canonical_version_ref text NOT NULL,
    value_type text NOT NULL,
    schema_version text NOT NULL,
    canonicalization_version text NOT NULL,
    value_digest text NOT NULL CHECK (length(value_digest) = 64),
    recorded_at timestamptz NOT NULL,
    FOREIGN KEY (canonical_target_ref, canonical_version_ref)
        REFERENCES proto.canonical_version(canonical_target_ref, canonical_version_ref),
    -- explicitly no accepted_value column: independent receipt value is forbidden by design
    CHECK (valid_period_start IS NULL OR valid_period_end IS NULL OR valid_period_start <= valid_period_end)
);

CREATE OR REPLACE FUNCTION proto.verify_accepted_fact_receipt() RETURNS trigger AS $$
DECLARE
    cv record;
BEGIN
    SELECT * INTO cv FROM proto.canonical_version
     WHERE canonical_target_ref = NEW.canonical_target_ref
       AND canonical_version_ref = NEW.canonical_version_ref;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'canonical_version_missing';
    END IF;
    IF cv.predicate <> NEW.predicate OR cv.value_type <> NEW.value_type
       OR cv.schema_version <> NEW.schema_version
       OR cv.canonicalization_version <> NEW.canonicalization_version
       OR cv.value_digest <> NEW.value_digest THEN
        RAISE EXCEPTION 'canonical_value_mismatch';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_verify_accepted_fact_receipt
BEFORE INSERT ON proto.accepted_fact_receipt
FOR EACH ROW EXECUTE FUNCTION proto.verify_accepted_fact_receipt();

CREATE VIEW proto.accepted_fact_derived_read AS
SELECT r.*, cv.value_json AS accepted_value_derived
  FROM proto.accepted_fact_receipt r
  JOIN proto.canonical_version cv
    ON cv.canonical_target_ref = r.canonical_target_ref
   AND cv.canonical_version_ref = r.canonical_version_ref;

-- 3. Conflicting claims kept separately (no automatic winner / no overwrite)
CREATE TABLE proto.claim (
    id text PRIMARY KEY,
    subject_ref text NOT NULL,
    predicate text NOT NULL,
    value_text text NOT NULL,
    claim_status text NOT NULL CHECK (claim_status IN ('candidate','accepted','rejected','conflicted','superseded')),
    observation_ref text NOT NULL
);
CREATE TABLE proto.contradiction (
    id text PRIMARY KEY,
    subject_ref text NOT NULL,
    predicate text NOT NULL,
    claim_refs text[] NOT NULL CHECK (cardinality(claim_refs) >= 2),
    status text NOT NULL CHECK (status IN ('open','resolved','dismissed')),
    decision_ref text,
    CHECK (status = 'open' OR decision_ref IS NOT NULL)
);

-- 4. Identity lineage, reversible merge/unmerge/split, serialized concurrency.
CREATE TABLE proto.identity_object (
    id text PRIMARY KEY,
    kind text NOT NULL,
    name text,
    merge_target text REFERENCES proto.identity_object(id),
    status text NOT NULL CHECK (status IN ('active','merged','split')),
    CHECK (merge_target IS NULL OR merge_target <> id),
    CHECK (status <> 'merged' OR merge_target IS NOT NULL),
    CHECK (status = 'merged' OR merge_target IS NULL)
);
CREATE TABLE proto.identity_change (
    id text PRIMARY KEY,
    change_kind text NOT NULL CHECK (change_kind IN ('merge','split','unmerge','rename','recode','transfer')),
    source_refs text[] NOT NULL CHECK (cardinality(source_refs) >= 1),
    target_refs text[] NOT NULL CHECK (cardinality(target_refs) >= 1),
    decision_ref text NOT NULL,
    effective_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('proposed','applied','reverted')),
    before_snapshot jsonb,
    after_snapshot jsonb,
    UNIQUE (decision_ref, change_kind, source_refs, target_refs)
);

CREATE OR REPLACE FUNCTION proto.prevent_identity_cycle() RETURNS trigger AS $$
DECLARE
    cur text;
    rel_kind text;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('identity_mutation', 0));
    IF NEW.merge_target IS NOT NULL THEN
        SELECT kind INTO rel_kind FROM proto.identity_object WHERE id = NEW.merge_target;
        IF NOT FOUND OR rel_kind <> NEW.kind THEN
            RAISE EXCEPTION 'merge_type_mismatch_or_missing_target';
        END IF;
        cur := NEW.merge_target;
        WHILE cur IS NOT NULL LOOP
            IF cur = NEW.id THEN
                RAISE EXCEPTION 'identity_cycle';
            END IF;
            SELECT merge_target INTO cur FROM proto.identity_object WHERE id = cur;
        END LOOP;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_identity_no_cycle
BEFORE UPDATE OF merge_target ON proto.identity_object
FOR EACH ROW EXECUTE FUNCTION proto.prevent_identity_cycle();

CREATE OR REPLACE FUNCTION proto.apply_identity_change(
    p_change_id text, p_kind text, p_sources text[], p_targets text[],
    p_decision text, p_effective_at timestamptz
) RETURNS text AS $$
DECLARE
    s text;
    t text;
    kind_s text;
    cur text;
    before_snap jsonb;
    after_snap jsonb;
    new_id text;
BEGIN
    -- one canonical serialization point for critical identity mutations; no check-then-act race
    PERFORM pg_advisory_xact_lock(hashtextextended('identity_mutation', 0));
    IF EXISTS (SELECT 1 FROM proto.identity_change WHERE id = p_change_id) THEN
        RETURN 'replay';
    END IF;
    IF p_kind = 'merge' THEN
        IF array_length(p_sources, 1) IS NULL OR array_length(p_targets, 1) <> 1 THEN
            RAISE EXCEPTION 'invalid_merge_cardinality';
        END IF;
        t := p_targets[1];
        IF t = ANY(p_sources) THEN
            RAISE EXCEPTION 'self_merge';
        END IF;
        SELECT kind INTO kind_s FROM proto.identity_object WHERE id = t FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'unknown_identity_ref';
        END IF;
        SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) INTO before_snap
          FROM proto.identity_object o WHERE o.id = ANY(p_sources) OR o.id = t;
        FOREACH s IN ARRAY p_sources LOOP
            IF s = t THEN
                RAISE EXCEPTION 'self_merge';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM proto.identity_object WHERE id = s FOR UPDATE) THEN
                RAISE EXCEPTION 'unknown_identity_ref';
            END IF;
            IF EXISTS (SELECT 1 FROM proto.identity_object WHERE id = s AND status = 'merged') THEN
                RAISE EXCEPTION 'already_merged';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM proto.identity_object WHERE id = s AND kind = kind_s AND status <> 'split') THEN
                RAISE EXCEPTION 'merge_type_mismatch_or_split';
            END IF;
            cur := t;
            WHILE cur IS NOT NULL LOOP
                IF cur = s THEN
                    RAISE EXCEPTION 'identity_cycle';
                END IF;
                SELECT merge_target INTO cur FROM proto.identity_object WHERE id = cur;
            END LOOP;
            UPDATE proto.identity_object SET merge_target = t, status = 'merged' WHERE id = s;
        END LOOP;
        SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) INTO after_snap
          FROM proto.identity_object o WHERE o.id = ANY(p_sources) OR o.id = t;
        INSERT INTO proto.identity_change(id, change_kind, source_refs, target_refs, decision_ref, effective_at, status, before_snapshot, after_snapshot)
        VALUES (p_change_id, 'merge', p_sources, p_targets, p_decision, p_effective_at, 'applied', before_snap, after_snap);
        RETURN 'applied';
    ELSIF p_kind = 'unmerge' THEN
        IF array_length(p_targets, 1) <> 1 THEN
            RAISE EXCEPTION 'invalid_unmerge_cardinality';
        END IF;
        t := p_targets[1];
        SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) INTO before_snap
          FROM proto.identity_object o WHERE o.id = ANY(p_sources) OR o.id = t;
        FOREACH s IN ARRAY p_sources LOOP
            IF NOT EXISTS (SELECT 1 FROM proto.identity_object WHERE id = s AND status = 'merged' AND merge_target = t FOR UPDATE) THEN
                RAISE EXCEPTION 'unmerge_without_merge';
            END IF;
            UPDATE proto.identity_object SET merge_target = NULL, status = 'active' WHERE id = s;
        END LOOP;
        SELECT jsonb_agg(to_jsonb(o) ORDER BY o.id) INTO after_snap
          FROM proto.identity_object o WHERE o.id = ANY(p_sources) OR o.id = t;
        INSERT INTO proto.identity_change(id, change_kind, source_refs, target_refs, decision_ref, effective_at, status, before_snapshot, after_snapshot)
        VALUES (p_change_id, 'unmerge', p_sources, p_targets, p_decision, p_effective_at, 'applied', before_snap, after_snap);
        RETURN 'applied';
    ELSIF p_kind = 'split' THEN
        IF array_length(p_sources, 1) <> 1 OR array_length(p_targets, 1) < 2 THEN
            RAISE EXCEPTION 'invalid_split_cardinality';
        END IF;
        s := p_sources[1];
        SELECT kind INTO kind_s FROM proto.identity_object WHERE id = s AND status = 'active' FOR UPDATE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'split_source_missing_or_not_active';
        END IF;
        FOREACH t IN ARRAY p_targets LOOP
            IF EXISTS (SELECT 1 FROM proto.identity_object WHERE id = t) THEN
                RAISE EXCEPTION 'split_target_already_exists';
            END IF;
            INSERT INTO proto.identity_object(id, kind, name, status) VALUES (t, kind_s, t, 'active');
        END LOOP;
        UPDATE proto.identity_object SET status = 'split' WHERE id = s;
        INSERT INTO proto.identity_change(id, change_kind, source_refs, target_refs, decision_ref, effective_at, status)
        VALUES (p_change_id, 'split', p_sources, p_targets, p_decision, p_effective_at, 'applied');
        RETURN 'applied';
    ELSE
        RAISE EXCEPTION 'unsupported_identity_change:%', p_kind;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- 5. Release immutable content + validation record + activation/publication state + transactional outbox.
CREATE TABLE proto.release (
    id text PRIMARY KEY,
    release_key text UNIQUE NOT NULL,
    scope_org_ref text NOT NULL,
    manifest_digest text NOT NULL CHECK (length(manifest_digest) = 64),
    source_bundle_digest text,
    supersedes_release_ref text REFERENCES proto.release(id),
    status text NOT NULL CHECK (status IN ('draft','validated','archived','retracted')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE proto.release_manifest_entry (
    release_id text NOT NULL REFERENCES proto.release(id),
    component_id text NOT NULL REFERENCES proto.component_registry(component_id),
    row_version_ref text NOT NULL,
    scope_org_ref text NOT NULL,
    content_digest text NOT NULL CHECK (length(content_digest) = 64),
    entry_schema_version text NOT NULL,
    required boolean NOT NULL DEFAULT false,
    references_refs text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (release_id, component_id, row_version_ref, scope_org_ref),
    FOREIGN KEY (component_id, row_version_ref, content_digest)
        REFERENCES proto.canonical_row(component_id, row_version_ref, content_digest)
);
CREATE TABLE proto.release_validation (
    id text PRIMARY KEY,
    release_id text NOT NULL REFERENCES proto.release(id),
    manifest_digest text NOT NULL CHECK (length(manifest_digest) = 64),
    validation_status text NOT NULL CHECK (validation_status IN ('passed','failed','revoked')),
    validator_version text NOT NULL,
    manifest_entry_count integer NOT NULL CHECK (manifest_entry_count >= 0),
    required_component_count integer NOT NULL CHECK (required_component_count >= 0),
    checks jsonb NOT NULL,
    errors text[] NOT NULL DEFAULT '{}',
    validated_at timestamptz NOT NULL,
    actor_ref text NOT NULL,
    decision_ref text NOT NULL,
    revoked_at timestamptz,
    supersedes_ref text REFERENCES proto.release_validation(id),
    CHECK (validation_status <> 'passed' OR (cardinality(errors) = 0 AND revoked_at IS NULL)),
    CHECK (validation_status <> 'revoked' OR revoked_at IS NOT NULL)
);
CREATE TABLE proto.release_activation (
    id text PRIMARY KEY,
    release_id text NOT NULL REFERENCES proto.release(id),
    validation_id text NOT NULL REFERENCES proto.release_validation(id),
    manifest_digest text NOT NULL CHECK (length(manifest_digest) = 64),
    channel text NOT NULL,
    scope text NOT NULL,
    status text NOT NULL CHECK (status IN ('active','completed','cancelled')),
    activated_at timestamptz NOT NULL,
    deactivated_at timestamptz,
    actor_ref text NOT NULL,
    reason text NOT NULL,
    CHECK (status <> 'completed' OR deactivated_at IS NOT NULL),
    CHECK (status <> 'active' OR deactivated_at IS NULL),
    CHECK (deactivated_at IS NULL OR deactivated_at >= activated_at)
);
CREATE UNIQUE INDEX one_active_activation_per_channel_scope
ON proto.release_activation (channel, scope) WHERE status = 'active';
CREATE SEQUENCE proto.activation_seq;

CREATE OR REPLACE FUNCTION proto.release_manifest_digest(p_release text) RETURNS text AS $$
DECLARE
    payload text;
BEGIN
    SELECT COALESCE(string_agg(
        component_id || '|' || row_version_ref || '|' || scope_org_ref || '|' ||
        content_digest || '|' || entry_schema_version || '|' || required::text || '|' ||
        COALESCE(array_to_string(ARRAY(SELECT unnest(references_refs) ORDER BY 1), ','), ''),
        E'\n' ORDER BY component_id, row_version_ref, scope_org_ref), '')
      INTO payload
      FROM proto.release_manifest_entry WHERE release_id = p_release;
    RETURN encode(sha256(convert_to(payload, 'UTF8')), 'hex');
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION proto.manifest_closure_errors(p_release text) RETURNS text[] AS $$
DECLARE
    errs text[] := ARRAY[]::text[];
    r record;
    ref text;
    ref_comp text;
    ref_row text;
    missing text;
    required_comp text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM proto.release_manifest_entry WHERE release_id = p_release) THEN
        errs := array_append(errs, 'manifest_incomplete:empty');
    END IF;
    FOR required_comp IN
        SELECT component_id FROM proto.component_registry WHERE required_in_release = true ORDER BY component_id
    LOOP
        IF NOT EXISTS (SELECT 1 FROM proto.release_manifest_entry
                        WHERE release_id = p_release AND component_id = required_comp) THEN
            errs := array_append(errs, 'manifest_incomplete:missing:' || required_comp);
        END IF;
    END LOOP;
    FOR r IN SELECT * FROM proto.release_manifest_entry WHERE release_id = p_release ORDER BY component_id, row_version_ref LOOP
        FOREACH ref IN ARRAY r.references_refs LOOP
            IF position(':' IN ref) = 0 THEN
                errs := array_append(errs, 'manifest_reference_not_closed:bad_format:' || ref);
                CONTINUE;
            END IF;
            ref_comp := split_part(ref, ':', 1);
            ref_row := substr(ref, position(':' IN ref) + 1);
            IF NOT EXISTS (SELECT 1 FROM proto.release_manifest_entry
                            WHERE release_id = p_release AND component_id = ref_comp AND row_version_ref = ref_row) THEN
                errs := array_append(errs, 'manifest_reference_not_closed:' || ref);
            END IF;
        END LOOP;
    END LOOP;
    RETURN errs;
END;
$$ LANGUAGE plpgsql STABLE;

CREATE OR REPLACE FUNCTION proto.release_guard() RETURNS trigger AS $$
DECLARE
    val_ok boolean;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'release_immutable_delete';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'draft' THEN
            RAISE EXCEPTION 'release_must_start_draft';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.id <> OLD.id OR NEW.release_key <> OLD.release_key
       OR NEW.scope_org_ref <> OLD.scope_org_ref OR NEW.created_at <> OLD.created_at
       OR NEW.source_bundle_digest IS DISTINCT FROM OLD.source_bundle_digest
       OR NEW.supersedes_release_ref IS DISTINCT FROM OLD.supersedes_release_ref THEN
        RAISE EXCEPTION 'release_immutable';
    END IF;
    IF OLD.status <> 'draft' AND NEW.manifest_digest <> OLD.manifest_digest THEN
        RAISE EXCEPTION 'release_immutable';
    END IF;
    IF NEW.status <> OLD.status THEN
        IF NOT (
            (OLD.status = 'draft' AND NEW.status = 'validated') OR
            (OLD.status = 'validated' AND NEW.status IN ('archived','retracted')) OR
            (OLD.status = 'archived' AND NEW.status = 'retracted')
        ) THEN
            RAISE EXCEPTION 'invalid_release_transition:%->%', OLD.status, NEW.status;
        END IF;
        IF OLD.status = 'draft' AND NEW.status = 'validated' THEN
            SELECT EXISTS (
                SELECT 1 FROM proto.release_validation v
                 WHERE v.release_id = NEW.id AND v.manifest_digest = NEW.manifest_digest
                   AND v.validation_status = 'passed' AND v.revoked_at IS NULL
            ) INTO val_ok;
            IF NOT val_ok THEN
                RAISE EXCEPTION 'validation_missing';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_release_guard
BEFORE INSERT OR UPDATE OR DELETE ON proto.release
FOR EACH ROW EXECUTE FUNCTION proto.release_guard();

CREATE OR REPLACE FUNCTION proto.manifest_guard() RETURNS trigger AS $$
DECLARE
    old_status text;
    new_status text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        SELECT status INTO old_status FROM proto.release WHERE id = OLD.release_id;
        IF old_status IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'manifest_immutable';
        END IF;
        RETURN OLD;
    END IF;
    IF TG_OP = 'INSERT' THEN
        SELECT status INTO new_status FROM proto.release WHERE id = NEW.release_id;
        IF new_status IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'manifest_immutable';
        END IF;
        RETURN NEW;
    END IF;
    -- UPDATE: check BOTH old and new release status; forbid cross-release move.
    SELECT status INTO old_status FROM proto.release WHERE id = OLD.release_id;
    SELECT status INTO new_status FROM proto.release WHERE id = NEW.release_id;
    IF old_status IS DISTINCT FROM 'draft' OR new_status IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION 'manifest_immutable';
    END IF;
    IF OLD.release_id <> NEW.release_id THEN
        RAISE EXCEPTION 'manifest_move_forbidden';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_manifest_guard
BEFORE INSERT OR UPDATE OR DELETE ON proto.release_manifest_entry
FOR EACH ROW EXECUTE FUNCTION proto.manifest_guard();

CREATE OR REPLACE FUNCTION proto.release_validation_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'release_validation_append_only';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_release_validation_immutable
BEFORE UPDATE OR DELETE ON proto.release_validation
FOR EACH ROW EXECUTE FUNCTION proto.release_validation_immutable();

CREATE OR REPLACE FUNCTION proto.validate_release(
    p_release text, p_actor text, p_decision text, p_validator_version text, p_now timestamptz
) RETURNS text AS $$
DECLARE
    rel record;
    errs text[] := ARRAY[]::text[];
    entries_count integer;
    req_count integer;
    computed_digest text;
    val_id text;
    check_list jsonb;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('pub_validate:' || p_release, 0));
    SELECT * INTO rel FROM proto.release WHERE id = p_release FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'release_missing';
    END IF;
    IF rel.status <> 'draft' THEN
        RAISE EXCEPTION 'release_not_draft';
    END IF;
    SELECT count(*) INTO entries_count FROM proto.release_manifest_entry WHERE release_id = p_release;
    SELECT count(*) INTO req_count FROM proto.component_registry WHERE required_in_release = true;
    errs := proto.manifest_closure_errors(p_release);
    computed_digest := proto.release_manifest_digest(p_release);
    IF computed_digest <> rel.manifest_digest THEN
        errs := array_append(errs, 'digest_mismatch');
    END IF;
    val_id := 'val-' || md5(p_release || ':' || rel.manifest_digest || ':' || p_now::text || ':' || p_actor);
    check_list := jsonb_build_array(
        jsonb_build_object('code','manifest_digest','status', CASE WHEN computed_digest = rel.manifest_digest THEN 'ok' ELSE 'failed' END),
        jsonb_build_object('code','required_components','status', CASE WHEN NOT EXISTS (SELECT 1 FROM unnest(errs) e WHERE e LIKE 'manifest_incomplete%') THEN 'ok' ELSE 'failed' END),
        jsonb_build_object('code','reference_closure','status', CASE WHEN NOT EXISTS (SELECT 1 FROM unnest(errs) e WHERE e LIKE 'manifest_reference_not_closed%') THEN 'ok' ELSE 'failed' END)
    );
    IF cardinality(errs) = 0 THEN
        INSERT INTO proto.release_validation(
            id, release_id, manifest_digest, validation_status, validator_version,
            manifest_entry_count, required_component_count, checks, errors,
            validated_at, actor_ref, decision_ref
        ) VALUES (
            val_id, p_release, rel.manifest_digest, 'passed', p_validator_version,
            entries_count, req_count, check_list, '{}', p_now, p_actor, p_decision
        );
        UPDATE proto.release SET status = 'validated' WHERE id = p_release;
        RETURN 'passed:' || val_id;
    ELSE
        INSERT INTO proto.release_validation(
            id, release_id, manifest_digest, validation_status, validator_version,
            manifest_entry_count, required_component_count, checks, errors,
            validated_at, actor_ref, decision_ref
        ) VALUES (
            val_id, p_release, rel.manifest_digest, 'failed', p_validator_version,
            entries_count, req_count, check_list, errs, p_now, p_actor, p_decision
        );
        RETURN 'failed:' || val_id;
    END IF;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION proto.activation_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'activation_delete_forbidden';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF NEW.id <> OLD.id OR NEW.release_id <> OLD.release_id OR NEW.validation_id <> OLD.validation_id
           OR NEW.manifest_digest <> OLD.manifest_digest OR NEW.channel <> OLD.channel
           OR NEW.scope <> OLD.scope OR NEW.actor_ref <> OLD.actor_ref OR NEW.reason <> OLD.reason
           OR NEW.activated_at <> OLD.activated_at THEN
            RAISE EXCEPTION 'activation_immutable';
        END IF;
        IF NOT (OLD.status = 'active' AND NEW.status IN ('completed','cancelled')) THEN
            RAISE EXCEPTION 'invalid_activation_transition:%->%', OLD.status, NEW.status;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_activation_guard
BEFORE UPDATE OR DELETE ON proto.release_activation
FOR EACH ROW EXECUTE FUNCTION proto.activation_guard();

CREATE OR REPLACE FUNCTION proto.activate_release(
    p_release text, p_channel text, p_scope text, p_actor text, p_reason text, p_now timestamptz
) RETURNS text AS $$
DECLARE
    rel record;
    val record;
    errs text[];
    computed_digest text;
    act_id text;
BEGIN
    -- exclusive transaction advisory lock serializes all activations for channel+scope
    PERFORM pg_advisory_xact_lock(hashtextextended('pub:' || p_channel || ':' || p_scope, 0));
    SELECT * INTO rel FROM proto.release WHERE id = p_release FOR UPDATE;
    IF NOT FOUND OR rel.status <> 'validated' THEN
        RAISE EXCEPTION 'release_not_validated';
    END IF;
    -- latest validation for exact manifest digest must be passed and not revoked
    SELECT * INTO val FROM proto.release_validation
     WHERE release_id = p_release AND manifest_digest = rel.manifest_digest
     ORDER BY validated_at DESC, id DESC LIMIT 1;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'validation_missing';
    END IF;
    IF val.validation_status <> 'passed' OR val.revoked_at IS NOT NULL THEN
        RAISE EXCEPTION 'validation_not_passed';
    END IF;
    errs := proto.manifest_closure_errors(p_release);
    IF cardinality(errs) > 0 THEN
        RAISE EXCEPTION 'manifest_incomplete:%', array_to_string(errs, ',');
    END IF;
    computed_digest := proto.release_manifest_digest(p_release);
    IF computed_digest <> rel.manifest_digest OR val.manifest_digest <> rel.manifest_digest THEN
        RAISE EXCEPTION 'digest_mismatch';
    END IF;
    IF EXISTS (SELECT 1 FROM proto.release_activation
                WHERE channel = p_channel AND scope = p_scope AND status = 'active'
                  AND release_id = p_release) THEN
        RAISE EXCEPTION 'already_active';
    END IF;
    UPDATE proto.release_activation
       SET status = 'completed', deactivated_at = p_now
     WHERE channel = p_channel AND scope = p_scope AND status = 'active';
    act_id := 'act-' || nextval('proto.activation_seq')::text;
    INSERT INTO proto.release_activation
        (id, release_id, validation_id, manifest_digest, channel, scope, status,
         activated_at, actor_ref, reason)
    VALUES (act_id, p_release, val.id, rel.manifest_digest, p_channel, p_scope, 'active',
            p_now, p_actor, p_reason);
    INSERT INTO proto.outbox(event_id, event_type, payload)
    VALUES ('pub:' || act_id, 'release_activated',
            jsonb_build_object('release_id', p_release, 'channel', p_channel,
                               'scope', p_scope, 'activation_id', act_id,
                               'validation_id', val.id, 'manifest_digest', rel.manifest_digest));
    RETURN act_id;
END;
$$ LANGUAGE plpgsql;

-- Transactional outbox: effect + processed_event in one transaction; processed without effect forbidden.
CREATE TABLE proto.outbox (
    seq bigserial PRIMARY KEY,
    event_id text UNIQUE NOT NULL,
    event_type text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE proto.outbox_effect (
    event_id text PRIMARY KEY REFERENCES proto.outbox(event_id),
    event_type text NOT NULL,
    payload jsonb NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE proto.processed_event (
    event_id text PRIMARY KEY REFERENCES proto.outbox_effect(event_id),
    effect_ref text NOT NULL,
    processed_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE FUNCTION proto.outbox_effect_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'outbox_effect_append_only';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_outbox_effect_immutable
BEFORE UPDATE OR DELETE ON proto.outbox_effect
FOR EACH ROW EXECUTE FUNCTION proto.outbox_effect_immutable();
CREATE TRIGGER trg_processed_event_immutable
BEFORE UPDATE OR DELETE ON proto.processed_event
FOR EACH ROW EXECUTE FUNCTION proto.outbox_effect_immutable();

CREATE OR REPLACE FUNCTION proto.apply_outbox_event(p_event_id text) RETURNS text AS $$
DECLARE
    ev record;
    inserted text;
BEGIN
    SELECT * INTO ev FROM proto.outbox WHERE event_id = p_event_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'outbox_event_missing';
    END IF;
    IF COALESCE((ev.payload->>'fail_effect')::boolean, false) THEN
        RAISE EXCEPTION 'outbox_effect_failed';
    END IF;
    IF EXISTS (SELECT 1 FROM proto.processed_event WHERE event_id = p_event_id) THEN
        IF NOT EXISTS (SELECT 1 FROM proto.outbox_effect WHERE event_id = p_event_id) THEN
            RAISE EXCEPTION 'outbox_effect_missing';
        END IF;
        RETURN 'duplicate';
    END IF;
    INSERT INTO proto.outbox_effect(event_id, event_type, payload)
    VALUES (p_event_id, ev.event_type, ev.payload)
    ON CONFLICT (event_id) DO NOTHING
    RETURNING event_id INTO inserted;
    IF inserted IS NULL THEN
        RETURN 'duplicate';
    END IF;
    INSERT INTO proto.processed_event(event_id, effect_ref)
    VALUES (p_event_id, p_event_id);
    RETURN 'applied';
END;
$$ LANGUAGE plpgsql;
-- Backward-compatible name used by earlier smoke attempts; now effect-coupled.
CREATE OR REPLACE FUNCTION proto.process_outbox_once(p_event_id text) RETURNS text AS $$
BEGIN
    RETURN proto.apply_outbox_event(p_event_id);
END;
$$ LANGUAGE plpgsql;

-- 6. Seat allocations / relations / queries / derived aggregate constraints + completeness proof v3.
CREATE TABLE proto.seat_allocation (
    id text PRIMARY KEY,
    seat_semantics text NOT NULL CHECK (seat_semantics IN
        ('pool_capacity','dedicated_allocation','quota_component','observed_enrollment','aggregate_total','unknown')),
    quantity_semantics text NOT NULL CHECK (quantity_semantics IN ('official_asserted','computed','aggregated','quota_component','total')),
    quantity integer CHECK (quantity IS NULL OR quantity >= 0),
    value_status text NOT NULL CHECK (value_status IN ('known','unknown','not_stated','not_applicable','withheld')),
    campaign_ref text NOT NULL,
    status text NOT NULL CHECK (status IN ('draft','accepted','disputed','cancelled','superseded')),
    valid_from date NOT NULL,
    valid_to date NOT NULL,
    CHECK (valid_from <= valid_to),
    CHECK ((value_status = 'known' AND quantity IS NOT NULL) OR (value_status <> 'known' AND quantity IS NULL))
);
CREATE TABLE proto.allocation_relation (
    id text PRIMARY KEY,
    allocation_a_ref text NOT NULL REFERENCES proto.seat_allocation(id),
    allocation_b_ref text NOT NULL REFERENCES proto.seat_allocation(id),
    overlap_kind text NOT NULL CHECK (overlap_kind IN ('disjoint','partial','subset','equal','unknown')),
    subset_direction text CHECK (subset_direction IN ('a_subset_b','b_subset_a')),
    status text NOT NULL CHECK (status IN ('accepted','disputed','retracted')),
    valid_from date NOT NULL,
    valid_to date NOT NULL,
    CHECK (allocation_a_ref <> allocation_b_ref),
    CHECK (valid_from <= valid_to),
    CHECK (overlap_kind <> 'subset' OR subset_direction IS NOT NULL),
    CHECK (overlap_kind = 'subset' OR subset_direction IS NULL)
);
CREATE TABLE proto.seat_query (
    id text PRIMARY KEY,
    query_kind text NOT NULL CHECK (query_kind IN
        ('pool_capacity','accessible_competition_capacity','dedicated_allocation',
         'sum_dedicated_allocations','aggregate_capacity','observed_enrollment','single_allocation')),
    target_ids text[] NOT NULL CHECK (cardinality(target_ids) >= 1),
    campaign_ref text NOT NULL,
    as_of date NOT NULL
);

CREATE TABLE proto.completeness_proof (
    id text PRIMARY KEY,
    proof_status text NOT NULL CHECK (proof_status IN
        ('complete','partial','unknown','contradictory','expired','superseded','not_applicable')),
    scope jsonb NOT NULL,
    source_ref text NOT NULL,
    document_edition_ref text NOT NULL,
    corpus_ref text NOT NULL,
    corpus_checksum text NOT NULL CHECK (length(corpus_checksum) = 64),
    method text NOT NULL,
    method_version text NOT NULL,
    exclusions jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(exclusions) = 'array'),
    review_ref text NOT NULL,
    reviewed_at timestamptz NOT NULL,
    decision_ref text NOT NULL,
    confirmed_at timestamptz NOT NULL,
    invalidation_policy text NOT NULL,
    valid_until timestamptz,
    invalidated_at timestamptz,
    superseded_by_ref text REFERENCES proto.completeness_proof(id),
    contradiction_refs text[] NOT NULL DEFAULT '{}',
    missing_targets text[] NOT NULL DEFAULT '{}',
    reason text,
    CHECK (confirmed_at >= reviewed_at),
    CHECK (jsonb_typeof(scope) = 'object' AND scope ? 'campaign_ref' AND scope ? 'target_refs' AND scope ? 'as_of'),
    CHECK (proof_status <> 'complete' OR (
        jsonb_array_length(COALESCE(scope->'target_refs','[]'::jsonb)) > 0
        AND superseded_by_ref IS NULL AND invalidated_at IS NULL
        AND (valid_until IS NULL OR valid_until > confirmed_at)
        AND coalesce(array_length(missing_targets, 1), 0) = 0
        AND cardinality(contradiction_refs) = 0
    )),
    CHECK (proof_status <> 'partial' OR coalesce(array_length(missing_targets, 1), 0) > 0),
    CHECK (proof_status <> 'unknown' OR reason IS NOT NULL),
    CHECK (proof_status <> 'contradictory' OR cardinality(contradiction_refs) > 0),
    CHECK (proof_status <> 'superseded' OR superseded_by_ref IS NOT NULL),
    CHECK (proof_status <> 'expired' OR invalidated_at IS NOT NULL OR valid_until IS NOT NULL),
    CHECK (proof_status <> 'not_applicable' OR reason IS NOT NULL)
);

CREATE TABLE proto.seat_aggregate_result (
    id text PRIMARY KEY,
    query_kind text NOT NULL CHECK (query_kind IN
        ('pool_capacity','accessible_competition_capacity','dedicated_allocation',
         'sum_dedicated_allocations','aggregate_capacity','observed_enrollment','single_allocation')),
    query_targets text[] NOT NULL DEFAULT '{}',
    aggregation_status text NOT NULL CHECK (aggregation_status IN
        ('exact','partial_lower_bound','indeterminate','conflict','unknown','not_applicable','invalid_context')),
    value integer,
    lower_bound integer,
    upper_bound integer,
    completeness text NOT NULL,
    union_completeness text,
    coverage_completeness text,
    missing_targets text[] NOT NULL DEFAULT '{}',
    campaign_ref text,
    as_of date,
    rule_version text NOT NULL CHECK (rule_version IN ('seat-aggregation-v2','seat-aggregation-v3')),
    completeness_proof_ref text REFERENCES proto.completeness_proof(id),
    completeness_proof_digest text CHECK (completeness_proof_digest IS NULL OR length(completeness_proof_digest) = 64),
    corpus_checksum text CHECK (corpus_checksum IS NULL OR length(corpus_checksum) = 64),
    computed_at timestamptz NOT NULL DEFAULT now(),
    CHECK (aggregation_status <> 'exact' OR (
        value IS NOT NULL AND value >= 0 AND completeness = 'complete'
        AND union_completeness = 'complete' AND coverage_completeness = 'complete'
        AND cardinality(missing_targets) = 0 AND campaign_ref IS NOT NULL AND as_of IS NOT NULL
    )),
    CHECK (aggregation_status = 'exact' OR value IS NULL),
    CHECK (aggregation_status <> 'partial_lower_bound' OR lower_bound IS NOT NULL),
    CHECK (rule_version <> 'seat-aggregation-v3' OR aggregation_status <> 'exact' OR (
        completeness_proof_ref IS NOT NULL AND completeness_proof_digest IS NOT NULL
        AND corpus_checksum IS NOT NULL
    ))
);
CREATE OR REPLACE FUNCTION proto.validate_seat_aggregate_v3() RETURNS trigger AS $$
DECLARE
    pr record;
BEGIN
    IF NEW.rule_version = 'seat-aggregation-v3' AND NEW.aggregation_status = 'exact' THEN
        SELECT * INTO pr FROM proto.completeness_proof WHERE id = NEW.completeness_proof_ref;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'completeness_proof_missing';
        END IF;
        IF pr.proof_status <> 'complete' THEN
            RAISE EXCEPTION 'exact_without_complete_proof:%', pr.proof_status;
        END IF;
        IF pr.scope->>'campaign_ref' <> NEW.campaign_ref THEN
            RAISE EXCEPTION 'completeness_proof_scope_mismatch:campaign';
        END IF;
        IF (pr.scope->>'as_of')::date <> NEW.as_of THEN
            RAISE EXCEPTION 'completeness_proof_scope_mismatch:as_of';
        END IF;
        IF COALESCE(array_length(NEW.query_targets, 1), 0) > 0
           AND NOT (NEW.query_targets <@ ARRAY(SELECT jsonb_array_elements_text(pr.scope->'target_refs'))) THEN
            RAISE EXCEPTION 'completeness_proof_scope_mismatch:targets';
        END IF;
        IF pr.corpus_checksum <> NEW.corpus_checksum THEN
            RAISE EXCEPTION 'completeness_proof_checksum_mismatch';
        END IF;
        IF pr.confirmed_at > NEW.computed_at THEN
            RAISE EXCEPTION 'completeness_proof_not_yet_confirmed';
        END IF;
        IF pr.invalidated_at IS NOT NULL AND pr.invalidated_at <= NEW.computed_at THEN
            RAISE EXCEPTION 'completeness_proof_expired';
        END IF;
        IF pr.valid_until IS NOT NULL AND NEW.computed_at >= pr.valid_until THEN
            RAISE EXCEPTION 'completeness_proof_expired';
        END IF;
        IF pr.superseded_by_ref IS NOT NULL THEN
            RAISE EXCEPTION 'completeness_proof_superseded';
        END IF;
        IF cardinality(pr.contradiction_refs) > 0 THEN
            RAISE EXCEPTION 'completeness_proof_contradictory';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_seat_aggregate_v3
BEFORE INSERT OR UPDATE ON proto.seat_aggregate_result
FOR EACH ROW EXECUTE FUNCTION proto.validate_seat_aggregate_v3();

-- 7. Typed extensions registry (no JSONB/EAV container; owner/cardinality/unit/version/archive/core conflict/duplicate).
CREATE TABLE proto.extension_definition (
    id text PRIMARY KEY,
    extension_key text NOT NULL,
    version text NOT NULL,
    extension_kind text NOT NULL CHECK (extension_kind IN
        ('entity_type','relation_type','property','reference_value','taxonomy','source_type','resource_type')),
    definition text NOT NULL,
    conceptual_type text,
    applies_to text NOT NULL,
    owner_scope text NOT NULL CHECK (owner_scope = 'global' OR owner_scope LIKE 'organization:%'),
    cardinality text NOT NULL CHECK (cardinality IN ('1','0..1','1..*','0..*')),
    unit text,
    unit_policy text CHECK (unit_policy IN ('fixed','from_allowed_set')),
    core_conflict boolean NOT NULL DEFAULT false CHECK (core_conflict = false),
    status text NOT NULL CHECK (status IN ('proposed','approved','rejected','archived')),
    approved_by_decision_ref text,
    archived_by_decision_ref text,
    superseded_by_ref text,
    canonical_payload_digest text NOT NULL CHECK (length(canonical_payload_digest) = 64),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (extension_key, version),
    CHECK (status <> 'approved' OR approved_by_decision_ref IS NOT NULL),
    CHECK (extension_kind <> 'property' OR conceptual_type IS NOT NULL),
    CHECK (conceptual_type NOT IN ('integer','quantity','decimal','money') OR (unit IS NOT NULL AND unit_policy IS NOT NULL)),
    CHECK (unit IS NULL OR unit_policy IS NOT NULL),
    CHECK (status <> 'archived' OR archived_by_decision_ref IS NOT NULL OR superseded_by_ref IS NOT NULL)
);

CREATE OR REPLACE FUNCTION proto.validate_extension_definition() RETURNS trigger AS $$
DECLARE
    comp text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'extension_delete_forbidden';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'proposed' THEN
            RAISE EXCEPTION 'extension_must_start_proposed';
        END IF;
    ELSE
        -- freeze content after approved/archived/rejected; only allowed status transitions
        IF NEW.extension_key <> OLD.extension_key OR NEW.version <> OLD.version
           OR NEW.extension_kind <> OLD.extension_kind OR NEW.definition <> OLD.definition
           OR NEW.conceptual_type IS DISTINCT FROM OLD.conceptual_type
           OR NEW.applies_to <> OLD.applies_to OR NEW.owner_scope <> OLD.owner_scope
           OR NEW.cardinality <> OLD.cardinality OR NEW.unit IS DISTINCT FROM OLD.unit
           OR NEW.unit_policy IS DISTINCT FROM OLD.unit_policy
           OR NEW.core_conflict <> OLD.core_conflict
           OR NEW.canonical_payload_digest <> OLD.canonical_payload_digest THEN
            RAISE EXCEPTION 'extension_immutable_version';
        END IF;
        IF NEW.status <> OLD.status THEN
            IF NOT ((OLD.status = 'proposed' AND NEW.status IN ('approved','rejected'))
                    OR (OLD.status = 'approved' AND NEW.status = 'archived')) THEN
                RAISE EXCEPTION 'invalid_extension_transition:%->%', OLD.status, NEW.status;
            END IF;
        END IF;
    END IF;
    FOREACH comp IN ARRAY (
        SELECT array_agg(trim(x)) FROM regexp_split_to_table(NEW.applies_to, '[|,;]') x
    ) LOOP
        IF comp = '' OR NOT EXISTS (SELECT 1 FROM proto.component_registry WHERE component_id = comp) THEN
            RAISE EXCEPTION 'invalid_applies_to:%', comp;
        END IF;
    END LOOP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_extension_definition
BEFORE INSERT OR UPDATE OR DELETE ON proto.extension_definition
FOR EACH ROW EXECUTE FUNCTION proto.validate_extension_definition();

CREATE TABLE proto.typed_extension_value (
    id text PRIMARY KEY,
    definition_id text NOT NULL REFERENCES proto.extension_definition(id),
    owner_component text NOT NULL,
    owner_row_ref text NOT NULL,
    decision_ref text NOT NULL,
    valid_from date NOT NULL,
    valid_to date,
    status text NOT NULL CHECK (status IN ('draft','accepted','superseded','retracted')),
    value_text text,
    value_integer integer,
    value_decimal numeric,
    value_boolean boolean,
    value_date date,
    value_ref text,
    value_money numeric,
    value_currency text,
    value_interval_start date,
    value_interval_end date,
    unit text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    supersedes_ref text REFERENCES proto.typed_extension_value(id),
    CHECK (valid_to IS NULL OR valid_from <= valid_to),
    CHECK (num_nonnulls(value_text, value_integer, value_decimal, value_boolean, value_date, value_ref, value_money, value_interval_start) = 1),
    CHECK (value_money IS NULL OR value_currency IS NOT NULL),
    CHECK (value_interval_start IS NULL OR value_interval_end IS NOT NULL OR value_interval_start IS NOT NULL)
);
CREATE OR REPLACE FUNCTION proto.validate_typed_extension() RETURNS trigger AS $$
DECLARE
    def record;
    col_type text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'typed_extension_value_delete_forbidden';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.id = OLD.id AND NEW.definition_id <> OLD.definition_id THEN
        RAISE EXCEPTION 'typed_extension_value_reference_immutable';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('extval:' || NEW.definition_id || ':' || NEW.owner_component || ':' || NEW.owner_row_ref, 0));
    SELECT * INTO def FROM proto.extension_definition WHERE id = NEW.definition_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'unapproved_definition';
    END IF;
    IF def.status = 'archived' THEN
        RAISE EXCEPTION 'archived_definition';
    END IF;
    IF def.status <> 'approved' THEN
        RAISE EXCEPTION 'unapproved_definition';
    END IF;
    IF NOT (NEW.owner_component = ANY(regexp_split_to_array(regexp_replace(def.applies_to, '\s', '', 'g'), '[|,;]'))) THEN
        RAISE EXCEPTION 'owner_component_mismatch:% not in %', NEW.owner_component, def.applies_to;
    END IF;
    col_type := CASE
        WHEN NEW.value_text IS NOT NULL THEN 'text'
        WHEN NEW.value_integer IS NOT NULL THEN 'integer'
        WHEN NEW.value_decimal IS NOT NULL THEN 'decimal'
        WHEN NEW.value_boolean IS NOT NULL THEN 'boolean'
        WHEN NEW.value_date IS NOT NULL THEN 'date'
        WHEN NEW.value_ref IS NOT NULL THEN 'reference'
        WHEN NEW.value_money IS NOT NULL THEN 'money'
        WHEN NEW.value_interval_start IS NOT NULL THEN 'date_interval'
        ELSE NULL END;
    IF def.conceptual_type IS NOT NULL AND NOT (
        col_type = def.conceptual_type OR
        (def.conceptual_type = 'quantity' AND col_type IN ('integer','decimal')) OR
        (def.conceptual_type = 'workload' AND col_type IN ('integer','decimal'))
    ) THEN
        RAISE EXCEPTION 'type_mismatch:%<>%', col_type, def.conceptual_type;
    END IF;
    IF def.conceptual_type IN ('integer','quantity','decimal','money') AND NEW.unit IS NULL THEN
        RAISE EXCEPTION 'missing_unit';
    END IF;
    IF def.unit IS NOT NULL AND NEW.unit IS DISTINCT FROM def.unit THEN
        RAISE EXCEPTION 'unit_mismatch';
    END IF;
    IF NEW.status = 'accepted' AND NEW.decision_ref IS NULL THEN
        RAISE EXCEPTION 'missing_decision';
    END IF;
    IF def.cardinality IN ('1','0..1') AND NEW.status IN ('accepted','draft') THEN
        IF EXISTS (
            SELECT 1 FROM proto.typed_extension_value v
             WHERE v.definition_id = NEW.definition_id
               AND v.owner_component = NEW.owner_component
               AND v.owner_row_ref = NEW.owner_row_ref
               AND v.status IN ('accepted','draft')
               AND v.id <> NEW.id
               AND (NEW.supersedes_ref IS NULL OR v.id <> NEW.supersedes_ref)
        ) THEN
            RAISE EXCEPTION 'cardinality_violation';
        END IF;
    END IF;
    IF EXISTS (
        SELECT 1 FROM proto.typed_extension_value v
         WHERE v.definition_id = NEW.definition_id AND v.owner_component = NEW.owner_component
           AND v.owner_row_ref = NEW.owner_row_ref AND v.status = NEW.status
           AND v.value_text IS NOT DISTINCT FROM NEW.value_text
           AND v.value_integer IS NOT DISTINCT FROM NEW.value_integer
           AND v.value_decimal IS NOT DISTINCT FROM NEW.value_decimal
           AND v.value_boolean IS NOT DISTINCT FROM NEW.value_boolean
           AND v.value_date IS NOT DISTINCT FROM NEW.value_date
           AND v.value_ref IS NOT DISTINCT FROM NEW.value_ref
           AND v.value_money IS NOT DISTINCT FROM NEW.value_money
           AND v.valid_from = NEW.valid_from AND v.valid_to IS NOT DISTINCT FROM NEW.valid_to
           AND v.id <> NEW.id
    ) THEN
        RAISE EXCEPTION 'duplicate_extension_value';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_typed_extension
BEFORE INSERT OR UPDATE ON proto.typed_extension_value
FOR EACH ROW EXECUTE FUNCTION proto.validate_typed_extension();

-- 8. Fail-closed RLS + valid_period + server identity + revocation epoch/emit gate.
CREATE ROLE proto_reader NOLOGIN;
CREATE TABLE proto.doc (
    id integer PRIMARY KEY,
    organization text NOT NULL CHECK (organization <> '' AND organization <> 'unknown'),
    module text NOT NULL CHECK (module <> '' AND module <> 'unknown'),
    object_ref text NOT NULL CHECK (object_ref <> '' AND object_ref <> 'unknown'),
    release text NOT NULL CHECK (release <> '' AND release <> 'unknown'),
    status text NOT NULL CHECK (status <> '' AND status <> 'unknown'),
    title text NOT NULL,
    revoked boolean NOT NULL DEFAULT false
);
CREATE TABLE proto.permission_grant (
    id text PRIMARY KEY,
    role_name text NOT NULL,
    actor_ref text,
    permission text NOT NULL,
    organization_scope jsonb NOT NULL,
    module_scope jsonb NOT NULL,
    object_scope jsonb NOT NULL,
    release_scope jsonb NOT NULL,
    data_status_scope jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('active','revoked','expired')),
    valid_from timestamptz NOT NULL,
    valid_to timestamptz NOT NULL,
    authorization_version bigint NOT NULL DEFAULT 1 CHECK (authorization_version > 0),
    decision_ref text NOT NULL,
    granted_by_ref text NOT NULL,
    revoked_at timestamptz,
    revoked_by_ref text,
    revoke_reason text,
    CHECK (valid_from < valid_to),
    CHECK (status <> 'revoked' OR (revoked_at IS NOT NULL AND revoked_by_ref IS NOT NULL AND revoke_reason IS NOT NULL)),
    CHECK (actor_ref IS NULL OR role_name IS NOT NULL)
);
CREATE TABLE proto.access_epoch (
    scope_key text PRIMARY KEY,
    epoch bigint NOT NULL CHECK (epoch > 0)
);
CREATE TABLE proto.access_audit (
    seq bigserial PRIMARY KEY,
    grant_id text NOT NULL,
    action text NOT NULL CHECK (action IN ('granted','revoked','emit_denied')),
    actor_ref text,
    reason text,
    at timestamptz NOT NULL,
    epoch bigint
);
CREATE OR REPLACE FUNCTION proto.access_scope_key(p_grant_id text) RETURNS text AS $$
    SELECT 'grant:' || p_grant_id;
$$ LANGUAGE sql IMMUTABLE;

CREATE OR REPLACE FUNCTION proto.scope_matches(grant_scope jsonb, request_scope jsonb) RETURNS boolean AS $$
DECLARE
    gk text;
    rk text;
BEGIN
    IF grant_scope IS NULL OR request_scope IS NULL
       OR jsonb_typeof(grant_scope) <> 'object' OR jsonb_typeof(request_scope) <> 'object' THEN
        RETURN false;
    END IF;
    gk := grant_scope->>'kind';
    rk := request_scope->>'kind';
    IF gk IS NULL OR rk IS NULL THEN
        RETURN false;
    END IF;
    IF rk IN ('unknown','omitted') OR gk IN ('unknown','omitted') THEN
        RETURN false;
    END IF;
    IF rk = 'not_applicable' THEN
        RETURN gk = 'not_applicable';
    END IF;
    IF rk = 'explicit' THEN
        IF request_scope->>'value' IS NULL OR request_scope->>'value' = '' THEN
            RETURN false;
        END IF;
        IF gk = 'explicit' THEN
            RETURN grant_scope->>'value' = request_scope->>'value';
        ELSIF gk = 'unrestricted' THEN
            RETURN true;
        ELSE
            RETURN false;
        END IF;
    END IF;
    IF rk = 'unrestricted' THEN
        RETURN gk = 'unrestricted';
    END IF;
    RETURN false;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

CREATE OR REPLACE FUNCTION proto.has_access(
    p_role text, p_permission text, p_org text, p_module text,
    p_object text, p_release text, p_status text, p_at timestamptz
) RETURNS boolean AS $$
    SELECT EXISTS (
        SELECT 1 FROM proto.permission_grant g
         WHERE g.role_name = p_role AND g.permission = p_permission
           AND g.status = 'active'
           AND g.valid_from <= p_at AND p_at < g.valid_to
           AND proto.scope_matches(g.organization_scope, jsonb_build_object('kind','explicit','value',p_org))
           AND proto.scope_matches(g.module_scope, jsonb_build_object('kind','explicit','value',p_module))
           AND proto.scope_matches(g.object_scope, jsonb_build_object('kind','explicit','value',p_object))
           AND proto.scope_matches(g.release_scope, jsonb_build_object('kind','explicit','value',p_release))
           AND proto.scope_matches(g.data_status_scope, jsonb_build_object('kind','explicit','value',p_status))
    );
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = proto, pg_temp;

ALTER TABLE proto.doc ENABLE ROW LEVEL SECURITY;
ALTER TABLE proto.doc FORCE ROW LEVEL SECURITY;
CREATE POLICY doc_access ON proto.doc FOR SELECT TO proto_reader
USING (
    NOT revoked AND status = 'published'
    AND proto.has_access(current_user, 'read', organization, module, object_ref, release, status, statement_timestamp())
);
GRANT USAGE ON SCHEMA proto TO proto_reader;
GRANT SELECT ON proto.doc TO proto_reader;

CREATE OR REPLACE FUNCTION proto.revoke_grant(
    p_grant_id text, p_actor text, p_reason text, p_decision text, p_now timestamptz
) RETURNS bigint AS $$
DECLARE
    g record;
    key text;
    new_epoch bigint;
BEGIN
    key := proto.access_scope_key(p_grant_id);
    -- exclusive epoch lock coordinates with shared emit gates
    PERFORM pg_advisory_xact_lock(hashtextextended(key, 0));
    SELECT * INTO g FROM proto.permission_grant WHERE id = p_grant_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'grant_missing';
    END IF;
    new_epoch := g.authorization_version + 1;
    UPDATE proto.permission_grant
       SET status = 'revoked', revoked_at = p_now, revoked_by_ref = p_actor,
           revoke_reason = p_reason, decision_ref = COALESCE(p_decision, decision_ref),
           authorization_version = new_epoch
     WHERE id = p_grant_id;
    INSERT INTO proto.access_epoch(scope_key, epoch) VALUES (key, new_epoch)
    ON CONFLICT (scope_key) DO UPDATE SET epoch = EXCLUDED.epoch;
    INSERT INTO proto.access_audit(grant_id, action, actor_ref, reason, at, epoch)
    VALUES (p_grant_id, 'revoked', p_actor, p_reason, p_now, new_epoch);
    RETURN new_epoch;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION proto.emit_gate(
    p_grant_id text, p_expected_epoch bigint, p_permission text,
    p_org text, p_module text, p_object text, p_release text, p_status text, p_at timestamptz
) RETURNS text AS $$
DECLARE
    g record;
    key text;
    cur_epoch bigint;
    iso text;
BEGIN
    iso := current_setting('transaction_isolation');
    IF iso IN ('repeatable read','serializable') THEN
        RAISE EXCEPTION 'stale_snapshot_emit_forbidden';
    END IF;
    key := proto.access_scope_key(p_grant_id);
    -- shared epoch lock: coordinates with exclusive revoke; fresh statement snapshot required
    PERFORM pg_advisory_xact_lock_shared(hashtextextended(key, 0));
    SELECT * INTO g FROM proto.permission_grant WHERE id = p_grant_id;
    IF NOT FOUND THEN
        RETURN 'denied:grant_missing';
    END IF;
    SELECT epoch INTO cur_epoch FROM proto.access_epoch WHERE scope_key = key;
    IF g.status <> 'active' THEN
        RETURN 'denied:revoked';
    END IF;
    IF cur_epoch IS NOT NULL AND cur_epoch <> p_expected_epoch THEN
        RETURN 'denied:stale_epoch';
    END IF;
    IF g.authorization_version <> p_expected_epoch THEN
        RETURN 'denied:stale_epoch';
    END IF;
    IF NOT proto.has_access(g.role_name, p_permission, p_org, p_module, p_object, p_release, p_status, p_at) THEN
        RETURN 'denied:access';
    END IF;
    RETURN 'allowed';
END;
$$ LANGUAGE plpgsql;

-- 9. Saved result server-side canonical digest + lifecycle
CREATE TABLE proto.saved_result (
    id text PRIMARY KEY,
    token_hash text UNIQUE NOT NULL,
    payload jsonb NOT NULL,
    payload_digest text NOT NULL,
    release_ref text NOT NULL REFERENCES proto.release(id),
    status text NOT NULL CHECK (status IN ('active','revoked','expired','deleted','invalid')),
    schema_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    CHECK (payload_digest = encode(sha256(convert_to(payload::text, 'UTF8')), 'hex')),
    CHECK (status <> 'revoked' OR revoked_at IS NOT NULL)
);

-- 10. Editorial optimistic concurrency
CREATE TABLE proto.editorial_proposal (
    id text PRIMARY KEY,
    version integer NOT NULL CHECK (version >= 0),
    status text NOT NULL CHECK (status IN ('draft','submitted','in_review','approved','rejected','published','withdrawn')),
    payload text NOT NULL
);

-- 11. Derived projection freshness / authorization version
CREATE TABLE proto.search_document (
    id text PRIMARY KEY,
    source_digest text NOT NULL,
    authorization_version text NOT NULL,
    status text NOT NULL CHECK (status IN ('fresh','stale','deleted','revoked')),
    content text NOT NULL
);

-- 12. Idempotency atomic model + long-operation state machine.
CREATE TABLE proto.idempotency_record (
    scope text NOT NULL,
    key text NOT NULL,
    payload_digest text NOT NULL,
    status text NOT NULL CHECK (status IN
        ('received','in_progress','completed','failed_retryable','failed_terminal','conflict')),
    result_ref text,
    result_payload jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, key)
);
CREATE TABLE proto.local_effect (
    scope text NOT NULL,
    key text NOT NULL,
    effect_ref text NOT NULL CHECK (effect_ref <> ''),
    payload jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, key),
    FOREIGN KEY (scope, key) REFERENCES proto.idempotency_record(scope, key) ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION proto.apply_local_command(
    p_scope text, p_key text, p_digest text, p_effect_ref text, p_payload jsonb DEFAULT '{}'::jsonb
) RETURNS text AS $$
DECLARE
    v_scope text;
    existing record;
BEGIN
    -- sampler: notice the lexical identifier in the documentation; we avoid SELECT-then-INSERT race
    -- by insert-on-conflict waiting on the unique key. Effect + row commit in one transaction.
    INSERT INTO proto.idempotency_record(scope, key, payload_digest, status, result_ref, result_payload)
    VALUES (p_scope, p_key, p_digest, 'completed', p_effect_ref, p_payload)
    ON CONFLICT (scope, key) DO NOTHING
    RETURNING scope INTO v_scope;
    IF v_scope IS NOT NULL THEN
        INSERT INTO proto.local_effect(scope, key, effect_ref, payload)
        VALUES (p_scope, p_key, p_effect_ref, p_payload);
        RETURN 'new';
    END IF;
    -- competing transaction has committed (if it rolled back our insert would succeed instead)
    SELECT * INTO existing FROM proto.idempotency_record WHERE scope = p_scope AND key = p_key;
    IF existing.payload_digest = p_digest THEN
        RETURN 'replay';
    END IF;
    RAISE EXCEPTION 'idempotency_conflict';
END;
$$ LANGUAGE plpgsql;

-- Compatibility wrapper for the older harness name; now atomic insert-on-conflict with effect row.
CREATE OR REPLACE FUNCTION proto.idempotency_apply(p_scope text, p_key text, p_digest text)
RETURNS text AS $$
DECLARE
    v_scope text;
    existing record;
    eff text := 'idem:' || p_scope || ':' || p_key;
BEGIN
    INSERT INTO proto.idempotency_record(scope, key, payload_digest, status, result_ref, result_payload)
    VALUES (p_scope, p_key, p_digest, 'completed', eff, '{}'::jsonb)
    ON CONFLICT (scope, key) DO NOTHING
    RETURNING scope INTO v_scope;
    IF v_scope IS NOT NULL THEN
        INSERT INTO proto.local_effect(scope, key, effect_ref) VALUES (p_scope, p_key, eff);
        RETURN 'new';
    END IF;
    SELECT * INTO existing FROM proto.idempotency_record WHERE scope = p_scope AND key = p_key;
    IF existing.payload_digest = p_digest THEN
        RETURN 'replay';
    END IF;
    RETURN 'conflict';
END;
$$ LANGUAGE plpgsql;

CREATE TABLE proto.long_idempotency_command (
    scope text NOT NULL,
    key text NOT NULL,
    payload_digest text NOT NULL,
    status text NOT NULL CHECK (status IN
        ('received','in_progress','completed','failed_retryable','failed_terminal','conflict')),
    result_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, key)
);

CREATE OR REPLACE FUNCTION proto.long_idempotency_guard() RETURNS trigger AS $$
BEGIN
    IF NEW.scope <> OLD.scope OR NEW.key <> OLD.key OR NEW.payload_digest <> OLD.payload_digest THEN
        RAISE EXCEPTION 'idempotency_key_immutable';
    END IF;
    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;
    IF OLD.status = 'received' AND NEW.status IN ('in_progress','conflict') THEN
        RETURN NEW;
    ELSIF OLD.status = 'in_progress' AND NEW.status IN ('completed','failed_retryable','failed_terminal','conflict') THEN
        RETURN NEW;
    ELSIF OLD.status = 'failed_retryable' AND NEW.status IN ('in_progress','failed_terminal') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'invalid_idempotency_transition:%->%', OLD.status, NEW.status;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_long_idempotency_guard
BEFORE UPDATE ON proto.long_idempotency_command
FOR EACH ROW EXECUTE FUNCTION proto.long_idempotency_guard();

CREATE OR REPLACE FUNCTION proto.long_idempotency_start(
    p_scope text, p_key text, p_digest text
) RETURNS text AS $$
DECLARE
    existing record;
BEGIN
    INSERT INTO proto.long_idempotency_command(scope, key, payload_digest, status)
    VALUES (p_scope, p_key, p_digest, 'received')
    ON CONFLICT (scope, key) DO NOTHING;
    SELECT * INTO existing FROM proto.long_idempotency_command WHERE scope = p_scope AND key = p_key FOR UPDATE;
    IF existing.payload_digest <> p_digest THEN
        RETURN 'conflict';
    END IF;
    IF existing.status = 'failed_retryable' THEN
        UPDATE proto.long_idempotency_command SET status = 'in_progress', updated_at = now()
         WHERE scope = p_scope AND key = p_key;
        RETURN 'in_progress';
    END IF;
    IF existing.status = 'received' THEN
        UPDATE proto.long_idempotency_command SET status = 'in_progress', updated_at = now()
         WHERE scope = p_scope AND key = p_key;
        RETURN 'in_progress';
    END IF;
    RETURN existing.status;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION proto.long_idempotency_event(
    p_scope text, p_key text, p_event text, p_result_ref text DEFAULT NULL
) RETURNS text AS $$
DECLARE
    cur record;
BEGIN
    SELECT * INTO cur FROM proto.long_idempotency_command
     WHERE scope = p_scope AND key = p_key FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'idempotency_unknown';
    END IF;
    IF p_event = 'complete' THEN
        IF cur.status <> 'in_progress' THEN RAISE EXCEPTION 'invalid_idempotency_transition:%+complete', cur.status; END IF;
        UPDATE proto.long_idempotency_command SET status='completed', result_ref=p_result_ref, updated_at=now() WHERE scope=p_scope AND key=p_key;
        RETURN 'completed';
    ELSIF p_event = 'retryable_fail' THEN
        IF cur.status <> 'in_progress' THEN RAISE EXCEPTION 'invalid_idempotency_transition:%+retryable_fail', cur.status; END IF;
        UPDATE proto.long_idempotency_command SET status='failed_retryable', updated_at=now() WHERE scope=p_scope AND key=p_key;
        RETURN 'failed_retryable';
    ELSIF p_event = 'terminal_fail' THEN
        IF cur.status NOT IN ('in_progress','failed_retryable') THEN RAISE EXCEPTION 'invalid_idempotency_transition:%+terminal_fail', cur.status; END IF;
        UPDATE proto.long_idempotency_command SET status='failed_terminal', updated_at=now() WHERE scope=p_scope AND key=p_key;
        RETURN 'failed_terminal';
    ELSIF p_event = 'conflict' THEN
        IF cur.status NOT IN ('received','in_progress') THEN RAISE EXCEPTION 'invalid_idempotency_transition:%+conflict', cur.status; END IF;
        UPDATE proto.long_idempotency_command SET status='conflict', updated_at=now() WHERE scope=p_scope AND key=p_key;
        RETURN 'conflict';
    ELSIF p_event = 'start' THEN
        IF cur.status NOT IN ('received','failed_retryable') THEN RAISE EXCEPTION 'invalid_idempotency_transition:%+start', cur.status; END IF;
        UPDATE proto.long_idempotency_command SET status='in_progress', updated_at=now() WHERE scope=p_scope AND key=p_key;
        RETURN 'in_progress';
    ELSE
        RAISE EXCEPTION 'unsupported_idempotency_event:%', p_event;
    END IF;
END;
$$ LANGUAGE plpgsql;
