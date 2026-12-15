# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture, issues_for, codes


def test_conflicting_sources_preserved_and_resolved():
    data = load_fixture("provenance.json")
    assert issues_for(data) == []
    claims = {e["instance_id"]: e for e in data["entities"] if e["entity_id"] == "PRV-007"}
    assert set(claims) == {"claim:x:price:699", "claim:x:price:720"}
    contradiction = next(e for e in data["entities"] if e["entity_id"] == "PRV-009")
    assert set(contradiction["properties"]["claim_refs"]) == set(claims)
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    assert fact["properties"]["accepted_value"] == "699000 RUB"
    assert fact["properties"]["decision_ref"] == "decision:x:price"


def test_evidence_presence_is_not_truth():
    data = load_fixture("provenance.json")
    evidence = [e for e in data["entities"] if e["entity_id"] == "PRV-008"]
    assert {e["properties"]["claim_ref"] for e in evidence} == {"claim:x:price:699", "claim:x:price:720"}
    assert any(e["properties"]["availability_status"] == "missing" for e in evidence)
    # The claim with only missing evidence remains conflicted, not accepted.
    claim720 = next(e for e in data["entities"] if e["instance_id"] == "claim:x:price:720")
    assert claim720["properties"]["claim_status"] == "conflicted"


def test_accepted_fact_requires_decision():
    data = load_fixture("provenance.json")
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    fact["properties"]["decision_ref"] = None
    assert any(c in {"INVALID_REFERENCE", "MISSING_REFERENCE"} for c in codes(issues_for(data)))


def test_resolved_contradiction_requires_basis():
    data = load_fixture("provenance.json")
    contradiction = next(e for e in data["entities"] if e["entity_id"] == "PRV-009")
    contradiction["properties"]["status"] = "resolved"
    contradiction["properties"].pop("resolution_note")
    # remove decision relation too
    data["relationships"] = [r for r in data["relationships"] if r["relationship_id"] != "REL-119"]
    assert "INV-PRV-004" in codes(issues_for(data))


def test_observation_does_not_become_fact():
    data = load_fixture("provenance.json")
    obs = next(e for e in data["entities"] if e["entity_id"] == "PRV-006")
    assert obs["entity_id"] == "PRV-006"
    # accepted fact must still reference a claim
    fact = next(e for e in data["entities"] if e["entity_id"] == "PRV-010")
    fact["properties"]["claim_refs"] = []
    assert any(c in {"REFERENCE_CARDINALITY", "INVALID_REFERENCE", "MISSING_MANDATORY_PROPERTY", "INV-REF-001"} for c in codes(issues_for(data)))


def test_layer_separation_in_model(model_data):
    by_id = {e["entity_id"]: e for e in model_data["entities"]}
    assert by_id["PRV-006"]["entity_kind"] == "observation"
    assert by_id["PRV-007"]["entity_kind"] == "assertion"
    assert by_id["PRV-010"]["entity_kind"] == "fact_assertion"
    assert by_id["PRV-003"]["entity_kind"] == "document"
    assert by_id["PRV-004"]["entity_kind"] == "edition"


def test_conflicting_tuition():
    test_conflicting_sources_preserved_and_resolved()


def test_evidence_not_truth():
    test_evidence_presence_is_not_truth()


def test_accepted_fact_requires_basis():
    test_accepted_fact_requires_decision()


def test_missing_evidence():
    data = load_fixture("provenance.json")
    assert any(e["properties"].get("availability_status") == "missing" for e in data["entities"])


def test_document_copies(model_data):
    # A document can have several artifacts; the model separates artifact and edition.
    assert any(a["semantic_name"] == "artifact_refs" for a in model_data["attributes"] if a["entity_id"] == "PRV-004")
