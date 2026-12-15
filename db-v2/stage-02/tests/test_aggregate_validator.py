# -*- coding: utf-8 -*-
"""Saved ADM-010 aggregate validation must use the single reference oracle."""
from __future__ import annotations

import copy

from conftest import load_fixture, issues_for, codes

POOL = "pool:bmstu:2026:target:app8.3:p3:t1:r14"
OFFERING = "offering:bmstu:2026:01.03.02:01"
CAMPAIGN = "campaign:bmstu:2026"


def _alloc(aid, qty, *, sem="dedicated_allocation", targets=(OFFERING,), scope="offering",
           beneficiaries=None, campaign=CAMPAIGN, status="accepted", valid=("2026-01-01", "2027-01-01"),
           **extra):
    p = {
        "quantity": qty,
        "quantity_semantics": "official_asserted",
        "seat_semantics": sem,
        "distribution_kind": "shared_pool" if sem == "pool_capacity" else "independent",
        "target_scope_type": scope,
        "target_refs": list(targets),
        "campaign_ref": campaign,
        "status": status,
        "valid_period": {"start": valid[0], "end": valid[1]},
    }
    if beneficiaries is not None:
        p["beneficiary_refs"] = list(beneficiaries)
    p.update(extra)
    return {"entity_id": "ADM-008", "instance_id": aid, "properties": p}


def _ov(oid, a, b, kind, *, direction=None, valid=("2026-01-01", "2027-01-01"), status="accepted"):
    p = {
        "allocation_a_ref": a,
        "allocation_b_ref": b,
        "overlap_kind": kind,
        "basis": "synthetic fixture",
        "status": status,
        "valid_period": {"start": valid[0], "end": valid[1]},
    }
    if direction:
        p["subset_direction"] = direction
    return {"entity_id": "ADM-009", "instance_id": oid, "properties": p}


def _agg(aid, *, qkind="dedicated_allocation", targets=(OFFERING,), status="exact",
         value=None, lower_bound=None, upper_bound=None, included=None, completeness="complete",
         rule_version="seat-aggregation-v2", ctx=None):
    p = {
        "query_scope": "test query",
        "query_kind": qkind,
        "query_targets": list(targets),
        "query_context": ctx or {"campaign_ref": CAMPAIGN, "as_of": "2026-06-01"},
        "included_allocations": included if included is not None else [],
        "aggregation_status": status,
        "completeness": completeness,
        "rule_version": rule_version,
        "computed_at": "2026-12-15T00:00:00+00:00",
    }
    if value is not None:
        p["value"] = value
    if lower_bound is not None:
        p["lower_bound"] = lower_bound
    if upper_bound is not None:
        p["upper_bound"] = upper_bound
    return {"entity_id": "ADM-010", "instance_id": aid, "properties": p}


def _instance(allocs, overlaps, agg):
    data = load_fixture("real_bmstu_slice.json")
    data["entities"] = [e for e in data["entities"] if e["entity_id"] not in {"ADM-008", "ADM-009", "ADM-010"}]
    data["relationships"] = [r for r in data["relationships"]
                             if r["relationship_id"] != "REL-040"
                             and not str(r["source_id"]).startswith("allocation:")]
    data["entities"].extend([copy.deepcopy(a) for a in allocs])
    data["entities"].extend([copy.deepcopy(o) for o in overlaps])
    data["entities"].append(copy.deepcopy(agg))
    return data


def _issue_codes(data):
    return codes(issues_for(data))


def test_equal_sets_saved_200_is_rejected_by_validator():
    # Critical Defect B: A=B=100; oracle union is 100, so a saved aggregate of
    # 200 must be rejected even though a naive validator might sum 100+100.
    allocs = [_alloc("A", 100), _alloc("B", 100)]
    ov = [_ov("eq", "A", "B", "equal")]
    data = _instance(allocs, ov, _agg("agg", status="exact", value=200, included=["A", "B"]))
    issues = issues_for(data)
    assert "INV-ADM-002" in codes(issues), issues
    assert any("oracle" in i["message"] or "included allocations" in i["message"] for i in issues)


def test_equal_sets_saved_100_is_accepted():
    allocs = [_alloc("A", 100), _alloc("B", 100)]
    ov = [_ov("eq", "A", "B", "equal")]
    data = _instance(allocs, ov, _agg("agg", status="exact", value=100, included=["A"]))
    issues = [i for i in issues_for(data) if i["code"] == "INV-ADM-002"]
    assert issues == [], issues


def test_validator_rejects_exact_over_unresolved_overlap():
    allocs = [_alloc("A", 100), _alloc("B", 80)]
    data = _instance(allocs, [], _agg("agg", status="exact", value=180, included=["A", "B"]))
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_rejects_exact_over_partial_overlap():
    allocs = [_alloc("A", 100), _alloc("B", 80)]
    ov = [_ov("part", "A", "B", "partial")]
    data = _instance(allocs, ov, _agg("agg", status="exact", value=180, included=["A", "B"]))
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_rejects_unknown_as_zero():
    allocs = [_alloc("A", {"status": "unknown"})]
    data = _instance(allocs, [], _agg("agg", status="exact", value=0, included=["A"]))
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_rejects_wrong_rule_version():
    allocs = [_alloc("A", 50)]
    data = _instance(allocs, [], _agg("agg", status="exact", value=50, included=["A"], rule_version="seat-aggregation-v1"))
    issues = issues_for(data)
    assert "INV-ADM-002" in codes(issues)
    assert any("rule_version" in i["message"] for i in issues)


def test_validator_rejects_inappropriate_included_allocation():
    allocs = [_alloc("A", 50, targets=[OFFERING]), _alloc("B", 70, targets=["other:offering"])]
    data = _instance(allocs, [], _agg("agg", status="exact", value=50, included=["B"]))
    issues = issues_for(data)
    assert "INV-ADM-002" in codes(issues)
    assert any("included allocations" in i["message"] for i in issues)


