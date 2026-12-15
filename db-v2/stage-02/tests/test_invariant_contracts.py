# -*- coding: utf-8 -*-
"""Targeted negative contracts for executable invariants not covered elsewhere."""
from __future__ import annotations

import copy
import sys

from conftest import load_fixture, issues_for, codes, STAGE

sys.path.insert(0, str(STAGE / "validation"))


def test_inv_org_001_relation_kind_required():
    data = load_fixture("real_urfu_slice.json")
    rel = next(e for e in data["entities"] if e["entity_id"] == "ORG-005")
    rel["properties"].pop("relation_kind")
    assert "INV-ORG-001" in codes(issues_for(data))


def test_inv_org_003_administrative_cycle_detected():
    data = load_fixture("real_urfu_slice.json")
    data["entities"].append({
        "entity_id": "ORG-005", "instance_id": "orgrel:urfu:cycle",
        "properties": {
            "relation_kind": "administrative_subordination",
            "from_organization_id": "org:urfu", "to_unit_id": "unit:urfu:nti",
            "valid_period": {"start": "2020-01-01", "open_end": True},
            "verification_status": "verified",
        },
    })
    assert "INV-ORG-003" in codes(issues_for(data))


def test_inv_cur_002_duplicate_ordinal_in_plan_edition():
    data = load_fixture("real_bmstu_slice.json")
    item = copy.deepcopy(next(e for e in data["entities"] if e["entity_id"] == "CUR-007"))
    item["instance_id"] = "item:duplicate-ordinal"
    # same ordinal 1 in the same edition (and same discipline/semester)
    data["entities"].append(item)
    data["relationships"] += [
        {"relationship_id": "REL-082", "source_id": item["instance_id"], "target_id": "plan-edition:bmstu:01.03.02-01:2026:1"},
        {"relationship_id": "REL-084", "source_id": item["instance_id"], "target_id": "discipline:foreign-language"},
        {"relationship_id": "REL-086", "source_id": item["instance_id"], "target_id": "assessment:pass"},
    ]
    assert "INV-CUR-002" in codes(issues_for(data))


def test_inv_cls_002_taxonomy_category_cycle():
    data = load_fixture("provenance.json")
    data["entities"] += [
        {"entity_id": "CLS-001", "instance_id": "tax:a", "properties": {"taxonomy_key": "a", "name": "A", "purpose": "test", "status": "active"}},
        {"entity_id": "CLS-002", "instance_id": "tv:a:1", "properties": {"taxonomy_ref": "tax:a", "version_label": "1", "definition_digest": "a" * 64, "status": "published"}},
        {"entity_id": "CLS-003", "instance_id": "cat:a:1:x", "properties": {"taxonomy_version_ref": "tv:a:1", "code": "x", "name": "X", "definition": "x", "ordinal": 1, "parent_category_ref": "cat:a:1:y"}},
        {"entity_id": "CLS-003", "instance_id": "cat:a:1:y", "properties": {"taxonomy_version_ref": "tv:a:1", "code": "y", "name": "Y", "definition": "y", "ordinal": 2, "parent_category_ref": "cat:a:1:x"}},
    ]
    data["relationships"] += [
        {"relationship_id": "REL-097", "source_id": "tv:a:1", "target_id": "tax:a"},
        {"relationship_id": "REL-098", "source_id": "cat:a:1:x", "target_id": "tv:a:1"},
        {"relationship_id": "REL-098", "source_id": "cat:a:1:y", "target_id": "tv:a:1"},
    ]
    assert "INV-CLS-002" in codes(issues_for(data))


def test_inv_prv_001_unknown_decision_does_not_confirm_fact():
    data = load_fixture("provenance.json")
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    fact["properties"]["decision_ref"] = {"status": "unknown"}
    assert "INV-PRV-001" in codes(issues_for(data))


def test_inv_adm_001_child_allocation_requires_parent():
    data = load_fixture("real_bmstu_slice.json")
    alloc = next(e for e in data["entities"] if e["entity_id"] == "ADM-008")
    alloc["properties"]["distribution_kind"] = "child_allocation"
    alloc["properties"].pop("parent_allocation_ref", None)
    assert "INV-ADM-001" in codes(issues_for(data))


def test_inv_tmp_001_invalid_interval_rejected():
    data = load_fixture("real_bmstu_slice.json")
    data["entities"][0]["valid_from"] = "2026-12-31"
    data["entities"][0]["valid_to"] = "2026-01-01"
    assert any(c in {"INV-TMP-001", "INVALID_INTERVAL"} for c in codes(issues_for(data)))
