# -*- coding: utf-8 -*-
import copy

from conftest import load_fixture, issues_for, codes


def test_reference_epistemic_wrapper_does_not_crash():
    data = load_fixture("real_bmstu_slice.json")
    item = next(e for e in data["entities"] if e["entity_id"] == "CUR-007")
    item["properties"]["plan_edition_ref"] = {"status": "unknown"}
    issues = issues_for(data)
    assert isinstance(issues, list)
    assert "INV-REF-001" in {i["code"] for i in issues}


def test_unknown_decision_does_not_satisfy_approved_extension():
    data = load_fixture("extensibility.json")
    ext = next(e for e in data["entities"] if e["entity_id"] == "EXT-003")
    ext["properties"]["approved_by_decision_ref"] = {"status": "not_applicable"}
    assert "INV-EXT-001" in codes(issues_for(data))


def test_unknown_aggregate_value_does_not_crash():
    data = load_fixture("real_bmstu_slice.json")
    data["entities"].append({"entity_id": "ADM-010", "instance_id": "agg:x", "properties": {
        "query_scope": "pool", "query_kind": "pool_capacity",
        "query_targets": ["pool:bmstu:2026:target:app8.3:p3:t1:r14"],
        "query_context": {"campaign_ref": "campaign:bmstu:2026", "as_of": "2026-06-01"},
        "included_allocations": ["allocation:bmstu:2026:target:r14"], "aggregation_status": "exact",
        "value": {"status": "not_applicable"}, "completeness": "complete", "rule_version": "seat-aggregation-v2",
        "computed_at": "2026-12-15T00:00:00+00:00"}})
    assert "INV-ADM-002" in codes(issues_for(data))


def test_reference_cardinality_single_vs_list():
    data = load_fixture("real_bmstu_slice.json")
    unit = next(e for e in data["entities"] if e["instance_id"] == "unit:bmstu:l2")
    unit["properties"]["unit_type_id"] = ["unittype:department", "unittype:department"]
    assert "REFERENCE_CARDINALITY" in codes(issues_for(data))


def test_interval_one_sided_and_bad_date():
    data = load_fixture("real_bmstu_slice.json")
    org = next(e for e in data["entities"] if e["entity_id"] == "ORG-001")
    org["valid_from"] = "2026-01-01garbage"
    assert "INVALID_DATETIME" in codes(issues_for(data)) or "INVALID_DATE" in codes(issues_for(data))


def test_publication_requires_known_refs():
    data = load_fixture("governance.json")
    p = next(e for e in data["entities"] if e["entity_id"] == "PUB-003")
    p["properties"]["decision_ref"] = {"status": "unknown"}
    p["properties"]["release_ref"] = {"status": "unknown"}
    assert "INV-PUB-002" in codes(issues_for(data))
