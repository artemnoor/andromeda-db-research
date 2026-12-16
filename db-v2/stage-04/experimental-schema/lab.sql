-- Stage 04 experimental additions. The pinned prototype is the comparison baseline.
BEGIN;
CREATE SCHEMA lab;
CREATE ROLE stage04_reader NOLOGIN;
CREATE TYPE lab.admission_scope AS (
    campaign text, targets text[], effective_period daterange, organization text,
    stage text, education_level text, study_form text, funding text,
    quota text, entry_basis text, corpus_version text, allocation_version text
);
CREATE FUNCTION lab.valid_scope(s lab.admission_scope) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT coalesce(
        array_position(ARRAY[(s).campaign,(s).organization,(s).stage,(s).education_level,
            (s).study_form,(s).funding,(s).quota,(s).entry_basis,(s).corpus_version,
            (s).allocation_version], NULL) IS NULL
        AND NOT EXISTS (SELECT 1 FROM unnest(ARRAY[(s).campaign,(s).organization,(s).stage,
            (s).education_level,(s).study_form,(s).funding,(s).quota,(s).entry_basis,
            (s).corpus_version,(s).allocation_version] || (s).targets) AS x
            WHERE x IS NULL OR btrim(x) IN ('','unknown'))
        AND (s).targets = ARRAY(SELECT DISTINCT x COLLATE "C" FROM unnest((s).targets) AS x ORDER BY 1)
        AND cardinality((s).targets) > 0
        AND NOT isempty((s).effective_period)
        AND NOT lower_inf((s).effective_period) AND NOT upper_inf((s).effective_period), false)
$$;

CREATE FUNCTION lab.reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable evidence';
END
$$;
CREATE FUNCTION lab.seal_digest(fields text[]) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT encode(sha256(convert_to(string_agg(octet_length(convert_to(item,'UTF8'))::text
               || ':' || item, '' ORDER BY pos), 'UTF8')), 'hex')
    FROM unnest(fields) WITH ORDINALITY AS f(item,pos)
$$;
CREATE TABLE lab.seat_snapshot (
    id text PRIMARY KEY, scope lab.admission_scope NOT NULL CHECK (lab.valid_scope(scope)),
    sealed boolean NOT NULL DEFAULT false,
    membership_digest text,
    CHECK (sealed = (membership_digest IS NOT NULL))
);
CREATE TABLE lab.seat_membership (
    snapshot text REFERENCES lab.seat_snapshot NOT NULL,
    target text NOT NULL, seat text NOT NULL, PRIMARY KEY(snapshot,target,seat)
);
CREATE FUNCTION lab.check_membership() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE snapshot lab.seat_snapshot;
BEGIN
    SELECT * INTO STRICT snapshot FROM lab.seat_snapshot WHERE id=NEW.snapshot FOR UPDATE;
    IF snapshot.sealed OR NOT NEW.target = ANY((snapshot.scope).targets) THEN
        RAISE EXCEPTION 'membership out of scope or sealed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER membership_insert BEFORE INSERT ON lab.seat_membership
    FOR EACH ROW EXECUTE FUNCTION lab.check_membership();
CREATE TRIGGER membership_immutable BEFORE UPDATE OR DELETE ON lab.seat_membership
    FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE TABLE lab.seat_census (
    snapshot text REFERENCES lab.seat_snapshot NOT NULL,
    target text NOT NULL, expected_members bigint NOT NULL CHECK (expected_members >= 0),
    PRIMARY KEY (snapshot,target)
);
CREATE TRIGGER census_insert BEFORE INSERT ON lab.seat_census
    FOR EACH ROW EXECUTE FUNCTION lab.check_membership();
CREATE TRIGGER census_immutable BEFORE UPDATE OR DELETE ON lab.seat_census
    FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE FUNCTION lab.seal_once() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='INSERT' THEN
        IF NEW.sealed THEN RAISE EXCEPTION 'new snapshot must start unsealed'; END IF;
        RETURN NEW;
    END IF;
    IF OLD.sealed OR NOT NEW.sealed OR OLD.id IS DISTINCT FROM NEW.id
       OR OLD.scope IS DISTINCT FROM NEW.scope THEN
        RAISE EXCEPTION 'snapshot allows only transition to sealed';
    END IF;
    IF EXISTS (SELECT 1 FROM unnest((NEW.scope).targets) AS t(id)
        LEFT JOIN lab.seat_census c ON c.snapshot=NEW.id AND c.target=t.id
        WHERE c.expected_members IS DISTINCT FROM
            (SELECT count(*) FROM lab.seat_membership m WHERE m.snapshot=NEW.id AND m.target=t.id)) THEN
        RAISE EXCEPTION 'snapshot census is missing or disagrees with membership';
    END IF;
    SELECT lab.seal_digest(ARRAY['stage04-membership-1'] || array_agg(v ORDER BY v COLLATE "C"))
    INTO NEW.membership_digest
    FROM (SELECT lab.seal_digest(ARRAY['member',target,seat]) v
          FROM lab.seat_membership WHERE snapshot=NEW.id
          UNION ALL
          SELECT lab.seal_digest(ARRAY['census',target,expected_members::text])
          FROM lab.seat_census WHERE snapshot=NEW.id) AS facts;
    RETURN NEW;
