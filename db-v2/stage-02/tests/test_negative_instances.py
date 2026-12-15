# -*- coding: utf-8 -*-
import copy
import json

import pytest

from conftest import load_fixture, issues_for, codes


def test_static_negative_cases():
    fixture = load_fixture("negative_instances.json")
    failures = []
    for case in fixture["cases"]:
        got = codes(issues_for(case["instance"]))
        if case["expected"] not in got:
            failures.append((case["id"], case["expected"], got))
    assert not failures, failures


def _base():
    return load_fixture("real_bmstu_slice.json")


def _add(data, entity):
    data["entities"].append(entity)
    return data


def _add_rel(data, rid, sid, tid):
    data["relationships"].append({"relationship_id": rid, "source_id": sid, "target_id": tid})
    return data


def test_duplicate_curriculum_requires_ambiguous():
    data = _base()
    item = copy.deepcopy(next(e for e in data["entities"] if e["instance_id"].startswith("item:bmstu") and e["instance_id"].endswith(":1")))
    item["instance_id"] = "item:duplicate"
    item["properties"]["ordinal"] = 99
    _add(data, item)
    _add_rel(data, "REL-082", "item:duplicate", "plan-edition:bmstu:01.03.02-01:2026:1")
    _add_rel(data, "REL-084", "item:duplicate", "discipline:foreign-language")
    _add_rel(data, "REL-086", "item:duplicate", "assessment:pass")
    assert "INV-CUR-001" in codes(issues_for(data))
    item["properties"]["identity_status"] = "ambiguous"
    assert "INV-CUR-001" not in codes(issues_for(data))


def test_parsed_plan_without_items():
    data = _base()
    # remove both items and their relationships
    data["entities"] = [e for e in data["entities"] if e["entity_id"] != "CUR-007"]
    data["relationships"] = [r for r in data["relationships"] if not r["source_id"].startswith("item:")]
    assert "INV-CUR-003" in codes(issues_for(data))


def test_unavailable_plan_with_items():
    data = _base()
    plan = next(e for e in data["entities"] if e["instance_id"] == "plan:bmstu:01.03.02-01:2026")
    plan["properties"]["status"] = "unavailable"
    assert "INV-CUR-003" in codes(issues_for(data))


def _agg(agg_id, *, qkind="pool_capacity", targets=None, status="exact", value=None,
         included=None, completeness="complete", rule_version="seat-aggregation-v2",
         ctx=None, **extra):
    props = {
        "query_scope": "pool capacity query", "query_kind": qkind,
        "query_targets": targets or ["pool:bmstu:2026:target:app8.3:p3:t1:r14"],
        "query_context": ctx or {"campaign_ref": "campaign:bmstu:2026", "as_of": "2026-06-01"},
        "included_allocations": included if included is not None else ["allocation:bmstu:2026:target:r14"],
        "aggregation_status": status, "completeness": completeness,
        "rule_version": rule_version, "computed_at": "2026-12-15T00:00:00+00:00",
    }
    if value is not None:
        props["value"] = value
    props.update(extra)
    return {"entity_id": "ADM-010", "instance_id": agg_id, "properties": props}


def test_aggregation_overclaims_exact_with_unknown():
    data = _base()
    _add(data, _agg("agg:bad", value=4))
    alloc = next(e for e in data["entities"] if e["entity_id"] == "ADM-008")
    alloc["properties"]["quantity"] = {"status": "unknown"}
    assert "INV-ADM-002" in codes(issues_for(data))


def test_aggregation_value_mismatch():
    data = _base()
    pool = next(e for e in data["entities"] if e["entity_id"] == "ADM-007")["instance_id"]
    cp = {"valid_from": "2026-01-01", "valid_to": "2027-01-01"}
    for aid, qty, parent in [("agg-parent", 100, None), ("agg-child1", 20, "agg-parent"), ("agg-child2", 30, "agg-parent")]:
        props = {"quantity": qty, "quantity_semantics": "quota_component" if parent else "total",
                 "seat_semantics": "quota_component" if parent else "pool_capacity",
                 "distribution_kind": "child_allocation" if parent else "aggregate",
                 "target_scope_type": "pool", "target_refs": [pool], "status": "accepted",
                 "campaign_ref": "campaign:bmstu:2026", "valid_period": {"start": "2026-01-01", "end": "2027-01-01"}}
        if parent:
            props["parent_allocation_ref"] = parent
        data["entities"].append({"entity_id": "ADM-008", "instance_id": aid, "properties": props})
    data["entities"].append(_agg(
        "agg:wrong", targets=[pool], included=["agg-parent", "agg-child1", "agg-child2"],
        status="exact", value=150,
    ))
    issues = issues_for(data)
    assert "INV-ADM-002" in codes(issues)
    assert any("oracle" in i["message"] for i in issues)


