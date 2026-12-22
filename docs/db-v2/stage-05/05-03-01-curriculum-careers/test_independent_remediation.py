"""Independent intake counterexamples on immutable originals and labelled copies."""
from copy import deepcopy
from itertools import permutations
import json
import os
from pathlib import Path

import pytest

from career_catalog import EvidenceCatalog
from impact import rebuild, update
from lab import load, reviewed
from model import choice_rules, compare_vectors, route_query, source_adapter
from projection_index import ProjectionIndex
from test_career_operations import accepted_evidence
from tsu_adapter import direct_practice_option


@pytest.fixture(scope="module")
def observed():
    if "CURRICULUM_RAW" not in os.environ:
        pytest.skip("accepted source snapshots required")
    raw = Path(os.environ["CURRICULUM_RAW"])
    entries = load(raw, True, {"nn-rpis-plan-2024", "nn-rpis-plan-2025", "tsu-pe-2025"})
    return {edition["document"]: (edition, rows) for edition, rows in entries}, reviewed(raw, True)


def locator(n):
    return f"План!A{n}:CY{n}"


def route(*numbers):
    return {
        "Б1.В.ДВ.01": [locator(63)], "Б1.В.ДВ.02": [locator(n) for n in numbers], "Б1.В.ДВ.03": [locator(71)],
    }


def test_r1b_real_route_and_alias_copy(observed):
    sources, evidence = observed
    edition, rows = sources["nn-rpis-plan-2025"]
    original = evidence.evaluate(edition)
    for choices, expected in ((route(66), ["reasoned"]), (route(67), []), (route(66, 67), [])):
        result = route_query(edition, rows, original, choices)
        assert [x["state"] for x in result["career"] if x["requirement"]["function"] == "B/01.5"] == expected
        assert result["status"] == ("incompatible" if len(choices["Б1.В.ДВ.02"]) > 1 else "locally_compatible")
    copy, observations = deepcopy((edition, rows))
    for group in (copy["elements"], observations):
        first, second = [next(row for row in group if row["locator"] == locator(n)) for n in (66, 67)]
        second.update(code=first["code"], choice_option=first["choice_option"])
    assert choice_rules(observations, "plx")["Б1.В.ДВ.02"]["membership"][locator(67)] == [locator(67)]
    java = route_query(copy, observations, evidence.evaluate(copy), route(67))
    assert not any(x["requirement"]["function"] == "B/01.5" for x in java["career"])
    incomplete = route_query(copy, observations, evidence.evaluate(copy), {"Б1.В.ДВ.01": [locator(63)]})
    assert incomplete["status"] == "unknown"
    assert any(x.get("plan_row") == locator(66) and x["state"] == "conditional" for x in incomplete["career"])


def test_r1b_explicit_nested_and_ambiguous_relationships():
    def row(loc, code, category, choice=None, option=None, **extra):
        return dict(locator=loc, code=code, title=loc, category=category, choice=choice,
                    choice_option=option or code, credits=2, hours=72, terms=[], **extra)

    rows = [row("H", "g", "choice"), row("B", "x", "option_bundle", "g"),
            row("B1", "x.1", "option_bundle", "g", "x", bundle_parent="B"),
            row("L", "repeated", "item", "g", "x", bundle_parent="B1"),
            row("A", "other", "item", "g"), row("K", "other", "item", "other-group"),
            row("L2", "x.2", "item", "g", "x")]
    for order in (rows, rows[::-1]):
        group = choice_rules(order, "plx")["g"]
        assert group["membership"] == {"B": ["B", "L", "L2"], "A": ["A"]}
    ambiguous = choice_rules([*rows, row("B2", "x", "option_bundle", "g")], "plx")["g"]
    assert ambiguous["uncertain_membership"] == ["L2"]
    assert ambiguous["membership"]["B"] == ["B", "L"]
    with pytest.raises(ValueError, match="publication and cohort"):
        choice_rules([*rows, dict(rows[0], cohort=2026)], "plx")


