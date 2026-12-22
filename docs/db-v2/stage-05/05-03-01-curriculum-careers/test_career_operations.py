"""Regression cases for catalog freshness and sparse projection dependencies."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import sqlite3
from threading import Barrier, Event

import pytest

from career_catalog import CatalogConflict, EvidenceCatalog
from career_evidence import ReviewedEvidence, basis, decision_key, element_fingerprint
from impact import rebuild, update
from model import canonical, digest, evaluate
from projection_index import ProjectionIndex
import sdk_lab
from test_model import fixture, reviewed_fixture


def accepted_evidence(tmp_path):
    edition = fixture()
    empty, requirement = reviewed_fixture(edition, tmp_path)
    data = empty.inputs
    sources = {source["id"]: source for source in data["sources"]}
    element = edition["elements"][0]
    claim = dict(role="programmer", function="test", skill="b", plan="doc", cohort=2025,
                 row=element["locator"], title=element["title"], content="rpd.v1", content_locator="p2",
                 outcome="test suite", decision="support_partial", content_sha256=sources["rpd.v1"]["sha256"],
                 requirement_key=digest(requirement))
    decision = dict(key=decision_key(claim, requirement), status="accepted", sequence=1, review="test",
                    basis_sha256=digest(basis(claim, requirement, sources, data["taxonomy"])),
                    row_sha256=element_fingerprint(element))
    data["links"]["teaching"].append(claim)
    data["decisions"].append(decision)
    return edition, data


def test_active_read_uses_persisted_catalog_after_revocation(monkeypatch, tmp_path):
    edition, initial = accepted_evidence(tmp_path)
    path = tmp_path / "career.sqlite"
    catalog = EvidenceCatalog(path, tmp_path)
    with pytest.raises(ValueError, match="no committed"):
        with catalog.current():
            pytest.fail("uninitialized catalog supplied a snapshot")
    assert not path.exists()
    assert catalog.commit(initial, expected_revision=0) == 1
    assert catalog.commit(initial, expected_revision=1) == 1
    ledger = ReviewedEvidence(**initial, raw=tmp_path)
    paths = evaluate(edition, ledger)
    assert paths[0]["state"] == "reasoned"
    fields = {"payload": canonical({"edition": edition}), "career_payload": canonical(paths)}
    release = {"id": "test-release", "entries": [{"component_kind": sdk_lab.SCHEMA.kind, "canonical": {"fields": fields}}]}
    archived = deepcopy(release)
    monkeypatch.setattr(sdk_lab.pub, "read_active_release", lambda *_: release)
    assert sdk_lab.read_active_career(None, None, "org", catalog)[0] == archived

    amendment = deepcopy(initial)
    amendment["decisions"].append(dict(initial["decisions"][0], sequence=2, status="revoked"))
    assert catalog.commit(amendment, expected_revision=1) == 2
    reopened = EvidenceCatalog(path, tmp_path)
    with reopened.current() as (revision, current):
        assert revision == 2
        assert evaluate(edition, current)[0]["state"] == "revoked"
    with pytest.raises(sdk_lab.StaleCareer):
        sdk_lab.read_active_career(None, None, "org", reopened)
    with pytest.raises(CatalogConflict):
        reopened.commit(initial, expected_revision=1)
    with pytest.raises(ValueError, match="prior editorial"):
        reopened.commit(initial, expected_revision=2)
    assert release == archived


def test_two_writers_share_the_same_revision_guard(tmp_path):
    _, initial = accepted_evidence(tmp_path)
    path = tmp_path / "career.sqlite"
    catalog = EvidenceCatalog(path, tmp_path)
    catalog.commit(initial, expected_revision=0)
    amendment = deepcopy(initial)
    amendment["decisions"].append(dict(initial["decisions"][0], sequence=2, status="revoked"))
    start = Barrier(2)

    def commit():
        start.wait(timeout=5)
        try:
            return EvidenceCatalog(path, tmp_path).commit(amendment, expected_revision=1)
        except CatalogConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as workers:
        first, second = [workers.submit(commit) for _ in range(2)]
        assert {first.result(timeout=10), second.result(timeout=10)} == {2, "conflict"}
    with catalog.current() as (revision, current):
        assert revision == 2 and current.inputs["decisions"][-1]["status"] == "revoked"


def test_activation_finishes_under_the_checked_catalog_revision(monkeypatch, tmp_path):
    edition, initial = accepted_evidence(tmp_path)
    catalog = EvidenceCatalog(tmp_path / "catalog.sqlite", tmp_path)
    catalog.commit(initial, expected_revision=0)
    amended = deepcopy(initial)
    amended["decisions"].append(dict(initial["decisions"][0], sequence=2, status="revoked"))
    expected = {"release_id": "test-release", "validation": {"status": "passed"}}
    fields = {"payload": canonical({"edition": edition}),
              "career_payload": canonical(evaluate(edition, ReviewedEvidence(**initial, raw=tmp_path)))}
    entry = {"entries": [{"component_kind": sdk_lab.SCHEMA.kind, "canonical": {"fields": fields}}]}
    started = Event()
    permit_activation = Event()
    order = []

    def activate(*_):
        started.set()
        if not permit_activation.wait(timeout=5):
            raise TimeoutError("test activation not released")
        order.append("activate")

    monkeypatch.setattr(sdk_lab.pub, "publish_release", lambda *_, **kw: expected)
    monkeypatch.setattr(sdk_lab.pub, "read_release", lambda *_: entry)
    monkeypatch.setattr(sdk_lab.pub, "activate_release", activate)

    def commit():
        result = catalog.commit(amended, expected_revision=1)
        order.append("commit")
        return result

    tokens = dict(editor="editor", reviewer="reviewer", reader="reader")
    with ThreadPoolExecutor(max_workers=2) as workers:
        publication = workers.submit(sdk_lab.publish_career, None, None, None, tokens, "org", "draft", catalog)
        try:
            assert started.wait(timeout=5)
            with closing(sqlite3.connect(tmp_path / "catalog.sqlite", timeout=0)) as contender:
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    contender.execute("BEGIN IMMEDIATE")
            revision = workers.submit(commit)
        finally:
            permit_activation.set()
        assert publication.result(timeout=10) == expected
        assert revision.result(timeout=10) == 2
    assert order == ["activate", "commit"]
    with pytest.raises(sdk_lab.StaleCareer):
        sdk_lab.publish_career(None, None, None, tokens, "org", "draft", catalog)


def test_dependency_index_tracks_edited_candidate_and_requirement(tmp_path):
    edition, data = accepted_evidence(tmp_path)
    other = dict(edition, id="empty", cohort=2026, status="unavailable", elements=[], occurrences=[])
    requirements = [data["links"]["requirements"][0], dict(data["links"]["requirements"][0], function="other")]
    data["links"]["requirements"] = requirements
    pairs = [(edition, []), (other, [])]
    previous_ledger = ReviewedEvidence(**data, raw=tmp_path)
    previous = ProjectionIndex(pairs, previous_ledger, {})
    original = rebuild(pairs, previous_ledger, {})

    modified = deepcopy(data)
    modified["links"]["teaching"][0]["outcome"] += " updated"
    ledger = ReviewedEvidence(**modified, raw=tmp_path)
    newer = ProjectionIndex(pairs, ledger, {})
    dirty, deleted = newer.changes_since(previous)
    assert dirty == {(edition["id"], digest(requirements[0]))}
    assert not deleted
    answer, changed = update(original, newer, ledger, dirty, deleted)
    assert answer == rebuild(pairs, ledger, {})
    assert changed == dirty

    modified["links"]["requirements"][1]["locator"] = "new location"
    ledger = ReviewedEvidence(**modified, raw=tmp_path)
    final = ProjectionIndex(pairs, ledger, {})
    dirty, deleted = final.changes_since(newer)
    assert len(dirty) == len(deleted) == 2
    final_view, _ = update(answer, final, ledger, dirty, deleted)
    assert final_view == rebuild(pairs, ledger, {})
