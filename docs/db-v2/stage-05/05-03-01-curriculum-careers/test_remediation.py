"""Regression classes found in independent Stage 05.3.1 acceptance."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import sys

import pytest

from adapters import term
from audit import check_blind
from lab import load, reviewed
from model import (baseline_totals, choice_rules, compare_vectors, possible_selection, project,
                   quantity, quantity_total, route_query)


def row(loc, title="Example", code="D", credits=1, hours=36, semester=4, **changes):
    return dict(dict(locator=loc, title=title, code=code, credits=credits, hours=hours,
                     terms=[term(semester, {"credits": credits, "hours": hours}, [])],
                     category="item", kind="discipline", scope="mandatory", block="1",
                     included_marker="+", method="openpyxl-plx-v1"), **changes)


def test_same_semester_without_budget_does_not_make_rule():
    rows = [row("H", credits=None, hours=None, code="g", category="choice"),
            row("A", credits=None, hours=None, code="a", choice="g"),
            row("B", credits=None, hours=None, code="b", choice="g")]
    rules = choice_rules(rows, "plx")
    assert rules["g"]["maximum"] is None
    assert possible_selection(rules, {"g": ["A"]}) == "unknown"


def test_incomplete_totals_and_other_quantity_states():
    observed = baseline_totals([row("A"), row("B", hours=None)], "plx")
    assert observed["plan_sum"] == {"hours": None, "credits": 2}
    assert observed["plan_metrics"]["hours"]["known_subtotal"] == 36
    assert observed["semester_metrics"][4]["hours"]["status"] == "partial"
    uncertainty = baseline_totals([row("A"), row("B", included_marker="")], "plx")
    assert uncertainty["semester_metrics"][4]["hours"]["status"] == "partial"
    assert quantity_total([quantity({"hours": 0}, "hours")])["value"] == 0
    assert quantity_total([quantity({"quantity_states": {"hours": "not_applicable"}}, "hours")])["status"] == "not_applicable"
    assert quantity_total([quantity({"quantity_states": {"hours": "unavailable"}}, "hours")])["status"] == "unavailable"
    with pytest.raises(ValueError):
        quantity({"hours": 0, "quantity_states": {"hours": "unknown"}}, "hours")


def test_nested_routes_identity_conflicts_and_scope():
    rows = [row("H1", code="g1", category="choice"), row("A", code="a", category="option_bundle", choice="g1"),
            row("AC", code="a.1", choice="g1", choice_option="a"), row("B", code="b", choice="g1", choice_option="b"),
            row("H2", code="g2", category="choice"), row("X", code="x", choice="g2"), row("Y", code="y", choice="g2")]
    edition = dict(id="e", document="doc", cohort=2026)
    paths = [dict(identity="a", plan_row="AC", state="reasoned", choice="g1", edition="e"),
             dict(identity="b", plan_row="A1", state="reasoned", choice=None, edition="e")]
    assert route_query(edition, rows, paths, {"g1": ["AC"]})["status"] == "invalid"
    assert route_query(edition, rows, paths, {"document": "doc", "cohort": 2025, "selection": {}})["status"] == "invalid_scope"
    with pytest.raises(ValueError, match="outside"):
        route_query(edition, rows, [dict(paths[0], edition="foreign")], {})
    excluded = [[("g1", "A"), ("g2", "X")]]
    denied = route_query(edition, rows, paths, {"g1": ["A"], "g2": ["X"]}, excluded)
    assert denied["status"] == "incompatible" and not denied["career"]
    missing = route_query(edition, rows, paths, {"g2": ["Y"]})
    assert [p["state"] for p in missing["career"]] == ["conditional", "reasoned"]
    omitted = route_query(edition, rows, paths, {"g1": ["B"], "g2": ["Y"]})
    assert omitted["excluded"] == ["a"] and omitted["career"][0]["identity"] == "b"
    included = route_query(edition, rows, paths, {"g1": ["A"], "g2": ["Y"]})
    assert [p["identity"] for p in included["career"]] == ["a", "b"]
    assert included["global_compatibility"] == "unverified"
    assert included == route_query(edition, rows, iter(paths), {"g1": ["A"], "g2": ["Y"]})


def test_multiset_matching_without_identity_joins():
    first = row("A", "Same", "Same")
    same = dict(first, locator="B")
    diff = compare_vectors([first, same], [same])
    assert len(diff["removed"]) == 1 and diff["removed"][0]["count"] == 1
    assert diff == compare_vectors([same, first], [same])
    residual = compare_vectors([first, same], [same, dict(first, title="Different")])
    assert residual["matching"][0]["status"] == "ambiguous"
    assert compare_vectors([first], [dict(first, included_marker="-")])["added"]
    clipped = dict(first, code=None, observed_code_prefix="old.")
    assert compare_vectors([clipped], [dict(clipped, observed_code_prefix="new.")])["added"]
    cases = [row("A2", "New title", "Same"), row("A3", "Same", "New code"), row("A4", "Same", "Same", semester=8)]
    ambiguous = compare_vectors([first, same], cases)
    assert {m["status"] for m in ambiguous["matching"]} == {"ambiguous"}
    assert not ambiguous["changed"]
    assert not compare_vectors([first], [dict(same, method="pdf-tsu-plx-v1")])["added"]
    # Null and measured observations can coexist within the same semester.
    assert not compare_vectors([dict(first, terms=first["terms"]+[term(4, {"credits": None, "hours": 3}, [])])], [])["added"]


def test_rejects_projection_bypass_under_python_optimization():
    program = """
