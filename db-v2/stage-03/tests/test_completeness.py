# -*- coding: utf-8 -*-
"""Defect C: formal completeness proof and seat-aggregation-v3 (>=14 cases)."""
from __future__ import annotations

import pytest
import logical_guards as G
from stage031_helpers import make_exact_v3, make_proof, sha

NOW = "2026-06-02T00:00:00+00:00"


def test_c01_complete_proof_enables_v3_exact():
    proof = make_proof()
    checked = G.validate_completeness_proof(proof, now=NOW)
    assert checked["proof_status"] == "complete"
    result = make_exact_v3(proof)
    G.validate_seat_aggregate_result(result, now=NOW)
    assert G.completeness_proof_allows_exact(proof, now=NOW)


def test_c02_v3_exact_without_proof_ref_rejected():
    result = make_exact_v3()
    result.pop("completeness_proof_ref")
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "exact_without_completeness_proof"


def test_c03_proof_ref_mismatch_rejected():
    proof = make_proof()
    result = make_exact_v3(proof, completeness_proof_ref="OTHER")
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_ref_mismatch"


def test_c04_missing_proof_object_rejected():
    result = make_exact_v3()
    result.pop("completeness_proof")
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_missing"


def test_c05_proof_digest_mismatch_rejected():
    proof = make_proof()
    result = make_exact_v3(proof, completeness_proof_digest=sha("wrong-digest"))
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_digest_mismatch"


def test_c06_corpus_checksum_mismatch_rejected():
    proof = make_proof()
    result = make_exact_v3(proof, corpus_checksum=sha("other-corpus"))
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_checksum_mismatch"


def test_c07_scope_campaign_mismatch_rejected():
    proof = make_proof()
    result = make_exact_v3(proof)
    result["context"]["campaign_ref"] = "C2"
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_scope_mismatch"


def test_c08_scope_targets_mismatch_rejected():
    proof = make_proof()
    result = make_exact_v3(proof, query_targets=["P1", "P2"])
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_scope_mismatch"


@pytest.mark.parametrize("status", ["partial", "unknown", "contradictory", "expired", "superseded", "not_applicable"])
def test_c09_non_complete_proof_statuses_block_exact(status):
    proof = make_proof(proof_status=status)
    result = make_exact_v3(proof)
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "exact_without_complete_proof"


def test_c10_expired_proof_valid_until_blocks_exact():
    proof = make_proof(valid_until="2026-06-01T12:00:00+00:00")
    result = make_exact_v3(proof)
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_expired"
    assert not G.completeness_proof_allows_exact(proof, now=NOW)


def test_c11_invalidated_at_blocks_exact_and_allows_exact_false():
    proof = make_proof()
    # validate_completeness allows field structurally; evaluation must treat it expired
    proof["invalidated_at"] = "2026-06-01T00:00:00+00:00"
    result = make_exact_v3(proof)
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(result, now=NOW)
    assert e.value.code == "completeness_proof_expired"
    assert not G.completeness_proof_allows_exact(proof, now=NOW)


def test_c12_required_fields_and_explicit_exclusions():
    base = make_proof()
    for fld, code in [
        ("source_ref", "missing_proof_source_ref"),
        ("document_edition_ref", "missing_proof_document_edition_ref"),
        ("corpus_ref", "missing_proof_corpus_ref"),
        ("method", "missing_proof_method"),
        ("method_version", "missing_proof_method_version"),
        ("review_ref", "missing_proof_review_ref"),
        ("decision_ref", "missing_proof_decision_ref"),
        ("invalidation_policy", "missing_proof_invalidation_policy"),
    ]:
        bad = dict(base)
        bad.pop(fld)
        with pytest.raises(G.GuardError) as e:
            G.validate_completeness_proof(bad)
        assert e.value.code == code, (fld, e.value.code)
    bad_scope = dict(base, scope={})
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(bad_scope)
    assert e.value.code == "missing_proof_scope"
    bad_checksum = dict(base, corpus_checksum="short")
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(bad_checksum)
    assert e.value.code == "missing_proof_corpus_checksum"
    bad_excl = dict(base, exclusions=[{"item_ref": "X"}])
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(bad_excl)
    assert e.value.code == "invalid_proof_exclusion"
    bad_excl2 = dict(base, exclusions=[{"item_ref": "X", "reason": "r", "decision_ref": "d", "accepted": False}])
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(bad_excl2)
    assert e.value.code == "invalid_proof_exclusion"
    # valid exclusion with decision is accepted
    ex = dict(base, exclusions=[{"item_ref": "X", "reason": "duplicate", "decision_ref": "DEC-X"}])
    G.validate_completeness_proof(ex, now=NOW)


def test_c13_status_specific_requirements():
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="partial", missing_targets=[]))
    assert e.value.code == "missing_proof_missing_targets"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="unknown", reason=None))
    assert e.value.code == "missing_proof_reason"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="not_applicable", reason=None))
    assert e.value.code == "missing_proof_reason"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="contradictory", contradiction_refs=[]))
    assert e.value.code == "missing_proof_contradictions"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="superseded", superseded_by_ref=None))
    assert e.value.code == "missing_proof_superseded_by"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(dict(make_proof(proof_status="expired"), valid_until=None, invalidated_at=None))
    assert e.value.code == "missing_proof_expiry"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="complete", missing_targets=["P2"]))
    assert e.value.code == "proof_status_conflict"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(proof_status="complete", superseded_by_ref="P2"))
    assert e.value.code == "proof_status_conflict"


def test_c14_time_order_review_confirmation_and_validity():
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(reviewed_at="2026-06-02T00:00:00+00:00",
                                                confirmed_at="2026-06-01T00:00:00+00:00"))
    assert e.value.code == "proof_time_order"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(), now="2026-05-01T00:00:00+00:00")
    assert e.value.code == "proof_not_yet_confirmed"
    with pytest.raises(G.GuardError) as e:
        G.validate_completeness_proof(make_proof(confirmed_at="2026-06-02T00:00:00+00:00",
                                                valid_until="2026-06-01T00:00:00+00:00"))
    assert e.value.code == "invalid_proof_validity"


def test_c15_proof_digest_deterministic_and_scope_match_success():
    p1 = make_proof()
    p2 = make_proof()
    assert G.completeness_proof_digest(p1) == G.completeness_proof_digest(p2)
    p3 = make_proof(corpus_ref="CORPUS-OTHER")
    assert G.completeness_proof_digest(p1) != G.completeness_proof_digest(p3)
    checked = G.validate_completeness_proof(p1, now=NOW, expected_scope={
        "campaign_ref": "C1", "target_refs": ["P1"], "as_of": "2026-06-01"})
    assert checked["scope"]["target_refs"] == ["P1"]


def test_c16_v2_legacy_preserved_without_proof():
    legacy = {"query_kind": "sum_dedicated_allocations", "aggregation_status": "exact", "value": 60,
              "completeness": "complete", "union_completeness": "complete",
              "coverage_completeness": "complete", "missing_targets": [],
              "rule_version": "seat-aggregation-v2",
              "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}}
    G.validate_seat_aggregate_result(legacy)
    # v3 requires proof even if otherwise complete
    v3 = dict(legacy, rule_version="seat-aggregation-v3")
    with pytest.raises(G.GuardError) as e:
        G.validate_seat_aggregate_result(v3, now=NOW)
    assert e.value.code == "exact_without_completeness_proof"