END $$;
CREATE TRIGGER snapshot_seal BEFORE INSERT OR UPDATE ON lab.seat_snapshot
    FOR EACH ROW EXECUTE FUNCTION lab.seal_once();
CREATE TRIGGER snapshot_keep BEFORE DELETE ON lab.seat_snapshot FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE TABLE lab.seat_proof (
    id text PRIMARY KEY, snapshot text NOT NULL REFERENCES lab.seat_snapshot,
    scope lab.admission_scope NOT NULL CHECK (lab.valid_scope(scope)),
    corpus_sha text NOT NULL CHECK (corpus_sha ~ '^[0-9a-f]{64}$'),
    membership_digest text NOT NULL CHECK (membership_digest ~ '^[0-9a-f]{64}$'),
    method text NOT NULL CHECK (method <> ''),
    review text NOT NULL CHECK (review <> ''),
    confirmed_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL CHECK (expires_at > confirmed_at)
);
CREATE FUNCTION lab.proof_digest(p lab.seat_proof) RETURNS text
LANGUAGE sql STABLE STRICT AS $$
    SELECT lab.seal_digest(ARRAY['stage04-proof-1',p.id,p.snapshot,p.corpus_sha,p.membership_digest,p.method,p.review,
        extract(epoch FROM p.confirmed_at)::text,extract(epoch FROM p.expires_at)::text,
        (p.scope).campaign, to_char(lower((p.scope).effective_period),'YYYY-MM-DD'),
        to_char(upper((p.scope).effective_period),'YYYY-MM-DD'),
        (p.scope).organization,(p.scope).stage,(p.scope).education_level,(p.scope).study_form,
        (p.scope).funding,(p.scope).quota,(p.scope).entry_basis,(p.scope).corpus_version,
        (p.scope).allocation_version] || (p.scope).targets)
$$;
CREATE TRIGGER proof_immutable BEFORE UPDATE OR DELETE ON lab.seat_proof
    FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE TABLE lab.proof_invalidation (
    proof text PRIMARY KEY REFERENCES lab.seat_proof, reason text NOT NULL CHECK (btrim(reason) <> '')
);
CREATE FUNCTION lab.lock_invalidated_proof() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM lab.seat_proof WHERE id=NEW.proof FOR UPDATE;
    RETURN NEW;
END $$;
CREATE TRIGGER invalidate_lock BEFORE INSERT ON lab.proof_invalidation
    FOR EACH ROW EXECUTE FUNCTION lab.lock_invalidated_proof();