def test_r1b_publisher_scope_keeps_tsu_bundles_with_clipped_children(observed):
    sources, _ = observed
    _, rows = sources["tsu-pe-2025"]
    rules = choice_rules(rows, source_adapter(rows))
    group = rules["Б.1.В.ДВ.05"]
    for first in (10, 15):
        option = f"p3:table1:r{first}"
        expected = [f"p3:table1:r{n}" for n in range(first, first + 5)]
        assert group["membership"][option] == expected
        assert not set(expected).intersection(group.get("uncertain_membership", ()))

    groups = {"Б.2.О.ДВ.01": (23, 24), "Б.2.О.ДВ.02": (26, 27), "Б.2.В.ДВ.01": (30, 31)}
    for group, indexes in groups.items():
        options = [f"p3:table1:r{n}" for n in indexes]
        assert rules[group]["options"] == options
        assert rules[group]["membership"] == {locator: [locator] for locator in options}
        assert rules[group]["maximum"] is None

    group = "Б.2.О.ДВ.01"
    verified = [{"hours_locator": "p6:table1:r30:c6"}]
    assert direct_practice_option(f"{group}.01(", group, verified) == f"{group}.01"
    for prefix in (f"{group}.(", f"{group}.01.01(", f"{group}.01"):
        assert direct_practice_option(prefix, group, verified) is None
    assert direct_practice_option(f"{group}.01(", group, [*verified, {}]) is None


def test_r2b_nested_reparenting_is_a_structural_change():
    common = dict(method="openpyxl-plx-v1", block="1", scope="choice", hours=72, credits=2, terms=[])
    rows = [
        dict(common, locator="group", category="choice", code="g"),
        dict(common, locator="root", category="option_bundle", choice="g", code="x", choice_option="x"),
        dict(common, locator="p1", category="option_bundle", choice="g", code="x.1",
             choice_option="x", bundle_parent="root"),
        dict(common, locator="p2", category="option_bundle", choice="g", code="x.2",
             choice_option="x", bundle_parent="root"),
        dict(common, locator="leaf", category="item", choice="g", code="x.3",
             choice_option="x", bundle_parent="p1"),
    ]
    edited = [*rows[:-1], dict(rows[-1], bundle_parent="p2")]
    delta = compare_vectors(rows, edited)
    assert not delta["added"] and not delta["removed"]
    assert delta["changed"]["choice_structure"]["added"]
    assert delta["changed"]["choice_structure"]["removed"]


def test_r2b_hours_competencies_and_tsu_literal_deletion(observed):
    sources, _ = observed
    _, rows = sources["nn-rpis-plan-2025"]
    first = next(row for row in rows if row["locator"] == locator(66))
    revised = deepcopy(first)
    detail = revised["terms"][0]["quantities"]["detail"]
    assert (detail["Лек"], detail["Пр"], detail["Итого"]) == (32, 16, 72)
    detail.update({"Лек": 16, "Пр": 32})
    changed = compare_vectors([first], [revised])
    assert changed["matching"][0]["differing_fields"] == ["term_observations"]
    assert changed["removed"][0]["hours"] == changed["added"][0]["hours"] == 72
    changed = compare_vectors([first], [dict(first, competencies=["SYNTHETIC_2"])])
    assert changed["matching"][0]["differing_fields"] == ["competencies"]
    assert not compare_vectors([first], [dict(first, locator="other coordinates")])["added"]
    _, rows = sources["tsu-pe-2025"]
    difference = compare_vectors(rows, [r for r in rows if r["locator"] != "p3:table1:r11"])
    assert [(r["credits"], r["hours"], r["count"]) for r in difference["removed"]] == [(17, 612, 1)]
    assert compare_vectors(rows, rows[::-1]) == dict(added=[], removed=[], changed={}, matching=[])


