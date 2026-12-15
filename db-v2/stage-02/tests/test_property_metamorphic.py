# -*- coding: utf-8 -*-
"""Property-based and metamorphic tests with fixed/derandomized seeds."""
from __future__ import annotations

import copy
import json
import random

from hypothesis import given, settings, strategies as st

from place_aggregation import aggregate_places
from requirement_engine import evaluate_rule_set
from temporal_identity import (
    bitemporal_value_at,
    candidate_match,
    dedupe_observations,
    known_at,
    retro_correct,
    value_at,
)

CTX = {"campaign_ref": "C1", "as_of": "2026-06-01"}


def _alloc(id, qty, targets, *, sem="dedicated_allocation", kind=None, scope="offering",
           campaign="C1", status="accepted", period=None, beneficiaries=None, **kw):
    d = {
        "id": id,
        "seat_semantics": sem,
        "quantity": qty,
        "quantity_semantics": "official_asserted",
        "distribution_kind": kind or ("shared_pool" if sem == "pool_capacity" else "independent"),
        "target_scope_type": scope,
        "target_refs": list(targets),
        "campaign_ref": campaign,
        "status": status,
        "valid_from": (period or {"valid_from": "2026-01-01", "valid_to": "2027-01-01"})["valid_from"],
        "valid_to": (period or {"valid_from": "2026-01-01", "valid_to": "2027-01-01"})["valid_to"],
    }
    if beneficiaries is not None:
        d["beneficiary_refs"] = list(beneficiaries)
    d.update(kw)
    return d


def _rel(a, b, kind, **kw):
    d = {"id": f"r:{a}:{b}:{kind}", "allocation_a_ref": a, "allocation_b_ref": b,
         "overlap_kind": kind, "status": "accepted", "valid_from": "2026-01-01", "valid_to": "2027-01-01"}
    d.update(kw)
    return d


def _q(targets, kind="aggregate_capacity", ctx=None):
    return {"query_kind": kind, "target_ids": list(targets), "context": dict(ctx or CTX)}


