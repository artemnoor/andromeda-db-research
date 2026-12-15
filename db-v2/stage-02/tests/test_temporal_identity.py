# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture, issues_for, codes
from temporal_identity import value_at, known_at, published_at, history, retro_correct, interval_valid, candidate_match, apply_identity_change


DATA = load_fixture("temporal.json")


def test_temporal_fixture_questions():
    for q in DATA["questions"]:
        if q["kind"] == "in_force":
            r = value_at(DATA["assertions"], q["as_of"])
            assert r["status"] == "known" and r["value"] == q["expected"], (q, r)
        elif q["kind"] == "known":
            ids = {x["id"] for x in known_at(DATA["assertions"], q["as_of"])}
            assert ids == set(q["expected_ids"]), (q, ids)
        elif q["kind"] == "published":
            ids = {x["id"] for x in published_at(DATA["assertions"], q["as_of"])}
            assert ids == set(q["expected_ids"]), (q, ids)


def test_unknown_period_is_not_always_valid():
    r = value_at([DATA["unknown_period"]], "2026-05-01")
    assert r["status"] == "unknown" and r["reason"] == "valid_period_unknown"


def test_future_change_and_publication_times_differ():
    records = DATA["assertions"]
    assert value_at(records, "2026-05-01")["value"] == 50000
    assert value_at(records, "2026-10-01")["value"] == 70000
    # At January 15 the future price (TA-2) was not yet published/known, although
    # its validity starts in September.
    assert "TA-2" not in {x["id"] for x in published_at(records, "2026-01-15")}
    assert "TA-2" in {x["id"] for x in published_at(records, "2026-03-01")}


def test_retroactive_correction_preserves_old_knowledge():
    old = DATA["assertions"][0]
    records = [old]
    rec = copy.deepcopy(old)
    rec["status"] = "superseded"
    records = [rec]
    corrected = dict(DATA["correction"])
    records = retro_correct(records, corrected)
    assert len(history(records)) == 2
    # before the correction was recorded, only the old value was known
    assert {x["id"] for x in known_at(records, "2026-05-15")} == {old["id"]}
    # after correction, the new value is in force; old remains in history
    assert value_at(records, "2026-05-01")["value"] == 52000
    assert any(x["id"] == old["id"] for x in records)


def test_contradictory_values_are_not_silently_chosen():
    a = {"id": "x1", "value": 1, "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "accepted"}
    b = {"id": "x2", "value": 2, "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "accepted"}
    assert value_at([a, b], "2026-06-01")["status"] == "contradictory"


def test_interval_validation():
    assert interval_valid("2026-01-01", "2026-12-31")
    assert not interval_valid("2027-01-01", "2026-12-31")
    assert interval_valid(None, None)


def test_identity_candidate_not_auto_merged():
    m = candidate_match("program:a", "program:b", "exact_name")
    assert m["match_status"] == "proposed" and m["auto_merged"] is False
    m2 = candidate_match("program:a", "program:b", "exact_name", evidence=["EV-001"], decision="D1")
    assert m2["match_status"] == "confirmed"
    with pytest.raises(ValueError):
        apply_identity_change({"program:a": {"id": "a"}, "program:b": {"id": "b"}}, {"change_kind": "merge", "source_refs": ["program:a", "program:b"], "target_refs": ["program:a"]})


def test_merge_unmerge_identity():
    entities = {"program:a": {"id": "a", "status": "active"}, "program:b": {"id": "b", "status": "active"}}
    change = {"change_kind": "merge", "source_refs": ["program:a", "program:b"], "target_refs": ["program:a"], "decision_ref": "D1"}
    merged = apply_identity_change(entities, change)
    assert merged["program:b"]["status"] == "merged" and merged["program:b"]["merged_into"] == "program:a"
    restored = apply_identity_change(merged, {"change_kind": "unmerge", "source_refs": ["program:b"], "target_refs": ["program:a"], "decision_ref": "D2"})
    assert restored["program:b"]["status"] == "active"


def test_rename_preserves_identity():
    entities = {"program:a": {"id": "a", "name": "Old", "status": "active"}}
    state = apply_identity_change(entities, {"change_kind": "rename", "source_refs": ["program:a"], "target_refs": ["program:a"], "decision_ref": "D1", "new_name": "New"})
    assert "program:a" in state and state["program:a"]["name"] == "New" and state["_history"]


def test_external_identifier_scope():
    data = {
        "context": {}, "relationships": [],
        "entities": [
            {"entity_id": "ORG-001", "instance_id": "org:a", "properties": {"official_name": "A", "organization_kind": "university", "status": "active"}},
            {"entity_id": "ORG-001", "instance_id": "org:b", "properties": {"official_name": "B", "organization_kind": "university", "status": "active"}},
            {"entity_id": "ORG-008", "instance_id": "id:a:1", "properties": {"scheme": "local", "publisher_ref": "org:a", "value": "01.03.02", "subject_ref": "org:a", "verification_status": "verified"}},
            {"entity_id": "ORG-008", "instance_id": "id:b:1", "properties": {"scheme": "local", "publisher_ref": "org:b", "value": "01.03.02", "subject_ref": "org:b", "verification_status": "verified"}},
        ],
    }
    assert issues_for(data) == []


def test_retroactive_correction():
    test_retroactive_correction_preserves_old_knowledge()


def test_temporal_questions():
    test_temporal_fixture_questions()


def test_unknown_period():
    test_unknown_period_is_not_always_valid()


def test_merge_unmerge():
    test_merge_unmerge_identity()


def test_external_id_scope():
    test_external_identifier_scope()


def test_discipline_name_not_identity(model_data=None):
    # The discipline model has no name->identity rule; identity is an internal ID
    # plus identity_basis and an explicit decision for merges.
    from pathlib import Path
    import json
    model = json.load(open(Path(__file__).resolve().parents[1] / "domain-model.json", encoding="utf-8"))
    assert any(e["entity_id"] == "CUR-005" for e in model["entities"])
    assert any(i["rule_id"] == "INV-CUR-004" for i in model["invariants"])
