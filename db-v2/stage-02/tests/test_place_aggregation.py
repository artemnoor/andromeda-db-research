# -*- coding: utf-8 -*-
"""Semantic tests for admission seat aggregation (Stage 02.1)."""
from __future__ import annotations

import copy
import itertools
import json
import random

import pytest
from hypothesis import given, settings, strategies as st

from conftest import load_fixture
from place_aggregation import aggregate_places

CASES = load_fixture("admission_places.json")["cases"]
PERIOD = {"valid_from": "2026-01-01", "valid_to": "2027-01-01"}
CTX = {"campaign_ref": "C1", "as_of": "2026-06-01"}


def _alloc(id, qty, targets, *, sem="dedicated_allocation", kind=None, scope="offering",
           status="accepted", campaign="C1", period=None, beneficiaries=None, **kw):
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
        "valid_from": (period or PERIOD)["valid_from"],
        "valid_to": (period or PERIOD)["valid_to"],
    }
    if beneficiaries is not None:
        d["beneficiary_refs"] = list(beneficiaries)
    d.update(kw)
    return d


def _rel(a, b, kind, **kw):
    d = {
        "id": f"R:{a}:{b}:{kind}",
        "allocation_a_ref": a,
        "allocation_b_ref": b,
        "overlap_kind": kind,
        "status": "accepted",
        "valid_from": "2026-01-01",
        "valid_to": "2027-01-01",
    }
    d.update(kw)
    return d


def _q(targets, qkind="aggregate_capacity", **kw):
    d = {"query_kind": qkind, "target_ids": list(targets), "context": dict(CTX)}
    d.update(kw)
    return d


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_reference_cases(case):
    for q in case["queries"]:
        result = aggregate_places(case["allocations"], q, case["overlaps"])
        assert result["status"] == q["expected_status"], (case["id"], q, result)
        if "expected_value" in q:
            assert result["value"] == q["expected_value"], (case["id"], q, result)
        if "expected_lower_bound" in q:
            assert result["lower_bound"] == q["expected_lower_bound"], (case["id"], q, result)
        if "expected_upper_bound" in q:
            assert result["upper_bound"] == q["expected_upper_bound"], (case["id"], q, result)
        if q.get("expected_reason"):
            assert q["expected_reason"] in result["reasons"], (case["id"], q, result)
        assert result["query_kind"] == q["query_kind"]


def test_shared_pool_counted_once_and_semantics_explicit():
    allocations = [
        _alloc("P", 100, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool",
               beneficiaries=["O1", "O2"])
    ]
    r = aggregate_places(allocations, _q(["O1", "O2"], "aggregate_capacity"))
    assert (r["status"], r["value"], r["query_kind"]) == ("exact", 100, "aggregate_capacity")
    for kind, expected in [
        ("pool_capacity", 100), ("accessible_competition_capacity", 100)
    ]:
        q = _q(["P1" if kind == "pool_capacity" else "O1"], kind)
        assert aggregate_places(allocations, q)["value"] == expected
    d = aggregate_places(allocations, _q(["O1"], "dedicated_allocation"))
    assert d["status"] == "unknown" and d["value"] is None
    assert "dedicated_distribution_not_stated" in d["reasons"]
    assert d.get("shared_pool_separate") is True


def test_repeated_target_ref_does_not_duplicate():
    a = _alloc("P", 100, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool",
               beneficiaries=["O1", "O1", "O2"])
    r = aggregate_places([a], _q(["O1"], "accessible_competition_capacity"))
    assert (r["status"], r["value"]) == ("exact", 100)


def test_unknown_is_not_zero():
    r = aggregate_places([_alloc("A", {"status": "unknown"}, ["O1"])], _q(["O1"]))
    assert r["status"] == "indeterminate" and r["value"] is None and r["lower_bound"] is None


def test_no_allocation_is_not_zero():
    r = aggregate_places([], _q(["O1"]))
    assert r["status"] == "not_applicable" and r["value"] is None


def test_zero_allocation_is_zero():
    r = aggregate_places([_alloc("A", 0, ["O1"])], _q(["O1"]))
    assert (r["status"], r["value"]) == ("exact", 0)


def test_order_permutation_invariant():
    allocations = [
        _alloc("A", 20, ["O1"]),
        _alloc("B", 30, ["O2"]),
        _alloc("C", 40, ["O3"]),
    ]
    overlaps = [_rel("A", "B", "disjoint"), _rel("A", "C", "disjoint"), _rel("B", "C", "disjoint")]
    query = _q(["O1", "O2", "O3"])
    results = []
    for perm in itertools.permutations(allocations):
        for op in itertools.permutations(overlaps):
            r = aggregate_places(list(perm), query, list(op))
            results.append((r["status"], r["value"]))
    assert set(results) == {("exact", 90)}


