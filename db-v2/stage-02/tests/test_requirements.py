# -*- coding: utf-8 -*-
"""Requirement tree, exception composition and admission rule tests."""
from __future__ import annotations

import copy
import os

import pytest

from conftest import load_fixture, STAGE
from requirement_engine import (
    RuleTreeError,
    evaluate_rule_set,
    select_applicable_rule_sets,
    validate_tree,
)

DATA = load_fixture("requirements.json")
RULES = {r["id"]: r for r in DATA["rule_sets"]}
ALL_NODES = DATA["nodes"]


def _rules_nodes(rs="R1"):
    return RULES[rs], [n for n in ALL_NODES if n.get("rule_set_ref") in (None, rs)]


def _ex(id, kind, **kw):
    d = {
        "id": id,
        "rule_set_ref": "R1",
        "exception_kind": kind,
        "applicant_category_ref": "general",
        "priority": 1,
        "source_ref": "EV-008",
    }
    d.update(kw)
    return d


@pytest.mark.parametrize("case", DATA["cases"], ids=[c["id"] for c in DATA["cases"]])
def test_rule_cases(case):
    result = evaluate_rule_set(RULES[case["rule_set"]], ALL_NODES, case["applicant"], case.get("exceptions"))
    assert result["status"] == case["expected_status"], (case["id"], result)
    assert result["eligible"] == case["expected_eligible"], (case["id"], result)
    if case.get("expected_applied") is not None:
        assert result["applied_exceptions"] == case["expected_applied"], (case["id"], result)
    if case.get("expected_reason"):
        assert case["expected_reason"] in result["reasons"], (case["id"], result)


def test_independent_exceptions_same_priority_are_both_applied():
    rs, nodes = _rules_nodes("R1")
    case = next(c for c in DATA["cases"] if c["id"] == "RQ-13")
    for order in (case["exceptions"], list(reversed(case["exceptions"]))):
        r = evaluate_rule_set(rs, nodes, case["applicant"], order)
        assert r["status"] == "exception_applied" and r["eligible"] is True
        assert r["applied_exceptions"] == ["EX3", "EX4"]


def test_conflicting_lower_minimum_same_node_same_priority_tie():
    rs, nodes = _rules_nodes("R1")
    ex = [
        _ex("E1", "lower_minimum", target_node_ref="N2", new_minimum_score=30),
        _ex("E2", "lower_minimum", target_node_ref="N2", new_minimum_score=35),
    ]
    applicant = {"category": "general", "exam_scores": {"russian": 36, "math": 70, "informatics": 80}}
    a = evaluate_rule_set(rs, nodes, applicant, ex)
    b = evaluate_rule_set(rs, nodes, applicant, list(reversed(ex)))
    assert a["status"] == b["status"] == "indeterminate"
    assert "exception_priority_tie" in a["reasons"] and "exception_priority_tie" in b["reasons"]


def test_compatible_waive_and_add_condition_compose():
    rs, nodes = _rules_nodes("R1")
    # math N3 missing; waive N3; add spo_diploma requirement true.
    ex = [
        _ex("W", "waive", target_node_ref="N3", priority=10, applicant_category_ref="*"),
        _ex("ADD", "add_condition", priority=1, applicant_category_ref="general",
            added_condition_expression={"fact": "spo_diploma", "equals": True}),
    ]
    applicant = {"category": "general", "exam_scores": {"russian": 70, "informatics": 80},
                 "conditions": {"spo_diploma": True}}
    r = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r["status"] == "exception_applied" and r["eligible"] is True
    assert r["applied_exceptions"] == ["ADD", "W"]
    applicant["conditions"]["spo_diploma"] = False
    r2 = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r2["status"] == "not_eligible" and r2["eligible"] is False
    # The waiver does not discard the independent added condition.
    assert r2["applied_exceptions"] == ["ADD", "W"]


