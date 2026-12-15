# -*- coding: utf-8 -*-
import copy
import json

import pytest

from validate_model import validate_model


def _mutate(model, fn):
    m = copy.deepcopy(model)
    fn(m)
    return m


def test_model_schema_and_semantics(model_data, schema):
    import jsonschema
    jsonschema.Draft202012Validator(schema).validate(model_data)
    assert validate_model(model_data) == []
    assert model_data["counts"]["entities"] == len(model_data["entities"])
    assert model_data["counts"]["attributes"] == len(model_data["attributes"])
    assert model_data["counts"]["relationships"] == len(model_data["relationships"])


def test_scope_and_domains(model_data):
    domains = {d["domain_id"]: d for d in model_data["domains"]}
    assert len(domains) == 14
    assert domains["DOM-ORG"]["classification"] == "core"
    assert domains["DOM-CAR"]["classification"] == "auxiliary"
    assert domains["DOM-EVT"]["classification"] == "perspective"
    labels = {r["category"] for r in model_data["requirements"]}
    assert labels == {"A", "B", "C"}
    assert not any("EAV" in a["definition"].upper() and "запрещ" not in a["definition"].lower() for a in model_data["attributes"])


def test_entity_identity_and_kind(model_data):
    kinds = {e["entity_kind"] for e in model_data["entities"]}
    assert {"entity", "classification_concept", "assertion", "observation", "document", "derived", "policy", "registry"} <= kinds
    for e in model_data["entities"]:
        assert e["identity_semantics"].strip()
        assert e["definition"].strip()
        assert e["mandatory_properties"], e["entity_id"]


def test_duplicate_entity(model_data):
    m = _mutate(model_data, lambda x: x["entities"].append(copy.deepcopy(x["entities"][0])))
    assert "DUP_ENTITY" in {i["code"] for i in validate_model(m, check_schema=False)}


def test_unknown_entity_reference(model_data):
    def f(x):
        x["relationships"][0]["target_entity"] = "ORG-999"
    assert "UNKNOWN_ENTITY" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_unknown_conceptual_type(model_data):
    def f(x):
        x["attributes"][0]["conceptual_type"] = "postgres_jsonb"
    assert "UNKNOWN_TYPE" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_bad_cardinality(model_data):
    def f(x):
        x["relationships"][0]["source_cardinality"] = "many"
    assert "INVALID_CARDINALITY" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_missing_mandatory_property(model_data):
    def f(x):
        x["entities"][0]["mandatory_properties"] = []
    assert "MANDATORY_MISSING" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_unknown_lifecycle(model_data):
    def f(x):
        x["entities"][0]["lifecycle"] = "LC-NOT-REAL"
    assert "UNKNOWN_LIFECYCLE" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_duplicate_requirement(model_data):
    def f(x):
        x["requirements"].append(copy.deepcopy(x["requirements"][0]))
    assert "DUP_REQUIREMENT" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_count_mismatch(model_data):
    def f(x):
        x["counts"]["entities"] += 1
    assert "COUNT_MISMATCH" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_unknown_evidence(model_data):
    def f(x):
        x["entities"][0]["evidence"].append("EV-999")
    assert "UNKNOWN_EVIDENCE" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_invalid_allowed_reference(model_data):
    def f(x):
        x["attributes"][0]["allowed_values"] = "ORG-999"
    assert "INVALID_ALLOWED_REF" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_lifecycle_unknown_transition_state(model_data):
    def f(x):
        x["lifecycles"][0]["transitions"].setdefault("active", []).append("cursed")
    assert "LIFECYCLE_UNKNOWN_STATE" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_requirement_without_test(model_data):
    def f(x):
        x["requirements"][0]["tests"] = []
    assert "REQUIREMENT_NO_TEST" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_empty_definition_required(model_data):
    def f(x):
        x["entities"][0]["definition"] = ""
    assert "EMPTY_REQUIRED" in {i["code"] for i in validate_model(_mutate(model_data, f), check_schema=False)}


def test_invalid_model_metadata_and_dangling_coverage(model_data):
    import copy
    m = copy.deepcopy(model_data)
    m["generated_at"] = "not-a-date"
    m["requirements"][0]["tests"] = [""]
    m["evidence"][0]["sha256"] = "bad"
    m["requirements"][0]["covered_by_entities"] = ["ORG-999"]
    m["domains"][0]["definition"] = "   "
    issues = validate_model(m)
    codes = {i["code"] for i in issues}
    assert {"MODEL_SCHEMA", "INVALID_TEST_REFERENCE", "INVALID_EVIDENCE_DIGEST", "UNKNOWN_COVERED_ENTITY", "EMPTY_REQUIRED"} & codes