def test_adding_unrelated_program_does_not_change_result():
    base = [_alloc("A", 100, ["O1"])]
    r1 = aggregate_places(base, _q(["O1"]))
    r2 = aggregate_places(base + [_alloc("B", 55, ["O9"])], _q(["O1"]))
    assert (r1["status"], r1["value"]) == (r2["status"], r2["value"]) == ("exact", 100)


def test_unknown_overlap_blocks_sum():
    allocations = [
        _alloc("P1", 100, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool",
               beneficiaries=["O1", "O2"]),
        _alloc("P2", 50, ["P2"], sem="pool_capacity", kind="shared_pool", scope="pool",
               beneficiaries=["O2", "O3"]),
    ]
    r = aggregate_places(allocations, _q(["O1", "O2", "O3"]))
    assert r["status"] == "indeterminate" and r["value"] is None
    assert r["reasons"] == ["unresolved_overlap_between_maximal_allocations"]


def test_versioned_change_after_publication():
    allocations = [
        _alloc("A1", 50, ["O1"], period={"valid_from": "2026-01-01", "valid_to": "2026-09-01"}),
        _alloc("A2", 70, ["O1"], period={"valid_from": "2026-09-01", "valid_to": "2027-01-01"}),
    ]
    q1 = _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C1", "as_of": "2026-06-01"})
    q2 = _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C1", "as_of": "2026-10-01"})
    assert aggregate_places(allocations, q1)["value"] == 50
    assert aggregate_places(allocations, q2)["value"] == 70


@settings(max_examples=80, derandomize=True, database=None, deadline=None)
@given(
    n=st.integers(min_value=1, max_value=6),
    quantities=st.lists(st.integers(min_value=0, max_value=1000), min_size=1, max_size=6),
)
def test_property_disjoint_sum_permutation(n, quantities):
    quantities = quantities[:n]
    allocations = [_alloc(f"A{i}", q, [f"O{i}"]) for i, q in enumerate(quantities)]
    overlaps = [_rel(f"A{i}", f"A{j}", "disjoint") for i in range(len(allocations)) for j in range(i + 1, len(allocations))]
    query = _q([f"O{i}" for i in range(len(allocations))])
    expected = sum(quantities)
    r = aggregate_places(allocations, query, overlaps)
    assert (r["status"], r["value"]) == ("exact", expected)
    rng = random.Random(20261215)
    shuffled = copy.deepcopy(allocations)
    rng.shuffle(shuffled)
    shuffled_rel = copy.deepcopy(overlaps)
    rng.shuffle(shuffled_rel)
    r2 = aggregate_places(shuffled, query, shuffled_rel)
    assert (r2["status"], r2["value"]) == ("exact", expected)


@settings(max_examples=40, derandomize=True, database=None, deadline=None)
@given(q1=st.integers(min_value=0, max_value=100), q2=st.integers(min_value=0, max_value=100))
def test_property_unknown_quantity_not_zero(q1, q2):
    allocations = [_alloc("A", q1, ["O1"]), _alloc("B", {"status": "unknown"}, ["O2"])]
    r = aggregate_places(allocations, _q(["O1", "O2"]), [_rel("A", "B", "disjoint")])
    assert r["status"] == "partial_lower_bound"
    assert r["lower_bound"] == q1
    assert r["value"] is None


