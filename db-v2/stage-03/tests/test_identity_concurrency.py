# -*- coding: utf-8 -*-
"""Identity concurrency, reversible changes and scoped external-ID overlap classification."""
from __future__ import annotations

import threading

import pytest
import logical_guards as G
from stage031_helpers import sha


def _ext(eid="E1", entity="P1", vf="2026-01-01", vt="2027-01-01", **over):
    r = {
        "id": eid, "scheme": "OKSO", "issuer": "issuer1", "entity_type": "direction",
        "value": "01.03.02", "organization_scope": "ORG1", "entity_ref": entity,
        "valid_from": vf, "valid_to": vt, "status": "active",
        "content_digest": sha(eid),
    }
    r.update(over)
    return r


def test_external_identifier_new_scope_and_disjoint_same_entity():
    assert G.classify_external_identifier_overlap(_ext("E1"), [])["classification"] == "new_scope"
    existing = [_ext("E1", entity="P1")]
    # disjoint next period same entity -> disjoint_new
    new = _ext("E2", entity="P1", vf="2027-01-01", vt="2028-01-01")
    assert G.classify_external_identifier_overlap(new, existing)["classification"] == "disjoint_new"


def test_external_identifier_exact_duplicate_replay():
    ex = _ext("E1")
    same = _ext("E1", content_digest=ex["content_digest"])
    r = G.classify_external_identifier_overlap(same, [ex])
    assert r["classification"] == "idempotent_duplicate" and r["action"] == "replay"
    # same content+period different id is also idempotent duplicate by content digest
    same2 = _ext("E2", content_digest=ex["content_digest"])
    assert G.classify_external_identifier_overlap(same2, [ex])["classification"] == "idempotent_duplicate"


def test_external_identifier_reuse_after_period_does_not_merge():
    existing = [_ext("E1", entity="P1")]
    new = _ext("E2", entity="P2", vf="2027-01-01", vt="2028-01-01")
    r = G.validate_external_identifier_registration(new, existing)
    assert r["classification"] == "reuse_after_period"
    assert r["action"] == "create_candidate_not_merge"
    assert r["existing_entity_ref"] == "P1"


def test_external_identifier_overlap_same_and_different_entity_conflict():
    existing = [_ext("E1", entity="P1")]
    overlap_same = _ext("E2", entity="P1", vf="2026-06-01", vt="2027-06-01")
    with pytest.raises(G.GuardError) as e:
        G.validate_external_identifier_registration(overlap_same, existing)
    assert e.value.code == "overlap_conflict"
    overlap_diff = _ext("E3", entity="P2", vf="2026-06-01", vt="2027-06-01")
    with pytest.raises(G.GuardError) as e2:
        G.validate_external_identifier_registration(overlap_diff, existing)
    assert e2.value.code == "overlap_conflict"
    # classification distinguishes different entity
    assert G.classify_external_identifier_overlap(overlap_diff, existing)["classification"] == "overlap_different_entity_conflict"


def test_external_identifier_unknown_period_requires_review():
    existing = [_ext("E1", entity="P1", vf=None, vt="2027-01-01", unknown=True)]
    new = _ext("E2", entity="P1")
    with pytest.raises(G.GuardError) as e:
        G.validate_external_identifier_registration(new, existing)
    assert e.value.code == "overlap_unknown_review_required"
    assert G.classify_external_identifier_overlap(new, existing)["classification"] == "review_required_unknown_period"


def test_external_identifier_editorial_overlap_decision_allows():
    existing = [_ext("E1", entity="P1")]
    new = _ext("E2", entity="P2", vf="2026-06-01", vt="2027-06-01",
               resolution={"kind": "editorial_overlap", "decision_ref": "DEC-OVERLAP-1"})
    r = G.validate_external_identifier_registration(new, existing)
    assert r["classification"] == "editorial_overlap_allowed"
    assert r["decision_ref"] == "DEC-OVERLAP-1"
    # editorial decision without ref rejected
    with pytest.raises(G.GuardError) as e:
        G.classify_external_identifier_overlap(
            _ext("E3", resolution={"kind": "editorial_overlap"}), existing)
    assert e.value.code == "missing_overlap_decision"


def test_external_identifier_scope_is_not_global():
    existing = [_ext("E1")]
    diff_issuer = _ext("E2", issuer="issuer2", entity="P2")
    diff_value = _ext("E3", value="02.03.01", entity="P3")
    assert G.classify_external_identifier_overlap(diff_issuer, existing)["classification"] == "new_scope"
    assert G.classify_external_identifier_overlap(diff_value, existing)["classification"] == "new_scope"
    with pytest.raises(G.GuardError) as e:
        G.classify_external_identifier_overlap({"id": "bad"}, existing)
    assert e.value.code == "invalid_external_identifier_scope"


def test_identity_coordinator_concurrent_reciprocal_merges_serialized():
    coord = G.IdentityMutationCoordinator(["C", "D"])
    results = []
    errors = []
    barrier = threading.Barrier(2)

    def do_merge(src, tgt, decision):
        barrier.wait()
        try:
            results.append(coord.apply({
                "change_kind": "merge", "source_refs": [src], "target_refs": [tgt],
                "decision_ref": decision, "effective_at": "2026-03-01T00:00:00+00:00"}))
        except G.GuardError as e:
            errors.append(e.code)

    t1 = threading.Thread(target=do_merge, args=("C", "D", "DEC-CD"))
    t2 = threading.Thread(target=do_merge, args=("D", "C", "DEC-DC"))
    t1.start(); t2.start(); t1.join(); t2.join()
    assert len(results) == 1
    assert len(errors) == 1 and errors[0] in {"identity_cycle", "already_merged"}
    assert len(coord.lineage) == 1
    assert len(coord.history) == 1


def test_identity_coordinator_unmerge_and_split_after_concurrency():
    coord = G.IdentityMutationCoordinator(["A", "B"])
    coord.apply({"change_kind": "merge", "source_refs": ["A"], "target_refs": ["B"],
                 "decision_ref": "D1", "effective_at": "2026-03-01T00:00:00+00:00"})
    assert coord.lineage == {"A": "B"}
    coord.apply({"change_kind": "unmerge", "source_refs": ["A"], "target_refs": ["B"],
                 "decision_ref": "D2", "effective_at": "2026-03-02T00:00:00+00:00"})
    assert coord.lineage == {}
    coord.apply({"change_kind": "split", "source_refs": ["B"], "target_refs": ["B1", "B2"],
                 "decision_ref": "D3", "effective_at": "2026-03-03T00:00:00+00:00"})
    assert {"B1", "B2"} <= coord.existing_ids
