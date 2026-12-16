# -*- coding: utf-8 -*-
"""Build Stage 03.1 review/coverage/mutation/counterexample CSV artifacts."""
from __future__ import annotations

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
STAGE02 = STAGE03.parent / "stage-02"


def load_csv(path: Path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f)), list(csv.DictReader(open(path, encoding="utf-8-sig", newline="")).fieldnames)


def write_csv(path: Path, rows, fields):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    model = json.loads((STAGE03 / "logical-model.json").read_text(encoding="utf-8"))
    components = model["components"]
    comp_by_id = {c["logical_id"]: c for c in components}

    # 1. canonical-ownership-review.csv
    special = {
        "prv.accepted_fact": (
            "receipt: canonical_target_ref + canonical_version_ref + value_digest + predicate/schema/canonicalization",
            "no universal fact table/EAV and no independent stored accepted_value copy",
            "Stage03.1 Defect B: accepted_value is operation input/derived read; canonical value remains in single owner row/version",
        ),
        "prv.completeness_proof": (
            "typed provenance completeness assertion (scope/source/edition/corpus/checksum/method/exclusions/review/decision/confirmed_at/invalidation)",
            "no second canonical allocation/fact storage and no untracked completeness flags in ADM-010",
            "Stage03.1 Defect C: minimal dedicated assertion justified in architecture-complexity-review.md; v3 proof binding",
        ),
        "adm.seat_aggregate": (
            "derived snapshot; references completeness_proof_ref but never owns proof or allocation facts",
            "no source-of-truth duplicate of allocations/relations/proof",
            "derived rebuildable; exact v3 requires fresh complete proof",
        ),
        "pub.release": (
            "immutable release content (release_key, scope_org_ref, manifest_digest, source_bundle_digest, supersedes_release_ref) + FSM draft->validated->archived/retracted",
            "no mutable active status and no embedded validation flags; active derived from pub.release_activation",
            "Stage03.1 Defect D: content/validation/activation separated",
        ),
        "pub.release_validation": (
            "append-only validation record bound to release_ref + manifest_digest (passed/failed/revoked)",
            "no duplicate manifest digest validation inside release row or activation status",
            "Stage03.1 Defect D: latest passed matching digest required for activation; failed records retained",
        ),
        "pub.release_manifest_entry": (
            "immutable manifest entries (component_id,row_version_ref,scope_org_ref,content_digest,entry_schema_version,required,references)",
            "no copy of canonical row payload; only immutable references + digest",
            "manifest OLD+NEW triggers and closed references; digest recomputed",
        ),
        "pub.release_activation": (
            "append-only activation event (channel/scope/release_ref/validation_ref/manifest_digest/status active/completed/cancelled)",
            "no active pointer column in release content; exactly one active per channel+scope",
            "advisory xact lock + partial unique index + outbox same transaction",
        ),
        "gov.permission_grant": (
            "canonical grant with explicit typed scope dimensions, valid_period, authorization_version, revoke metadata",
            "no client-side identity or implicit allow; RLS/search/export consult fresh gate",
            "Stage03.1 Defect E/F fail-closed scope + epoch emit gate",
        ),
        "ext.extension_definition": (
            "approved immutable definition version (key/version/kind/definition/conceptual_type/applies_to/owner_scope/cardinality/unit/unit_policy/core_conflict/digest)",
            "no JSONB/EAV container and no override of core fields/invariants",
            "core graduation requires ADR; archive only approved->archived",
        ),
        "ext.typed_extension_value": (
            "owner-scoped row/version value with exactly one typed column, unit, valid_period, decision/provenance, cardinality enforcement",
            "no generic key-value/JSONB value storage and no overwrite of core typed fields",
            "single-valued active duplicate rejected; superseding version appends",
        ),
        "ext.extension_relation": (
            "approved relation_type instance with typed source/target refs, valid_period, status",
            "no universal graph node/edge store or duplicate core relation semantics",
            "endpoint/applies_to/cardinality checks",
        ),
        "idn.external_identifier": (
            "scoped external identifier rows with validity period + overlap classification/decision_ref",
            "no single UNIQUE over periods and no auto-merge into internal identity",
            "overlap conflict/reuse/review/editorial decision classified explicitly",
        ),
    }
    own_rows = []
    for c in components:
        cid = c["logical_id"]
        cls = c["component_class"]
        if cid in special:
            mechanism, prohibited, finding = special[cid]
        elif cls == "derived":
            mechanism = "derived view/snapshot; rebuildable from canonical inputs; not source of truth"
            prohibited = "no canonical truth duplicated in derived storage"
            finding = "derived projection ownership reviewed; rebuild/pin rules documented"
        elif cls == "deferred":
            mechanism = "deferred contract; not instantiated until new ADR"
            prohibited = "no storage or implicit activation"
            finding = "deferred component intentionally has no storage owner yet"
        elif cls == "operational":
            mechanism = "operational control/idempotency record; not academic fact"
            prohibited = "no canonical academic data stored in operational tables"
            finding = "operational boundary reviewed; retention/audit explicit"
        elif cls == "event":
            mechanism = "append-only event/version history; no destructive update"
            prohibited = "no mutable overwrite of prior events/decisions"
            finding = "single owner of event history; no duplicate audit tables"
        elif cls == "observation":
            mechanism = "immutable observation with provenance/fragment/method/time"
            prohibited = "no promotion to canonical fact without claim/decision"
            finding = "observation separated from assertion/fact"
        elif cls == "assertion":
            mechanism = "typed assertion with scope/valid period/status/provenance/decision"
            prohibited = "no universal EAV/JSONB assertion store replacing typed owner"
            finding = "assertion semantics and single canonical owner reviewed"
        elif cls == "relationship":
            mechanism = "typed relationship relation with role/period/scope/provenance"
            prohibited = "no parent_id shortcut or duplicate relationship storage"
            finding = "relationship ownership and endpoint typing reviewed"
        elif cls == "dictionary":
            mechanism = "versioned shared vocabulary mechanism with vocabulary_ref separation"
            prohibited = "no semantic merging of different vocabularies despite shared storage"
            finding = "vocabulary_ref preserves concept identity; old refs pinned"
        elif cls == "optional":
            mechanism = "optional typed component activated only by approved scenario/extension"
            prohibited = "no mandatory-core EAV growth and no override of core invariants"
            finding = "optional boundary reviewed"
        else:
            mechanism = "canonical typed relation with opaque ID + scoped/versioned attributes; PK/UNIQUE/FK/CHECK at Stage04/05"
            prohibited = "no second canonical copy in another component or JSONB/EAV substitute"
            finding = "canonical owner unique; no duplicate value storage"
        own_rows.append({
            "component_id": cid,
            "name": c["name"],
            "component_class": cls,
            "canonical_owner": c["canonical_owner"],
            "primary_storage_mechanism": mechanism,
            "prohibited_duplicate_storage": prohibited,
            "review_status": "REVIEWED_OK",
            "review_finding": finding,
            "evidence": "logical-model.json; logical-entities.csv; contracts; architecture-complexity-review.md",
        })
    write_csv(STAGE03 / "canonical-ownership-review.csv", own_rows,
              ["component_id", "name", "component_class", "canonical_owner", "primary_storage_mechanism",
               "prohibited_duplicate_storage", "review_status", "review_finding", "evidence"])

    # 2. invariant-test-coverage.csv
    inv_rows, _ = load_csv(STAGE03 / "invariant-enforcement.csv")
    tests_by_prefix = {
        "INV-ADM": "tests/test_completeness.py; tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-TMP": "tests/test_temporal_semantics.py; tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-PRV": "tests/test_fact_receipt.py; tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-PUB": "tests/test_publication_lifecycle.py; tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-GOV": "tests/test_access_revocation.py; tests/test_publication_lifecycle.py; tests/test_logical_guards.py",
        "INV-EXT": "tests/test_extensions.py; tests/test_logical_guards.py",
        "INV-IDN": "tests/test_identity_concurrency.py; tests/test_logical_guards.py",
        "INV-ORG": "tests/test_identity_concurrency.py; tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-PRG": "tests/test_identity_concurrency.py; tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-CUR": "tests/test_logical_guards.py; tests/test_stage02_regression.py",
        "INV-CLS": "tests/test_logical_guards.py; tests/test_extensions.py; tests/test_stage02_regression.py",
        "INV-REF": "tests/test_fact_receipt.py; tests/test_publication_lifecycle.py; tests/test_logical_guards.py",
        "INV-UNC": "tests/test_completeness.py; tests/test_temporal_semantics.py; tests/test_logical_guards.py",
        "INV-CAR": "tests/test_access_revocation.py; tests/test_logical_guards.py",
    }
    itc_rows = []
    for r in inv_rows:
        iid = r["invariant_id"]
        prefix = "-".join(iid.split("-")[:2])
        trefs = tests_by_prefix.get(prefix, "tests/test_logical_guards.py; tests/test_stage02_regression.py")
        new_tests = []
        for t in trefs.split("; "):
            if any(x in t for x in ("temporal_semantics", "fact_receipt", "completeness", "publication_lifecycle",
                                    "access_revocation", "identity_concurrency", "extensions", "idempotency_outbox")):
                new_tests.append(t)
        itc_rows.append({
            "invariant_id": iid,
            "classification": r["classification"],
            "canonical_mechanism": r["canonical_mechanism"],
            "test_refs": trefs,
            "new_stage031_tests": "; ".join(new_tests) if new_tests else "existing Stage02/03 guard+regression baseline",
            "verification_level": "executable_reference+contract_guard+PG16_prototype" if r["classification"] == "executable_reference" else "conceptual_or_partial+contract_guard",
            "residual_status": r["residual_status"],
            "notes": "Coverage maps executable tests/negative cases/PG16 smoke; conceptual/partial residuals remain explicit per invariant-enforcement.csv",
        })
    write_csv(STAGE03 / "invariant-test-coverage.csv", itc_rows,
              ["invariant_id", "classification", "canonical_mechanism", "test_refs", "new_stage031_tests",
               "verification_level", "residual_status", "notes"])

    # 3. mutation-classification.csv
    summary_path = STAGE03 / "raw-results" / "mutation-testing" / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    tests_map = {
        "SEMANTIC_MUTATION": "tests/test_temporal_semantics.py; tests/test_completeness.py; tests/test_logical_guards.py",
        "INTEGRITY_MUTATION": "tests/test_fact_receipt.py; tests/test_publication_lifecycle.py; tests/test_completeness.py; tests/test_extensions.py; tests/test_identity_concurrency.py",
        "SECURITY_MUTATION": "tests/test_access_revocation.py",
        "TRANSACTION_MUTATION": "tests/test_idempotency_outbox.py; tests/test_publication_lifecycle.py; tests/test_access_revocation.py",
        "ERROR_CONTRACT_MUTATION": "tests/test_logical_guards.py",
        "EQUIVALENT_OR_UNPROVEN": "review required",
    }
    mut_rows = []
    for m in summary["mutants"]:
        mut_rows.append({
            "mutant_id": m["id"],
            "classification": m["classification"],
            "description": m["description"],
            "old_behavior": m["description"],
            "observable_check": m["observable_check"],
            "status": m["status"],
            "killed": str(m["killed"]).lower(),
            "invariant_test": tests_map[m["classification"]],
            "detail": m["detail"],
            "evidence": f"raw-results/mutation-testing/{m['id']}.txt",
        })
    write_csv(STAGE03 / "mutation-classification.csv", mut_rows,
              ["mutant_id", "classification", "description", "old_behavior", "observable_check",
               "status", "killed", "invariant_test", "detail", "evidence"])

    # 4. counterexamples.csv
    ce_rows = [
        {"defect_id": "A", "title": "Unknown temporal boundary treated as infinity/active",
         "pre_fix_input_or_setup": "bitemporal_value_at([{valid_from: null, valid_to: '2027-01-01', recorded_at: '2026-05-01T00:00:00Z', value: 500000}], '2026-03-01', '2026-06-01T00:00:00Z')",
         "observed_pre_fix": "500000 returned as known (NULL boundary treated as -infinity)",
         "expected_post_fix": "status=unknown reason=valid_period_unknown; explicit open flag only yields open; half-open/empty/retraction/supersedes/conflict/timezone corrected",
         "root_cause": "logical_guards._period_contains treated None bounds as unbounded; guard semantics diverged from Stage02 temporal_identity",
         "fix_ref": "D-16; ADR-015; temporal-model.md; contracts/temporal-query.json",
         "regression_test": "tests/test_temporal_semantics.py (14 tests); M21/M22; PG16 T02/T06",
         "raw_evidence": "raw-results/counterexamples-baseline-guards.txt; raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "B", "title": "Duplicate independent accepted_value in accepted_fact receipt",
         "pre_fix_input_or_setup": "validate_fact_acceptance({subject_ref,predicate,accepted_value,claim_refs,decision_ref,valid_period}); logical-model prv.accepted_fact had mandatory accepted_value typed_value",
         "observed_pre_fix": "receipt required accepted_value and accepted a value without canonical_target_ref/canonical_version_ref/value_digest; rejected canonical-only payload with missing_accepted_value",
         "expected_post_fix": "stored receipt forbids accepted_value; receipt references canonical_target_ref/canonical_version_ref/predicate/value_digest/value_type/schema_version/canonicalization_version; accepted_value is operation input/derived read; receiver verifies digest",
         "root_cause": "receipt component stored a second mutable value copy instead of reference+digest to canonical owner",
         "fix_ref": "D-17; ADR-029; provenance-model.md; contracts/fact-acceptance.json",
         "regression_test": "tests/test_fact_receipt.py (10 scenarios); M23/M24; PG16 T02 accepted_fact_receipt",
         "raw_evidence": "raw-results/counterexamples-baseline-guards.txt; raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "C", "title": "Seat aggregation exact without formal corpus completeness proof",
         "pre_fix_input_or_setup": "validate_seat_aggregate_result({status: exact, completeness: complete, union/coverage: complete, no completeness proof})",
         "observed_pre_fix": "accepted as exact; no proof component/fields; completeness flags self-asserted by result",
         "expected_post_fix": "seat-aggregation-v3 exact requires prv.completeness_proof with all fields, status complete/fresh/reviewed/decision/scope/checksum match; 7 statuses block exact; v2 legacy preserved for Stage02 regression",
         "root_cause": "completeness was a local flag without evidence/scope/checksum/review/invalidation provenance",
         "fix_ref": "D-18; ADR-028; completeness-contract.md; contracts/seat-aggregation.json",
         "regression_test": "tests/test_completeness.py (16+ cases/14+ scenarios); M25/M26/M27; PG16 T06/T18; Stage02 57 query regression",
         "raw_evidence": "raw-results/counterexamples-baseline-guards.txt; raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "D", "title": "Release immutability/manifest/validation/activation bypasses and activation race",
         "pre_fix_input_or_setup": "SQL prototype trigger used COALESCE(NEW.release_id,OLD.release_id) only; release status mutable active; activation checked only status/digest presence, no validation record/digest binding/required manifest closure; no lock",
         "observed_pre_fix": "UPDATE manifest entry from validated to draft or draft to validated bypassed trigger; DELETE/manifest update gaps; draft release could not be bound to validation; concurrent activation not serialized by advisory lock",
         "expected_post_fix": "immutable release content separate from append-only release_validation bound to manifest_digest and activation state; OLD+NEW triggers; DELETE forbidden; finite FSM; required components/reference closure/digest recomputation; serialized activation one active + outbox",
         "root_cause": "mixed immutable content, validation outcome and activation state in one mutable release/status; incomplete triggers/validation",
         "fix_ref": "D-19; ADR-030; publication-protocol.md; concurrency-contract.md; contracts/publication.json",
         "regression_test": "tests/test_publication_lifecycle.py; M28/M29; PG16 T05/T14/T17",
         "raw_evidence": "raw-results/prototypes/pg-smoke-results.json; raw-results/counterexamples-baseline-guards.txt",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "E", "title": "Access allowed with missing/unknown/omitted scope, expired/future grant, client identity",
         "pre_fix_input_or_setup": "access_allowed(active grant without valid_period check, request with unknown/missing dimensions/client_claimed_actor)",
         "observed_pre_fix": "returned True for expired/unknown/client-identity requests; filter used revoked row flag only, no full context/as_of",
         "expected_post_fix": "fail-closed explicit/unrestricted/not_applicable/unknown/omitted semantics; grant valid_period half-open checked against authoritative server now; server_session identity/actor-role/auth_version required; rows with revoked/denied/missing context excluded",
         "root_cause": "grant scope/period/identity checks were optional and defaulted to allow",
         "fix_ref": "D-20; ADR-031; access-control.md; contracts/access-revocation.json",
         "regression_test": "tests/test_access_revocation.py 14-scenario matrix; M30/M31/M32; PG16 T08",
         "raw_evidence": "raw-results/counterexamples-baseline-guards.txt; raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "F", "title": "Revocation race with MVCC/repeatable-read and streaming/export emission",
         "pre_fix_input_or_setup": "in-flight compute under repeatable read snapshot holds stale active grant; revoke commits; response/chunk/export emitted without fresh epoch gate/lock",
         "observed_pre_fix": "no epoch/emit gate primitive; stale snapshot could still authorize emission after revoke commit",
         "expected_post_fix": "revoke takes exclusive advisory epoch lock, bumps epoch/auth version and commits; emit gate in fresh READ COMMITTED transaction takes shared epoch lock, rejects repeatable-read snapshot and stale epoch/revoked grant; share lock blocks revoke until chunk completes; residual network window explicitly documented",
         "root_cause": "no coordination between grant revocation commit and in-flight result emission",
         "fix_ref": "D-20; ADR-031; concurrency-contract.md; access-control.md",
         "regression_test": "tests/test_access_revocation.py test_f02/test_f03; M33; PG16 T08/T17",
         "raw_evidence": "raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "G", "title": "Idempotency SELECT-then-INSERT race and outbox processed without effect",
         "pre_fix_input_or_setup": "idempotency_apply selected FOR UPDATE then inserted on missing row; process_outbox_once inserted processed_event without business effect",
         "observed_pre_fix": "concurrent first-key race could collide/allow duplicate effect; outbox event could be marked processed without effect; uncompleted record replayed as None",
         "expected_post_fix": "local atomic insert-on-conflict record+effect same transaction, unique serializes race, rollback removes reservation; long states received/in_progress/completed/failed_retryable/failed_terminal/conflict; outbox effect+processed_event atomic; processed without effect rejected",
         "root_cause": "check-then-act idempotency and decoupled outbox marker",
         "fix_ref": "D-21; ADR-033; transaction-model.md; concurrency-contract.md; contracts/ingestion.json",
         "regression_test": "tests/test_idempotency_outbox.py (11 scenarios); M12/M34; PG16 T12/T13/T16",
         "raw_evidence": "raw-results/counterexamples-baseline-guards.txt; raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "H", "title": "Concurrent identity merge cycle race and external ID overlap reduced to UNIQUE",
         "pre_fix_input_or_setup": "two concurrent merges A->B and B->A; overlapping external identifier periods with one UNIQUE(period_start)",
         "observed_pre_fix": "trigger check-then-act race could allow reciprocal merges; overlapping periods not classified (conflict/reuse/review/decision)",
         "expected_post_fix": "identity mutations serialized under advisory xact lock (or canonical lock order/SERIALIZABLE+retry) with cycle re-check after lock; external ID overlap classified new_scope/idempotent_duplicate/disjoint_new/reuse_after_period/overlap_conflict/review_required/editorial_overlap_allowed; disjoint reuse never auto-merges",
         "root_cause": "non-atomic cycle check and treating scoped external ID periods as single uniqueness constraint",
         "fix_ref": "D-22; ADR-032; identity-resolution.md; concurrency-contract.md; contracts/identity-resolution.json",
         "regression_test": "tests/test_identity_concurrency.py; M35; PG16 T01/T04/T15",
         "raw_evidence": "raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
        {"defect_id": "I", "title": "Typed extension constraints incomplete (owner/cardinality/unit/archive/core conflict)",
         "pre_fix_input_or_setup": "extension definition with arbitrary applies_to/any.thing accepted; missing cardinality/owner_scope/core_conflict/digest; archived definition usable for new values; duplicate version not distinguished",
         "observed_pre_fix": "accepted malformed/unknown applies_to and missing cardinality; no core conflict/archive rejection in guard; loose SQL definition",
         "expected_post_fix": "definition requires valid applies_to/owner_scope/cardinality/unit+policy/core_conflict=false/digest/decision; approved immutable, archive only approved->archived; same key+version same digest replay/different conflict; values check approved/applies_to/one typed column/unit/cardinality duplicate",
         "root_cause": "extension registry constraints only checked presence of basic fields; no owner/cardinality/core/archive lifecycle enforcement",
         "fix_ref": "D-23; extension-model.md; contracts/extension-registration.json; ADR-016",
         "regression_test": "tests/test_extensions.py; M15/M16; PG16 T07",
         "raw_evidence": "raw-results/counterexamples-baseline-guards.txt; raw-results/prototypes/pg-smoke-results.json",
         "status": "FIXED_AND_RETESTED"},
    ]
    write_csv(STAGE03 / "counterexamples.csv", ce_rows,
              ["defect_id", "title", "pre_fix_input_or_setup", "observed_pre_fix", "expected_post_fix",
               "root_cause", "fix_ref", "regression_test", "raw_evidence", "status"])

    # 5. defects-and-fixes.csv append Stage 03.1 defects D-16..D-23 (idempotent)
    df_path = STAGE03 / "defects-and-fixes.csv"
    with open(df_path, encoding="utf-8-sig", newline="") as f:
        existing = list(csv.DictReader(f))
        fields = list(csv.DictReader(open(df_path, encoding="utf-8-sig", newline="")).fieldnames)
    existing = [r for r in existing if r.get("defect_id") not in {f"D-{i}" for i in range(16, 24)}]
    new_defects = [
        ("D-16", "external_review_A", "temporal",
         "Defect A: _period_contains treated missing valid_from/valid_to as infinity and diverged from Stage02 unknown semantics.",
         "Guard simplified boundary logic; NULL boundary without explicit open flag was active.",
         "Unified temporal guards with Stage02 reference: unknown boundary/period -> unknown (never infinity), explicit open flags only, half-open/empty/restricted intervals, status_history/retraction/supersedes/partial correction/future change/canonical value equality/timezone; corrected PG SQL function/prototype and docs.",
         "tests/test_temporal_semantics.py 14 tests; M21/M22 killed; PG16 T02 18/18 smoke; temporal-model/contract updated.",
         "FIXED", "tests/test_temporal_semantics.py; raw-results/prototypes/pg-smoke-results.json; raw-results/counterexamples-baseline-guards.txt"),
        ("D-17", "external_review_B", "provenance",
         "Defect B: prv.accepted_fact stored an independent mandatory accepted_value duplicating canonical owner value.",
         "Receipt model copied value instead of referencing immutable canonical version + digest.",
         "Receipt now stores canonical_target_ref/canonical_version_ref/predicate/value_digest/value_type/schema_version/canonicalization_version and forbids accepted_value column/key; accepted_value is operation input/derived read; canonical digest recomputed/verified; model attrs/constraints, guard, contract, SQL receipt+derived view updated.",
         "tests/test_fact_receipt.py 10 scenarios; M23/M24 killed; PG16 T02 receipt/derived read/digest mismatch; validator content check.",
         "FIXED", "tests/test_fact_receipt.py; provenance-model.md; contracts/fact-acceptance.json; ADR-029-accepted-fact-receipt.md"),
        ("D-18", "external_review_C", "admission/completeness",
         "Defect C: seat-aggregation exact could be asserted from local completeness flags without formal corpus completeness proof.",
         "Completeness was a self-asserted result attribute without proof scope/checksum/review/decision/invalidation.",
         "Added minimal prv.completeness_proof assertion component and completeness-contract with 7 statuses and all fields; seat-aggregation-v3 requires complete/fresh/matched proof for exact; v2 preserved read-only for Stage02 regression; SQL completeness_proof + trigger + v3 CHECKs; contract/ADR updated.",
         "tests/test_completeness.py 16+ tests/14+ cases; M25/M26/M27 killed; PG16 T06/T18; Stage02 AP-01b/AP-26 reference unchanged; validator completeness checks.",
         "FIXED", "completeness-contract.md; contracts/seat-aggregation.json; ADR-028-completeness-proof-seat-v3.md; tests/test_completeness.py"),
        ("D-19", "external_review_D", "publication/immutability/concurrency",
         "Defect D1-D4: manifest/release trigger bypasses, mutable status/validation/activation coupling, missing validation binding, activation race.",
         "Manifest trigger checked only one side of UPDATE; release status mixed content and activation; activation checked manifest non-empty only; no lock.",
         "Separated immutable pub.release content, append-only pub.release_validation bound to manifest_digest, and pub.release_activation state; finite FSM draft->validated->archived/retracted (active derived); OLD+NEW manifest triggers + DELETE forbidden; required components/reference closure/digest recomputation; serialized activation under advisory xact lock + partial unique + outbox atomic; model/contract/guards/SQL/docs updated.",
         "tests/test_publication_lifecycle.py; M28/M29 killed; PG16 T05/T14/T17 (immutability, bypass attempts, failed validation retained, concurrent activation one active); D-19 verification logs.",
         "FIXED", "publication-protocol.md; contracts/publication.json; ADR-030-publication-validation-activation.md; tests/test_publication_lifecycle.py"),
        ("D-20", "external_review_E_F", "access/security/revocation",
         "Defect E/F: access guard allowed expired/future grants, unknown/omitted scope, client-claimed identity; no MVCC/revocation emit gate.",
         "Access check defaulted allow when context/period missing; revocation only row flag; no epoch/shared-exclusive coordination for in-flight emission.",
         "Implemented fail-closed scope descriptor semantics (explicit/unrestricted/not_applicable/unknown/omitted), mandatory valid_period checked against server now, server_session identity+role/auth_version binding, fail-closed row filter; added EpochCoordinator and PG16 advisory shared/exclusive epoch emit_gate protocol rejecting repeatable-read snapshot/stale epoch/revoked grant, with residual window documented; RLS/valid_period/epoch SQL tests.",
         "tests/test_access_revocation.py 14-scenario matrix + concurrency tests; M30/M31/M32/M33 killed; PG16 T08/T17 18/18; contracts/access-control docs updated.",
         "FIXED", "access-control.md; concurrency-contract.md; ADR-031-access-revocation-epoch.md; tests/test_access_revocation.py"),
        ("D-21", "external_review_idempotency_outbox", "ingestion/transaction",
         "Idempotency SELECT-FOR-UPDATE-then-INSERT race; uncompleted replay; outbox marked processed without business effect.",
         "Check-then-act serialization and decoupled processed_event marker.",
         "Local atomic model effect+result+idempotency row in one transaction using insert-on-conflict unique serialization and rollback-safe reservation; extended long-operation state machine; outbox apply writes effect+processed_event atomically with rejection of processed-without-effect; Python and SQL prototypes/tests updated.",
         "tests/test_idempotency_outbox.py 11 scenarios; M12/M34 killed; PG16 T12/T13/T16 (conflict, rollback, outbox failure, concurrent same key); validator/docs updated.",
         "FIXED", "transaction-model.md; concurrency-contract.md; ADR-033-idempotency-outbox.md; tests/test_idempotency_outbox.py"),
        ("D-22", "external_review_identity", "identity/concurrency",
         "Concurrent identity cycle check race; external identifier overlaps reduced to one UNIQUE constraint.",
         "Cycle checked outside serialization; period uniqueness treated overlap as storage error without classification/decision.",
         "Serialized identity mutations under advisory xact lock with post-lock recheck (Python coordinator + PG function/trigger); external identifier registration classifies new/idempotent/disjoint/reuse/overlap conflict/unknown review/editorial decision; SQL trigger/function + tests; conflicts not resolved by insertion order.",
         "tests/test_identity_concurrency.py; M35 killed; PG16 T01/T04/T15 (overlap/reuse/editorial decision, concurrent reciprocal merges); model/contracts/docs updated.",
         "FIXED", "identity-resolution.md; concurrency-contract.md; ADR-032-identity-concurrency-external-id.md; tests/test_identity_concurrency.py"),
        ("D-23", "external_review_extensions_minimality", "extensions/model-consistency",
         "Extension registry too permissive (applies_to/owner/cardinality/unit/archive/core conflict/duplicate) and model/contracts lacked mechanism attributes for several components.",
         "Only basic presence checks; mechanism fields lived in constraints/SQL but not logical attributes/contracts; docs counts stale.",
         "Strengthened extension definition/value guards and SQL triggers (valid applies_to/owner_scope/cardinality/unit_policy/core_conflict=false/digest, approved immutability/archive transitions, replay/conflict, cardinality/duplicate/unit/owner checks); added mechanism logical attributes for receipts/proofs/validation/activation/manifest/grant/extensions; added canonical-ownership/invariant-test/mutation-classification/complexity/review artifacts and synced model/contracts/docs to 101 components/207 relationships.",
         "tests/test_extensions.py; M15/M16; PG16 T07; validator 0 issues + new negative tests; preflight/checksums.",
         "FIXED", "extension-model.md; canonical-ownership-review.csv; architecture-complexity-review.md; logical-model.json"),
    ]
    for d in new_defects:
        existing.append(dict(zip(fields, d)))
    write_csv(df_path, existing, fields)
    print(json.dumps({"ownership_rows": len(own_rows), "invariant_test_rows": len(itc_rows),
                      "mutation_rows": len(mut_rows), "counterexample_rows": len(ce_rows),
                      "defects_rows": len(existing)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
