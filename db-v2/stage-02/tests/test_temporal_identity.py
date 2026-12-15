# -*- coding: utf-8 -*-
"""Temporal semantics and identity integrity tests (Stage 02.1)."""
from __future__ import annotations

import copy

import pytest

from conftest import load_fixture, issues_for
from temporal_identity import (
    apply_identity_change,
    bitemporal_value_at,
    candidate_match,
    dedupe_observations,
    history,
    interval_state,
    interval_valid,
    known_at,
    published_at,
    retro_correct,
    value_at,
)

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
    assert "TA-2" not in {x["id"] for x in published_at(records, "2026-01-15")}
    assert "TA-2" in {x["id"] for x in published_at(records, "2026-03-01")}


def test_retroactive_correction_preserves_old_knowledge():
    old = DATA["assertions"][0]
    records = [copy.deepcopy(old)]
    rec = copy.deepcopy(DATA["correction"])
    records = retro_correct(records, rec)
    assert len(history(records)) == 2
    assert {x["id"] for x in known_at(records, "2026-05-15T00:00:00+00:00")} == {old["id"]}
    assert value_at(records, "2026-05-01")["value"] == 52000
    assert any(x["id"] == old["id"] for x in records)
    assert records[0]["status"] == "accepted"  # history not rewritten