def test_repeated_pool_link_does_not_increase_places():
    allocations = [
        _alloc("P", 100, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool", beneficiaries=["O1", "O2"])
    ]
    one = aggregate_places(allocations, _q(["O1", "O2"]))
    two = aggregate_places(allocations + copy.deepcopy(allocations), _q(["O1", "O2"]))
    assert (one["status"], one["value"]) == (two["status"], two["value"]) == ("exact", 100)


def test_repeated_relation_does_not_change_result():
    allocations = [_alloc("A", 60, ["O1"]), _alloc("B", 40, ["O2"])]
    rel = _rel("A", "B", "disjoint")
    one = aggregate_places(allocations, _q(["O1", "O2"]), [rel])
    two = aggregate_places(allocations, _q(["O1", "O2"]), [rel, copy.deepcopy(rel)])
    assert (one["status"], one["value"]) == (two["status"], two["value"]) == ("exact", 100)


def test_same_code_does_not_merge_programs():
    c1 = candidate_match("program:a", "ext:01.03.02", "exact_code", evidence=[], decision=None)
    c2 = candidate_match("program:b", "ext:01.03.02", "exact_code", evidence=[], decision=None)
    assert c1["match_status"] == c2["match_status"] == "proposed"
    assert c1["target_ref"] != c2["target_ref"]


def test_same_value_does_not_prove_identity_or_merge_allocations():
    # Two distinct allocation assertions with equal quantity are not merged.
    allocations = [_alloc("A", 50, ["O1"]), _alloc("B", 50, ["O1"])]
    r = aggregate_places(allocations, _q(["O1"]))
    assert r["status"] == "indeterminate" and set(r["included"]) == {"A", "B"}


def test_adding_unrelated_university_does_not_change_places():
    base = [_alloc("P", 70, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool", beneficiaries=["O1"])]
    extra = [_alloc("Q", 30, ["U2-P1"], sem="pool_capacity", kind="shared_pool", scope="pool", beneficiaries=["U2-O1"])]
    r1 = aggregate_places(base, _q(["O1"]))
    r2 = aggregate_places(base + extra, _q(["O1"]))
    assert (r1["status"], r1["value"]) == (r2["status"], r2["value"]) == ("exact", 70)


@settings(max_examples=50, derandomize=True, database=None, deadline=None)
@given(
    qs=st.lists(st.integers(min_value=0, max_value=500), min_size=1, max_size=5),
    seed=st.integers(min_value=0, max_value=2**31 - 1),
)
def test_metamorphic_permutation_disjoint(qs, seed):
    allocations = [_alloc(f"A{i}", q, [f"O{i}"]) for i, q in enumerate(qs)]
    overlaps = [_rel(f"A{i}", f"A{j}", "disjoint") for i in range(len(qs)) for j in range(i + 1, len(qs))]
    query = _q([f"O{i}" for i in range(len(qs))])
    expected = sum(qs)
    for _ in range(2):
        rng = random.Random(seed)
        shuffled = copy.deepcopy(allocations)
        shuffled_rel = copy.deepcopy(overlaps)
        rng.shuffle(shuffled)
        rng.shuffle(shuffled_rel)
        r = aggregate_places(shuffled, query, shuffled_rel)
        assert (r["status"], r["value"]) == ("exact", expected)


@settings(max_examples=30, derandomize=True, database=None, deadline=None)
@given(
    q1=st.integers(min_value=0, max_value=100),
    q2=st.integers(min_value=0, max_value=100),
    seed=st.integers(min_value=0, max_value=2**31 - 1),
)
def test_metamorphic_contradiction_never_resolved_by_order(q1, q2, seed):
    if q1 == q2:
        q2 = q1 + 1
    allocations = [_alloc("A", q1, ["O1"]), _alloc("B", q2, ["O2"])]
    rels = [_rel("A", "B", "disjoint"), _rel("A", "B", "equal", id="r:equal")]
    rng = random.Random(seed)
    for _ in range(2):
        a = copy.deepcopy(allocations)
        r = copy.deepcopy(rels)
        rng.shuffle(a)
        rng.shuffle(r)
        res = aggregate_places(a, _q(["O1", "O2"]), r)
        assert res["status"] == "conflict"


@settings(max_examples=40, derandomize=True, database=None, deadline=None)
@given(q1=st.integers(min_value=0, max_value=100))
def test_property_unknown_never_becomes_known(q1):
    allocations = [_alloc("A", q1, ["O1"]), _alloc("B", {"status": "unknown"}, ["O2"])]
    r = aggregate_places(allocations, _q(["O1", "O2"]), [_rel("A", "B", "disjoint")])
    assert r["value"] is None and r["lower_bound"] == q1 and r["status"] == "partial_lower_bound"


@settings(max_examples=30, derandomize=True, database=None, deadline=None)
@given(q1=st.integers(min_value=0, max_value=100), q2=st.integers(min_value=0, max_value=100))
def test_property_campaigns_never_mixed(q1, q2):
    allocations = [_alloc("A", q1, ["O1"], campaign="C1"), _alloc("B", q2, ["O1"], campaign="C2")]
    r1 = aggregate_places(allocations, _q(["O1"], "dedicated_allocation", {"campaign_ref": "C1", "as_of": "2026-06-01"}))
    r2 = aggregate_places(allocations, _q(["O1"], "dedicated_allocation", {"campaign_ref": "C2", "as_of": "2026-06-01"}))
    assert r1["value"] == q1 and r2["value"] == q2


@settings(max_examples=30, derandomize=True, database=None, deadline=None)
@given(q=st.integers(min_value=0, max_value=100))
def test_property_exact_requires_disjoint_proof(q):
    allocations = [_alloc("A", q, ["O1"]), _alloc("B", q, ["O2"])]
    r = aggregate_places(allocations, _q(["O1", "O2"]))
    assert r["status"] == "indeterminate" and r["value"] is None


def test_historical_correction_preserves_past_knowledge():
    old = {"id": "v1", "value": 100, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
           "status": "accepted", "recorded_at": "2026-01-02T00:00:00+00:00"}
    versions = retro_correct([old], {"id": "v2", "value": 200, "valid_from": "2026-01-01",
                                     "valid_to": "2027-01-01", "status": "accepted",
                                     "recorded_at": "2026-09-10T00:00:00+00:00"})
    assert bitemporal_value_at(versions, "2026-03-01", "2026-06-01T00:00:00+00:00")["value"] == 100
    assert bitemporal_value_at(versions, "2026-03-01", "2026-10-01T00:00:00+00:00")["value"] == 200


def test_same_value_same_scope_does_not_create_identity():
    from temporal_identity import candidate_match as cm
    assert cm("discipline:a", "discipline:b", "same_name")["auto_merged"] is False


def test_same_source_does_not_make_fact_true():
    from conftest import load_fixture, issues_for
    data = load_fixture("provenance.json")
    # Evidence exists for both claims, but available evidence on the conflicting
    # claim is missing; the fact still needs decision and the conflict remains.
    assert issues_for(data) == []
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    assert fact["properties"]["decision_ref"] == "decision:x:price"


def test_independent_exceptions_are_not_suppressed_by_priority():
    rs = {"id": "R", "rule_set_ref": "R", "campaign_ref": "C1", "status": "published",
          "root_node_ref": "N1", "scope_refs": ["D1"], "applicant_category_ref": None}
    nodes = [
        {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0, "rule_set_ref": "R"},
        {"id": "N2", "parent_node_ref": "N1", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 1, "rule_set_ref": "R"},
        {"id": "N3", "parent_node_ref": "N1", "node_kind": "exam", "exam_ref": "y", "minimum_score": 50, "ordinal": 2, "rule_set_ref": "R"},
    ]
    ex = [
        {"id": "WAIVE_X", "rule_set_ref": "R", "exception_kind": "waive", "target_node_ref": "N2", "applicant_category_ref": "*", "priority": 10, "source_ref": "EV-008"},
        {"id": "LOWER_Y", "rule_set_ref": "R", "exception_kind": "lower_minimum", "target_node_ref": "N3", "applicant_category_ref": "*", "priority": 1, "source_ref": "EV-008", "new_minimum_score": 30},
    ]
    r = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {"y": 35}}, ex)
    assert r["status"] == "exception_applied" and r["eligible"] is True
    assert r["applied_exceptions"] == ["LOWER_Y", "WAIVE_X"]


def test_repeated_observation_idempotent_but_conflicting_value_kept():
    base = {"source_ref": "s", "artifact_ref": "a", "edition_ref": "e", "fragment_ref": "f",
            "dataset_name": "d", "extraction_method": "parser", "method_version": "1",
            "observed_at": "2026-10-02T00:00:00+00:00", "raw_value": "1", "id": "o1"}
    assert len(dedupe_observations([base, dict(base, id="o2")])) == 1
    assert len(dedupe_observations([base, dict(base, id="o2", raw_value="2")])) == 2


def test_known_time_never_falls_back_to_observed():
    rec = {"id": "x", "value": 1, "status": "accepted", "observed_at": "2026-01-01T00:00:00+00:00",
           "valid_from": "2026-01-01", "valid_to": "2027-01-01"}
    assert known_at([rec], "2026-12-31T00:00:00+00:00") == []
