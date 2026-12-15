-- Stage 03 isolated logical-mechanism prototype.
-- PROTOTYPE ONLY: NOT the final Andromeda DB 2.0 physical schema and NOT a migration.
-- Runs on local isolated PostgreSQL 17 (product target is PostgreSQL 16.12; see README/docs).

CREATE SCHEMA proto;

-- 1. Composite scoped key for external identifiers
CREATE TABLE proto.external_identifier (
    scheme text NOT NULL,
    issuer text NOT NULL,
    entity_type text NOT NULL,
    value text NOT NULL,
    org_scope text NOT NULL,
    valid_from date NOT NULL,
    valid_to date,
    PRIMARY KEY (scheme, issuer, entity_type, value, org_scope, valid_from),
    CHECK (valid_to IS NULL OR valid_from <= valid_to)
);

-- 2. Bitemporal assertion with explicit status/unknown semantics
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
    recorded_at timestamptz NOT NULL,
    supersedes_ref text REFERENCES proto.accepted_assertion(id),
    retracted_at timestamptz,
    CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from <= valid_to),
    CHECK (NOT valid_from_open OR valid_from IS NULL),
    CHECK (NOT valid_to_open OR valid_to IS NULL),
    CHECK (value_status <> 'known' AND value_int IS NULL AND value_text IS NULL
           OR value_status = 'known' AND num_nonnulls(value_int, value_text) = 1)
);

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

-- 4. Identity lineage and reversible merge/unmerge
CREATE TABLE proto.identity_object (
    id text PRIMARY KEY,
    kind text NOT NULL,
    merge_target text REFERENCES proto.identity_object(id),
    status text NOT NULL CHECK (status IN ('active','merged','split')),
    CHECK (merge_target IS NULL OR merge_target <> id)
);
CREATE TABLE proto.identity_change (
    id text PRIMARY KEY,
    change_kind text NOT NULL CHECK (change_kind IN ('merge','split','unmerge','rename','recode','transfer')),
    source_refs text[] NOT NULL CHECK (cardinality(source_refs) >= 1),
    target_refs text[] NOT NULL CHECK (cardinality(target_refs) >= 1),
    decision_ref text NOT NULL,
    effective_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('proposed','applied','reverted'))
);
CREATE OR REPLACE FUNCTION proto.prevent_identity_cycle() RETURNS trigger AS $$
DECLARE cur text;
BEGIN
    cur := NEW.merge_target;
    WHILE cur IS NOT NULL LOOP
        IF cur = NEW.id THEN
            RAISE EXCEPTION 'identity_cycle';
        END IF;
        SELECT merge_target INTO cur FROM proto.identity_object WHERE id = cur;
    END LOOP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_identity_no_cycle
BEFORE UPDATE OF merge_target ON proto.identity_object
FOR EACH ROW EXECUTE FUNCTION proto.prevent_identity_cycle();