def test_replace_and_lower_minimum_same_node_conflict_priority_resolves():
    # Single exam rule tree.
    rs = {"id": "RX", "rule_set_ref": "RX", "campaign_ref": "C1", "status": "published",
          "root_node_ref": "N1", "scope_refs": ["D1"], "applicant_category_ref": None}
    nodes = [{"id": "N1", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 0, "rule_set_ref": "RX"}]
    ex = [
        _ex("REP", "replace", rule_set_ref="RX", target_node_ref="N1", priority=10,
            replacement={"node_kind": "exam", "exam_ref": "z", "minimum_score": 40}),
        _ex("LOW", "lower_minimum", rule_set_ref="RX", target_node_ref="N1", priority=1, new_minimum_score=30),
    ]
    applicant = {"category": "general", "exam_scores": {"x": 20, "z": 60}}
    r = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r["status"] == "exception_applied" and r["eligible"] is True
    assert r["applied_exceptions"] == ["REP"]
    # Reversed priority makes lower_minimum authoritative.
    ex2 = [dict(ex[0], priority=1), dict(ex[1], priority=10)]
    applicant2 = {"category": "general", "exam_scores": {"x": 35, "z": 10}}
    r2 = evaluate_rule_set(rs, nodes, applicant2, ex2)
    assert r2["status"] == "exception_applied" and r2["eligible"] is True
    assert r2["applied_exceptions"] == ["LOW"]


def test_replace_and_lower_minimum_different_nodes_compose():
    rs = {"id": "RX2", "rule_set_ref": "RX2", "campaign_ref": "C1", "status": "published",
          "root_node_ref": "N1", "scope_refs": ["D1"], "applicant_category_ref": None}
    nodes = [
        {"id": "N1", "node_kind": "operator", "operator": "AND", "ordinal": 0, "rule_set_ref": "RX2"},
        {"id": "NX", "parent_node_ref": "N1", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 1, "rule_set_ref": "RX2"},
        {"id": "NY", "parent_node_ref": "N1", "node_kind": "exam", "exam_ref": "y", "minimum_score": 50, "ordinal": 2, "rule_set_ref": "RX2"},
    ]
    ex = [
        _ex("REP", "replace", rule_set_ref="RX2", target_node_ref="NX", priority=5,
            replacement={"node_kind": "exam", "exam_ref": "z", "minimum_score": 40}),
        _ex("LOW", "lower_minimum", rule_set_ref="RX2", target_node_ref="NY", priority=1, new_minimum_score=30),
    ]
    r = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {"z": 60, "y": 35}}, ex)
    assert r["status"] == "exception_applied" and r["eligible"] is True
    assert r["applied_exceptions"] == ["LOW", "REP"]


def test_conflicting_same_priority_returns_indeterminate():
    rs = {"id": "RX3", "rule_set_ref": "RX3", "campaign_ref": "C1", "status": "published",
          "root_node_ref": "N1", "scope_refs": ["D1"], "applicant_category_ref": None}
    nodes = [{"id": "N1", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 0, "rule_set_ref": "RX3"}]
    ex = [
        _ex("REP", "replace", rule_set_ref="RX3", target_node_ref="N1", priority=5,
            replacement={"node_kind": "exam", "exam_ref": "z", "minimum_score": 40}),
        _ex("LOW", "lower_minimum", rule_set_ref="RX3", target_node_ref="N1", priority=5, new_minimum_score=30),
    ]
    r = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {"x": 20, "z": 60}}, ex)
    assert r["status"] == "indeterminate" and "exception_priority_tie" in r["reasons"]


def test_unknown_applicability_condition_is_not_false():
    rs, nodes = _rules_nodes("R1")
    ex = [_ex("W", "waive", target_node_ref="N3", applicability_condition="unknown_fact")]
    applicant = {"category": "general", "exam_scores": {"russian": 70, "informatics": 80}, "conditions": {}}
    r = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r["status"] == "indeterminate"
    assert "exception_condition_unknown:W" in r["reasons"]


