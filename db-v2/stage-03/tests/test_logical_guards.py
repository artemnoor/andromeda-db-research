# -*- coding: utf-8 -*-
"""Executable tests for Stage 03.1 logical guards (core contract checks)."""
from __future__ import annotations

import pytest
import logical_guards as G
from stage031_helpers import (
    default_manifest, explicit, identity, make_extension_definition, make_extension_value,
    make_exact_v3, make_grant, make_manifest_entry, make_proof, make_receipt,
    make_receipt_command, make_release, make_request, make_validation, scope, sha,
)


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
            "rule_version": "seat-aggregation-v2",
            "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    G.validate_seat_aggregate_result(good)
    for field, value, code in [
        ("coverage_completeness", "partial", "exact_without_coverage_completeness"),
        ("union_completeness", "unknown", "exact_without_union_completeness"),
        ("missing_targets", ["B"], "exact_with_missing_targets"),
        ("value", None, "exact_invalid_value"),
        ("context", {"campaign_ref": "C1"}, "exact_without_context"),
        ("rule_version", None, "invalid_rule_version"),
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
            "missing_targets": ["B"], "rule_version": "seat-aggregation-v2",
            "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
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
                                       "decision_ref": "D1", "effective_at": "2026-01-01T00:00:00+00:00"}, ["A", "B"])
    lineage = base["lineage_after"]
    assert lineage == {"A": "B"}
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_change({"change_kind": "merge", "source_refs": ["B"], "target_refs": ["A"],
                                    "decision_ref": "D2", "effective_at": "2026-01-02T00:00:00+00:00"}, ["A", "B"], lineage)
    assert e.value.code == "identity_cycle"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_change({"change_kind": "merge", "source_refs": ["A"], "target_refs": ["B"],
                                    "decision_ref": "D3", "effective_at": "2026-01-03T00:00:00+00:00"}, ["A", "B"], lineage)
    assert e.value.code == "already_merged"
    with pytest.raises(G.GuardError) as e:
        G.validate_identity_change({"change_kind": "unmerge", "source_refs": ["A"], "target_refs": ["B"],
                                    "decision_ref": "D4", "effective_at": "2026-01-04T00:00:00+00:00"}, ["A", "B"])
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
    assert G.validate_interval(None, None, from_open=True, to_open=True)["state"] == "open"
    assert G.validate_interval(None, None)["state"] == "partial"


def test_bitemporal_retro_correction_and_no_observation_fallback():
    versions = [
        {"id": "v1", "value": 500000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
         "recorded_at": "2026-05-01T00:00:00+00:00", "observed_at": "2026-02-01T00:00:00+00:00"},
        {"id": "v2", "value": 520000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
         "recorded_at": "2026-09-10T00:00:00+00:00", "supersedes": "v1"},
    ]
    assert G.bitemporal_value_at(versions, "2026-03-01", "2026-06-01T00:00:00+00:00")["value"] == 500000
    assert G.bitemporal_value_at(versions, "2026-03-01", "2026-10-01T00:00:00+00:00")["value"] == 520000
    assert G.bitemporal_value_at(versions, "2026-03-01", "2026-04-01T00:00:00+00:00")["status"] == "unknown"
    assert G.bitemporal_value_at(versions, "2027-01-01", "2026-10-01T00:00:00+00:00")["status"] == "unknown"


def test_event_order_same_day_and_timezone():
    out = G.validate_event_ordering(observed_at="2026-09-01T09:00:00+03:00",
                                    recorded_at="2026-09-01T10:00:00+03:00",
                                    decided_at="2026-09-01T11:00:00+03:00",
                                    published_at="2026-09-01T12:00:00+03:00")
    assert out["published_at"].hour == 9
    with pytest.raises(G.GuardError) as e:
        G.validate_event_ordering(observed_at="2026-09-01T12:00:00+00:00", recorded_at="2026-09-01T10:00:00+00:00")
    assert e.value.code == "temporal_order_violation"
    with pytest.raises(G.GuardError) as e:
        G.validate_event_ordering(observed_at="2026-09-01T09:00:00", recorded_at="2026-09-01T10:00:00")
    assert e.value.code == "naive_observed_at"


def test_fact_acceptance_command_decision_claims_period():
    cmd = make_receipt_command()
    G.validate_fact_acceptance(cmd)
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(cmd, decision_ref=None))
    assert e.value.code == "missing_decision"
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(cmd, claim_refs=[]))
    assert e.value.code == "missing_claims"
    with pytest.raises(G.GuardError) as e:
        G.validate_fact_acceptance(dict(cmd, valid_period=None))
    assert e.value.code == "missing_valid_period"


def test_idempotency_replay_conflict_and_rollback():
    store = {}
    assert G.execute_local_idempotent(store, "ingest", "k1", "digest-A", lambda: {"run": 1}) == ("new", {"run": 1})
    assert G.execute_local_idempotent(store, "ingest", "k1", "digest-A", lambda: {"run": 2}) == ("replay", {"run": 1})
    with pytest.raises(G.GuardError) as e:
        G.execute_local_idempotent(store, "ingest", "k1", "digest-B", lambda: {"run": 3})
    assert e.value.code == "idempotency_conflict"
    assert store[("ingest", "k1")]["result"] == {"run": 1}

    def boom():
        raise RuntimeError("effect failed")
    with pytest.raises(RuntimeError):
        G.execute_local_idempotent(store, "roll", "k1", "d", boom)
    assert ("roll", "k1") not in store
    assert G.execute_local_idempotent(store, "roll", "k1", "d", lambda: "ok") == ("new", "ok")


