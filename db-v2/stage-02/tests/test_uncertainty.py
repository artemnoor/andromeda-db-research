# -*- coding: utf-8 -*-
import pytest

from conftest import load_fixture, issues_for, codes
from place_aggregation import aggregate_places


def _entity(instance_id, props):
    return {"entity_id": "ORG-001", "instance_id": instance_id, "properties": props}


def _valid(**overrides):
    p = {"official_name": "X", "organization_kind": "university", "status": "active"}
    p.update(overrides)
    return {"context": {}, "relationships": [], "entities": [_entity("org:x", p)]}


def test_known_zero_and_false_are_values():
    assert issues_for(_valid()) == []
    # explicit known 0/false at a numeric/boolean property are valid (zero is not unknown)
    data = load_fixture("career.json")
    promo = next(e for e in data["entities"] if e["entity_id"] == "CAR-011")
    promo["properties"]["ranking_effect"] = {"boost": 0}
    assert issues_for(data) == []


def test_unknown_not_stated_not_applicable_are_distinct():
    data = load_fixture("real_bmstu_slice.json")
    alloc = next(e for e in data["entities"] if e["entity_id"] == "ADM-008")
    alloc["properties"]["quantity"] = {"status": "unknown"}
    assert "INV-ADM-002" not in codes(issues_for(data))  # no aggregate declared
    alloc["properties"]["quantity"] = {"status": "not_stated"}
    assert issues_for(data) == []
    alloc["properties"]["quantity"] = {"status": "not_applicable"}
    assert issues_for(data) == []
    alloc["properties"]["quantity"] = {"status": "withheld"}
    assert issues_for(data) == []


def test_contradictory_requires_candidates():
    data = load_fixture("real_bmstu_slice.json")
    alloc = next(e for e in data["entities"] if e["entity_id"] == "ADM-008")
    alloc["properties"]["quantity"] = {"status": "contradictory"}
    assert "CONTRADICTION_WITHOUT_CANDIDATES" in codes(issues_for(data))
    alloc["properties"]["quantity"] = {"status": "contradictory", "candidates": [4, 6]}
    assert "CONTRADICTION_WITHOUT_CANDIDATES" not in codes(issues_for(data))


def test_unknown_not_zero_in_aggregate():
    base = {"quantity_semantics": "official_asserted", "seat_semantics": "dedicated_allocation",
            "distribution_kind": "independent", "target_scope_type": "offering",
            "campaign_ref": "C1", "status": "accepted", "valid_from": "2026-01-01", "valid_to": "2027-01-01"}
    allocations = [dict(base, id="A", quantity=0, target_refs=["O1"]),
                   dict(base, id="B", quantity={"status": "unknown"}, target_refs=["O2"])]
    overlaps = [{"id": "R", "allocation_a_ref": "A", "allocation_b_ref": "B", "overlap_kind": "disjoint",
                 "status": "accepted", "valid_from": "2026-01-01", "valid_to": "2027-01-01"}]
    r = aggregate_places(allocations, {"query_kind": "aggregate_capacity", "target_ids": ["O1", "O2"],
                                       "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}, overlaps)
    assert r["status"] == "partial_lower_bound" and r["lower_bound"] == 0 and r["value"] is None


def test_unknown_quantity_not_negative_or_zero_in_instance():
    data = load_fixture("real_bmstu_slice.json")
    alloc = next(e for e in data["entities"] if e["entity_id"] == "ADM-008")
    alloc["properties"]["quantity"] = -1
    assert "INVALID_INTEGER" in codes(issues_for(data))