def test_unknown_condition_of_lower_priority_is_resolved_by_higher_conflict_winner():
    rs = {"id": "RX4", "rule_set_ref": "RX4", "campaign_ref": "C1", "status": "published",
          "root_node_ref": "N1", "scope_refs": ["D1"], "applicant_category_ref": None}
    nodes = [{"id": "N1", "node_kind": "exam", "exam_ref": "x", "minimum_score": 50, "ordinal": 0, "rule_set_ref": "RX4"}]
    ex = [
        _ex("HI", "waive", rule_set_ref="RX4", target_node_ref="N1", priority=10, applicant_category_ref="*"),
        _ex("LO", "replace", rule_set_ref="RX4", target_node_ref="N1", priority=1,
            applicability_condition="unknown_condition",
            replacement={"node_kind": "exam", "exam_ref": "z", "minimum_score": 40}),
    ]
    r = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {"x": 10, "z": 60}}, ex)
    assert r["status"] == "exception_applied" and r["eligible"] is True
    assert r["applied_exceptions"] == ["HI"]


def test_expired_and_future_exceptions_are_not_applied():
    rs, nodes = _rules_nodes("R1")
    ex = [
        _ex("OLD", "waive", target_node_ref="N3", priority=5,
            valid_period={"valid_from": "2024-01-01", "valid_to": "2025-01-01"}),
        _ex("FUT", "waive", target_node_ref="N3", priority=5,
            valid_period={"valid_from": "2027-01-01", "valid_to": "2028-01-01"}),
    ]
    applicant = {"category": "general", "exam_scores": {"russian": 70, "informatics": 80}, "as_of": "2026-06-01"}
    r = evaluate_rule_set(rs, nodes, applicant, ex, as_of="2026-06-01")
    assert r["status"] == "indeterminate" and r["applied_exceptions"] == []
    assert r["eligible"] is None  # missing math stays unknown, not waived


def test_exception_from_another_rule_set_is_ignored():
    rs, nodes = _rules_nodes("R1")
    ex = [_ex("OTHER", "waive", rule_set_ref="R3", target_node_ref="N3", applicant_category_ref="general")]
    applicant = {"category": "general", "exam_scores": {"russian": 40, "informatics": 80}}
    r = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r["status"] == "not_eligible" and r["applied_exceptions"] == []


def test_category_mismatch_and_unknown_category():
    rs, nodes = _rules_nodes("R1")
    ex = [_ex("CAT", "waive", target_node_ref="N3", applicant_category_ref="olympiad")]
    applicant = {"category": "general", "exam_scores": {"russian": 70, "informatics": 80}}
    r = evaluate_rule_set(rs, nodes, applicant, ex)
    assert "CAT" not in r["applied_exceptions"]
    applicant2 = {"exam_scores": {"russian": 70, "informatics": 80}}
    r2 = evaluate_rule_set(rs, nodes, applicant2, ex)
    assert r2["status"] == "indeterminate"
    assert any("applicant_category_unknown" in x for x in r2["reasons"])


def test_added_condition_is_separate_from_applicability_condition():
    rs, nodes = _rules_nodes("R1")
    ex = [_ex(
        "ADD", "add_condition", priority=1,
        applicability_condition={"fact": "eligible_category", "equals": True},
        added_condition_expression={"fact": "spo_diploma", "equals": True},
    )]
    base = {"category": "general", "exam_scores": {"russian": 70, "math": 70, "informatics": 80}}
    # applicability false -> exception not applied; base eligible (choice exam meets via informatics)
    r = evaluate_rule_set(rs, nodes, dict(base, conditions={"eligible_category": False, "spo_diploma": False}), ex)
    assert r["status"] == "eligible" and r["applied_exceptions"] == []
    # applicability true, added false -> not eligible
    r2 = evaluate_rule_set(rs, nodes, dict(base, conditions={"eligible_category": True, "spo_diploma": False}), ex)
    assert r2["status"] == "not_eligible" and r2["applied_exceptions"] == ["ADD"]
    # applicability unknown -> indeterminate
    r3 = evaluate_rule_set(rs, nodes, dict(base, conditions={"spo_diploma": True}), ex)
    assert r3["status"] == "indeterminate"


