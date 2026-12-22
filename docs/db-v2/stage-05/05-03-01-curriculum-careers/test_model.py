"""Synthetic regression checks for the curriculum and evidence contract."""
from hashlib import sha256

import pytest

from career_evidence import ReviewedEvidence, basis, decision_key, element_fingerprint

from adapters import number, term
from model import (baseline_totals, choice_rules, classification, digest, evaluate, mark_ambiguous, possible_selection,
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
    right["occurrences"][0]["discipline"] = right["elements"][0]["discipline"]
    assert evaluate(right, reviewed_fixture(right)[0])[0]["state"] == "absent"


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
            dict(category="item", code="a", scope="choice", included_marker="+", choice="slot", locator="r1", terms=terms),
            dict(category="item", code="b", scope="choice", included_marker="-", choice="slot", locator="r2", terms=terms)]
    rules = choice_rules(rows, "plx")
    assert possible_selection(rules, {"slot": ["r1"]}) == "locally_compatible"
    assert possible_selection(rules, {"slot": ["r1", "r2"]}) == "incompatible"
    assert possible_selection(rules, {}) == "unknown"
    assert baseline_totals(rows, "plx")["by_semester"] == {5: {"credits": 2, "hours": 72}}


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


def reviewed_fixture(ed, raw=None):
    text = {"doc": b"plan", "rpd.v1": b"course", "work": b"job"}
    sources = [dict(id=k, ext="txt", sha256=sha256(v).hexdigest(), program="program", cohort=2025)
               for k, v in text.items()]
    if raw is not None:
        for k, v in text.items():
            (raw / (k + ".txt")).write_bytes(v)
    index = {x["id"]: x for x in sources}
    ed["source_sha256"] = index["doc"]["sha256"]
    req = dict(role="programmer", function="test", skill="b", document="work", locator="p2, sample")
    return ReviewedEvidence(dict(teaching=[], requirements=[req]), sources, [], taxonomy(), raw), req


def test_evidence_dependency_and_rejection(tmp_path):
    ed = fixture()
    empty, requirement = reviewed_fixture(ed, tmp_path)
    data = empty.inputs
    index = {x["id"]: x for x in data["sources"]}
    c = dict(role="programmer", function="test", skill="b", plan="doc", cohort=2025, row="A1",
             title=ed["elements"][0]["title"], content="rpd.v1", content_locator="p2",
             content_sha256=index["rpd.v1"]["sha256"], outcome="test suite", review="independent_document_sample",
             decision="support_partial", requirement_key=digest(requirement))
    data["links"]["teaching"].append(c)
    decision = dict(key=decision_key(c, requirement), status="accepted", sequence=1, review="synthetic test")
    data["decisions"].append(decision)

    def state(raw=tmp_path):
        return evaluate(ed, ReviewedEvidence(**data, raw=raw))[0]

    def approve():
        decision["basis_sha256"] = digest(basis(c, requirement, index, data["taxonomy"]))
        decision["row_sha256"] = element_fingerprint(ed["elements"][0])

    approve()
    first = state()
    assert first["state"] == "reasoned"
    snapshot = ReviewedEvidence(**data, raw=tmp_path)
    altered = dict(ed, elements=[dict(ed["elements"][0], code="changed")])
    assert evaluate(altered, snapshot)[0]["state"] == "review_required"
    abandoned_copy = snapshot.pair_inputs(ed, digest(requirement))
    abandoned_copy["candidates"][0]["event"]["status"] = "revoked"
    assert evaluate(ed, snapshot)[0]["state"] == "reasoned"
    assert state(None)["state"] == "unverified_source"
    assert evaluate(dict(ed, program="other"), ReviewedEvidence(**data, raw=tmp_path))[0]["state"] == "scope_mismatch"
    assert evaluate(dict(ed, cohort=2024), ReviewedEvidence(**data, raw=tmp_path))[0]["state"] == "absent"

    c["review"] = "changed"
    assert state()["state"] == "review_required"
    c["decision"] = "rejected"
    approve()
    assert state()["state"] == "rejected"
    c["decision"] = "support_partial"
    c["outcome"] = " "
    approve()
    assert state()["state"] == "absent"
    c["outcome"] = "new verified teaching annotation"
    approve()
    data["decisions"].append(dict(decision, sequence=2, status="revoked"))
    assert state()["state"] == "revoked"
    data["decisions"].pop()

    index["work"]["sha256"] = sha256(b"replacement labor source").hexdigest()
    with pytest.raises(ValueError, match="byte digest mismatch"):
        state()
    (tmp_path / "work.txt").write_bytes(b"replacement labor source")
    assert state()["state"] == "review_required"
    approve()
    (tmp_path / "rpd.v1.txt").write_bytes(b"replacement teaching source")
    index["rpd.v1"]["sha256"] = c["content_sha256"] = sha256(b"replacement teaching source").hexdigest()
    assert state()["state"] == "review_required"
    c["content_sha256"] = "0"*64
    with pytest.raises(ValueError, match="declared digest"):
        state()
    assert first["state"] == "reasoned"
    snapshot = ReviewedEvidence(**data, raw=tmp_path)
    altered = dict(ed, elements=[dict(ed["elements"][0], code="changed")])
    assert evaluate(altered, snapshot)[0]["state"] == "review_required"
    abandoned_copy = snapshot.pair_inputs(ed, digest(requirement))
    abandoned_copy["candidates"][0]["event"]["status"] = "revoked"
    assert evaluate(ed, snapshot)[0]["state"] == "reasoned" and first["basis"]["availability"]["work"] == "bytes_verified"


def test_choice_cannot_ignore_hours_without_credits():
    first = term(5, {"credits": 2, "hours": 72}, [])
    same = term(6, {"credits": None, "hours": 20}, [])
    different = term(6, {"credits": None, "hours": 30}, [])
    group = dict(category="choice", code="slot", locator="r0", terms=[first, same])
    a = dict(category="item", code="a", choice="slot", locator="r1", scope="choice", included_marker="+", terms=[first, same])
    b = dict(category="item", code="b", choice="slot", locator="r2", scope="choice", included_marker="-", terms=[first, different])
    excluded = dict(a, choice=None, included_marker="-", locator="excluded", scope="unknown")
    assert choice_rules([group, a, b], "plx")["slot"]["maximum"] is None
    assert baseline_totals([group, a, b, excluded], "plx") == baseline_totals([group, b, a, excluded], "plx")
    assert baseline_totals([group, a, b, excluded], "plx")["by_semester"][6] == {"credits": None, "hours": 20}
    assert choice_rules([a, b], "plx")["slot"]["status"] == "header_missing"
    assert baseline_totals([a, b], "plx")["unknown_items"] == ["r1"]


def test_nested_choice_sums_children_not_option_total():
    terms = [term(5, {"credits": 2, "hours": 72}, [])]
    common = dict(terms=terms, credits=2, hours=72)
    group = dict(common, category="choice", code="slot", locator="A1")
    a = dict(common, category="option_bundle", choice="slot", choice_option="a", code="a", locator="A2")
    b = dict(common, category="option_bundle", choice="slot", choice_option="b", code="b", locator="A4")
    child = dict(common, category="item", choice="slot", choice_option="a", code="a.1", locator="A3",
                 scope="choice", included_marker="+")
    rows = [group, a, b, child]
    assert choice_rules(rows, "rudn_pdf")["slot"]["options"] == ["A2", "A4"]
    assert baseline_totals(rows, "rudn_pdf")["plan_sum"] == {"credits": 2, "hours": 72}