def test_validator_rejects_expired_period_mismatch():
    allocs = [_alloc("A", 50, valid=("2026-01-01", "2026-03-01"))]
    data = _instance(allocs, [], _agg("agg", status="exact", value=50, included=["A"]))
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_rejects_missing_campaign_context_when_mixed():
    allocs = [_alloc("A", 50, campaign="C1"), _alloc("B", 70, campaign="C2")]
    agg = _agg("agg", status="exact", value=120, included=["A", "B"], ctx={"as_of": "2026-06-01"})
    data = _instance(allocs, [], agg)
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_rejects_funding_quota_mismatch():
    allocs = [_alloc("A", 50, funding_type_ref="budget", quota_type_ref="general")]
    agg = _agg("agg", status="exact", value=50, included=["A"],
               ctx={"campaign_ref": CAMPAIGN, "as_of": "2026-06-01", "funding_type_ref": "paid"})
    data = _instance(allocs, [], agg)
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_rejects_subset_exceeds_parent():
    allocs = [_alloc("P", 100), _alloc("C", 120, parent_allocation_ref="P")]
    data = _instance(allocs, [], _agg("agg", status="exact", value=120, included=["P", "C"]))
    assert "INV-ADM-002" in _issue_codes(data)


def test_validator_accepts_disjoint_exact_and_rejects_wrong_completeness():
    allocs = [_alloc("A", 60), _alloc("B", 40)]
    ov = [_ov("d", "A", "B", "disjoint")]
    good = _instance(allocs, ov, _agg("agg", status="exact", value=100, included=["A", "B"]))
    assert "INV-ADM-002" not in _issue_codes(good)
    bad = _instance(allocs, ov, _agg("agg", status="exact", value=100, included=["A", "B"], completeness="known_subset"))
    assert "INV-ADM-002" in _issue_codes(bad)


def test_validator_accepts_partial_lower_bound_and_rejects_numeric_value():
    allocs = [_alloc("A", 50), _alloc("B", {"status": "unknown"})]
    ov = [_ov("d", "A", "B", "disjoint")]
    good = _instance(allocs, ov, _agg(
        "agg", status="partial_lower_bound", lower_bound=50, included=["A", "B"], completeness="known_subset"))
    assert "INV-ADM-002" not in _issue_codes(good)
    bad = _instance(allocs, ov, _agg(
        "agg", status="partial_lower_bound", lower_bound=50, value=50, included=["A", "B"],
        completeness="known_subset"))
    assert "INV-ADM-002" in _issue_codes(bad)


def test_validator_shared_pool_is_not_dedicated_allocation():
    allocs = [_alloc("P", 100, sem="pool_capacity", targets=[POOL], scope="pool", beneficiaries=[OFFERING])]
    unknown_agg = _agg("agg", status="unknown", included=[], completeness="unknown")
    data = _instance(allocs, [], unknown_agg)
    assert "INV-ADM-002" not in _issue_codes(data)
    wrong = _instance(allocs, [], _agg("agg", status="exact", value=100, included=["P"]))
    assert "INV-ADM-002" in _issue_codes(wrong)


def test_validator_rejects_subset_without_direction():
    allocs = [_alloc("A", 100), _alloc("B", 50)]
    ov = [_ov("s", "A", "B", "subset")]  # subset_direction deliberately missing
    data = _instance(allocs, ov, _agg("agg", status="exact", value=100, included=["A"]))
    issues = issues_for(data)
    assert "INV-ADM-002" in codes(issues)
    assert any("subset_direction" in i["message"] for i in issues)


def test_validator_rejects_exact_over_incomplete_target_coverage():
    # A has 60 known dedicated seats; the requested target B has no allocation.
    # Saved exact=60 must be rejected by the common oracle (partial_lower_bound).
    allocs = [_alloc("A", 60)]
    agg = _agg(
        "agg", qkind="sum_dedicated_allocations",
        targets=[OFFERING, "offering:bmstu:2026:missing-target"],
        status="exact", value=60, included=["A"], completeness="complete",
    )
    issues = issues_for(_instance(allocs, [], agg))
    assert "INV-ADM-002" in codes(issues), issues
    assert any("oracle" in i["message"] or "status" in i["message"] for i in issues)


def test_validator_rejects_missing_query_kind():
    allocs = [_alloc("A", 60)]
    agg = _agg("agg", qkind=None, status="exact", value=60, included=["A"])
    issues = issues_for(_instance(allocs, [], agg))
    assert "INV-ADM-002" in codes(issues), issues
    assert any("query_kind" in i["message"] for i in issues), issues


def test_validator_rejects_missing_or_unknown_query_context():
    allocs = [_alloc("A", 60)]
    for ctx in (
        {"campaign_ref": CAMPAIGN},  # as_of missing
        {"as_of": "2026-06-01"},  # campaign_ref missing
        {"campaign_ref": {"status": "unknown"}, "as_of": "2026-06-01"},
        {"campaign_ref": CAMPAIGN, "as_of": "bad-date"},
    ):
        agg = _agg("agg", status="exact", value=60, included=["A"], ctx=ctx)
        issues = issues_for(_instance(allocs, [], agg))
        assert "INV-ADM-002" in codes(issues), (ctx, issues)


def test_validator_accepts_complete_coverage_and_context_exact():
    allocs = [_alloc("A", 60)]
    agg = _agg("agg", status="exact", value=60, included=["A"], completeness="complete")
    issues = [i for i in issues_for(_instance(allocs, [], agg)) if i["code"] == "INV-ADM-002"]
    assert issues == [], issues
