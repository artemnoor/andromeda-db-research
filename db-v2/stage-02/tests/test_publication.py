# -*- coding: utf-8 -*-
import copy

import pytest

from conftest import load_fixture, issues_for, codes


def test_release_publication():
    data = load_fixture("governance.json")
    assert issues_for(data) == []
    release = next(e for e in data["entities"] if e["entity_id"] == "PUB-001")
    activation = next(e for e in data["entities"] if e["entity_id"] == "PUB-002")
    publication = next(e for e in data["entities"] if e["entity_id"] == "PUB-003")
    assert release["properties"]["release_key"] == "x-2026:v1"
    assert activation["properties"]["release_ref"] == "release:x:2026"
    assert publication["properties"]["target_ref"] == "release:x:2026"


def test_multiple_active_releases_same_scope():
    data = load_fixture("governance.json")
    first = next(e for e in data["entities"] if e["entity_id"] == "PUB-001")
    first["properties"]["status"] = "active"
    data["entities"].append({"entity_id": "PUB-001", "instance_id": "release:x:2025", "properties": {
        "release_key": "x-2025:v1", "scope_org_ref": "org:x", "created_at": "2025-10-01T00:00:00+00:00", "manifest_digest": "b" * 64, "status": "active"}})
    data["entities"].append({"entity_id": "PUB-002", "instance_id": "activation:x:2025", "properties": {
        "release_ref": "release:x:2025", "activated_at": "2025-10-05T00:00:00+00:00", "status": "active"}})
    data["relationships"].append({"relationship_id": "REL-166", "source_id": "activation:x:2025", "target_id": "release:x:2025"})
    assert "INV-PUB-001" in codes(issues_for(data))


def test_retraction_requires_reason():
    data = load_fixture("governance.json")
    pub = next(e for e in data["entities"] if e["entity_id"] == "PUB-003")
    pub["properties"]["status"] = "retracted"
    assert "INV-PUB-002" in codes(issues_for(data))
    pub["properties"]["retraction_reason"] = "Ошибочная публикация"
    assert "INV-PUB-002" not in codes(issues_for(data))


def test_release_mixing():
    data = load_fixture("governance.json")
    data["context"] = {"release_id": "release:other"}
    data["entities"][0]["release_id"] = "release:worse"
    assert "RELEASE_MIXING" in codes(issues_for(data))


def test_active_release():
    test_multiple_active_releases_same_scope()


def test_retraction():
    test_retraction_requires_reason()
