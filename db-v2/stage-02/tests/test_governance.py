# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture, issues_for, codes


def test_proposal_workflow():
    data = load_fixture("governance.json")
    assert issues_for(data) == []
    proposal = next(e for e in data["entities"] if e["entity_id"] == "GOV-004")
    review = next(e for e in data["entities"] if e["entity_id"] == "GOV-006")
    decision = next(e for e in data["entities"] if e["entity_id"] == "GOV-007")
    assert proposal["properties"]["status"] == "review"
    assert review["properties"]["verdict"] == "approve"
    assert decision["properties"]["decision_kind"] == "accept"


def test_proposal_is_not_canonical_fact(model_data):
    kinds = {e["entity_id"]: e["entity_kind"] for e in model_data["entities"]}
    assert kinds["GOV-004"] == "entity"
    assert kinds["PRV-010"] == "fact_assertion"
    assert kinds["GOV-007"] == "event"


def test_decision_without_actor():
    data = load_fixture("governance.json")
    decision = next(e for e in data["entities"] if e["entity_id"] == "GOV-007")
    decision["properties"]["actor_ref"] = None
    assert any(c in {"INVALID_REFERENCE", "MISSING_REFERENCE"} for c in codes(issues_for(data)))


def test_publication_without_decision_or_release():
    data = load_fixture("governance.json")
    pub = next(e for e in data["entities"] if e["entity_id"] == "PUB-003")
    pub["properties"].pop("decision_ref")
    pub["properties"].pop("release_ref")
    assert "INV-PUB-002" in codes(issues_for(data))


def test_permissions(model_data):
    roles = {e["entity_id"] for e in model_data["entities"]}
    assert {"GOV-001", "GOV-002", "GOV-003"} <= roles
    assert any(i["rule_id"] == "INV-GOV-002" for i in model_data["invariants"])


def test_decision_history():
    data = load_fixture("governance.json")
    decision = next(e for e in data["entities"] if e["entity_id"] == "GOV-007")
    decision["properties"]["status"] = "reverted"
    assert issues_for(data) == []
    decision["properties"]["decided_at"] = "2026-09-30T00:00:00+00:00"
    decision["published_at"] = "2026-10-05T00:00:00+00:00"
    assert issues_for(data) == []


def test_analytics_separate(model_data):
    kinds = {e["entity_id"]: e["entity_kind"] for e in model_data["entities"]}
    assert kinds["GOV-008"] == "event"
    assert kinds["GOV-009"] == "derived"
    assert kinds["PRV-010"] == "fact_assertion"
