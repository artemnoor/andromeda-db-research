# -*- coding: utf-8 -*-
"""Executable tests for Stage 03 logical guards (contract-level)."""
from __future__ import annotations

import pytest
import logical_guards as G


def test_seat_query_kind_required_no_default():
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_query({"target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})
    assert e.value.code == "missing_query_kind"
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_query({"query_kind": "aggregate_capacity", "target_ids": ["P1"], "context": {"campaign_ref": "C1"}})
    assert e.value.code == "missing_query_context:as_of"


def test_seat_query_accepts_explicit_kind_and_context():
    out = G.validate_seat_query({"query_kind": "pool_capacity", "target_ids": ["P1"],
                                 "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})
    assert out["query_kind"] == "pool_capacity"


def test_exact_requires_complete_union_and_coverage_and_context():
    good = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "exact", "value": 60,
            "completeness": "complete", "union_completeness": "complete",
            "coverage_completeness": "complete", "missing_targets": [],
            "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    G.validate_seat_aggregate_result(good)
    for field, value, code in [
        ("coverage_completeness", "partial", "exact_without_coverage_completeness"),
        ("union_completeness", "unknown", "exact_without_union_completeness"),
        ("missing_targets", ["B"], "exact_with_missing_targets"),
        ("value", None, "exact_invalid_value"),
        ("context", {"campaign_ref": "C1"}, "exact_without_context"),
    ]:
        bad = dict(good)
        bad[field] = value
        with pytest.raises(G.GuardError) as e:
            G.validate_seat_aggregate_result(bad)
        assert e.value.code == code


def test_partial_and_indeterminate_cannot_carry_value():
    base = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "partial_lower_bound",
            "value": None, "lower_bound": 60, "completeness": "known_subset",
            "union_completeness": "complete", "coverage_completeness": "partial",
            "missing_targets": ["B"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    G.validate_seat_aggregate_result(base)
    bad = dict(base, value=60)
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(bad)
    assert e.value.code == "value_not_allowed_for_status"
    ind = dict(base, aggregation_status="indeterminate", lower_bound=None, upper_bound=120, completeness="unknown")
    G.validate_seat_aggregate_result(ind)


def test_allocation_relation_subset_requires_direction():
    good = {"allocation_a_ref": "A", "allocation_b_ref": "B", "overlap_kind": "subset", "subset_direction": "a_subset_b"}
    G.validate_relation_symmetry(good)
    with pytest.raises(G.GuardError) as e:
        G.validate_relation_symmetry(dict(good, subset_direction=None))
    assert e.value.code == "missing_subset_direction"
    with pytest.raises(G.GuardError) as e:
        G.validate_relation_symmetry({"allocation_a_ref": "A", "allocation_b_ref": "A", "overlap_kind": "disjoint"})
    assert e.value.code == "self_relation"


def test_identity_match_proposed_vs_confirmed():
    assert G.validate_identity_match({"target_ref": "T1", "candidate_ref": "X1", "match_status": "proposed", "method": "exact_code"}) == "proposed"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_match({"target_ref": "T1", "candidate_ref": "X1", "match_status": "proposed", "auto_merged": True})
    assert e.value.code == "proposed_mutates_canonical"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_match({"target_ref": "T1", "candidate_ref": "X1", "match_status": "confirmed", "method": "exact_code"})
    assert e.value.code == "missing_evidence"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_match({"target_ref": "T1", "candidate_ref": "X1", "match_status": "confirmed", "evidence_refs": ["EV-1"]})
    assert e.value.code == "missing_decision"
    assert G.validate_identity_match({"target_ref": "T1", "candidate_ref": "X1", "match_status": "confirmed",
                                      "evidence_refs": ["EV-1"], "decision_ref": "D-1", "method": "manual"}) == "confirmed"


def test_identity_merge_cycle_and_unmerge():
    base = G.validate_identity_change({"change_kind": "merge", "source_refs": ["A"], "target_refs": ["B"],
                                       "decision_ref": "D1", "effective_at": "2026-01-01"}, ["A", "B"])
    lineage = base["lineage_after"]
    assert lineage == {"A": "B"}
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_change({"change_kind": "merge", "source_refs": ["B"], "target_refs": ["A"],
                                    "decision_ref": "D2", "effective_at": "2026-01-02"}, ["A", "B"], lineage)
    assert e.value.code == "identity_cycle"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_change({"change_kind": "merge", "source_refs": ["A"], "target_refs": ["B"],
                                    "decision_ref": "D3", "effective_at": "2026-01-03"}, ["A", "B"], lineage)
    assert e.value.code == "already_merged"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_change({"change_kind": "unmerge", "source_refs": ["A"], "target_refs": ["B"],
                                    "decision_ref": "D4", "effective_at": "2026-01-04"}, ["A", "B"])
    assert e.value.code == "unmerge_without_merge"


def test_temporal_intervals_unknown_not_infinity_and_half_open():
    assert G.boundary_state(None, False) == "unknown"
    assert G.boundary_state(None, True) == "open"
    assert G.validate_interval("2026-01-01", "2026-01-01")["empty"] is True
    with pytest.raises(G.GuardError) as e:
        G.validate_interval("2026-01-02", "2026-01-01")
    assert e.value.code == "invalid_interval"
    with pytest.raises(G.GuardError) as e:
        G.boundary_state("2026-01-01", True)
    assert e.value.code == "open_with_value"
    assert G.boundary_state(None, False) != "open"


def test_bitemporal_retro_correction_and_no_observation_fallback():
    versions = [
        {"id": "v1", "value": 500000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
         "recorded_at": "2026-05-01T00:00:00+00:00", "observed_at": "2026-02-01T00:00:00+00:00"},
        {"id": "v2", "value": 520000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
         "recorded_at": "2026-09-10T00:00:00+00:00", "supersedes": "v1"},
    ]
    assert G.bitemporal_value_at(versions, "2026-03-01", "2026-06-01T00:00:00+00:00") == 500000
    assert G.bitemporal_value_at(versions, "2026-03-01", "2026-10-01T00:00:00+00:00") == 520000
    # Before recorded_at, even observed_at exists, not known
    assert G.bitemporal_value_at(versions, "2026-03-01", "2026-04-01T00:00:00+00:00") is None
    # Half-open boundary: valid_to excluded
    assert G.bitemporal_value_at(versions, "2027-01-01", "2026-10-01T00:00:00+00:00") is None


def test_event_order_same_day_and_timezone():
    out = G.validate_event_ordering(observed_at="2026-09-01T09:00:00+03:00",
                                    recorded_at="2026-09-01T10:00:00+03:00",
                                    decided_at="2026-09-01T11:00:00+03:00",
                                    published_at="2026-09-01T12:00:00+03:00")
    assert out["published_at"].hour == 9  # 12:00+03 = 09:00 UTC
    with pytest.raises(G.GuardError) as e:
        G.validate_event_ordering(observed_at="2026-09-01T12:00:00+00:00", recorded_at="2026-09-01T10:00:00+00:00")
    assert e.value.code == "temporal_order_violation"
    with pytest.raises(G.GuardError) as e:
        G.validate_event_ordering(observed_at="2026-09-01T09:00:00", recorded_at="2026-09-01T10:00:00")
    assert e.value.code == "naive_observed_at"


def test_fact_acceptance_requires_basis_decision_period():
    fact = {"subject_ref": "T", "predicate": "price", "accepted_value": 699000, "claim_refs": ["C1"],
            "decision_ref": "D1", "valid_period": {"from": "2026-01-01", "to": "2027-01-01"}}
    G.validate_fact_acceptance(fact)
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(fact, decision_ref=None))
    assert e.value.code == "missing_decision"
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(fact, claim_refs=[]))
    assert e.value.code == "missing_claims"
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(fact, valid_period=None))
    assert e.value.code == "missing_valid_period"


def test_idempotency_replay_and_conflict():
    store = {}
    assert G.idempotency_decide(store, "ingest", "k1", "digest-A") == ("new", None)
    G.idempotency_complete(store, "ingest", "k1", {"run": 1})
    assert G.idempotency_decide(store, "ingest", "k1", "digest-A") == ("replay", {"run": 1})
    with pytest.raises(G.GuardError) as e:
        G.idempotency_decide(store, "ingest", "k1", "digest-B")
    assert e.value.code == "idempotency_conflict"


def test_access_revocation_and_filter_rows():
    grant = {"status": "active", "permission": "read", "organization": "ORG-A", "release": "R1"}
    rows = [{"organization": "ORG-A", "release": "R1", "id": 1},
            {"organization": "ORG-B", "release": "R1", "id": 2}]
    assert len(G.filter_visible_rows(grant, rows)) == 1
    grant2 = dict(grant, status="revoked")
    assert G.filter_visible_rows(grant2, rows) == []
    assert G.access_allowed(grant, {"operation": "read", "scope": {"organization": "ORG-A", "release": "R1"}})
    assert not G.access_allowed(grant, {"operation": "write", "scope": {"organization": "ORG-A"}})
    assert not G.access_allowed(grant2, {"operation": "read", "scope": {"organization": "ORG-A"}})


def test_editorial_optimistic_stale_base():
    assert G.validate_editorial_base("v1", "v1") is True
    with pytest.raises(G.GuardError) as e:
        G.validate_editorial_base("v1", "v2")
    assert e.value.code == "stale_base_version"


def test_extension_definition_and_typed_value():
    d = {"extension_key": "x", "extension_kind": "property", "definition": "desc", "applies_to": "cur.plan_component",
         "version": "1", "status": "approved", "approved_by_decision_ref": "D1", "conceptual_type": "integer"}
    G.validate_extension_definition(d)
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, approved_by_decision_ref=None))
    assert e.value.code == "missing_decision"
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, conceptual_type=None))
    assert e.value.code == "missing_conceptual_type"
    val = {"extension_definition_ref": "D1", "owner_ref": "cur.plan_component:1", "value_integer": 5, "unit": "hours"}
    G.validate_typed_extension_value(val, d)
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value({"extension_definition_ref": "D1", "owner_ref": "x", "value_text": "5"}, d)
    assert e.value.code == "type_mismatch"
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value({"extension_definition_ref": "D1", "owner_ref": "x", "value_integer": 5}, d)
    assert e.value.code == "missing_unit"
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value({"extension_definition_ref": "D1", "owner_ref": "x", "value_integer": 5, "value_text": "5", "unit": "h"}, d)
    assert e.value.code == "invalid_typed_value"
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(val, dict(d, status="proposed"))
    assert e.value.code == "unapproved_definition"


