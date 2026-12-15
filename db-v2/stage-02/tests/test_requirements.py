# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture
from requirement_engine import evaluate_rule_set, validate_tree, RuleTreeError, select_applicable_rule_sets


DATA = load_fixture("requirements.json")
RULES = {r["id"]: r for r in DATA["rule_sets"]}


@pytest.mark.parametrize("case", DATA["cases"], ids=[c["id"] for c in DATA["cases"]])
def test_rule_cases(case):
    result = evaluate_rule_set(RULES[case["rule_set"]], DATA["nodes"], case["applicant"], case.get("exceptions"))
    assert result["status"] == case["expected_status"], (case["id"], result)
    assert result["eligible"] == case["expected_eligible"], (case["id"], result)
    if case.get("expected_applied") is not None:
        assert result["applied_exceptions"] == case["expected_applied"], (case["id"], result)
    if case.get("expected_reason"):
        assert case["expected_reason"] in result["reasons"], (case["id"], result)


def test_exception_order_does_not_decide_tie():
    case = next(c for c in DATA["cases"] if c["id"] == "RQ-13")
    a = evaluate_rule_set(RULES["R1"], DATA["nodes"], case["applicant"], case["exceptions"])
    b = evaluate_rule_set(RULES["R1"], DATA["nodes"], case["applicant"], list(reversed(case["exceptions"])))
    assert a["status"] == b["status"] == "indeterminate"
    assert "exception_priority_tie" in a["reasons"] and "exception_priority_tie" in b["reasons"]


def test_tree_validation_rejects_two_roots():
    with pytest.raises(RuleTreeError) as e:
        validate_tree({"id": "R", "root_node_ref": "N1"}, [
            {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0},
            {"id": "N2", "node_kind": "operator", "operator": "AND", "ordinal": 1},
        ])
    assert e.value.code == "TREE_ROOT_COUNT"


def test_tree_validation_rejects_cycle():
    with pytest.raises(RuleTreeError) as e:
        validate_tree({"id": "R", "root_node_ref": "N1"}, [
            {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0, "parent_node_ref": "N2"},
            {"id": "N2", "node_kind": "operator", "operator": "AND", "ordinal": 1, "parent_node_ref": "N1"},
        ])
    assert e.value.code in {"TREE_ROOT_COUNT", "TREE_CYCLE"}


def test_tree_validation_rejects_bad_at_least():
    with pytest.raises(RuleTreeError) as e:
        validate_tree({"id": "R", "root_node_ref": "N1"}, [
            {"id": "N1", "node_kind": "operator", "operator": "AT_LEAST", "min_count": 3, "ordinal": 0},
            {"id": "N2", "node_kind": "exam", "exam_ref": "x", "ordinal": 1, "parent_node_ref": "N1"},
            {"id": "N3", "node_kind": "exam", "exam_ref": "y", "ordinal": 2, "parent_node_ref": "N1"},
        ])
    assert e.value.code == "TREE_AT_LEAST_RANGE"


def test_tree_validation_rejects_wrong_node_shape():
    with pytest.raises(RuleTreeError) as e:
        validate_tree({"id": "R", "root_node_ref": "N1"}, [
            {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0},
            {"id": "N2", "node_kind": "exam", "operator": "OR", "exam_ref": "x", "ordinal": 1, "parent_node_ref": "N1"},
        ])
    assert e.value.code == "TREE_NODE_SHAPE"


def test_campaign_rule_selection():
    rs = [
        {"id": "A", "campaign_ref": "C1", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": None},
        {"id": "B", "campaign_ref": "C1", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": "olympiad"},
        {"id": "C", "campaign_ref": "C2", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": None},
    ]
    assert select_applicable_rule_sets(rs, "C1", "olympiad", ["D1"])["rule_sets"][0]["id"] == "B"
    assert select_applicable_rule_sets(rs, "C1", "general", ["D1"])["rule_sets"][0]["id"] == "A"
    assert select_applicable_rule_sets(rs, "C2", "general", ["D1"])["rule_sets"][0]["id"] == "C"
    assert select_applicable_rule_sets(rs, "C3", "general", ["D1"])["status"] == "none"


def test_selection_ambiguous_for_equal_specificity():
    rs = [
        {"id": "A", "campaign_ref": "C1", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": None},
        {"id": "B", "campaign_ref": "C1", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": None},
    ]
    r = select_applicable_rule_sets(rs, "C1", "general", ["D1"])
    assert r["status"] == "ambiguous" and len(r["rule_sets"]) == 2


def test_mixed_priority_exception_higher_wins():
    rules = [{"id": "R1", "campaign_ref": "C1", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": None}]
    nodes = [
        {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0},
        {"id": "N2", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 1, "parent_node_ref": "N1"},
    ]
    ex = [
        {"id": "HI", "rule_set_ref": "R1", "exception_kind": "lower_minimum", "target_node_ref": "N2", "applicant_category_ref": "general", "priority": 10, "source_ref": "EV-008", "new_minimum_score": 30},
        {"id": "LO", "rule_set_ref": "R1", "exception_kind": "lower_minimum", "target_node_ref": "N2", "applicant_category_ref": "general", "priority": 1, "source_ref": "EV-008", "new_minimum_score": 45},
    ]
    r = evaluate_rule_set(rules[0], nodes, {"category": "general", "exam_scores": {"x": 40}}, ex)
    assert r["status"] == "exception_applied" and r["applied_exceptions"] == ["HI"]


def test_unknown_string_condition_is_not_false():
    rules = [{"id": "R1", "campaign_ref": "C1", "status": "published", "scope_refs": ["D1"], "applicant_category_ref": None}]
    nodes = [{"id": "N1", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 0}]
    ex = [{"id": "E", "rule_set_ref": "R1", "exception_kind": "waive", "target_node_ref": "N1", "applicant_category_ref": "general", "priority": 1, "source_ref": "EV-008", "condition_expression": "olympiad"}]
    r = evaluate_rule_set(rules[0], nodes, {"category": "general", "exam_scores": {"x": 30}}, ex)
    assert r["status"] == "indeterminate"