def test_rule_set_scope_waive_and_subtree_scope():
    rs, nodes = _rules_nodes("R1")
    ex_rule = [_ex("ALL", "waive", target_scope="rule_set", applicant_category_ref="*")]
    r = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {}}, ex_rule)
    assert r["status"] == "exception_applied" and r["eligible"] is True
    # subtree waive on OR group N4 removes only choice requirement, not math/russian
    ex_sub = [_ex("SUB", "waive", target_scope="subtree", target_node_ref="N4", applicant_category_ref="*")]
    r2 = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {"russian": 70, "math": 70}}, ex_sub)
    assert r2["status"] == "exception_applied" and r2["eligible"] is True
    r3 = evaluate_rule_set(rs, nodes, {"category": "general", "exam_scores": {"russian": 70, "math": 40}}, ex_sub)
    assert r3["status"] == "not_eligible" and r3["eligible"] is False


def test_condition_truthiness_not_string_boolean():
    # A string "false" must not be coerced to True via Python bool().
    rs, nodes = _rules_nodes("R1")
    ex = [_ex("W", "waive", target_node_ref="N3", applicability_condition="some_flag")]
    applicant = {"category": "general", "exam_scores": {"russian": 70, "informatics": 80},
                 "conditions": {"some_flag": "false"}}
    r = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r["status"] == "indeterminate"
    applicant["conditions"]["some_flag"] = True
    r2 = evaluate_rule_set(rs, nodes, applicant, ex)
    assert r2["status"] == "exception_applied" and r2["eligible"] is True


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


# --- Real official BMSTU rule tree (public bundle) -------------------------

@pytest.mark.skipif(not os.environ.get("ANDROMEDA_PRODUCT_ROOT"), reason="ANDROMEDA_PRODUCT_ROOT required for real-rule test")
def test_real_bmstu_2026_01_03_02_rule_tree():
    import json
    root = os.environ["ANDROMEDA_PRODUCT_ROOT"]
    path = os.path.join(root, "backend", "data", "bmstu-2026", "data", "admission_exam_requirements.jsonl")
    rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
    row = next(r for r in rows if r.get("direction_code") == "01.03.02")
    # Convert the real requirement_tree into ADM-013 nodes; no invented thresholds.
    nodes = []
    counter = [0]

    def conv(obj, parent=None):
        counter[0] += 1
        nid = f"n{counter[0]}"
        if "exam" in obj:
            ex = obj["exam"]
            nodes.append({"id": nid, "node_kind": "exam", "exam_ref": ex["subject_code"],
                          "minimum_score": ex["minimum_score"], "ordinal": counter[0], "parent_node_ref": parent})
        else:
            nodes.append({"id": nid, "node_kind": "operator", "operator": obj.get("operator"),
                          "min_count": obj.get("min_count"), "ordinal": counter[0], "parent_node_ref": parent})
            for ch in obj.get("children", []):
                conv(ch, nid)
        return nid

    root_id = conv(row["requirement_tree"])
    rule_set = {"id": row["external_key"], "rule_set_ref": row["external_key"],
                "campaign_ref": row["campaign_key"], "status": "published",
                "root_node_ref": root_id, "scope_refs": [row["direction_key"]],
                "applicant_category_ref": None}
    assert validate_tree(rule_set, nodes) == root_id
    # Real values: russian 46, math 46, OR(physics 46, informatics_and_ict 46).
    ok = evaluate_rule_set(rule_set, nodes, {"category": "general", "exam_scores": {
        "russian_language": 70, "mathematics": 70, "informatics_and_ict": 60}})
    assert ok["status"] == "eligible" and ok["eligible"] is True
    fail = evaluate_rule_set(rule_set, nodes, {"category": "general", "exam_scores": {
        "russian_language": 70, "mathematics": 45, "physics": 80}})
    assert fail["status"] == "not_eligible" and fail["eligible"] is False
    unknown_choice = evaluate_rule_set(rule_set, nodes, {"category": "general", "exam_scores": {
        "russian_language": 70, "mathematics": 70}})
    assert unknown_choice["status"] == "indeterminate" and unknown_choice["eligible"] is None
