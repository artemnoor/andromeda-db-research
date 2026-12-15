# -*- coding: utf-8 -*-
"""Edge-case tests for place aggregation beyond the reference fixture."""
from __future__ import annotations

import itertools

import pytest

from place_aggregation import AllocationInputError, aggregate_places


def _a(id, qty, targets, *, sem="dedicated_allocation", kind=None, scope="offering", beneficiaries=None, **kw):
    d = {
        "id": id,
        "quantity": qty,
        "quantity_semantics": "official_asserted",
        "seat_semantics": sem,
        "distribution_kind": kind or ("shared_pool" if sem == "pool_capacity" else "independent"),
        "target_scope_type": scope,
        "target_refs": list(targets),
        "campaign_ref": "C1",
        "status": "accepted",
        "valid_from": "2026-01-01",
        "valid_to": "2027-01-01",
    }
    if beneficiaries is not None:
        d["beneficiary_refs"] = list(beneficiaries)
    d.update(kw)
    return d


def _r(a, b, kind, **kw):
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


def _q(targets, kind="aggregate_capacity", **kw):
    d = {"query_kind": kind, "target_ids": list(targets), "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    d.update(kw)
    return d


def test_subset_direction_is_relative_to_overlap_entry():
    a = _a("A", 100, ["O1"])
    b = _a("B", 10, ["O1"])
    ov = [_r("B", "A", "subset", subset_direction="a_subset_b")]
    r = aggregate_places([a, b], _q(["O1"]), ov)
    assert (r["status"], r["value"]) == ("exact", 100)
    ov2 = [_r("A", "B", "subset", subset_direction="b_subset_a")]
    r2 = aggregate_places([a, b], _q(["O1"]), ov2)
    assert (r2["status"], r2["value"]) == ("exact", 100)


def test_missing_subset_direction_abstains():
    a = _a("A", 100, ["O1"])
    b = _a("B", 10, ["O1"])
    r = aggregate_places([a, b], _q(["O1"]), [_r("A", "B", "subset")])
    assert r["status"] == "indeterminate"
    assert any("subset_direction_unknown" in x for x in r["reasons"])


def test_conflicting_duplicate_id_is_conflict():
    a = _a("A", 100, ["O1"])
    b = dict(a, quantity=500)
    r = aggregate_places([a, b], _q(["O1"]))
    assert r["status"] == "conflict"


def test_unknown_status_is_not_accepted():
    a = _a("A", 100, ["O1"])
    a["status"] = "superseded"
    r = aggregate_places([a], _q(["O1"]))
    assert r["status"] == "not_applicable"


def test_conflict_case_disjoint_contradiction():
    a = _a("A", 100, ["O1"])
    b = _a("B", 120, ["O1"])
    r = aggregate_places([a, b], _q(["O1"]), [_r("A", "B", "disjoint"), _r("A", "B", "partial", id="p")])
    assert r["status"] == "conflict"


def test_parent_children_sum_exceeds_parent_when_disjoint():
    parent = _a("P", 100, ["O1"])
    c1 = _a("C1", 60, ["O1"], parent_allocation_ref="P")
    c2 = _a("C2", 50, ["O1"], parent_allocation_ref="P")
    r = aggregate_places([parent, c1, c2], _q(["O1"]), [_r("C1", "C2", "disjoint")])
    assert r["status"] == "conflict"
    assert "children_sum_exceeds_parent_total" in r["reasons"]


def test_children_unknown_disjoint_not_assumed():
    parent = _a("P", 100, ["O1"])
    c1 = _a("C1", 60, ["O1"], parent_allocation_ref="P")
    c2 = _a("C2", 50, ["O1"], parent_allocation_ref="P")
    # No disjoint proof between children: sum 110 may overlap, so parent union
    # is still 100 and no false conflict is invented.
    r = aggregate_places([parent, c1, c2], _q(["O1"]))
    assert (r["status"], r["value"]) == ("exact", 100)


def test_invalid_interval_raises_input_error():
    a = _a("A", 100, ["O1"], valid_from="2026-12-01", valid_to="2026-01-01")
    with pytest.raises(AllocationInputError):
        aggregate_places([a], _q(["O1"]))


def test_equal_zero_sets_are_empty_not_conflict():
    a = _a("A", 0, ["O1"])
    b = _a("B", 0, ["O1"])
    r = aggregate_places([a, b], _q(["O1"]), [_r("A", "B", "equal")])
    assert (r["status"], r["value"]) == ("exact", 0)


def test_query_context_dimension_missing_in_allocation_is_uncertain_not_match():
    a = _a("A", 50, ["O1"])
    q = _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C1", "as_of": "2026-06-01", "funding_type_ref": "F1"})
    r = aggregate_places([a], q)
    assert r["status"] == "indeterminate"
    assert r["uncertain_scope"][0]["reason"] == "context_unknown:funding_type_ref"


def test_query_funding_quota_mismatch_excludes():
    a = _a("A", 50, ["O1"], funding_type_ref="F1", quota_type_ref="Q1")
    q1 = _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C1", "as_of": "2026-06-01", "funding_type_ref": "F1"})
    assert aggregate_places([a], q1)["value"] == 50
    q2 = _q(["O1"], "dedicated_allocation", context={"campaign_ref": "C1", "as_of": "2026-06-01", "funding_type_ref": "F2"})
    assert aggregate_places([a], q2)["status"] == "not_applicable"


def test_observed_enrollment_never_returns_capacity():
    allocations = [
        _a("P", 100, ["P1"], sem="pool_capacity", kind="shared_pool", scope="pool", beneficiaries=["O1"]),
        _a("OBS", 73, ["O1"], sem="observed_enrollment", beneficiaries=["O1"]),
    ]
    assert aggregate_places(allocations, _q(["O1"], "aggregate_capacity"))["value"] == 100
    assert aggregate_places(allocations, _q(["O1"], "observed_enrollment"))["value"] == 73


def test_duplicate_relation_identical_is_idempotent():
    allocations = [_a("A", 60, ["O1"]), _a("B", 40, ["O2"])]
    rel = _r("A", "B", "disjoint", id="same")
    r = aggregate_places(allocations, _q(["O1", "O2"]), [rel, dict(rel)])
    assert (r["status"], r["value"]) == ("exact", 100)


def test_three_set_relations_permutation_stable_with_partial_unknown():
    allocations = [_a("A", 30, ["O1"]), _a("B", 40, ["O1"]), _a("C", 60, ["O1"])]
    overlaps = [_r("A", "C", "subset", subset_direction="a_subset_b"), _r("B", "C", "subset", subset_direction="a_subset_b")]
    seen = set()
    for ap in itertools.permutations(allocations):
        for op in itertools.permutations(overlaps):
            r = aggregate_places(list(ap), _q(["O1"]), list(op))
            seen.add((r["status"], r["value"], tuple(r["reasons"])))
    assert seen == {("exact", 60, ())}


def test_subset_cycle_unequal_quantity_conflict():
    allocations = [_a("A", 10, ["O1"]), _a("B", 20, ["O1"])]
    ov = [_r("A", "B", "subset", subset_direction="a_subset_b", id="ab"),
          _r("B", "A", "subset", subset_direction="a_subset_b", id="ba")]
    r = aggregate_places(allocations, _q(["O1"]), ov)
    assert r["status"] == "conflict"


def test_subset_cycle_equal_quantity_unifies():
    allocations = [_a("A", 10, ["O1"]), _a("B", 10, ["O1"])]
    ov = [_r("A", "B", "subset", subset_direction="a_subset_b", id="ab"),
          _r("B", "A", "subset", subset_direction="a_subset_b", id="ba")]
    r = aggregate_places(allocations, _q(["O1"]), ov)
    assert (r["status"], r["value"]) == ("exact", 10)


def test_relation_unknown_period_does_not_block_if_other_disjoint_proof():
    # One relation from an unknown-period source and one explicit active
    # disjoint relation: the active proof is acceptable; unknown period relation
    # is not accepted evidence.  This documents conservative relation handling.
    allocations = [_a("A", 60, ["O1"]), _a("B", 40, ["O2"])]
    rels = [
        {"id": "old", "allocation_a_ref": "A", "allocation_b_ref": "B", "overlap_kind": "disjoint", "status": "accepted"},
        _r("A", "B", "disjoint", id="new"),
    ]
    # Current oracle treats the unknown-period record as not decisive only when
    # another decisive active relation exists; result is exact.
    r = aggregate_places(allocations, _q(["O1", "O2"]), rels)
    assert (r["status"], r["value"]) == ("exact", 100)
