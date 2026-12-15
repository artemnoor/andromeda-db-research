# -*- coding: utf-8 -*-
import copy

from conftest import load_fixture, issues_for, codes


def test_admin_cycle_forbidden():
    data = load_fixture("real_urfu_slice.json")
    data["entities"] += [
        {"entity_id": "ORG-005", "instance_id": "orgrel:cycle1", "properties": {
            "relation_kind": "administrative_subordination", "from_unit_id": "unit:urfu:iem", "to_unit_id": "unit:urfu:nti",
            "valid_period": {"start": "2020-01-01", "end": None}, "verification_status": "verified"}},
        {"entity_id": "ORG-005", "instance_id": "orgrel:cycle2", "properties": {
            "relation_kind": "administrative_subordination", "from_unit_id": "unit:urfu:nti", "to_unit_id": "unit:urfu:iem",
            "valid_period": {"start": "2020-01-01", "end": None}, "verification_status": "verified"}},
    ]
    data["relationships"] += [
        {"relationship_id": "REL-004", "source_id": "orgrel:cycle1", "target_id": "unit:urfu:iem"},
        {"relationship_id": "REL-006", "source_id": "orgrel:cycle1", "target_id": "unit:urfu:nti"},
        {"relationship_id": "REL-004", "source_id": "orgrel:cycle2", "target_id": "unit:urfu:nti"},
        {"relationship_id": "REL-006", "source_id": "orgrel:cycle2", "target_id": "unit:urfu:iem"},
    ]
    assert "INV-ORG-003" in codes(issues_for(data))


def test_relationship_cardinality_max():
    data = load_fixture("real_bmstu_slice.json")
    data["entities"].append({"entity_id": "ORG-004", "instance_id": "unittype:faculty", "properties": {
        "code": "faculty", "name": "Факультет", "definition": "Тип."}})
    data["relationships"].append({"relationship_id": "REL-002", "source_id": "unit:bmstu:iu9", "target_id": "unittype:faculty"})
    assert "CARDINALITY_MAX" in codes(issues_for(data))


def test_relationship_cardinality_mandatory():
    data = load_fixture("real_bmstu_slice.json")
    data["relationships"] = [r for r in data["relationships"] if not (r["relationship_id"] == "REL-086" and r["source_id"] == "item:bmstu:01.03.02-01:2026:foreign-language:1")]
    assert "CARDINALITY_MANDATORY" in codes(issues_for(data))


def test_duplicate_relationship():
    data = load_fixture("real_bmstu_slice.json")
    rel = next(r for r in data["relationships"] if r["relationship_id"] == "REL-001")
    data["relationships"].append(copy.deepcopy(rel))
    assert "DUPLICATE_RELATIONSHIP" in codes(issues_for(data))


def test_unknown_relationship():
    data = load_fixture("real_bmstu_slice.json")
    data["relationships"].append({"relationship_id": "REL-999", "source_id": "org:bmstu", "target_id": "unit:bmstu:iu9"})
    assert "UNKNOWN_RELATIONSHIP" in codes(issues_for(data))


def test_missing_required_scope_context():
    data = load_fixture("real_bmstu_slice.json")
    alloc = next(e for e in data["entities"] if e["entity_id"] == "ADM-008")
    alloc["properties"].pop("target_refs")
    assert "MISSING_MANDATORY_PROPERTY" in codes(issues_for(data))


def test_unknown_saved_result_version_is_explicit():
    data = load_fixture("career.json")
    saved = next(e for e in data["entities"] if e["entity_id"] == "CAR-009")
    saved["properties"]["release_ref"] = {"status": "unknown"}
    saved["properties"]["status"] = "invalid"
    # an explicit unknown release must not coexist with a known canonical link
    data["relationships"] = [r for r in data["relationships"] if not (r["relationship_id"] == "REL-147" and r["source_id"] == "saved:token1")]
    assert issues_for(data) == []
    saved["properties"]["status"] = "active"
    assert "INV-CAR-002" in codes(issues_for(data))


def test_invalid_enum_value():
    data = load_fixture("real_bmstu_slice.json")
    data["entities"][0]["properties"]["organization_kind"] = "school"
    assert "INVALID_ENUM" in codes(issues_for(data))


def test_unknown_property():
    data = load_fixture("real_bmstu_slice.json")
    data["entities"][0]["properties"]["jsonb_blob"] = {"anything": True}
    assert "UNKNOWN_PROPERTY" in codes(issues_for(data))