CREATE TRIGGER invalidate_immutable BEFORE UPDATE OR DELETE ON lab.proof_invalidation
    FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE TABLE lab.seat_query (
    id text PRIMARY KEY, scope lab.admission_scope NOT NULL CHECK (lab.valid_scope(scope)),
    kind text NOT NULL CHECK (kind='union_capacity'), effective_on date NOT NULL,
    CHECK (effective_on <@ (scope).effective_period)
);
CREATE TRIGGER query_immutable BEFORE UPDATE OR DELETE ON lab.seat_query
    FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE TABLE lab.seat_result (
    query text PRIMARY KEY REFERENCES lab.seat_query,
    proof text NOT NULL REFERENCES lab.seat_proof,
    digest text NOT NULL, computed_at timestamptz NOT NULL,
    rule_version text NOT NULL CHECK (rule_version='seat-aggregation-v3'),
    value bigint NOT NULL CHECK (value>=0)
);
CREATE FUNCTION lab.guard_result() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE q lab.seat_query; p lab.seat_proof; s lab.seat_snapshot; calculated bigint;
BEGIN
    SELECT * INTO STRICT q FROM lab.seat_query WHERE id=NEW.query;
    SELECT * INTO STRICT p FROM lab.seat_proof WHERE id=NEW.proof FOR SHARE;
    SELECT * INTO STRICT s FROM lab.seat_snapshot WHERE id=p.snapshot FOR SHARE;
    IF NOT s.sealed OR s.scope IS DISTINCT FROM q.scope OR p.scope IS DISTINCT FROM q.scope THEN
        RAISE EXCEPTION 'proof or snapshot scope mismatch';
    END IF;
    IF NEW.computed_at < p.confirmed_at OR NEW.computed_at >= p.expires_at
       OR statement_timestamp() < p.confirmed_at OR statement_timestamp() >= p.expires_at
       OR NEW.computed_at > statement_timestamp()
       OR q.effective_on > (NEW.computed_at AT TIME ZONE 'UTC')::date
       OR EXISTS (SELECT 1 FROM lab.proof_invalidation i WHERE i.proof=p.id) THEN
        RAISE EXCEPTION 'proof outside its validity interval';
    END IF;
    IF p.membership_digest IS DISTINCT FROM s.membership_digest THEN
        RAISE EXCEPTION 'proof is bound to another census';
    END IF;
    IF NEW.digest IS DISTINCT FROM lab.proof_digest(p) THEN
        RAISE EXCEPTION 'proof digest mismatch';
    END IF;
    SELECT count(DISTINCT seat) INTO calculated FROM lab.seat_membership WHERE snapshot=s.id;
    IF calculated <> NEW.value THEN
        RAISE EXCEPTION 'numeric result disagrees with canonical membership';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER result_check BEFORE INSERT ON lab.seat_result FOR EACH ROW EXECUTE FUNCTION lab.guard_result();
CREATE TRIGGER result_immutable BEFORE UPDATE OR DELETE ON lab.seat_result
    FOR EACH ROW EXECUTE FUNCTION lab.reject_mutation();
CREATE VIEW lab.seat_api AS
    SELECT r.query,r.rule_version,'exact'::text AS status,r.value,r.digest
    FROM lab.seat_result r JOIN lab.seat_proof p ON p.id=r.proof
    WHERE statement_timestamp() < p.expires_at
        AND NOT EXISTS (SELECT 1 FROM lab.proof_invalidation i WHERE i.proof=p.id);

CREATE TABLE lab.organization (id text PRIMARY KEY, name text NOT NULL);
CREATE TABLE lab.asset (id text PRIMARY KEY, sha text, url text, UNIQUE (id,sha));
CREATE TABLE lab.unit (
    id text PRIMARY KEY, organization text REFERENCES lab.organization NOT NULL, code text, name text NOT NULL
);
CREATE TABLE lab.program (
    id text PRIMARY KEY, organization text REFERENCES lab.organization NOT NULL,
    department text REFERENCES lab.unit, direction_code text, name text NOT NULL
);
CREATE TABLE lab.campaign (
    id text PRIMARY KEY, organization text REFERENCES lab.organization NOT NULL, year smallint NOT NULL
);
CREATE TABLE lab.offering (
    id text PRIMARY KEY, campaign text REFERENCES lab.campaign,
    program text REFERENCES lab.program, study_form text, language text, asset text REFERENCES lab.asset
);
CREATE TABLE lab.pool (
    id text PRIMARY KEY, campaign text REFERENCES lab.campaign, funding text, quota text,
    places integer CHECK (places >= 0), asset text REFERENCES lab.asset, locator text
);
CREATE TABLE lab.pool_offering (
    id text PRIMARY KEY, pool text NOT NULL REFERENCES lab.pool,
    offering text NOT NULL REFERENCES lab.offering, asset text REFERENCES lab.asset,
    evidence_kind text, UNIQUE(pool,offering)
);
CREATE TABLE lab.plan (
    id text PRIMARY KEY, program text REFERENCES lab.program, semesters smallint,
    status text, source_version text, asset text REFERENCES lab.asset
);
CREATE TABLE lab.plan_item (
    id text PRIMARY KEY, plan text REFERENCES lab.plan, title text, semester smallint,
    hours numeric, credits numeric, assessment text, asset text REFERENCES lab.asset
);
CREATE INDEX program_by_org ON lab.program(organization,name);
CREATE INDEX pool_by_campaign ON lab.pool(campaign,funding);
CREATE INDEX offering_by_campaign ON lab.offering(campaign,program);
CREATE INDEX pool_offering_by_offering ON lab.pool_offering(offering);
CREATE INDEX plan_item_by_plan ON lab.plan_item(plan,semester);
COMMIT;
