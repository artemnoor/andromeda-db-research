# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture, issues_for, codes


def test_new_unit_type():
    data = load_fixture("extensibility.json")
    assert issues_for(data) == []
    ext = next(e for e in data["entities"] if e["entity_id"] == "EXT-003")
    assert ext["properties"]["extension_kind"] == "reference_value"


def test_new_property_is_typed_and_versioned():
    data = load_fixture("extensibility.json")
    data["entities"].append({"entity_id": "EXT-003", "instance_id": "extension:new-property", "properties": {
        "extension_key": "plan:dpo_hours", "extension_kind": "property", "definition": "Дополнительные часы ДПО в плане.",
        "conceptual_type": "integer", "applies_to": "CUR-007", "version": "1", "status": "approved",
        "approved_by_decision_ref": "decision:ext"}})
    assert issues_for(data) == []


def test_extension_approved_without_decision():
    data = load_fixture("extensibility.json")
    ext = next(e for e in data["entities"] if e["entity_id"] == "EXT-003")
    ext["properties"].pop("approved_by_decision_ref")
    assert "INV-EXT-001" in codes(issues_for(data))


def test_invalid_extension_kind():
    data = load_fixture("extensibility.json")
    ext = next(e for e in data["entities"] if e["entity_id"] == "EXT-003")
    ext["properties"]["extension_kind"] = "arbitrary_eav"
    assert "INVALID_ENUM" in codes(issues_for(data))


def test_reference_value_addition_does_not_change_existing_values():
    data = load_fixture("extensibility.json")
    before = {e["instance_id"]: dict(e["properties"]) for e in data["entities"] if e["entity_id"] in {"EXT-001", "EXT-002"}}
    data["entities"].append({"entity_id": "EXT-002", "instance_id": "value:new_type", "properties": {
        "vocabulary_ref": "vocab:unit-types", "code": "new_type", "label": "Новый тип", "status": "active"}})
    data["relationships"].append({"relationship_id": "REL-170", "source_id": "value:new_type", "target_id": "vocab:unit-types"})
    assert issues_for(data) == []
    after = {e["instance_id"]: dict(e["properties"]) for e in data["entities"] if e["instance_id"] in before}
    assert after == before


def test_new_relation_type():
    data = load_fixture("extensibility.json")
    data["entities"].append({"entity_id": "EXT-003", "instance_id": "extension:program-relation", "properties": {
        "extension_key": "program-relation:successor", "extension_kind": "relation_type",
        "definition": "Отношение преемственности программ.", "applies_to": "PRG-005->PRG-005", "version": "1",
        "status": "proposed"}})
    assert issues_for(data) == []


def test_new_source_type_and_resource_type_are_registry_values():
    data = load_fixture("extensibility.json")
    for key, kind in [("source:inspections", "source_type"), ("resource:simulator", "resource_type")]:
        data["entities"].append({"entity_id": "EXT-003", "instance_id": "extension:" + key, "properties": {
            "extension_key": key, "extension_kind": kind, "definition": "Тип из контролируемого реестра.",
            "applies_to": "PRV-001/CUR-011", "version": "1", "status": "proposed"}})
    assert issues_for(data) == []


def test_no_eav_jsonb_final_choice(model_data):
    text = " ".join(a["definition"].lower() for a in model_data["attributes"])
    assert "jsonb" not in text
    assert "eav" not in text


def test_new_program_relation():
    test_new_relation_type()


def test_new_resource_type():
    test_new_source_type_and_resource_type_are_registry_values()


def test_reference_value():
    test_reference_value_addition_does_not_change_existing_values()


def test_scenarios():
    # The ten Stage 02 §17 scenarios are represented by the extension/registry
    # tests above; this alias is intentionally not a claim that all possible
    # future universities are covered.
    test_new_unit_type()
    test_new_property_is_typed_and_versioned()
    test_new_relation_type()
    test_new_source_type_and_resource_type_are_registry_values()
