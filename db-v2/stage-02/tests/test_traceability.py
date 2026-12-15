# -*- coding: utf-8 -*-
import csv
from collections import Counter
from pathlib import Path

import pytest

STAGE = Path(__file__).resolve().parents[1]
PUBLIC_PROBLEMS = [f"P-{i:02d}" for i in [1,3,4,5,6,7,8,9,10,11,13,14,15,16,17,18,19,20,21,22,25,26,27,28,29,30,31,32,33]]
TRANSFORMATION = {"PRESERVE", "RENAME", "SPLIT", "MERGE", "TRANSFORM", "DERIVE", "EXTERNAL", "DEPRECATE", "UNRESOLVED"}


def rows(name):
    with open(STAGE / name, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_problem_traceability_29():
    data = rows("problem-traceability.csv")
    assert len(data) == 29
    ids = {r["problem_id"] for r in data}
    assert ids == set(PUBLIC_PROBLEMS)
    assert len(ids) == len(data)
    assert all(r["model_relevance"] in {"DIRECT", "INDIRECT", "NONE"} for r in data)
    assert all(r["status"] for r in data)
    for r in data:
        if r["model_relevance"] == "DIRECT":
            assert r["model_parts"], r
            assert r["resolution_type"], r


def test_as_is_mapping():
    data = rows("as-is-to-to-be.csv")
    assert len(data) >= 50
    assert len({r["mapping_id"] for r in data}) == len(data)
    assert {r["transformation"] for r in data} <= TRANSFORMATION
    for r in data:
        assert r["as_is_object"]
        assert r["as_is_object_type"] in {"table", "column", "view", "service", "roles", "frontend", "artifact", "external_service", "tables", "views", "relation"}
        assert r["to_be_object"]
        assert r["potential_loss"] and r["resolution"]
        if r["transformation"] in {"MERGE", "DEPRECATE"}:
            assert r["normalization"] and r["evidence"], r["mapping_id"]


def test_research_scenarios_87():
    data = rows("research-scenario-mapping.csv")
    assert len(data) == 87
    assert len({r["mapping_id"] for r in data}) == 87
    assert Counter(r["research_status"] for r in data) == Counter({"Пройдено на стенде": 55, "Частично": 29, "Не измерено": 2, "Порог нарушен": 1})
    for r in data:
        assert r["mapping_type"] == "scenario"
        assert r["required_semantic_capability"]
        assert r["notes"]
        if r["applicability_to_model"] == "direct":
            assert r["model_entities"]
        # analytical assessment is never labelled as a passed model test
        assert r["current_system_assessment_type"] == "analytical_code_review_not_acceptance_test"


def test_hypotheses_48():
    data = rows("research-hypotheses-mapping.csv")
    assert len(data) == 48
    assert len({r["mapping_id"] for r in data}) == 48
    assert Counter(r["research_status"] for r in data) == Counter({"Подтверждена на наборе": 25, "Опровергнута на наборе": 13, "Недостаточно данных": 10})
    assert {r["mapping_type"] for r in data} == {"hypothesis"}


def test_requirements_66_cover_entities(model_data):
    data = rows("requirements-traceability.csv")
    assert len(data) == 66
    ids = {r["requirement_id"] for r in data}
    assert len(ids) == 66
    entity_ids = {e["entity_id"] for e in model_data["entities"]}
    covered = set()
    for r in data:
        assert r["category"] in {"A", "B", "C"}
        assert r["category_label"] in {"existing", "required", "perspective"}
        assert r["tests"]
        if r["entities"]:
            covered.update(r["entities"].split(";"))
    assert entity_ids <= covered
    # all public problems are considered
    problems = rows("problem-traceability.csv")
    assert len(problems) == 29