def test_contradictory_values_are_not_silently_chosen():
    a = {"id": "x1", "value": 1, "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "accepted"}
    b = {"id": "x2", "value": 2, "valid_from": "2026-01-01", "valid_to": "2027-01-01", "status": "accepted"}
    assert value_at([a, b], "2026-06-01")["status"] == "contradictory"


def test_interval_validation_and_empty_interval():
    assert interval_valid("2026-01-01", "2026-12-31")
    assert not interval_valid("2027-01-01", "2026-12-31")
    assert interval_valid(None, None)  # not malformed; semantics are unknown
    st = interval_state("2026-01-01", "2026-01-01")
    assert st["valid"] is True and st["empty"] is True
    # Empty half-open interval is never active.
    a = {"id": "z", "value": 1, "valid_from": "2026-01-01", "valid_to": "2026-01-01", "status": "accepted"}
    assert value_at([a], "2026-01-01")["status"] == "unknown"


def test_interval_boundaries_half_open():
    a = {"id": "a", "value": 1, "valid_from": "2026-06-01", "valid_to": "2026-09-01", "status": "accepted"}
    assert value_at([a], "2026-06-01")["status"] == "known"  # start inclusive
    assert value_at([a], "2026-08-31")["status"] == "known"
    assert value_at([a], "2026-09-01")["status"] == "unknown"  # end exclusive


def test_unknown_bounds_distinct_from_open_bounds():
    st_unknown = interval_state(None, None)
    assert st_unknown["start"] == "unknown" and st_unknown["end"] == "unknown"
    st_open = interval_state(None, None, open_start=True, open_end=True)
    assert st_open["start"] == "open" and st_open["end"] == "open"
    unknown = {"id": "u", "value": 5, "valid_from": None, "valid_to": None, "status": "accepted"}
    assert value_at([unknown], "2026-05-01")["status"] == "unknown"
    opened = {"id": "o", "value": 5, "valid_from": None, "valid_to": None,
              "open_start": True, "open_end": True, "status": "accepted"}
    assert value_at([opened], "2026-05-01")["value"] == 5
    # start unknown, end known and already passed -> definitely inactive
    st = interval_state(None, "2026-01-01", open_end=True)
    assert st["start"] == "unknown" and st["end"] == "known"
    past_end = {"id": "p", "value": 5, "valid_from": None, "valid_to": "2026-01-01", "status": "accepted"}
    assert value_at([past_end], "2026-05-01")["status"] == "unknown"


def test_defect_d1_observation_is_not_knowledge_time():
    rec = {
        "id": "T1", "value": 100, "status": "accepted",
        "valid_from": "2026-09-01", "valid_to": "2027-09-01",
        "source_published_at": "2026-09-05T08:00:00+00:00",
        "observed_at": "2026-09-05T09:00:00+00:00",
        "recorded_at": "2026-09-10T10:00:00+00:00",
        "decided_at": "2026-09-12T12:00:00+00:00",
        "published_at": "2026-09-15T14:00:00+00:00",
    }
    assert known_at([rec], "2026-09-07T00:00:00+00:00") == []
    assert known_at([rec], "2026-09-10T10:00:00+00:00") == [rec]
    # Missing receipt time never falls back to observed/created time.
    no_receipt = dict(rec)
    no_receipt.pop("recorded_at")
    no_receipt["created_at"] = "2026-09-05T09:00:00+00:00"
    assert known_at([no_receipt], "2026-09-20T00:00:00+00:00") == []


def test_defect_d2_combined_bitemporal_query():
    assertions = [
        {"id": "v1", "value": 500000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
         "status": "accepted", "recorded_at": "2026-01-02T00:00:00+00:00"},
    ]
    correction = {
        "id": "v2", "value": 520000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
        "status": "accepted", "recorded_at": "2026-09-10T12:00:00+00:00",
    }
    versions = retro_correct(assertions, correction)
    # On 1 March, as known on 1 June: old value; as known on 1 October: correction.
    assert bitemporal_value_at(versions, "2026-03-01", "2026-06-01T00:00:00+00:00")["value"] == 500000
    assert bitemporal_value_at(versions, "2026-03-01", "2026-10-01T00:00:00+00:00")["value"] == 520000
    # The old answer is reproducible directly with value_at(..., known_at=...).
    assert value_at(versions, "2026-03-01", known_at="2026-06-01T00:00:00+00:00")["value"] == 500000
    # Before receipt of either record the value is unknown.
    assert bitemporal_value_at(versions, "2026-03-01", "2026-01-01T00:00:00+00:00")["status"] == "unknown"


def test_defect_d3_status_versions_and_publication_context_preserved():
    rec = {
        "id": "r", "value": 10, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
        "recorded_at": "2026-01-02T00:00:00+00:00",
        "status_history": [
            {"at": "2026-01-02T00:00:00+00:00", "status": "accepted"},
            {"at": "2026-06-01T00:00:00+00:00", "status": "superseded"},
            {"at": "2026-07-01T00:00:00+00:00", "status": "retracted"},
        ],
    }
    assert bitemporal_value_at([rec], "2026-03-01", "2026-03-01T00:00:00+00:00")["value"] == 10
    assert bitemporal_value_at([rec], "2026-03-01", "2026-06-15T00:00:00+00:00")["status"] == "unknown"
    assert bitemporal_value_at([rec], "2026-03-01", "2026-08-01T00:00:00+00:00")["status"] == "unknown"


def test_defect_d5_event_times_same_day_not_rounded():
    pubs = [
        {"id": "p1", "status": "published", "published_at": "2026-09-05T09:00:00+00:00",
         "retracted_at": "2026-09-05T10:00:00+00:00"},
        {"id": "p2", "status": "published", "published_at": "2026-09-05T11:00:00+00:00"},
    ]
    assert {p["id"] for p in published_at(pubs, "2026-09-05T09:30:00+00:00")} == {"p1"}
    assert {p["id"] for p in published_at(pubs, "2026-09-05T10:30:00+00:00")} == set()
    assert {p["id"] for p in published_at(pubs, "2026-09-05T11:30:00+00:00")} == {"p2"}


def test_republish_and_retraction_month_boundaries():
    pubs = [
        {"id": "p1", "status": "published", "published_at": "2026-01-10T00:00:00+00:00",
         "retracted_at": "2026-02-01T00:00:00+00:00"},
        {"id": "p2", "status": "published", "published_at": "2026-02-15T00:00:00+00:00"},
    ]
    assert {p["id"] for p in published_at(pubs, "2026-01-31T23:59:59+00:00")} == {"p1"}
    assert published_at(pubs, "2026-02-01T00:00:00+00:00") == []
    assert {p["id"] for p in published_at(pubs, "2026-03-01T00:00:00+00:00")} == {"p2"}


def test_identity_candidate_not_auto_merged():
    m = candidate_match("program:a", "program:b", "exact_name")
    assert m["match_status"] == "proposed" and m["auto_merged"] is False
    m2 = candidate_match("program:a", "program:b", "exact_name", evidence=["EV-001"], decision="D1")
    assert m2["match_status"] == "confirmed"
    with pytest.raises(ValueError):
        apply_identity_change({"program:a": {"id": "a"}, "program:b": {"id": "b"}},
                              {"change_kind": "merge", "source_refs": ["program:a", "program:b"], "target_refs": ["program:a"]})


def test_candidate_requires_both_decision_and_evidence():
    m = candidate_match("program:a", "program:b", "exact_name", evidence=[], decision="D1")
    assert m["match_status"] == "proposed" and m["auto_merged"] is False


def test_merge_unmerge_identity():
    entities = {"program:a": {"id": "a", "status": "active"}, "program:b": {"id": "b", "status": "active"}}
    change = {"change_kind": "merge", "source_refs": ["program:a", "program:b"], "target_refs": ["program:a"], "decision_ref": "D1"}
    merged = apply_identity_change(entities, change)
    assert merged["program:b"]["status"] == "merged" and merged["program:b"]["merged_into"] == "program:a"
    restored = apply_identity_change(merged, {"change_kind": "unmerge", "source_refs": ["program:b"], "target_refs": ["program:a"], "decision_ref": "D2"})
    assert restored["program:b"]["status"] == "active"


def test_merge_validation_missing_self_duplicate_type_and_repeat():
    base = {
        "a": {"id": "a", "entity_type": "program", "status": "active"},
        "b": {"id": "b", "entity_type": "program", "status": "active"},
        "u": {"id": "u", "entity_type": "unit", "status": "active"},
    }
    def merge(srcs, tgt, **kw):
        return apply_identity_change(base, {"change_kind": "merge", "source_refs": srcs,
                                            "target_refs": [tgt], "decision_ref": "D1", **kw})
    with pytest.raises(ValueError):
        merge(["a", "b"], "missing")  # missing target
    with pytest.raises(ValueError):
        merge(["a", "missing"], "a")  # missing source
    with pytest.raises(ValueError):
        merge(["a"], "a")  # self merge
    with pytest.raises(ValueError):
        merge(["b", "b"], "a")  # duplicate source
    with pytest.raises(ValueError):
        merge(["u", "b"], "a")  # different types
    merged = merge(["b"], "a")
    with pytest.raises(ValueError):
        apply_identity_change(merged, {"change_kind": "merge", "source_refs": ["b"], "target_refs": ["a"], "decision_ref": "D2"})
    with pytest.raises(ValueError):
        apply_identity_change(merged, {"change_kind": "merge", "source_refs": ["b", "a"], "target_refs": ["a"], "decision_ref": "D2"})


def test_unmerge_preserves_target_edits_and_rejects_repeat():
    entities = {"a": {"id": "a", "entity_type": "program", "name": "A", "status": "active"},
                "b": {"id": "b", "entity_type": "program", "name": "B", "status": "active"}}
    merged = apply_identity_change(entities, {"change_kind": "merge", "source_refs": ["a", "b"],
                                               "target_refs": ["a"], "decision_ref": "D1"})
    # Editorial edit on surviving target after merge must not be lost by unmerge.
    merged["a"]["name"] = "A (edited after merge)"
    restored = apply_identity_change(merged, {"change_kind": "unmerge", "source_refs": ["b"], "target_refs": ["a"], "decision_ref": "D2"})
    assert restored["a"]["name"] == "A (edited after merge)"
    assert restored["b"]["status"] == "active" and restored["b"]["name"] == "B"
    with pytest.raises(ValueError):
        apply_identity_change(restored, {"change_kind": "unmerge", "source_refs": ["b"], "target_refs": ["a"], "decision_ref": "D3"})
    with pytest.raises(ValueError):
        apply_identity_change(entities, {"change_kind": "unmerge", "source_refs": ["b"], "target_refs": ["a"], "decision_ref": "D4"})


def test_unmerge_restores_relations_without_dropping_new_links():
    entities = {
        "_relationships": [{"id": "r1", "source": "b", "target": "x", "type": "offers"}],
        "a": {"id": "a", "entity_type": "program", "status": "active"},
        "b": {"id": "b", "entity_type": "program", "status": "active"},
    }
    merged = apply_identity_change(entities, {"change_kind": "merge", "source_refs": ["a", "b"],
                                               "target_refs": ["a"], "decision_ref": "D1"})
    merged["_relationships"].append({"id": "r2", "source": "a", "target": "y", "type": "new_link"})
    merged["_relationships"] = [r for r in merged["_relationships"] if r["id"] != "r1"]
    restored = apply_identity_change(merged, {"change_kind": "unmerge", "source_refs": ["b"], "target_refs": ["a"], "decision_ref": "D2"})
    assert {r["id"] for r in restored["_relationships"]} == {"r1", "r2"}


def test_unmerge_old_merge_after_later_target_merge():
    entities = {
        "a": {"id": "a", "entity_type": "program", "status": "active"},
        "b": {"id": "b", "entity_type": "program", "status": "active"},
        "c": {"id": "c", "entity_type": "program", "status": "active"},
    }
    m1 = apply_identity_change(entities, {"change_kind": "merge", "source_refs": ["a", "b"], "target_refs": ["a"], "decision_ref": "D1"})
    m2 = apply_identity_change(m1, {"change_kind": "merge", "source_refs": ["a"], "target_refs": ["c"], "decision_ref": "D2"})
    restored = apply_identity_change(m2, {"change_kind": "unmerge", "source_refs": ["b"], "target_refs": ["a"], "decision_ref": "D3"})
    assert restored["b"]["status"] == "active"
    assert restored["a"]["status"] == "merged" and restored["a"]["merged_into"] == "c"


def test_split_creates_distinct_objects_and_rejects_repeat():
    entities = {"a": {"id": "a", "entity_type": "program", "name": "A", "status": "active"}}
    split = apply_identity_change(entities, {"change_kind": "split", "source_refs": ["a"],
                                              "target_refs": ["a1", "a2"], "decision_ref": "D1"})
    assert split["a"]["status"] == "split"
    assert split["a1"]["status"] == "active" and split["a1"]["split_from"] == "a"
    assert split["a2"]["status"] == "active" and split["a1"]["id"] != split["a2"]["id"]
    with pytest.raises(ValueError):
        apply_identity_change(split, {"change_kind": "split", "source_refs": ["a"],
                                      "target_refs": ["a3", "a4"], "decision_ref": "D2"})
    with pytest.raises(ValueError):
        apply_identity_change(entities, {"change_kind": "split", "source_refs": ["a"],
                                         "target_refs": ["a1", "a1"], "decision_ref": "D3"})
    with pytest.raises(ValueError):
        apply_identity_change(entities, {"change_kind": "split", "source_refs": ["missing"],
                                         "target_refs": ["a1", "a2"], "decision_ref": "D4"})


def test_rename_preserves_identity():
    entities = {"program:a": {"id": "a", "name": "Old", "status": "active"}}
    state = apply_identity_change(entities, {"change_kind": "rename", "source_refs": ["program:a"],
                                              "target_refs": ["program:a"], "decision_ref": "D1", "new_name": "New"})
    assert "program:a" in state and state["program:a"]["name"] == "New" and state["_history"]
    assert state["program:a"]["previous_names"] == ["Old"]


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


def test_dedupe_observations_does_not_drop_conflicting_values():
    base = {
        "source_ref": "src:1", "artifact_ref": "art:1", "edition_ref": "ed:1",
        "fragment_ref": "frag:1", "dataset_name": "tuition", "extraction_method": "parser",
        "method_version": "1.0", "observed_at": "2026-10-02T00:00:00+00:00",
        "raw_value": "699000", "id": "obs1",
    }
    assert len(dedupe_observations([base, dict(base, id="obs2")])) == 1
    # Same locator, conflicting extracted value: both preserved.
    both = dedupe_observations([base, dict(base, id="obs2", raw_value="720000")])
    assert {x["id"] for x in both} == {"obs1", "obs2"}
    # Different independent extraction method or method version: distinct observations.
    assert len(dedupe_observations([base, dict(base, id="obs2", extraction_method="manual")])) == 2
    assert len(dedupe_observations([base, dict(base, id="obs2", method_version="2.0")])) == 2
    # Document edition change / another source publisher / repeated source ID reuse.
    assert len(dedupe_observations([base, dict(base, id="obs2", edition_ref="ed:2")])) == 2
    assert len(dedupe_observations([base, dict(base, id="obs2", source_ref="src:2")])) == 2
    # Incomplete locator observations are never silently collapsed.
    incomplete = dict(base)
    incomplete.pop("fragment_ref")
    assert len(dedupe_observations([incomplete, dict(incomplete, id="obs3")])) == 2


def test_discipline_name_not_identity(model_data=None):
    from pathlib import Path
    import json
    model = json.load(open(Path(__file__).resolve().parents[1] / "domain-model.json", encoding="utf-8"))
    assert any(e["entity_id"] == "CUR-005" for e in model["entities"])
    assert any(i["rule_id"] == "INV-CUR-004" for i in model["invariants"])
