# -*- coding: utf-8 -*-
"""Metamorphic and property checks with fixed/derandomized seeds.

Each failure is represented by a minimal case printed by pytest/Hypothesis.
No property is declared PASS merely because a model "allows" it: the assertions
below operate on the executable reference oracles.
"""
import copy
import itertools
import random

import pytest
from hypothesis import given, settings, strategies as st

from conftest import load_fixture, issues_for
from place_aggregation import aggregate_places
from temporal_identity import candidate_match, value_at, dedupe_observations


def _alloc(id, qty, targets, **kw):
    d = {"id": id, "quantity": qty, "quantity_semantics": "official_asserted", "distribution_kind": "shared_pool" if len(targets) > 1 else "independent", "target_scope_type": "offering", "target_refs": targets, "status": "accepted"}
    d.update(kw)
    return d


def test_repeated_pool_link_does_not_increase_places():
    # The pool is one allocation shared by two offerings; linking it twice must not double count.
    allocations = [_alloc("A", 100, ["O1", "O2"]), _alloc("A", 100, ["O1", "O2"])]
    one = aggregate_places(allocations[:1], {"target_ids": ["O1", "O2"]})
    two = aggregate_places(allocations, {"target_ids": ["O1", "O2"]})
    assert (one["status"], one["value"]) == (two["status"], two["value"]) == ("exact", 100)


def test_same_code_does_not_merge_programs():
    c1 = candidate_match("program:a", "ext:01.03.02", "exact_code", evidence=[], decision=None)
    c2 = candidate_match("program:b", "ext:01.03.02", "exact_code", evidence=[], decision=None)
    assert c1["match_status"] == c2["match_status"] == "proposed"
    assert c1["target_ref"] != c2["target_ref"]


def test_adding_unrelated_university_does_not_change_places():
    base = [_alloc("A", 70, ["O1"], distribution_kind="independent")]
    extra = [_alloc("B", 30, ["U2-O1"], distribution_kind="independent")]
    r1 = aggregate_places(base, {"target_ids": ["O1"]})
    r2 = aggregate_places(base + extra, {"target_ids": ["O1"]})
    assert (r1["status"], r1["value"]) == (r2["status"], r2["value"]) == ("exact", 70)


def test_source_order_does_not_resolve_conflict():
    a = {"id": "A", "value": 100, "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "accepted"}
    b = {"id": "B", "value": 120, "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "accepted"}
    r1 = value_at([a, b], "2026-06-01")
    r2 = value_at([b, a], "2026-06-01")
    assert r1["status"] == r2["status"] == "contradictory"
    assert set(r1["candidates"]) == set(r2["candidates"]) == {100, 120}


def test_repeated_observation_is_deduplicated():
    base = {"artifact": "artifact:1", "fragment": "frag:1", "dataset": "tuition", "method": "parser", "observed_at": "2026-10-02T00:00:00+00:00", "id": "obs1"}
    dup = dict(base, id="obs2")
    out = dedupe_observations([base, dup])
    assert len(out) == 1


def test_unknown_never_becomes_zero():
    allocations = [_alloc("A", {"status": "unknown"}, ["O1"], distribution_kind="independent")]
    r = aggregate_places(allocations, {"target_ids": ["O1"]})
    assert r["value"] is None and r["status"] != "exact"


@settings(max_examples=50, derandomize=True, database=None, deadline=None)
@given(
    qs=st.lists(st.integers(min_value=0, max_value=500), min_size=1, max_size=5),
    seed=st.integers(min_value=0, max_value=2**31 - 1),
)
def test_metamorphic_permutation_disjoint(qs, seed):
    allocations = [_alloc(f"A{i}", q, [f"O{i}"], distribution_kind="independent") for i, q in enumerate(qs)]
    query = {"target_ids": [f"O{i}" for i in range(len(qs))]}
    expected = sum(qs)
    for _ in range(2):
        rng = random.Random(seed)
        shuffled = copy.deepcopy(allocations)
        rng.shuffle(shuffled)
        r = aggregate_places(shuffled, query)
        assert (r["status"], r["value"]) == ("exact", expected)


def test_source_order():
    test_source_order_does_not_resolve_conflict()