def test_unknown_overlap():
    allocations = [
        _alloc("P1", 100, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool", beneficiaries=["O1", "O2"]),
        _alloc("P2", 50, ["P2"], sem="pool_capacity", kind="shared_pool", scope="pool", beneficiaries=["O2", "O3"]),
    ]
    r = aggregate_places(allocations, _q(["O1", "O2", "O3"]))
    assert r["status"] == "indeterminate"


# --- Critical external-review regressions ---------------------------------

def test_external_review_defect_a_shared_pool_is_not_dedicated():
    case = next(c for c in CASES if c["id"] == "AP-01")
    r = aggregate_places(case["allocations"], _q(["O1"], "dedicated_allocation"))
    assert r["status"] == "unknown" and r["value"] is None
    assert "dedicated_distribution_not_stated" in r["reasons"]
    # exact without a semantic query kind is impossible: query_kind is always echoed
    r2 = aggregate_places(case["allocations"], _q(["O1"], "accessible_competition_capacity"))
    assert r2["query_kind"] == "accessible_competition_capacity" and r2["value"] == 100


def test_external_review_defect_c1_same_scope_independent_allocations_not_merged():
    allocations = [_alloc("A", 50, ["O1"]), _alloc("B", 50, ["O1"])]
    r = aggregate_places(allocations, _q(["O1"]))
    assert r["status"] == "indeterminate"
    assert set(r["included"]) == {"A", "B"}
    assert r["value"] is None
    # different values are also not automatically a conflict
    r2 = aggregate_places([_alloc("A", 50, ["O1"]), _alloc("B", 70, ["O1"])], _q(["O1"]))
    assert r2["status"] == "indeterminate"


def test_external_review_defect_c2_duplicate_id_complete_context_conflict():
    base = _alloc("A", 100, ["O1"])
    for variation in [
        {"campaign_ref": "C2"},
        {"funding_type_ref": "F2"},
        {"quota_type_ref": "Q2"},
        {"parent_allocation_ref": "P9"},
        {"valid_to": "2026-12-31"},
        {"status": "disputed"},
        {"quantity": 101},
    ]:
        dup = dict(base, **variation)
        r = aggregate_places([base, dup], _q(["O1"]))
        assert r["status"] == "conflict", (variation, r)
        assert "duplicate_allocation_id_conflicting" in r["reasons"]
    # identical repetition is idempotent
    r0 = aggregate_places([base, copy.deepcopy(base)], _q(["O1"]))
    assert (r0["status"], r0["value"]) == ("exact", 100)


def test_external_review_defect_c3_explicit_overlap_ignores_target_intersection():
    # Different target_refs: explicit disjoint must still be honored; other
    # relations must still be applied.
    a = _alloc("A", 60, ["O1"])
    b = _alloc("B", 40, ["O2"])
    disjoint = _rel("A", "B", "disjoint")
    assert aggregate_places([a, b], _q(["O1", "O2"]), [disjoint])["value"] == 100
    equal = _rel("A", "B", "equal")
    assert aggregate_places([a, b], _q(["O1", "O2"]), [equal])["status"] == "conflict"
    partial = _rel("A", "B", "partial")
    r = aggregate_places([a, b], _q(["O1", "O2"]), [partial])
    assert r["status"] == "indeterminate" and r["lower_bound"] == 60 and r["upper_bound"] == 100


def test_external_review_defect_c4_contradictory_relations_order_independent():
    allocations = [_alloc("A", 100, ["O1"]), _alloc("B", 100, ["O1"])]
    rels = [_rel("A", "B", "disjoint"), _rel("A", "B", "equal", id="R:equal")]
    results = [aggregate_places(allocations, _q(["O1"]), list(p)) for p in itertools.permutations(rels)]
    assert all(r["status"] == "conflict" for r in results)
    assert len({tuple(r["reasons"]) for r in results}) == 1
    # reverse allocation input order too
    r_rev = aggregate_places(list(reversed(allocations)), _q(["O1"]), list(reversed(rels)))
    assert r_rev["status"] == "conflict"


def test_external_review_defect_c5_subset_direction_not_inferred_from_size():
    # B (small id) has larger cardinality than A; explicit direction is B⊆A
    a = _alloc("A", 100, ["O1"])
    b = _alloc("B", 10, ["O1"])
    ov = _rel("A", "B", "subset", subset_direction="b_subset_a")
    r = aggregate_places([a, b], _q(["O1"]), [ov])
    assert (r["status"], r["value"]) == ("exact", 100)
    # reversed direction would contradict quantity monotonicity
    ov_bad = _rel("A", "B", "subset", subset_direction="a_subset_b")
    assert aggregate_places([a, b], _q(["O1"]), [ov_bad])["status"] == "conflict"


def test_external_review_defect_c6_unknown_parent_does_not_suppress_known_child():
    allocations = [
        _alloc("P", {"status": "unknown"}, ["O1"]),
        _alloc("C", 60, ["O1"], parent_allocation_ref="P"),
    ]
    r = aggregate_places(allocations, _q(["O1"]))
    assert r["status"] == "indeterminate"
    assert "P" in r["included"]


def test_external_review_defect_c7_unknown_period_not_exact():
    a = _alloc("A", 50, ["O1"])
    a.pop("valid_from")
    a.pop("valid_to")
    r = aggregate_places([a], _q(["O1"]))
    assert r["status"] == "indeterminate"
    assert r["uncertain_scope"] and r["uncertain_scope"][0]["reason"] == "valid_period_unknown"


def test_external_review_defect_c8_campaign_isolation():
    allocations = [_alloc("A", 50, ["O1"], campaign="C1"), _alloc("B", 70, ["O1"], campaign="C2")]
    r1 = aggregate_places(allocations, _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C1", "as_of": "2026-06-01"}))
    r2 = aggregate_places(allocations, _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C2", "as_of": "2026-06-01"}))
    assert r1["value"] == 50 and r2["value"] == 70
    r3 = aggregate_places(allocations, _q(["O1"], "dedicated_allocation", context={"as_of": "2026-06-01"}))
    assert r3["status"] == "invalid_context" and "missing_query_context:campaign_ref" in r3["reasons"]


def test_external_review_defect_c9_completeness_and_bounds():
    allocations = [_alloc("A", 100, ["O1"]), _alloc("B", 80, ["O1"])]
    r = aggregate_places(allocations, _q(["O1"]))
    assert r["status"] == "indeterminate" and r["value"] is None
    assert r["lower_bound"] == 100 and r["upper_bound"] == 180
    assert r["completeness"] == "unknown"


def test_external_review_defect_c10_pairwise_relations_insufficient_for_three_sets():
    # Three sets with only disjoint A-B and B-C; A-C relations unknown.  The
    # aggregator must abstain from an exact union because A and C may overlap.
    allocations = [_alloc("A", 30, ["O1"]), _alloc("B", 40, ["O1"]), _alloc("C", 50, ["O1"])]
    overlaps = [_rel("A", "B", "disjoint"), _rel("B", "C", "disjoint")]
    r = aggregate_places(allocations, _q(["O1"]), overlaps)
    assert r["status"] == "indeterminate"
    assert r["lower_bound"] == 50 and r["upper_bound"] == 120


def test_relation_id_duplicate_conflicting():
    allocations = [_alloc("A", 60, ["O1"]), _alloc("B", 40, ["O2"])]
    r1 = _rel("A", "B", "disjoint", id="same")
    r2 = _rel("A", "B", "equal", id="same")
    r = aggregate_places(allocations, _q(["O1", "O2"]), [r1, r2])
    assert r["status"] == "conflict"


# --- Independent finite-set oracle (not using the oracle implementation) ----

def _relation_from_sets(sa, sb, aid, bid):
    if sa == sb:
        return _rel(aid, bid, "equal")
    if sa.isdisjoint(sb):
        return _rel(aid, bid, "disjoint")
    if sa < sb:
        return _rel(aid, bid, "subset", subset_direction="a_subset_b")
    if sb < sa:
        return _rel(aid, bid, "subset", subset_direction="b_subset_a")
    return _rel(aid, bid, "partial")


@settings(max_examples=120, derandomize=True, database=None, deadline=None)
@given(
    sets=st.lists(
        st.sets(st.integers(min_value=0, max_value=7), min_size=0, max_size=7),
        min_size=1, max_size=4,
    )
)
def test_property_finite_set_oracle_soundness_and_complete_relations(sets):
    ids = [f"A{i}" for i in range(len(sets))]
    allocations = [_alloc(aid, len(s), ["O1"]) for aid, s in zip(ids, sets)]
    actual_union = set().union(*sets) if sets else set()
    overlaps = []
    all_deterministic = True
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            rel = _relation_from_sets(sets[i], sets[j], ids[i], ids[j])
            overlaps.append(rel)
            if rel["overlap_kind"] == "partial":
                all_deterministic = False
    result = aggregate_places(allocations, _q(["O1"]), overlaps)
    # Soundness: whenever a number is returned it matches the actual set union.
    if result["status"] == "exact":
        assert result["value"] == len(actual_union), (sets, result, actual_union)
    if result.get("lower_bound") is not None:
        assert result["lower_bound"] <= len(actual_union)
    if result.get("upper_bound") is not None:
        assert result["upper_bound"] >= len(actual_union)
    # Completeness for fully deterministic subset/equality/disjoint relations.
    if all_deterministic:
        assert result["status"] == "exact"
        assert result["value"] == len(actual_union)


def test_concrete_finite_set_counterexample_equal_100():
    # A = B = set of 100; aggregate must be 100 (the old semantic_engine bug
    # accepted 200 as sum).
    allocations = [_alloc("A", 100, ["O1"]), _alloc("B", 100, ["O1"])]
    r = aggregate_places(allocations, _q(["O1"]), [_rel("A", "B", "equal")])
    assert r["status"] == "exact" and r["value"] == 100