def test_release_activation_atomic_one_active_and_history():
    rel1 = {"id": "R1", "status": "validated", "manifest_digest": "abc", "manifest_complete": True}
    rel2 = {"id": "R2", "status": "validated", "manifest_digest": "def", "manifest_complete": True}
    acts = G.activate_release([], rel1, "site", "org:A", "2026-01-01T10:00:00+00:00")
    assert len(acts) == 1 and acts[0]["status"] == "active"
    acts2 = G.activate_release(acts, rel2, "site", "org:A", "2026-01-02T10:00:00+00:00")
    assert len(acts2) == 2
    assert sum(1 for a in acts2 if a["status"] == "active" and a["channel"] == "site" and a["scope"] == "org:A") == 1
    assert acts2[0]["status"] == "completed" and acts2[1]["status"] == "active"
    # rollback as new activation retains history
    acts3 = G.activate_release(acts2, rel1, "site", "org:A", "2026-01-03T10:00:00+00:00")
    assert len(acts3) == 3 and acts3[-1]["release_ref"] == "R1"
    with pytest.raises(G.GuardError) as e:
        G.activate_release(acts, {"id": "R3", "status": "draft", "manifest_digest": "x"}, "site", "org:A", "2026-01-04T10:00:00+00:00")
    assert e.value.code == "release_not_validated"
    with pytest.raises(G.GuardError) as e:
        G.activate_release(acts, {"id": "R4", "status": "validated", "manifest_digest": "x", "manifest_complete": False}, "site", "org:A", "2026-01-04T10:00:00+00:00")
    assert e.value.code == "manifest_incomplete"


def test_projection_freshness():
    p = {"status": "fresh", "source_digest": "d1", "authorization_version": "a1"}
    assert G.projection_is_fresh(p, "d1", "a1")
    assert not G.projection_is_fresh(p, "d2", "a1")
    assert not G.projection_is_fresh(p, "d1", "a2")
    assert not G.projection_is_fresh(dict(p, status="stale"), "d1", "a1")