def test_accepted_fact_without_decision():
    data = load_fixture("provenance.json")
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    fact["properties"].pop("decision_ref")
    assert "MISSING_MANDATORY_PROPERTY" in codes(issues_for(data))
    # relation to decision can be removed, but property is the conceptual basis
    data = load_fixture("provenance.json")
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    fact["properties"]["decision_ref"] = None
    assert "INVALID_REFERENCE" in codes(issues_for(data)) or "MISSING_REFERENCE" in codes(issues_for(data))


def test_stale_recommendation_not_marked():
    data = load_fixture("career.json")
    release = next(e for e in data["entities"] if e["entity_id"] == "PUB-001")
    release["properties"]["status"] = "archived"
    assert "INV-CAR-001" in codes(issues_for(data))


def test_saved_result_revoked_without_time():
    data = load_fixture("career.json")
    saved = next(e for e in data["entities"] if e["entity_id"] == "CAR-009")
    saved["properties"]["status"] = "revoked"
    assert "INV-CAR-002" in codes(issues_for(data))


def test_promotion_without_disclosure():
    data = load_fixture("career.json")
    promo = next(e for e in data["entities"] if e["entity_id"] == "CAR-011")
    promo["properties"]["disclosure_text"] = ""
    assert "EMPTY_VALUE" in codes(issues_for(data)) or "INV-CAR-003" in codes(issues_for(data))
    promo["properties"]["disclosure_text"] = "x"
    promo["properties"].pop("disclosure_text")
    assert "MISSING_MANDATORY_PROPERTY" in codes(issues_for(data))


def test_multiple_active_releases():
    data = load_fixture("governance.json")
    first = next(e for e in data["entities"] if e["entity_id"] == "PUB-001")
    first["properties"]["status"] = "active"
    _add(data, {"entity_id": "PUB-001", "instance_id": "release:x:2025", "properties": {
        "release_key": "x-2025:v1", "scope_org_ref": "org:x", "created_at": "2025-10-01T00:00:00+00:00", "manifest_digest": "b" * 64, "status": "active"}})
    _add(data, {"entity_id": "PUB-002", "instance_id": "activation:x:2025", "properties": {
        "release_ref": "release:x:2025", "activated_at": "2025-10-05T00:00:00+00:00", "status": "active"}})
    _add_rel(data, "REL-166", "activation:x:2025", "release:x:2025")
    assert "INV-PUB-001" in codes(issues_for(data))


def test_publication_without_decision_or_release():
    data = load_fixture("governance.json")
    pub = next(e for e in data["entities"] if e["entity_id"] == "PUB-003")
    pub["properties"].pop("decision_ref")
    pub["properties"].pop("release_ref")
    assert "INV-PUB-002" in codes(issues_for(data))


def test_extension_approved_without_decision():
    data = load_fixture("extensibility.json")
    ext = next(e for e in data["entities"] if e["entity_id"] == "EXT-003")
    ext["properties"].pop("approved_by_decision_ref")
    assert "INV-EXT-001" in codes(issues_for(data))


def test_invalid_money_shape():
    data = _base()
    tuition = next(e for e in data["entities"] if e["entity_id"] == "ADM-018")
    tuition["properties"]["amount"] = 699000
    assert "INVALID_MONEY" in codes(issues_for(data))


def test_wrong_temporal_order_and_interval():
    data = _base()
    data["entities"][0]["recorded_at"] = "2026-10-02T00:00:00+00:00"
    data["entities"][0]["observed_at"] = "2026-10-01T00:00:00+00:00"
    data["entities"][0]["published_at"] = "2026-09-30T00:00:00+00:00"
    data["entities"][0]["decided_at"] = "2026-10-01T00:00:00+00:00"
    assert "TEMPORAL_ORDER" in codes(issues_for(data))
    data = _base()
    data["entities"][0]["valid_from"] = "2026-02-01"
    data["entities"][0]["valid_to"] = "2026-01-01"
    assert "INVALID_INTERVAL" in codes(issues_for(data))