-- 5. Local immutable release + manifest + atomic activation + transactional outbox
CREATE TABLE proto.release (
    id text PRIMARY KEY,
    release_key text UNIQUE NOT NULL,
    manifest_digest text NOT NULL,
    status text NOT NULL CHECK (status IN ('draft','validated','active','archived','retracted')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE proto.release_manifest_entry (
    release_id text NOT NULL REFERENCES proto.release(id),
    component_id text NOT NULL,
    row_ref text NOT NULL,
    content_digest text NOT NULL,
    PRIMARY KEY (release_id, component_id, row_ref)
);
CREATE OR REPLACE FUNCTION proto.freeze_validated_release() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'release_immutable_delete';
    END IF;
    IF OLD.status IN ('validated','active','archived','retracted')
       AND (NEW.release_key <> OLD.release_key OR NEW.manifest_digest <> OLD.manifest_digest) THEN
        RAISE EXCEPTION 'release_immutable';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_freeze_release
BEFORE UPDATE OR DELETE ON proto.release
FOR EACH ROW EXECUTE FUNCTION proto.freeze_validated_release();
CREATE OR REPLACE FUNCTION proto.freeze_manifest() RETURNS trigger AS $$
DECLARE rel_status text;
BEGIN
    SELECT status INTO rel_status FROM proto.release WHERE id = COALESCE(NEW.release_id, OLD.release_id);
    IF rel_status IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION 'manifest_immutable';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_freeze_manifest
BEFORE INSERT OR UPDATE OR DELETE ON proto.release_manifest_entry
FOR EACH ROW EXECUTE FUNCTION proto.freeze_manifest();
CREATE TABLE proto.release_activation (
    id text PRIMARY KEY,
    release_id text NOT NULL REFERENCES proto.release(id),
    channel text NOT NULL,
    scope text NOT NULL,
    status text NOT NULL CHECK (status IN ('active','completed','cancelled')),
    activated_at timestamptz NOT NULL,
    deactivated_at timestamptz,
    actor_ref text NOT NULL,
    reason text NOT NULL
);
CREATE UNIQUE INDEX one_active_activation_per_channel_scope
ON proto.release_activation (channel, scope) WHERE status = 'active';
CREATE TABLE proto.outbox (
    seq bigserial PRIMARY KEY,
    event_id text UNIQUE NOT NULL,
    event_type text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE proto.processed_event (
    event_id text PRIMARY KEY,
    processed_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE FUNCTION proto.activate_release(
    p_release text, p_channel text, p_scope text, p_actor text, p_reason text, p_now timestamptz
) RETURNS text AS $$
DECLARE act_id text;
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM proto.release
        WHERE id = p_release AND status = 'validated' AND manifest_digest IS NOT NULL
    ) THEN
        RAISE EXCEPTION 'release_not_validated';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM proto.release_manifest_entry WHERE release_id = p_release) THEN
        RAISE EXCEPTION 'manifest_incomplete';
    END IF;
    UPDATE proto.release_activation
       SET status = 'completed', deactivated_at = p_now
     WHERE channel = p_channel AND scope = p_scope AND status = 'active';
    act_id := 'act-' || md5(p_channel || ':' || p_scope || ':' || p_now::text || ':' || p_release);
    INSERT INTO proto.release_activation
        (id, release_id, channel, scope, status, activated_at, actor_ref, reason)
    VALUES (act_id, p_release, p_channel, p_scope, 'active', p_now, p_actor, p_reason);
    INSERT INTO proto.outbox(event_id, event_type, payload)
    VALUES ('pub:' || act_id, 'release_activated',
            jsonb_build_object('release_id', p_release, 'channel', p_channel, 'scope', p_scope, 'activation_id', act_id));
    RETURN act_id;
END;
$$ LANGUAGE plpgsql;
CREATE OR REPLACE FUNCTION proto.process_outbox_once(p_event_id text) RETURNS text AS $$
BEGIN
    INSERT INTO proto.processed_event(event_id) VALUES (p_event_id)
    ON CONFLICT (event_id) DO NOTHING;
    IF FOUND THEN
        RETURN 'applied';
    ELSE
        RETURN 'duplicate';
    END IF;
END;
$$ LANGUAGE plpgsql;

-- 6. Seat allocations / relations / queries / derived aggregate constraints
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
CREATE TABLE proto.seat_aggregate_result (
    id text PRIMARY KEY,
    query_kind text NOT NULL CHECK (query_kind IN
        ('pool_capacity','accessible_competition_capacity','dedicated_allocation',
         'sum_dedicated_allocations','aggregate_capacity','observed_enrollment','single_allocation')),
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
    rule_version text NOT NULL CHECK (rule_version = 'seat-aggregation-v2'),
    CHECK (aggregation_status <> 'exact' OR (
        value IS NOT NULL AND value >= 0 AND completeness = 'complete'
        AND union_completeness = 'complete' AND coverage_completeness = 'complete'
        AND cardinality(missing_targets) = 0 AND campaign_ref IS NOT NULL AND as_of IS NOT NULL
    )),
    CHECK (aggregation_status = 'exact' OR value IS NULL),
    CHECK (aggregation_status <> 'partial_lower_bound' OR lower_bound IS NOT NULL)
);

-- 7. Typed extensions registry (no JSONB/EAV container)
CREATE TABLE proto.extension_definition (
    id text PRIMARY KEY,
    extension_key text NOT NULL,
    version text NOT NULL,
    extension_kind text NOT NULL CHECK (extension_kind IN
        ('entity_type','relation_type','property','reference_value','taxonomy','source_type','resource_type')),
    definition text NOT NULL,
    conceptual_type text,
    applies_to text NOT NULL,
    status text NOT NULL CHECK (status IN ('proposed','approved','rejected','archived')),
    approved_by_decision_ref text,
    UNIQUE (extension_key, version),
    CHECK (status <> 'approved' OR approved_by_decision_ref IS NOT NULL),
    CHECK (extension_kind <> 'property' OR conceptual_type IS NOT NULL)
);
CREATE TABLE proto.typed_extension_value (
    id text PRIMARY KEY,
    definition_id text NOT NULL REFERENCES proto.extension_definition(id),
    owner_ref text NOT NULL,
    value_text text,
    value_integer integer,
    value_decimal numeric,
    value_boolean boolean,
    value_date date,
    value_ref text,
    unit text,
    valid_from date,
    valid_to date,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(value_text, value_integer, value_decimal, value_boolean, value_date, value_ref) = 1)
);
CREATE OR REPLACE FUNCTION proto.validate_typed_extension() RETURNS trigger AS $$
DECLARE def_status text;
DECLARE def_type text;
DECLARE col_type text;
BEGIN
    SELECT status, conceptual_type INTO def_status, def_type
      FROM proto.extension_definition WHERE id = NEW.definition_id;
    IF def_status IS DISTINCT FROM 'approved' THEN
        RAISE EXCEPTION 'unapproved_definition';
    END IF;
    col_type := CASE
        WHEN NEW.value_text IS NOT NULL THEN 'text'
        WHEN NEW.value_integer IS NOT NULL THEN 'integer'
        WHEN NEW.value_decimal IS NOT NULL THEN 'decimal'
        WHEN NEW.value_boolean IS NOT NULL THEN 'boolean'
        WHEN NEW.value_date IS NOT NULL THEN 'date'
        WHEN NEW.value_ref IS NOT NULL THEN 'reference'
        ELSE NULL END;
    IF def_type IS NOT NULL AND col_type <> def_type THEN
        RAISE EXCEPTION 'type_mismatch:%<>%', col_type, def_type;
    END IF;
    IF def_type IN ('integer','decimal') AND NEW.unit IS NULL THEN
        RAISE EXCEPTION 'missing_unit';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_validate_typed_extension
BEFORE INSERT OR UPDATE ON proto.typed_extension_value
FOR EACH ROW EXECUTE FUNCTION proto.validate_typed_extension();

-- 8. RLS / revocation prototype
CREATE ROLE proto_reader NOLOGIN;
CREATE TABLE proto.doc (
    id integer PRIMARY KEY,
    organization text NOT NULL,
    release text NOT NULL,
    title text NOT NULL,
    revoked boolean NOT NULL DEFAULT false
);
CREATE TABLE proto.permission_grant (
    role_name text NOT NULL,
    organization text NOT NULL,
    release text NOT NULL,
    status text NOT NULL CHECK (status IN ('active','revoked','expired')),
    PRIMARY KEY (role_name, organization, release)
);
CREATE OR REPLACE FUNCTION proto.has_access(p_role text, p_org text, p_release text)
RETURNS boolean AS $$
    SELECT EXISTS (
        SELECT 1 FROM proto.permission_grant
        WHERE role_name = p_role AND organization = p_org
          AND release = p_release AND status = 'active'
    );
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = proto, pg_temp;
ALTER TABLE proto.doc ENABLE ROW LEVEL SECURITY;
ALTER TABLE proto.doc FORCE ROW LEVEL SECURITY;
CREATE POLICY doc_access ON proto.doc FOR SELECT TO proto_reader
USING (NOT revoked AND proto.has_access(current_user, organization, release));
GRANT USAGE ON SCHEMA proto TO proto_reader;
GRANT SELECT ON proto.doc TO proto_reader;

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

-- 12. Idempotency key + canonical payload digest
CREATE TABLE proto.idempotency_command (
    scope text NOT NULL,
    key text NOT NULL,
    payload_digest text NOT NULL,
    outcome text NOT NULL,
    PRIMARY KEY (scope, key)
);
CREATE OR REPLACE FUNCTION proto.idempotency_apply(p_scope text, p_key text, p_digest text)
RETURNS text AS $$
DECLARE existing_digest text;
BEGIN
    SELECT payload_digest INTO existing_digest
      FROM proto.idempotency_command
     WHERE scope = p_scope AND key = p_key
     FOR UPDATE;
    IF NOT FOUND THEN
        INSERT INTO proto.idempotency_command(scope, key, payload_digest, outcome)
        VALUES (p_scope, p_key, p_digest, 'stored');
        RETURN 'new';
    ELSIF existing_digest = p_digest THEN
        RETURN 'replay';
    ELSE
        RETURN 'conflict';
    END IF;
END;
$$ LANGUAGE plpgsql;
