# -*- coding: utf-8 -*-
"""Targeted Stage 02.1 corrections: coverage, query_kind and context."""
from __future__ import annotations

import pytest

from place_aggregation import AllocationInputError, aggregate_places

PERIOD = {"valid_from": "2026-01-01", "valid_to": "2027-01-01"}
CTX = {"campaign_ref": "C1", "as_of": "2026-06-01"}


def _alloc(aid, qty, targets, *, sem="dedicated_allocation", campaign="C1", **kw):
    d = {
        "id": aid,
        "seat_semantics": sem,
        "quantity": qty,
        "quantity_semantics": "official_asserted",
        "distribution_kind": "shared_pool" if sem == "pool_capacity" else "independent",
        "target_scope_type": "offering",
        "target_refs": list(targets),
        "campaign_ref": campaign,
        "status": "accepted",
        "valid_from": PERIOD["valid_from"],
        "valid_to": PERIOD["valid_to"],
    }
    d.update(kw)
    return d


def _q(targets, kind="aggregate_capacity", **kw):
    d = {"query_kind": kind, "target_ids": list(targets), "context": dict(CTX)}
    d.update(kw)
    return d


def test_incomplete_requested_target_coverage_is_not_exact():
    # A has a known dedicated allocation of 60; B has no assertion at all.
    # Union of known assertions is exact (60), but coverage of requested
    # targets {A,B} is partial; total must not be exact=60.
    allocations = [_alloc("A", 60, ["O1"])]
    r = aggregate_places(allocations, _q(["O1", "O2"], "sum_dedicated_allocations"))
    assert r["status"] == "partial_lower_bound", r
    assert r["value"] is None, r
    assert r["lower_bound"] == 60, r
    assert r["union_completeness"] == "complete", r
    assert r["coverage_completeness"] == "partial", r
    assert r["completeness"] == "known_subset", r
    assert r["missing_targets"] == ["O2"], r
    assert "incomplete_target_coverage" in r["reasons"], r


def test_complete_requested_target_coverage_may_be_exact():
    allocations = [_alloc("A", 60, ["O1"]), _alloc("B", 40, ["O2"])]
    overlaps = [{
        "id": "r", "allocation_a_ref": "A", "allocation_b_ref": "B",
        "overlap_kind": "disjoint", "status": "accepted",
        "valid_from": "2026-01-01", "valid_to": "2027-01-01",
    }]
    r = aggregate_places(allocations, _q(["O1", "O2"], "sum_dedicated_allocations"), overlaps)
    assert r["status"] == "exact" and r["value"] == 100, r
    assert r["union_completeness"] == "complete", r
    assert r["coverage_completeness"] == "complete", r
    assert r["missing_targets"] == [], r


def test_missing_query_kind_is_rejected_without_default():
    allocations = [_alloc("A", 60, ["O1"])]
    query = {"target_ids": ["O1"], "context": dict(CTX)}
    with pytest.raises(AllocationInputError):
        aggregate_places(allocations, query)


def test_missing_campaign_ref_is_invalid_context_not_exact():
    allocations = [_alloc("A", 60, ["O1"])]
    r = aggregate_places(allocations, {
        "query_kind": "dedicated_allocation", "target_ids": ["O1"],
        "context": {"as_of": "2026-06-01"},
    })
    assert r["status"] == "invalid_context", r
    assert r["value"] is None, r
    assert "missing_query_context:campaign_ref" in r["reasons"], r


def test_missing_as_of_is_invalid_context_not_exact():
    allocations = [_alloc("A", 60, ["O1"])]
    r = aggregate_places(allocations, {
        "query_kind": "dedicated_allocation", "target_ids": ["O1"],
        "context": {"campaign_ref": "C1"},
    })
    assert r["status"] == "invalid_context", r
    assert r["value"] is None, r
    assert "missing_query_context:as_of" in r["reasons"], r


