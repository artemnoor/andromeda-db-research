"""Synthetic regression checks for the curriculum and evidence contract."""
from copy import deepcopy

import pytest

from adapters import number, term
from model import (choice_rules, classification, evaluate, mark_ambiguous, possible_selection,
                   validate_edition, verify_taxonomy)


def fixture(forms=()):
    row = dict(id="e:r1", edition="e", discipline="d", block_id="e:b", ordinal=1,
               title="Программирование", scope="mandatory", locator="A1", choice=None,
               terms=[term(1, {"credits": 0, "hours": None}, list(forms))])
    occurrence = dict(row["terms"][0], edition="e", element=row["id"], discipline=row["discipline"],
                      block=row["block_id"], ordinal="1:1", identity_status="source_local")
    return dict(id="e", organization="uni", program="program", cohort=2025, document="doc",
                status="parsed", elements=[row], occurrences=[occurrence])


def test_cur001_preserves_duplicate_occurrences():
    d = fixture()
    d["occurrences"].append(dict(d["occurrences"][0], ordinal="2:1"))
    with pytest.raises(ValueError, match="unmarked"):
        validate_edition(d)
    mark_ambiguous(d["occurrences"])
    validate_edition(d)
    assert len(d["occurrences"]) == 2


def test_cur002_edition_closure():
    d = fixture()
    validate_edition(d)
    d["occurrences"][0]["edition"] = "other"
    with pytest.raises(ValueError, match="outside"):
        validate_edition(d)


def test_cur003_unavailable_distinct_from_empty():
    d = dict(fixture(), status="unavailable", elements=[], occurrences=[])
    validate_edition(d)
    with pytest.raises(ValueError, match="availability"):
        validate_edition(dict(d, status="parsed"))
    with pytest.raises(ValueError, match="availability"):
        validate_edition(dict(fixture(), status="unavailable"))


def test_cur004_no_title_merge():
    right = fixture()
    right["elements"][0]["discipline"] = "separate-scoped-identity"
    left = fixture()
    assert left["elements"][0]["title"] == right["elements"][0]["title"]
    assert left["elements"][0]["discipline"] != right["elements"][0]["discipline"]
    requirements = [dict(role="programmer", function="test", skill="testing")]
    assert evaluate(right, [], requirements, "v1")[0]["state"] == "absent"


def test_cur005_two_forms_two_semesters_and_zero():
    d = fixture(["exam", "coursework"])
    d["occurrences"].append(dict(d["occurrences"][0], ordinal="1:2", semester=2))
    validate_edition(d)
    assert d["occurrences"][0]["controls"] == ["exam", "coursework"]
    assert d["occurrences"][0]["quantities"] == {"credits": 0, "hours": None}
    assert number(0) == 0 and number("") is None


def test_choice_is_not_sum_of_alternatives():
    terms = [term(5, {"credits": 2, "hours": 72}, [])]
    rows = [dict(category="choice", code="slot", locator="r0", terms=terms),
            dict(category="item", choice="slot", locator="r1", terms=terms),
            dict(category="item", choice="slot", locator="r2", terms=terms)]
    rules = choice_rules(rows, "plx")
    assert possible_selection(rules, {"slot": ["r1"]}) == "locally_compatible"
    assert possible_selection(rules, {"slot": ["r1", "r2"]}) == "incompatible"
    assert possible_selection(rules, {}) == "unknown"


def taxonomy():
    return dict(id="s", version="1", categories=[{"code": "a", "parent": None}, {"code": "b", "parent": "a"}])


def test_cls001_review_independent_of_evidence():
    t = taxonomy()
    assert classification("content", t, "v1", ["b"], "needs_review")["status"] == "needs_review"
    for status in ("approved", "rejected"):
        with pytest.raises(ValueError, match="decision"):
            classification("content", t, "v1", ["b"], status)
        assert classification("content", t, "v1", ["b"], status, "review:/1")["status"] == status


def test_cls002_no_cycle_or_parent_outside_version():
    t = taxonomy()
    verify_taxonomy(t)
    t["categories"][0]["parent"] = "b"
    with pytest.raises(ValueError, match="cycle"):
        verify_taxonomy(t)
    t["categories"][0]["parent"] = "other-version"
    with pytest.raises(ValueError, match="outside"):
        verify_taxonomy(t)


def test_cls003_repeat_and_version_changes():
    t = taxonomy()
    before = classification("content", t, "method-v1", ["b"], "classified")
    assert before == classification("content", t, "method-v1", ["b"], "classified")
    assert before["run"] != classification("correction", t, "method-v1", ["b"], "classified")["run"]
    assert before["run"] != classification("content", dict(t, version="2"), "method-v1", ["b"], "classified")["run"]
    with pytest.raises(ValueError, match="not in"):
        classification("content", t, "method-v1", ["foreign"], "classified")


def test_evidence_dependency_and_rejection():
    ed = fixture()
    requirement = dict(role="programmer", function="test", skill="testing")
    c = dict(role="programmer", function="test", skill="testing", plan="doc", cohort=2025, row="A1",
             title=ed["elements"][0]["title"], content="rpd.v1", outcome="test suite", review="peer")
    first = evaluate(ed, [c], [requirement], "skills1")
    assert first[0]["state"] == "reasoned"
    late = evaluate(ed, [dict(c, content="rpd.v2")], [requirement], "skills1")
    assert late[0]["identity"] != first[0]["identity"]
    assert first[0]["content"]["content"] == "rpd.v1"
    assert evaluate(ed, [c], [requirement], "skills2")[0]["identity"] != first[0]["identity"]
    assert evaluate(ed, [dict(c, decision="rejected")], [requirement], "skills1")[0]["state"] == "rejected"
    assert evaluate(ed, [dict(c, cohort=2024)], [requirement], "skills1")[0]["state"] == "absent"
