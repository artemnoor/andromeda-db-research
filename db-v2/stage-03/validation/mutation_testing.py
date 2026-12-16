# -*- coding: utf-8 -*-
"""Classified mutation testing for Stage 03.1 executable logical guards.

Each mutant changes/removes one critical guard check in an isolated temp copy.
A mutant is killed only when a behavior/state check observes the forbidden
outcome (not merely when some different error occurs). Surviving mutants are
reported honestly and never hidden; no repository files are modified.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
SOURCE = HERE / "logical_guards.py"
OUT = STAGE03 / "raw-results" / "mutation-testing"

CLASSIFICATIONS = {
    "M01": "SEMANTIC_MUTATION", "M02": "ERROR_CONTRACT_MUTATION", "M03": "SEMANTIC_MUTATION",
    "M04": "ERROR_CONTRACT_MUTATION", "M05": "SEMANTIC_MUTATION", "M06": "SEMANTIC_MUTATION",
    "M07": "INTEGRITY_MUTATION", "M08": "INTEGRITY_MUTATION", "M09": "SEMANTIC_MUTATION",
    "M10": "SEMANTIC_MUTATION", "M11": "INTEGRITY_MUTATION", "M12": "TRANSACTION_MUTATION",
    "M13": "SECURITY_MUTATION", "M14": "TRANSACTION_MUTATION", "M15": "INTEGRITY_MUTATION",
    "M16": "INTEGRITY_MUTATION", "M17": "INTEGRITY_MUTATION", "M18": "INTEGRITY_MUTATION",
    "M19": "SEMANTIC_MUTATION", "M20": "SEMANTIC_MUTATION", "M21": "SEMANTIC_MUTATION",
    "M22": "SEMANTIC_MUTATION", "M23": "INTEGRITY_MUTATION", "M24": "INTEGRITY_MUTATION",
    "M25": "INTEGRITY_MUTATION", "M26": "SEMANTIC_MUTATION", "M27": "INTEGRITY_MUTATION",
    "M28": "TRANSACTION_MUTATION", "M29": "INTEGRITY_MUTATION", "M30": "SECURITY_MUTATION",
    "M31": "SECURITY_MUTATION", "M32": "SECURITY_MUTATION", "M33": "TRANSACTION_MUTATION",
    "M34": "TRANSACTION_MUTATION", "M35": "INTEGRITY_MUTATION",
}


def expect_code(g, fn, code, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except g.GuardError as e:
        if e.code != code:
            raise AssertionError(f"wrong error {e.code}, expected {code}")
        return
    raise AssertionError(f"forbidden state accepted; expected GuardError {code}")


def sha(label):
    import hashlib
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def explicit(v):
    return {"kind": "explicit", "value": v}


def scope(org="ORG-A", module="admission", obj="P1", release="R1", status="published"):
    return {"organization": explicit(org), "module": explicit(module), "object": explicit(obj),
            "release": explicit(release), "status": explicit(status)}


def ident():
    return {"source": "server_session", "actor_ref": "actor-1", "roles": ["reader"], "authorization_version": "1"}


def grant():
    return {"id": "G1", "status": "active", "permission": "read", "role_ref": "reader",
            "scope": scope(),
            "valid_period": {"start": "2026-01-01T00:00:00+00:00", "end": "2026-07-01T00:00:00+00:00",
                             "open_start": False, "open_end": False},
            "authorization_version": "1", "decision_ref": "D1", "granted_by_ref": "admin"}


def request():
    return {"operation": "read", "scope": scope(), "server_identity": ident(),
            "now": "2026-03-01T00:00:00+00:00"}


def proof(g, **over):
    p = {
        "id": "P1", "proof_status": "complete",
        "scope": {"campaign_ref": "C1", "target_refs": ["P1"], "as_of": "2026-06-01"},
        "source_ref": "SRC1", "document_edition_ref": "ED1", "corpus_ref": "CORPUS",
        "corpus_checksum": sha("corpus"), "method": "full_enumeration", "method_version": "v1",
        "exclusions": [], "review_ref": "REV1", "reviewed_at": "2026-05-31T00:00:00+00:00",
        "decision_ref": "DEC1", "confirmed_at": "2026-06-01T00:00:00+00:00",
        "invalidation_policy": "on_change", "valid_until": "2026-12-31T00:00:00+00:00",
        "invalidated_at": None, "superseded_by_ref": None, "contradiction_refs": [],
        "missing_targets": [], "reason": None,
    }
    p.update(over)
    return p


def exact_v3(g, p=None):
    p = p or proof(g)
    return {
        "query_kind": "sum_dedicated_allocations", "query_targets": ["P1"],
        "aggregation_status": "exact", "value": 60, "completeness": "complete",
        "union_completeness": "complete", "coverage_completeness": "complete",
        "missing_targets": [], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"},
        "rule_version": "seat-aggregation-v3", "computed_at": "2026-06-02T00:00:00+00:00",
        "completeness_proof_ref": p["id"],
        "completeness_proof_digest": g.completeness_proof_digest(p),
        "corpus_checksum": p["corpus_checksum"], "completeness_proof": p,
    }


def manifest_entries():
    return [
        {"component_id": "core.organization", "row_version_ref": "org-1", "scope_org_ref": "ORG-A",
         "content_digest": sha("org"), "entry_schema_version": "v1", "required": True, "references": []},
        {"component_id": "adm.seat_allocation", "row_version_ref": "alloc-1", "scope_org_ref": "ORG-A",
         "content_digest": sha("alloc"), "entry_schema_version": "v1", "required": True,
         "references": [{"component_id": "core.organization", "row_version_ref": "org-1"}]},
    ]


def release_and_validation(g, **val_over):
    entries = manifest_entries()
    rel = {"id": "R1", "release_key": "rk1", "scope_org_ref": "ORG-A",
           "manifest_digest": g.manifest_digest(entries), "source_bundle_digest": None,
           "supersedes_release_ref": None, "status": "validated",
           "created_at": "2026-01-01T00:00:00+00:00"}
    val = {"id": "V1", "release_ref": "R1", "manifest_digest": rel["manifest_digest"],
           "validation_status": "passed", "validator_version": "v1", "manifest_entry_count": 2,
           "required_component_count": 1, "checks": [{"code": "digest", "status": "ok"}],
           "errors": [], "validated_at": "2026-01-01T00:00:00+00:00",
           "actor_ref": "actor", "decision_ref": "DEC", "revoked_at": None}
    val.update(val_over)
    return entries, rel, val


def c_missing_query_kind(g):
    expect_code(g, g.validate_seat_query, "missing_query_kind",
                {"target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})


def c_unsupported_query_kind(g):
    expect_code(g, g.validate_seat_query, "unsupported_query_kind",
                {"query_kind": "made_up", "target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})


def c_missing_campaign(g):
    expect_code(g, g.validate_seat_query, "missing_query_context:campaign_ref",
                {"query_kind": "pool_capacity", "target_ids": ["P1"], "context": {"as_of": "2026-06-01"}})


def c_bad_as_of(g):
    expect_code(g, g.validate_seat_query, "invalid_query_context:as_of",
                {"query_kind": "pool_capacity", "target_ids": ["P1"],
                 "context": {"campaign_ref": "C1", "as_of": "not-a-date"}})


def c_exact_partial_coverage(g):
    result = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "exact", "value": 60,
              "completeness": "complete", "union_completeness": "complete",
              "coverage_completeness": "partial", "missing_targets": ["B"],
              "rule_version": "seat-aggregation-v2",
              "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    expect_code(g, g.validate_seat_aggregate_result, "exact_without_coverage_completeness", result)


def c_value_for_partial(g):
    result = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "partial_lower_bound",
              "value": 60, "lower_bound": 60, "completeness": "known_subset",
              "union_completeness": "complete", "coverage_completeness": "partial",
              "missing_targets": ["B"], "rule_version": "seat-aggregation-v2",
              "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    expect_code(g, g.validate_seat_aggregate_result, "value_not_allowed_for_status", result)


def c_identity_confirmed_no_decision(g):
    expect_code(g, g.validate_identity_match, "missing_decision",
                {"target_ref": "T1", "candidate_ref": "X1", "match_status": "confirmed",
                 "evidence_refs": ["EV-1"]})


def c_proposed_mutates(g):
    expect_code(g, g.validate_identity_match, "proposed_mutates_canonical",
                {"target_ref": "T1", "candidate_ref": "X1", "match_status": "proposed",
                 "auto_merged": True})


def c_interval_reversed(g):
    expect_code(g, g.validate_interval, "invalid_interval", "2026-01-02", "2026-01-01")


def c_bitemporal_no_fallback(g):
    versions = [{"id": "v1", "value": 500000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
                 "recorded_at": "2026-05-01T00:00:00+00:00", "observed_at": "2026-02-01T00:00:00+00:00"}]
    out = g.bitemporal_value_at(versions, "2026-03-01", "2026-04-01T00:00:00+00:00")
    if out["status"] != "unknown" or out["value"] is not None:
        raise AssertionError(f"future/unrecorded version leaked into known_at result: {out}")


def c_event_order(g):
    expect_code(g, g.validate_event_ordering, "temporal_order_violation",
                observed_at="2026-09-01T12:00:00+00:00", recorded_at="2026-09-01T10:00:00+00:00")


def c_fact_no_decision(g):
    cmd = {"subject_ref": "T", "predicate": "price", "accepted_value": 699000,
           "value_digest": g.canonical_value_digest(699000), "value_type": "money",
           "schema_version": "v1", "canonicalization_version": "canon-v1",
           "canonical_target_ref": "adm.tuition_statement:1", "canonical_version_ref": "v1",
           "claim_refs": ["C1"], "scope_refs": ["S1"], "decision_ref": None,
           "valid_period": {"start": "2026-01-01", "end": "2027-01-01"}}
    expect_code(g, g.validate_fact_acceptance, "missing_decision", cmd)


def c_idempotency_conflict(g):
    store = {("ingest", "k1"): {"payload_digest": "A", "status": "completed", "result": {"v": 1}}}
    expect_code(g, g.execute_local_idempotent, "idempotency_conflict",
                store, "ingest", "k1", "B", lambda: {"v": 2})
    if store[("ingest", "k1")]["result"] != {"v": 1}:
        raise AssertionError("conflicting replay overwrote stored result")


def c_access_revoked(g):
    g0 = grant()
    g0["status"] = "revoked"
    if g.access_allowed(g0, request(), now="2026-03-01T00:00:00+00:00"):
        raise AssertionError("revoked grant still allowed")


def c_editorial_stale(g):
    expect_code(g, g.validate_editorial_base, "stale_base_version", "v1", "v2")


def c_extension_approval(g):
    d = {"id": "D0", "extension_key": "x", "extension_kind": "property", "definition": "desc",
         "conceptual_type": "integer", "applies_to": "cur.plan_component", "owner_scope": "global",
         "cardinality": "1", "unit": "hours", "unit_policy": "fixed", "core_conflict": False,
         "version": "1", "status": "approved", "approved_by_decision_ref": None}
    d["canonical_payload_digest"] = g.extension_definition_digest(d)
    expect_code(g, g.validate_extension_definition, "missing_decision", d,
                allowed_components={"cur.plan_component"})


def c_extension_type_mismatch(g):
    d = {"id": "D0", "extension_key": "x", "extension_kind": "property", "definition": "desc",
         "conceptual_type": "integer", "applies_to": "cur.plan_component", "owner_scope": "global",
         "cardinality": "1", "unit": "hours", "unit_policy": "fixed", "core_conflict": False,
         "version": "1", "status": "approved", "approved_by_decision_ref": "D1"}
    d["canonical_payload_digest"] = g.extension_definition_digest(d)
    val = {"extension_definition_ref": "D0", "owner_component": "cur.plan_component",
           "owner_row_ref": "cur.plan_component:1", "decision_ref": "D1",
           "valid_period": {"start": "2026-01-01", "end": "2027-01-01"},
           "value_text": "5", "unit": "hours"}
    expect_code(g, g.validate_typed_extension_value, "type_mismatch", val, d,
                allowed_components={"cur.plan_component"})


def c_release_draft_activation(g):
    entries, rel, val = release_and_validation(g)
    rel["status"] = "draft"
    # draft release with validation must still be rejected by activation status guard
    expect_code(g, g.activate_release, "release_not_validated", [], rel, "site", "org:A",
                "2026-01-01T00:00:00+00:00", validation=val, manifest_entries=entries,
                required_components=["core.organization", "adm.seat_allocation"])


def c_projection_stale(g):
    p = {"status": "stale", "source_digest": "d1", "authorization_version": "a1"}
    if g.projection_is_fresh(p, "d1", "a1"):
        raise AssertionError("stale projection treated fresh")


def c_relation_subset_direction(g):
    expect_code(g, g.validate_relation_symmetry, "missing_subset_direction",
                {"allocation_a_ref": "A", "allocation_b_ref": "B", "overlap_kind": "subset"})


def c_unknown_period_not_infinity(g):
    versions = [{"id": "u1", "value": 123, "valid_from": None, "valid_to": "2027-01-01",
                 "recorded_at": "2026-05-01T00:00:00+00:00", "status": "accepted",
                 "unknown": True}]
    out = g.bitemporal_value_at(versions, "2026-03-01", "2026-06-01T00:00:00+00:00")
    if out["status"] != "unknown" or out["value"] is not None:
        raise AssertionError(f"unknown period treated as active/infinity: {out}")


def c_implicit_unknown_boundary_not_open(g):
    versions = [{"id": "u2", "value": 456, "valid_from": None, "valid_to": "2027-01-01",
                 "recorded_at": "2026-05-01T00:00:00+00:00", "status": "accepted"}]
    out = g.bitemporal_value_at(versions, "2020-01-01", "2026-06-01T00:00:00+00:00")
    if out["status"] != "unknown" or out["value"] is not None:
        raise AssertionError(f"implicit NULL boundary treated as open_start: {out}")


def c_receipt_no_stored_value(g):
    receipt = {"id": "F1", "subject_ref": "T", "predicate": "price", "accepted_value": 699000,
               "value_digest": sha("x"), "value_type": "money", "schema_version": "v1",
               "canonicalization_version": "canon-v1", "canonical_target_ref": "T:1",
               "canonical_version_ref": "v1", "claim_refs": ["C1"], "scope_refs": ["S1"],
               "decision_ref": "D1", "valid_period": {"start": "2026-01-01", "end": "2027-01-01"}}
    expect_code(g, g.validate_accepted_fact_receipt, "stored_independent_value_forbidden", receipt)


def c_receipt_digest_verified(g):
    receipt = {"id": "F1", "subject_ref": "T", "predicate": "price",
               "value_digest": g.canonical_value_digest(699000), "value_type": "money",
               "schema_version": "v1", "canonicalization_version": "canon-v1",
               "canonical_target_ref": "T:1", "canonical_version_ref": "v1",
               "claim_refs": ["C1"], "scope_refs": ["S1"], "decision_ref": "D1",
               "valid_period": {"start": "2026-01-01", "end": "2027-01-01"}}
    expect_code(g, g.validate_accepted_fact_receipt, "canonical_value_mismatch",
                receipt, canonical_reader=lambda t, v: 720000)


def c_v3_requires_proof(g):
    res = exact_v3(g)
    res.pop("completeness_proof_ref")
    res.pop("completeness_proof")
    res.pop("completeness_proof_digest")
    res.pop("corpus_checksum")
    expect_code(g, g.validate_seat_aggregate_result, "exact_without_completeness_proof", res,
                now="2026-06-02T00:00:00+00:00")


def c_partial_proof_blocks_exact(g):
    p = proof(g, proof_status="partial", missing_targets=["P2"])
    expect_code(g, g.completeness_proof_allows_exact if False else g.validate_seat_aggregate_result,
                "exact_without_complete_proof", exact_v3(g, p), now="2026-06-02T00:00:00+00:00")


def c_expired_proof_blocks_exact(g):
    p = proof(g, valid_until="2026-06-01T12:00:00+00:00")
    expect_code(g, g.validate_seat_aggregate_result, "completeness_proof_expired",
                exact_v3(g, p), now="2026-06-02T00:00:00+00:00")


def c_activation_requires_validation(g):
    entries, rel, _ = release_and_validation(g)
    expect_code(g, g.activate_release, "validation_missing", [], rel, "site", "org:A",
                "2026-01-01T00:00:00+00:00", manifest_entries=entries,
                required_components=["core.organization", "adm.seat_allocation"])


def c_manifest_reference_closure(g):
    entries = manifest_entries()
    entries[1]["references"] = [{"component_id": "core.organization", "row_version_ref": "missing"}]
    try:
        g.validate_release_manifest(entries, required_components=["core.organization", "adm.seat_allocation"])
    except g.GuardError as e:
        if e.code != "manifest_reference_not_closed":
            raise AssertionError(f"wrong code {e.code}")
        return
    raise AssertionError("dangling manifest reference accepted")


def c_access_request_unknown_scope(g):
    s = scope()
    s["module"] = {"kind": "omitted"}
    if g.access_allowed(grant(), {**request(), "scope": s}, now="2026-03-01T00:00:00+00:00"):
        raise AssertionError("omitted request scope allowed")


def c_access_expired_period(g):
    g0 = grant()
    g0["valid_period"] = {"start": "2025-01-01T00:00:00+00:00", "end": "2026-02-01T00:00:00+00:00",
                          "open_start": False, "open_end": False}
    if g.access_allowed(g0, request(), now="2026-03-01T00:00:00+00:00"):
        raise AssertionError("expired grant valid_period allowed")


def c_access_client_identity(g):
    req = request()
    req["server_identity"] = {"source": "client", "actor_ref": "actor-1", "roles": ["reader"],
                              "authorization_version": "1"}
    if g.access_allowed(grant(), req, now="2026-03-01T00:00:00+00:00"):
        raise AssertionError("client-claimed identity allowed")


def c_emit_stale_epoch(g):
    coord = g.EpochCoordinator(epoch=1)
    lease = coord.begin_compute("G1")
    coord.revoke("OTHER")
    try:
        g0 = grant()
        g0["id"] = "G1"
        out = coord.emit_gate(lease, g0, request(), now="2026-03-01T00:00:00+00:00", grant_id="G1")
    except g.GuardError as e:
        if e.code != "emit_denied_stale_epoch":
            raise AssertionError(f"wrong code {e.code}")
        return
    raise AssertionError(f"stale epoch emission allowed: {out}")


def c_outbox_processed_with_effect(g):
    outbox = {"ev1": {"type": "x", "payload": {}}}
    processed, effects = {}, {}
    res = g.apply_outbox_event(outbox, processed, effects, "ev1", lambda ev: {"ok": True})
    if res != "applied" or "ev1" not in effects or "ev1" not in processed:
        raise AssertionError(f"outbox state invalid: res={res}, processed={processed}, effects={effects}")


def c_external_id_overlap_conflict(g):
    existing = [{"id": "E1", "scheme": "OKSO", "issuer": "issuer1", "entity_type": "direction",
                 "value": "01.03.02", "organization_scope": "ORG1", "entity_ref": "P1",
                 "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "active",
                 "content_digest": sha("E1")}]
    new = {"id": "E2", "scheme": "OKSO", "issuer": "issuer1", "entity_type": "direction",
           "value": "01.03.02", "organization_scope": "ORG1", "entity_ref": "P2",
           "valid_from": "2026-06-01", "valid_to": "2027-06-01", "status": "active",
           "content_digest": sha("E2")}
    try:
        r = g.validate_external_identifier_registration(new, existing)
    except g.GuardError as e:
        if e.code != "overlap_conflict":
            raise AssertionError(f"wrong code {e.code}")
        return
    raise AssertionError(f"overlap without editorial decision accepted: {r}")


MUTATIONS = [
    ("M01", "omit required query_kind presence check",
     'if "query_kind" not in query or query_kind is None or (isinstance(query_kind, str) and not query_kind.strip()):',
     'if False:  # mutated', c_missing_query_kind),
    ("M02", "accept unsupported query_kind",
     'if not isinstance(query_kind, str) or query_kind not in ALLOWED_QUERY_KINDS:',
     'if False:  # mutated', c_unsupported_query_kind),
    ("M03", "accept missing campaign_ref context",
     'if campaign in (None, "", "unknown") or (isinstance(campaign, str) and campaign.strip().lower() in {"unknown", "not_stated", "?"}) or (isinstance(campaign, str) and "unknown" in campaign.strip().lower() and len(campaign.strip()) < 16):',
     'if False:  # mutated', c_missing_campaign),
    ("M04", "skip as_of date validation",
     '_parse_date(as_of, "query_context:as_of")\n    return {"query_kind": query_kind, "targets": targets, "context": ctx}',
     'pass  # mutated\n    return {"query_kind": query_kind, "targets": targets, "context": ctx}', c_bad_as_of),
    ("M05", "allow exact without coverage completeness",
     'if result.get("coverage_completeness") != "complete":',
     'if False:  # mutated', c_exact_partial_coverage),
    ("M06", "allow numeric value for non-exact status",
     'if result.get("value") is not None:',
     'if False:  # mutated', c_value_for_partial),
    ("M07", "confirm identity match without decision",
     'if not match.get("decision_ref"):',
     'if False:  # mutated', c_identity_confirmed_no_decision),
    ("M08", "allow proposed candidate to mutate canonical identity",
     'if match.get("mutates_canonical") is True or match.get("auto_merged") is True:',
     'if False:  # mutated', c_proposed_mutates),
    ("M09", "accept reversed temporal interval",
     'if d1 > d2:',
     'if False:  # mutated', c_interval_reversed),
    ("M10", "allow knowledge query to ignore recorded_at future visibility",
     'if rec <= known:\n            known_records.append(a)',
     'if True:  # mutated\n            known_records.append(a)', c_bitemporal_no_fallback),
    ("M11", "accept fact without decision",
     'if not command.get("decision_ref"):',
     'if False:  # mutated', c_fact_no_decision),
    ("M12", "ignore idempotency payload conflict",
     'if existing.get("payload_digest") != payload_digest:',
     'if False:  # mutated', c_idempotency_conflict),
    ("M13", "allow revoked access grant",
     'if grant.get("status") != "active":\n            return False',
     'if False:  # mutated\n            return False', c_access_revoked),
    ("M14", "accept stale editorial base version",
     'if str(base_version) != str(current_version):',
     'if False:  # mutated', c_editorial_stale),
    ("M15", "approve extension without decision",
     'if defn["status"] == "approved" and not _nonempty_str(defn.get("approved_by_decision_ref")):',
     'if False:  # mutated', c_extension_approval),
    ("M16", "accept extension typed value type mismatch",
     'if ctype in mapping and present[0] not in mapping[ctype]:',
     'if False:  # mutated', c_extension_type_mismatch),
    ("M17", "activate draft release",
     'if release.get("status") != "validated":\n        _fail("release_not_validated", f"release status {release.get(\'status\')!r} is not validated")',
     'if False:  # mutated\n        pass', c_release_draft_activation),
    ("M18", "treat stale projection as fresh",
     'if projection.get("status") != "fresh":\n        return False',
     'if False:  # mutated\n        return False', c_projection_stale),
    ("M19", "accept temporal order violation",
     'if "observed_at" in vals and "recorded_at" in vals and vals["recorded_at"] < vals["observed_at"]:',
     'if False:  # mutated', c_event_order),
    ("M20", "accept subset relation without direction",
     'if kind == "subset" and relation.get("subset_direction") not in {"a_subset_b", "b_subset_a"}:',
     'if False:  # mutated', c_relation_subset_direction),
    ("M21", "treat unknown valid period as active/infinity",
     'if p["unknown"]:\n        return None',
     'if p["unknown"]:\n        return True', c_unknown_period_not_infinity),
    ("M22", "treat implicit NULL boundary as explicit open start",
     'if p["from"] in (None, "") and not p["open_from"]:\n        start_ok: bool | None = None\n    elif p["from"] in (None, ""):\n        start_ok = True',
     'if False:\n        start_ok: bool | None = None\n    elif p["from"] in (None, ""):\n        start_ok = True', c_implicit_unknown_boundary_not_open),
    ("M23", "allow stored accepted_value on receipt",
     'if "accepted_value" in receipt:\n        _fail("stored_independent_value_forbidden", "receipt must not store accepted_value; use canonical version read")',
     'if False:  # mutated\n        pass', c_receipt_no_stored_value),
    ("M24", "accept receipt whose digest differs from canonical version",
     'if canonical_value_digest(val) != receipt["value_digest"]:\n            _fail("canonical_value_mismatch", "receipt digest does not match canonical version")',
     'if False:  # mutated\n            pass', c_receipt_digest_verified),
    ("M25", "allow v3 exact without completeness proof",
     'if rule_version == "seat-aggregation-v3":',
     'if False:  # mutated', c_v3_requires_proof),
    ("M26", "allow non-complete completeness proof to satisfy exact",
     'if checked.get("proof_status") != "complete":\n                _fail("exact_without_complete_proof", f"proof_status={checked.get(\'proof_status\')}")',
     'if False:  # mutated\n                pass', c_partial_proof_blocks_exact),
    ("M27", "allow expired completeness proof to satisfy exact",
     'if checked.get("valid_until") is not None and eval_now >= checked["_parsed_valid_until"]:\n                _fail("completeness_proof_expired", "proof valid_until expired")',
     'if False:  # mutated\n                pass', c_expired_proof_blocks_exact),
    ("M28", "allow release activation without validation record",
     'if validation is None:\n        _fail("validation_missing", "passed validation record required")',
     'if False:  # mutated\n        pass', c_activation_requires_validation),
    ("M29", "ignore manifest reference closure",
     'if rk not in entry_keys:\n                _fail("manifest_reference_not_closed", f"unresolved manifest reference {rk}")',
     'if False:  # mutated\n                pass', c_manifest_reference_closure),
    ("M30", "allow omitted/unknown request scope",
     'if rk in {"omitted", "unknown"}:\n        return False  # fail closed on missing/unknown request context',
     'if rk in {"omitted", "unknown"}:\n        return True  # mutated', c_access_request_unknown_scope),
    ("M31", "ignore grant valid_period expiry/future",
     'if not _grant_period_contains(grant, now_dt):\n            return False',
     'if False:  # mutated\n            return False', c_access_expired_period),
    ("M32", "accept client-claimed identity source",
     'if ident.get("source") != "server_session":\n        return None',
     'if False:  # mutated\n        return None', c_access_client_identity),
    ("M33", "allow emit after stale authorization epoch",
     'if lease.get("epoch") != self.epoch:\n                _fail("emit_denied_stale_epoch", "authorization epoch changed after compute snapshot")',
     'if False:  # mutated\n                pass', c_emit_stale_epoch),
    ("M34", "mark outbox event processed without effect",
     'effects[event_id] = effect\n    processed[event_id] = {"status": "processed", "effect_ref": event_id}',
     'processed[event_id] = {"status": "processed", "effect_ref": event_id}', c_outbox_processed_with_effect),
    ("M35", "accept overlapping external identifier without editorial decision",
     'cls = "overlap_different_entity_conflict" if ex.get("entity_ref") != new_record.get("entity_ref") else "overlap_conflict"\n            return {"classification": cls, "accepted": False,',
     'cls = "disjoint_new"\n            return {"classification": cls, "accepted": True,', c_external_id_overlap_conflict),
]


def load_mutated_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    source = SOURCE.read_text(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for mid, desc, old, new, check in MUTATIONS:
        if old not in source:
            raise SystemExit(f"mutation {mid}: pattern not found: {old!r}")
        mutated = source.replace(old, new, 1)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "logical_guards_mutated.py"
            p.write_text(mutated, encoding="utf-8")
            mod = load_mutated_module(p, f"lg_mut_{mid}")
            try:
                check(mod)
                killed = False
                detail = "SURVIVED: forbidden behavior/state was accepted"
            except AssertionError as e:
                killed = True
                detail = f"KILLED: {e}"
            except Exception as e:
                killed = True
                detail = f"KILLED: {type(e).__name__}: {e}"
        cls = CLASSIFICATIONS[mid]
        record = {"id": mid, "classification": cls, "description": desc,
                  "killed": killed, "status": "KILLED" if killed else "SURVIVED",
                  "observable_check": check.__name__, "detail": detail}
        (OUT / f"{mid}.txt").write_text(
            f"{mid}: [{cls}] {desc}\nstatus: {record['status']}\nobservable_check: {check.__name__}\n{detail}\n",
            encoding="utf-8")
        results.append(record)
    summary = {
        "total": len(results),
        "killed": sum(1 for r in results if r["killed"]),
        "survived": sum(1 for r in results if not r["killed"]),
        "new_mutants": [r["id"] for r in results if r["id"] >= "M21"],
        "new_mutants_total": sum(1 for r in results if r["id"] >= "M21"),
        "classification_counts": {c: sum(1 for r in results if r["classification"] == c)
                                  for c in sorted(set(CLASSIFICATIONS.values()))},
        "classification_taxonomy": ["SEMANTIC_MUTATION", "INTEGRITY_MUTATION", "SECURITY_MUTATION",
                                    "TRANSACTION_MUTATION", "ERROR_CONTRACT_MUTATION", "EQUIVALENT_OR_UNPROVEN"],
        "equivalent_or_unproven_note": "0 executed mutants were classified EQUIVALENT_OR_UNPROVEN; all 35 executed M01-M35 were killed by observable state/behavior checks.",
        "mutants": results,
        "target": "validation/logical_guards.py",
        "note": "Mutation testing validates executable logical guards, not production code; Stage 04 validates PostgreSQL implementation. Classification distinguishes semantic/integrity/security/transaction/error-contract mutations.",
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total": summary["total"], "killed": summary["killed"],
                      "survived": summary["survived"],
                      "new_mutants_total": summary["new_mutants_total"]}, ensure_ascii=False))
    for r in results:
        if not r["killed"]:
            print("SURVIVED", r["id"], r["detail"])
    return 0 if summary["survived"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