def test_unknown_query_context_value_is_invalid_context():
    allocations = [_alloc("A", 60, ["O1"])]
    r = aggregate_places(allocations, {
        "query_kind": "dedicated_allocation", "target_ids": ["O1"],
        "context": {"campaign_ref": {"status": "unknown"}, "as_of": "2026-06-01"},
    })
    assert r["status"] == "invalid_context", r
    assert r["value"] is None, r
    assert r["reasons"] == ["unknown_query_context:campaign_ref"], r
    # Both required parameters missing are reported together.
    r2 = aggregate_places(allocations, {
        "query_kind": "dedicated_allocation", "target_ids": ["O1"], "context": {},
    })
    assert r2["status"] == "invalid_context", r2
    assert set(r2["reasons"]) == {"missing_query_context:campaign_ref",
                                  "missing_query_context:as_of"}, r2


def test_unknown_allocation_campaign_is_not_exact_even_with_query_campaign():
    allocations = [_alloc("A", 60, ["O1"])]
    allocations[0]["campaign_ref"] = {"status": "unknown"}
    r = aggregate_places(allocations, _q(["O1"], "dedicated_allocation"))
    assert r["status"] != "exact" and r["value"] is None, r
    assert r["coverage_completeness"] != "complete", r


def test_mixed_scope_context_dimension_requires_explicit_filter():
    allocations = [
        _alloc("A", 60, ["O1"], stage_ref="S1"),
        _alloc("B", 40, ["O1"], stage_ref="S2"),
    ]
    overlaps = [{
        "id": "r", "allocation_a_ref": "A", "allocation_b_ref": "B",
        "overlap_kind": "disjoint", "status": "accepted",
        "valid_from": "2026-01-01", "valid_to": "2027-01-01",
    }]
    # Stage is a scope dimension: mixing multiple stages without an explicit
    # query filter is invalid context, never an implicit exact union.
    r = aggregate_places(allocations, _q(["O1"], "aggregate_capacity"), overlaps)
    assert r["status"] == "invalid_context", r
    assert "ambiguous_context:stage_ref" in r["reasons"], r
    assert "union_completeness" in r and "coverage_completeness" in r, r
    # Explicit context resolves it and may be exact.
    r2 = aggregate_places(allocations, _q(
        ["O1"], "aggregate_capacity",
        context={"campaign_ref": "C1", "as_of": "2026-06-01", "stage_ref": "S1"},
    ), overlaps)
    assert r2["status"] == "exact" and r2["value"] == 60, r2
    assert r2["coverage_completeness"] == "complete", r2


def test_funding_axes_unioned_only_with_explicit_disjoint_proof():
    allocations = [
        _alloc("A", 60, ["O1"], funding_type_ref="F1"),
        _alloc("B", 40, ["O1"], funding_type_ref="F2"),
    ]
    # Omitting an optional funding filter means aggregate across funding axes;
    # without a disjoint proof this stays indeterminate (not context collapse).
    r = aggregate_places(allocations, _q(["O1"], "aggregate_capacity"))
    assert r["status"] == "indeterminate" and r["value"] is None, r
    overlaps = [{
        "id": "r", "allocation_a_ref": "A", "allocation_b_ref": "B",
        "overlap_kind": "disjoint", "status": "accepted",
        "valid_from": "2026-01-01", "valid_to": "2027-01-01",
    }]
    r2 = aggregate_places(allocations, _q(["O1"], "aggregate_capacity"), overlaps)
    assert r2["status"] == "exact" and r2["value"] == 100, r2
    # Explicit filter isolates one funding category.
    r3 = aggregate_places(allocations, _q(
        ["O1"], "aggregate_capacity",
        context={"campaign_ref": "C1", "as_of": "2026-06-01", "funding_type_ref": "F1"},
    ), overlaps)
    assert r3["status"] == "exact" and r3["value"] == 60, r3


def test_unknown_optional_context_wrapper_is_invalid_not_exact():
    allocations = [_alloc("A", 60, ["O1"])]
    r = aggregate_places(allocations, _q(
        ["O1"], "aggregate_capacity",
        context={"campaign_ref": "C1", "as_of": "2026-06-01",
                 "funding_type_ref": {"status": "unknown"}},
    ))
    assert r["status"] == "invalid_context", r
    assert r["value"] is None, r
    assert "unknown_query_context:funding_type_ref" in r["reasons"], r