def test_access_explicit_allow_and_revoked_deny():
    grant = make_grant()
    ident = identity()
    rows = [
        {"organization": "ORG-A", "module": "admission", "object": "P1", "release": "R1", "status": "published", "id": 1},
        {"organization": "ORG-B", "module": "admission", "object": "P1", "release": "R1", "status": "published", "id": 2},
    ]
    assert len(G.filter_visible_rows(grant, rows, now="2026-03-01T00:00:00+00:00", identity=ident)) == 1
    assert G.access_allowed(grant, make_request(ident=ident))
    assert not G.access_allowed(grant, make_request(operation="write", ident=ident))
    assert not G.filter_visible_rows(dict(grant, status="revoked"), rows, now="2026-03-01T00:00:00+00:00", identity=ident)
    assert not G.access_allowed(dict(grant, status="revoked"), make_request(ident=ident))


def test_editorial_optimistic_stale_base():
    assert G.validate_editorial_base("v1", "v1") is True
    with pytest.raises(G.GuardError) as e:
        G.validate_editorial_base("v1", "v2")
    assert e.value.code == "stale_base_version"


def test_extension_definition_and_typed_value():
    d = make_extension_definition(status="approved", approved_by_decision_ref="D1")
    G.validate_extension_definition(d, allowed_components={"cur.plan_component"})
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, approved_by_decision_ref=None), allowed_components={"cur.plan_component"})
    assert e.value.code == "missing_decision"
    with pytest.raises(G.GuardError) as e:
        G.validate_extension_definition(dict(d, conceptual_type=None), allowed_components={"cur.plan_component"})
    assert e.value.code == "missing_conceptual_type"
    val = make_extension_value()
    G.validate_typed_extension_value(val, d, allowed_components={"cur.plan_component"})
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(make_extension_value(value_text="5", value_integer=None), d, allowed_components={"cur.plan_component"})
    assert e.value.code == "type_mismatch"
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(make_extension_value(unit=None), d, allowed_components={"cur.plan_component"})
    assert e.value.code == "missing_unit"
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(make_extension_value(value_text="5"), d, allowed_components={"cur.plan_component"})
    assert e.value.code == "invalid_typed_value"
    with pytest.raises(G.GuardError) as e:
        G.validate_typed_extension_value(val, dict(d, status="proposed"), allowed_components={"cur.plan_component"})
    assert e.value.code == "unapproved_definition"


def test_release_activation_requires_validation_manifest_and_one_active():
    entries = default_manifest()
    rel1 = make_release("R1", "rk1", "validated", entries)
    rel2 = make_release("R2", "rk2", "validated", entries)
    val1 = make_validation(rel1, entries)
    val2 = make_validation(rel2, entries)
    acts = G.activate_release([], rel1, "site", "org:A", "2026-01-01T10:00:00+00:00",
                              validation=val1, manifest_entries=entries, required_components=["core.organization"])
    assert len(acts) == 1 and acts[0]["status"] == "active"
    acts2 = G.activate_release(acts, rel2, "site", "org:A", "2026-01-02T10:00:00+00:00",
                               validation=val2, manifest_entries=entries, required_components=["core.organization"])
    assert len(acts2) == 2
    assert sum(1 for a in acts2 if a["status"] == "active" and a["channel"] == "site" and a["scope"] == "org:A") == 1
    assert acts2[0]["status"] == "completed" and acts2[1]["status"] == "active"
    assert rel1["status"] == "validated" and rel2["status"] == "validated"
    acts3 = G.activate_release(acts2, rel1, "site", "org:A", "2026-01-03T10:00:00+00:00",
                               validation=val1, manifest_entries=entries, required_components=["core.organization"])
    assert len(acts3) == 3 and acts3[-1]["release_ref"] == "R1"
    with pytest.raises(G.GuardError) as e:
        G.activate_release(acts, make_release("R3", "rk3", "draft", entries), "site", "org:A",
                           "2026-01-04T10:00:00+00:00", validation=make_validation(make_release("R3", "rk3", "validated", entries), entries),
                           manifest_entries=entries, required_components=["core.organization"])
    assert e.value.code == "release_not_validated"
    with pytest.raises(G.GuardError) as e:
        G.activate_release(acts, rel1, "site", "org:A", "2026-01-04T10:00:00+00:00",
                           manifest_entries=entries, required_components=["core.organization"])
    assert e.value.code == "validation_missing"


def test_projection_freshness():
    p = {"status": "fresh", "source_digest": "d1", "authorization_version": "a1"}
    assert G.projection_is_fresh(p, "d1", "a1")
    assert not G.projection_is_fresh(p, "d2", "a1")
    assert not G.projection_is_fresh(p, "d1", "a2")
    assert not G.projection_is_fresh(dict(p, status="stale"), "d1", "a1")