def test_r5b_document_alias_and_r5c_request_permutations(observed):
    sources, evidence = observed
    edition, rows = sources["nn-rpis-plan-2024"]
    request = {edition["id"]: dict(document=edition["document"], cohort=edition["cohort"], selection=route(66))}
    source = [(edition, rows)]
    replacement = [(dict(edition, document="independent-alias"), [dict(row, document="independent-alias") for row in rows])]
    prior = ProjectionIndex(source, evidence, request)
    original = rebuild(source, evidence, request)
    changed = ProjectionIndex(replacement, evidence, request)
    recompute, removed = changed.changes_since(prior)
    incremental, _ = update(original, changed, evidence, recompute, removed)
    assert len(recompute) == 6 and not removed
    assert {v["route"]["status"] for v in original.values()} == {"locally_compatible"}
    assert incremental == rebuild(replacement, evidence, request)
    assert {v["route"]["status"] for v in incremental.values()} == {"invalid_scope"}

    edition, rows = sources["nn-rpis-plan-2025"]
    for selection, status in (
        (route(66), "locally_compatible"),
        (dict(route(66), **{"Б1.В.ДВ.01": [], "Б1.В.ДВ.02": ["unknown"]}), "invalid"),
        (dict(route(66), **{"Б1.В.ДВ.02": [locator(66), locator(66)]}), "invalid"),
        (dict(route(66, 67), unknown=[]), "invalid"),
    ):
        target = [(edition, rows)]
        initial = {edition["id"]: selection}
        oracle = rebuild(target, evidence, initial)
        assert {v["route"]["status"] for v in oracle.values()} == {status}
        for order in permutations(selection.items()):
            ordered = {edition["id"]: json.loads(json.dumps(dict(order)))}
            new = ProjectionIndex(target, evidence, ordered)
            diff = new.changes_since(ProjectionIndex(target, evidence, initial))
            assert diff == (set(), set())
            assert update(oracle, new, evidence, *diff)[0] == rebuild(target, evidence, ordered) == oracle


@pytest.mark.parametrize("invalid", [True, False, 1.0, "1", None, -1, 2**63])
def test_r6_revision_fields_remain_strict_after_restart(tmp_path, invalid):
    _, data = accepted_evidence(tmp_path)
    path = tmp_path / "events.db"
    catalog = EvidenceCatalog(path, tmp_path)
    assert catalog.commit(data, expected_revision=0) == 1
    reopened = EvidenceCatalog(path, tmp_path)
    amended = deepcopy(data)
    amended["decisions"].append(dict(amended["decisions"][0], sequence=2, status="revoked"))
    with pytest.raises(ValueError):
        reopened.commit(amended, expected_revision=invalid)
    damaged = deepcopy(amended)
    damaged["decisions"][0]["sequence"] = invalid
    with pytest.raises(ValueError):
        reopened.commit(damaged, expected_revision=1)
    with reopened.current() as (revision, current):
        assert revision == 1 and current.inputs == data
    assert reopened.commit(amended, expected_revision=1) == 2
    assert reopened.commit(amended, expected_revision=2) == 2
    with pytest.raises(ValueError):
        reopened.commit(dict(amended, decisions=amended["decisions"][::-1]), expected_revision=2)


def test_r7_edition_rule_only_delta_and_historical_route(observed):
    sources, evidence = observed
    edition, rows = sources["nn-rpis-plan-2025"]
    forbid = dict(edition=edition["id"], verdict="exclude", synthetic=True, source="synthetic-policy",
                  locator="rule:1", decision="synthetic-v1",
                  members=[["Б1.В.ДВ.01", locator(63)], ["Б1.В.ДВ.02", locator(66)]])
    before = [(dict(edition, compatibility=[forbid]), rows)]
    after = [(edition, rows)]
    requests = {edition["id"]: route(66)}
    prior = rebuild(before, evidence, requests)
    assert {output["route"]["global_compatibility"] for output in prior.values()} == {"known_conflict"}
    assert all(not output["route"]["career"] for output in prior.values())
    index = ProjectionIndex(after, evidence, requests)
    dirty, deleted = index.changes_since(ProjectionIndex(before, evidence, requests))
    result, changed = update(prior, index, evidence, dirty, deleted)
    assert len(dirty) == len(changed) == 6 and not deleted
    assert result == rebuild(after, evidence, requests)
    assert {output["route"]["global_compatibility"] for output in result.values()} == {"unverified"}
    assert {output["route"]["global_compatibility"] for output in prior.values()} == {"known_conflict"}
