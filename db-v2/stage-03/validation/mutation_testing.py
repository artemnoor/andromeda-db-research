# -*- coding: utf-8 -*-
"""Targeted mutation tests for Stage 03 executable logical guards.

Each mutant removes/changes one critical check in logical_guards.py in an
isolated temp copy. A mutant is killed if the corresponding negative behavior
check fails to reject/wrongly behaves. Mutants that survive are reported as
survived (not hidden). No repository files are modified.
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


def expect_guard_code(g, fn, expected_code, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except g.GuardError as e:
        if e.code == expected_code:
            return
        raise AssertionError(f"expected GuardError code {expected_code}, got {e.code}")
    raise AssertionError(f"guard did not reject; expected {expected_code}")


def c_missing_query_kind(g):
    expect_guard_code(g, g.validate_seat_query, "missing_query_kind",
                      {"target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})


def c_unsupported_query_kind(g):
    expect_guard_code(g, g.validate_seat_query, "unsupported_query_kind",
                      {"query_kind": "made_up", "target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})


def c_missing_campaign(g):
    expect_guard_code(g, g.validate_seat_query, "missing_query_context:campaign_ref",
                      {"query_kind": "pool_capacity", "target_ids": ["P1"], "context": {"as_of": "2026-06-01"}})


def c_bad_as_of(g):
    expect_guard_code(g, g.validate_seat_query, "invalid_query_context:as_of",
                      {"query_kind": "pool_capacity", "target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "not-a-date"}})


def c_exact_partial_coverage(g):
    result = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "exact", "value": 60,
              "completeness": "complete", "union_completeness": "complete",
              "coverage_completeness": "partial", "missing_targets": ["B"],
              "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    expect_guard_code(g, g.validate_seat_aggregate_result, "exact_without_coverage_completeness", result)


def c_value_for_partial(g):
    result = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "partial_lower_bound",
              "value": 60, "lower_bound": 60, "completeness": "known_subset",
              "union_completeness": "complete", "coverage_completeness": "partial",
              "missing_targets": ["B"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    expect_guard_code(g, g.validate_seat_aggregate_result, "value_not_allowed_for_status", result)


def c_identity_confirmed_no_decision(g):
    expect_guard_code(g, g.validate_identity_match, "missing_decision",
                      {"target_ref": "T1", "candidate_ref": "X1", "match_status": "confirmed",
                       "evidence_refs": ["EV-1"]})


def c_proposed_mutates(g):
    expect_guard_code(g, g.validate_identity_match, "proposed_mutates_canonical",
                      {"target_ref": "T1", "candidate_ref": "X1", "match_status": "proposed",
                       "auto_merged": True})


def c_interval_reversed(g):
    expect_guard_code(g, g.validate_interval, "invalid_interval", "2026-01-02", "2026-01-01")


def c_bitemporal_no_fallback(g):
    versions = [{"id": "v1", "value": 500000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
                 "recorded_at": "2026-05-01T00:00:00+00:00", "observed_at": "2026-02-01T00:00:00+00:00"}]
    if g.bitemporal_value_at(versions, "2026-03-01", "2026-04-01T00:00:00+00:00") is not None:
        raise AssertionError("unknown knowledge time fell back to observed_at")
    # also ensure no accepted fact without decision
    fact = {"subject_ref": "T", "predicate": "price", "accepted_value": 1, "claim_refs": ["C1"],
            "decision_ref": "D1", "valid_period": {"from": "2026-01-01", "to": "2027-01-01"}}
    expect_guard_code(g, g.validate_fact_acceptance, "missing_decision", dict(fact, decision_ref=None))


def c_event_order(g):
    expect_guard_code(g, g.validate_event_ordering, "temporal_order_violation",
                      observed_at="2026-09-01T12:00:00+00:00", recorded_at="2026-09-01T10:00:00+00:00")


def c_idempotency_conflict(g):
    store = {("ingest", "k1"): {"digest": "A", "value": 1}}
    expect_guard_code(g, g.idempotency_decide, "idempotency_conflict", store, "ingest", "k1", "B")


def c_access_revoked(g):
    grant = {"status": "revoked", "permission": "read", "organization": "ORG-A", "release": "R1"}
    rows = [{"organization": "ORG-A", "release": "R1", "id": 1}]
    if g.filter_visible_rows(grant, rows) != []:
        raise AssertionError("revoked grant still exposes rows")
    if g.access_allowed(grant, {"operation": "read", "scope": {"organization": "ORG-A"}}):
        raise AssertionError("revoked grant still allowed")


def c_editorial_stale(g):
    expect_guard_code(g, g.validate_editorial_base, "stale_base_version", "v1", "v2")


def c_extension_approval(g):
    d = {"extension_key": "x", "extension_kind": "property", "definition": "desc",
         "applies_to": "cur.plan_component", "version": "1", "status": "approved",
         "approved_by_decision_ref": None, "conceptual_type": "integer"}
    expect_guard_code(g, g.validate_extension_definition, "missing_decision", d)


def c_extension_type_mismatch(g):
    d = {"extension_key": "x", "extension_kind": "property", "definition": "desc",
         "applies_to": "cur.plan_component", "version": "1", "status": "approved",
         "approved_by_decision_ref": "D1", "conceptual_type": "integer"}
    val = {"extension_definition_ref": "D1", "owner_ref": "x", "value_text": "5"}
    expect_guard_code(g, g.validate_typed_extension_value, "type_mismatch", val, d)


def c_release_draft_activation(g):
    acts = [{"channel": "site", "scope": "org:A", "status": "active", "activation_id": "a1"}]
    rel = {"id": "R3", "status": "draft", "manifest_digest": "x", "manifest_complete": True}
    expect_guard_code(g, g.activate_release, "release_not_validated", acts, rel, "site", "org:A", "2026-01-01T00:00:00+00:00")


def c_projection_stale(g):
    p = {"status": "stale", "source_digest": "d1", "authorization_version": "a1"}
    if g.projection_is_fresh(p, "d1", "a1"):
        raise AssertionError("stale projection treated fresh")


def c_relation_subset_direction(g):
    expect_guard_code(g, g.validate_relation_symmetry, "missing_subset_direction",
                      {"allocation_a_ref": "A", "allocation_b_ref": "B", "overlap_kind": "subset"})


MUTATIONS = [
    ("M01", "omit required query_kind presence check",
     'if "query_kind" not in query or query_kind is None or (isinstance(query_kind, str) and not query_kind.strip()):',
     'if False:  # mutated', c_missing_query_kind),
    ("M02", "accept unsupported query_kind",
     'if not isinstance(query_kind, str) or query_kind not in ALLOWED_QUERY_KINDS:',
     'if False:  # mutated', c_unsupported_query_kind),
    ("M03", "accept missing campaign_ref context",
     'if campaign in (None, "", "unknown") or "unknown" in str(campaign).strip().lower() and len(str(campaign)) < 16:',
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
    ("M10", "allow knowledge query fallback to unrecorded future version",
     'if rec is None or rec > known:  # no fallback to observed_at/created_at',
     'if False:  # mutated', c_bitemporal_no_fallback),
    ("M11", "accept fact without decision/policy",
     'if not fact.get("decision_ref") and not fact.get("policy_ref"):',
     'if False:  # mutated', c_event_order if False else None),
    ("M12", "ignore idempotency payload conflict",
     'if store[k]["digest"] != payload_digest:',
     'if False:  # mutated', c_idempotency_conflict),
    ("M13", "allow revoked access grant",
     'if grant.get("status") != "active":',
     'if False:  # mutated', c_access_revoked),
    ("M14", "accept stale editorial base version",
     'if str(base_version) != str(current_version):',
     'if False:  # mutated', c_editorial_stale),
    ("M15", "approve extension without decision",
     'if defn["status"] == "approved" and not defn.get("approved_by_decision_ref"):',
     'if False:  # mutated', c_extension_approval),
    ("M16", "accept extension typed value type mismatch",
     'if ctype in mapping and present[0] != mapping[ctype]:',
     'if False:  # mutated', c_extension_type_mismatch),
    ("M17", "activate draft release",
     'if not isinstance(release, dict) or release.get("status") not in ("validated", "active"):',
     'if False:  # mutated', c_release_draft_activation),
    ("M18", "treat stale projection as fresh",
     'if projection.get("status") != "fresh":',
     'if False:  # mutated', c_projection_stale),
    ("M19", "accept temporal order violation",
     'if "observed_at" in vals and "recorded_at" in vals and vals["recorded_at"] < vals["observed_at"]:',
     'if False:  # mutated', c_event_order),
    ("M20", "accept subset relation without direction",
     'if kind == "subset" and relation.get("subset_direction") not in {"a_subset_b", "b_subset_a"}:',
     'if False:  # mutated', c_relation_subset_direction),
]

# fix M11 check function explicitly (accept fact without decision)
def c_fact_no_decision(g):
    fact = {"subject_ref": "T", "predicate": "price", "accepted_value": 1, "claim_refs": ["C1"],
            "decision_ref": None, "valid_period": {"from": "2026-01-01", "to": "2027-01-01"}}
    expect_guard_code(g, g.validate_fact_acceptance, "missing_decision", fact)

for i, (mid, desc, old, new, check) in enumerate(MUTATIONS):
    if mid == "M11":
        MUTATIONS[i] = (mid, desc, old, new, c_fact_no_decision)
# c_bitemporal_no_fallback also checks fact acceptance; if M10 mutates bitemporal only fact check still passes; scenario checks both -> killed due bitemporal.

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
                detail = "SURVIVED: forbidden behavior was accepted"
            except AssertionError as e:
                killed = True
                detail = f"KILLED: {e}"
            except Exception as e:
                killed = True
                detail = f"KILLED: {type(e).__name__}: {e}"
        (OUT / f"{mid}.txt").write_text(f"{mid}: {desc}\n{detail}\n", encoding="utf-8")
        results.append({"id": mid, "description": desc, "killed": killed, "detail": detail})
    summary = {
        "total": len(results),
        "killed": sum(1 for r in results if r["killed"]),
        "survived": sum(1 for r in results if not r["killed"]),
        "mutants": results,
        "target": "validation/logical_guards.py",
        "note": "Mutation testing validates executable guard tests, not production code; Stage 04 validates PostgreSQL implementation.",
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total": summary["total"], "killed": summary["killed"], "survived": summary["survived"]}, ensure_ascii=False))
    for r in results:
        if not r["killed"]:
            print("SURVIVED", r["id"], r["detail"])
    return 0 if summary["survived"] == 0 else 1

if __name__ == "__main__":
    raise SystemExit(main())