from model import project, quantity
for fn in (lambda: project([], {}), lambda: quantity({'hours': 0, 'quantity_states': {'hours': 'unknown'}}, 'hours')):
    try:
        fn()
    except (TypeError, ValueError):
        pass
    else:
        raise SystemExit(4)
"""
    completed = subprocess.run([sys.executable, "-O", "-c", program],
                               cwd=Path(__file__).parent, check=False, capture_output=True)
    assert completed.returncode == 0, completed.stderr


def test_blind_transcription_detects_code_and_title_substitution():
    rec = row("Sheet!A1:E1")
    expected = dict(document_id="doc", university="university", cohort=2025, locator="Sheet!A1:C1",
                    code="D", name="Example", credits=1, academic_hours=36, semesters=[4], unavailable=[])
    edition = dict(document="doc", cohort=2025)
    assert not check_blind([(edition,[rec])], [expected])["deviations"]
    modified = dict(rec, code="R", title="Different")
    assert set(check_blind([(edition,[modified])], [expected])["deviations"][0]["fields"]) == {"code", "name"}
    absent = dict(expected, code=None, credits=None, academic_hours=None,
                  unavailable=["code", "credits", "academic_hours", "controls_by_semester"])
    hallucinated = dict(rec, terms=[term(4, {"credits": None, "hours": None}, [{"label": "exam"}])])
    fields = check_blind([(edition,[hallucinated])], [absent])["deviations"][0]["fields"]
    assert set(fields) == {"code", "credits", "academic_hours", "controls_by_semester"}


@pytest.mark.skipif("CURRICULUM_RAW" not in os.environ, reason="actual source snapshot required")
def test_real_tsu_duplicate_code_and_nn_routes():
    root = Path(os.environ["CURRICULUM_RAW"])
    entries = load(root, True, {"tsu-pe-2025", "nn-rpis-plan-2025"})
    tsu = next(rows for edition, rows in entries if edition["document"] == "tsu-pe-2025")
    work = next(r for r in tsu if r["credits"] == 17 and "Практикум по программной инженерии" in r["title"])
    missing = [r for r in tsu if r is not work]
    diff = compare_vectors(tsu, missing)
    assert len(diff["removed"]) == 1 and diff["removed"][0]["credits"] == 17
    assert diff == compare_vectors(tsu[::-1], missing[::-1])
    nn = [(edition, rows) for edition, rows in entries if edition["document"] == "nn-rpis-plan-2025"]
    edition, rows = nn[0]
    paths = project(nn, reviewed(root, True))
    num = {i: next(r["locator"] for r in rows if r["locator"].startswith(f"План!A{i}:")) for i in [63,66,67,71]}
    fixed = {r["choice"]: [r["locator"]] for r in rows if r["locator"] in [num[63], num[71]]}
    routes = [route_query(edition, rows, paths, dict(fixed, **{"Б1.В.ДВ.02": [num[i] for i in ids]}))
              for ids in ((66,), (67,), (66,67))]
    assert [r["status"] for r in routes] == ["locally_compatible", "locally_compatible", "incompatible"]
    assert any(p["plan_row"] == num[66] and p["state"] == "reasoned" for p in routes[0]["career"])
    assert all(p["plan_row"] != num[66] for p in routes[1]["career"])
    assert not routes[2]["career"]
