# -*- coding: utf-8 -*-
import itertools
import json
import random

import pytest
from hypothesis import given, settings, strategies as st, HealthCheck

from conftest import load_fixture
from place_aggregation import aggregate_places


CASES = load_fixture("admission_places.json")["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_reference_cases(case):
    for q in case["queries"]:
        result = aggregate_places(case["allocations"], q, case["overlaps"])
        assert result["status"] == q["expected_status"], (case["id"], q, result)
        if q.get("expected_value") is not None:
            assert result["value"] == q["expected_value"], (case["id"], q, result)
        if q.get("expected_lower_bound") is not None:
            assert result["lower_bound"] == q["expected_lower_bound"], (case["id"], q, result)


def _alloc(id, qty, targets, kind="independent", status="accepted", **kw):
    d = {"id": id, "quantity": qty, "quantity_semantics": "official_asserted", "distribution_kind": kind, "target_scope_type": "offering", "target_refs": targets, "status": status}
    d.update(kw)
    return d


def test_shared_pool_counted_once():
    allocations = [_alloc("A", 100, ["O1", "O2"], "shared_pool"), _alloc("A", 100, ["O1", "O2"], "shared_pool")]
    r = aggregate_places(allocations, {"target_ids": ["O1", "O2"]})
    assert (r["status"], r["value"]) == ("exact", 100)


def test_repeated_target_ref_does_not_duplicate():
    a = _alloc("A", 100, ["O1", "O1", "O2"], "shared_pool")
    r = aggregate_places([a], {"target_ids": ["O1"]})
    assert (r["status"], r["value"]) == ("exact", 100)


def test_unknown_is_not_zero():
    r = aggregate_places([_alloc("A", {"status": "unknown"}, ["O1"])], {"target_ids": ["O1"]})
    assert r["status"] == "indeterminate" and r["value"] is None


def test_no_allocation_is_not_zero():
    r = aggregate_places([], {"target_ids": ["O1"]})
    assert r["status"] == "not_applicable" and r["value"] is None


def test_zero_allocation_is_zero():
    r = aggregate_places([_alloc("A", 0, ["O1"])], {"target_ids": ["O1"]})
    assert (r["status"], r["value"]) == ("exact", 0)


def test_order_permutation_invariant():
    allocations = [_alloc("A", 20, ["O1"]), _alloc("B", 30, ["O2"]), _alloc("C", 40, ["O3"])]
    query = {"target_ids": ["O1", "O2", "O3"]}
    results = []
    for perm in itertools.permutations(allocations):
        r = aggregate_places(list(perm), query)
        results.append((r["status"], r["value"]))
    assert set(results) == {("exact", 90)}


def test_adding_unrelated_program_does_not_change_result():
    base = [_alloc("A", 100, ["O1"], "independent")]
    r1 = aggregate_places(base, {"target_ids": ["O1"]})
    r2 = aggregate_places(base + [_alloc("B", 55, ["O9"])], {"target_ids": ["O1"]})
    assert (r1["status"], r1["value"]) == (r2["status"], r2["value"]) == ("exact", 100)


def test_unknown_overlap_blocks_sum():
    allocations = [_alloc("A", 100, ["O1", "O2"], "intersecting"), _alloc("B", 50, ["O2", "O3"], "intersecting")]
    r = aggregate_places(allocations, {"target_ids": ["O1", "O2", "O3"]})
    assert r["status"] == "indeterminate" and r["value"] is None


def test_versioned_change_after_publication():
    allocations = [
        _alloc("A1", 50, ["O1"], valid_from="2026-01-01", valid_to="2026-09-01"),
        _alloc("A2", 70, ["O1"], valid_from="2026-09-01", valid_to="2027-01-01"),
    ]
    assert aggregate_places(allocations, {"target_ids": ["O1"], "as_of": "2026-06-01"})["value"] == 50
    assert aggregate_places(allocations, {"target_ids": ["O1"], "as_of": "2026-10-01"})["value"] == 70


@settings(max_examples=80, derandomize=True, database=None, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    n=st.integers(min_value=1, max_value=6),
    quantities=st.lists(st.integers(min_value=0, max_value=1000), min_size=1, max_size=6),
)
def test_property_disjoint_sum_permutation(n, quantities):
    quantities = quantities[:n]
    allocations = [_alloc(f"A{i}", q, [f"O{i}"]) for i, q in enumerate(quantities)]
    query = {"target_ids": [f"O{i}" for i in range(len(allocations))]}
    expected = sum(quantities)
    r = aggregate_places(allocations, query)
    assert (r["status"], r["value"]) == ("exact", expected)
    rng = random.Random(20261215)
    rng.shuffle(allocations)
    r2 = aggregate_places(allocations, query)
    assert (r2["status"], r2["value"]) == ("exact", expected)


@settings(max_examples=40, derandomize=True, database=None, deadline=None)
@given(q1=st.integers(min_value=0, max_value=100), q2=st.integers(min_value=0, max_value=100))
def test_property_unknown_quantity_not_zero(q1, q2):
    allocations = [_alloc("A", q1, ["O1"]), _alloc("B", {"status": "unknown"}, ["O2"])]
    r = aggregate_places(allocations, {"target_ids": ["O1", "O2"]})
    assert r["status"] == "partial_lower_bound"
    assert r["lower_bound"] == q1
    assert r["value"] is None  # unknown is not silently converted to 0 or q1


def test_unknown_overlap():
    test_unknown_overlap_blocks_sum()