def test_invalid_as_of_is_invalid_context_not_exact():
    allocations = [_alloc("A", 60, ["O1"])]
    r = aggregate_places(allocations, {
        "query_kind": "dedicated_allocation", "target_ids": ["O1"],
        "context": {"campaign_ref": "C1", "as_of": "not-a-date"},
    })
    assert r["status"] == "invalid_context", r
    assert r["value"] is None, r
    assert "invalid_query_context:as_of" in r["reasons"], r


def test_unknown_and_missing_allocation_campaign_block_exact():
    for campaign in ({"status": "unknown"}, None):
        a = _alloc("A", 60, ["O1"])
        if campaign is None:
            a.pop("campaign_ref")
        else:
            a["campaign_ref"] = campaign
        r = aggregate_places([a], _q(["O1"], "dedicated_allocation"))
        assert r["status"] == "indeterminate" and r["value"] is None, (campaign, r)
        assert any(x["id"] == "A" and x["reason"] == "context_unknown:campaign_ref"
                   for x in r["uncertain_scope"]), r
        assert r["coverage_completeness"] != "complete", r


def test_query_kind_empty_or_unknown_rejected():
    allocations = [_alloc("A", 60, ["O1"])]
    for bad in ("", None, "seat_count", 123):
        query = {"query_kind": bad, "target_ids": ["O1"], "context": dict(CTX)}
        with pytest.raises(AllocationInputError):
            aggregate_places(allocations, query)
    # Missing query_kind with otherwise complete context must not fall back.
    with pytest.raises(AllocationInputError):
        aggregate_places(allocations, {"target_ids": ["O1"], "context": dict(CTX)})


def test_incomplete_coverage_for_aggregate_and_pool_queries():
    a = _alloc("A", 60, ["O1"])
    for qkind, targets, key in [
        ("aggregate_capacity", ["O1", "O2"], "O2"),
        ("sum_dedicated_allocations", ["O1", "O2"], "O2"),
    ]:
        r = aggregate_places([a], _q(targets, qkind))
        assert r["status"] == "partial_lower_bound", (qkind, r)
        assert r["value"] is None, (qkind, r)
        assert r["lower_bound"] == 60, (qkind, r)
        assert r["union_completeness"] == "complete", (qkind, r)
        assert r["coverage_completeness"] == "partial", (qkind, r)
        assert r["missing_targets"] == [key], (qkind, r)
    pool = _alloc("P", 100, ["P1"], sem="pool_capacity", scope="pool", beneficiaries=["O1"])
    rp = aggregate_places([pool], _q(["P1", "P2"], "pool_capacity"))
    assert rp["status"] == "partial_lower_bound" and rp["value"] is None, rp
    assert rp["lower_bound"] == 100 and rp["missing_targets"] == ["P2"], rp
    assert rp["union_completeness"] == "complete" and rp["coverage_completeness"] == "partial", rp


def test_union_and_coverage_completeness_are_independent():
    # Coverage of O1 is complete, but union of two unproven allocations is not.
    allocations = [_alloc("A", 60, ["O1"]), _alloc("B", 40, ["O1"])]
    r = aggregate_places(allocations, _q(["O1"], "aggregate_capacity"))
    assert r["status"] == "indeterminate" and r["value"] is None, r
    assert r["union_completeness"] == "unknown", r
    assert r["coverage_completeness"] == "complete", r
    assert r["missing_targets"] == [], r
    # A shared pool covering two targets gives complete union and coverage.
    shared = _alloc("P", 100, ["P1"], sem="pool_capacity", kind="shared_pool",
                    target_scope_type="pool", beneficiary_refs=["O1", "O2"])
    r2 = aggregate_places([shared], _q(["O1", "O2"], "aggregate_capacity"))
    assert r2["status"] == "exact" and r2["value"] == 100, r2
    assert r2["union_completeness"] == "complete", r2
    assert r2["coverage_completeness"] == "complete", r2
    assert r2["covered_targets"] == ["O1", "O2"] and r2["missing_targets"] == [], r2
