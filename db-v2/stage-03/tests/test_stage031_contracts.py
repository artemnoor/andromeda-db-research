# -*- coding: utf-8 -*-
"""Cross-artifact consistency tests for Stage 03.1 model/contracts/docs/tests."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

STAGE03 = Path(__file__).resolve().parent.parent
STAGE02 = STAGE03.parent / "stage-02"
VALID02 = STAGE02 / "validation"
if str(VALID02) not in sys.path:
    sys.path.insert(0, str(VALID02))

import logical_guards as G


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def load_csv(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_model_counts_and_new_components_consistent():
    model = load_json(STAGE03 / "logical-model.json")
    assert model["logical_model_version"] == "1.1.0-stage03.1"
    assert model["counts"]["modules"] == 16
    assert model["counts"]["logical_components"] == 101
    assert model["counts"]["logical_relationships"] == 207
    assert model["counts"]["conceptual_entities"] == 96
    assert model["counts"]["conceptual_attributes"] == 671
    comps = {c["logical_id"]: c for c in model["components"]}
    assert "prv.completeness_proof" in comps and "pub.release_validation" in comps
    assert set(comps["pub.release"]["lifecycle"]["states"]) == {"draft", "validated", "archived", "retracted"}
    assert "active" not in comps["pub.release"]["lifecycle"]["states"]
    # every mechanism field used by contract/guard exists as logical attribute
    attrs = {cid: {a["name"] for a in c["logical_attributes"]} for cid, c in comps.items()}
    assert {"canonical_target_ref", "canonical_version_ref", "value_digest", "value_type",
            "schema_version", "canonicalization_version"} <= attrs["prv.accepted_fact"]
    assert {"proof_status", "scope", "source_ref", "document_edition_ref", "corpus_ref",
            "corpus_checksum", "method", "method_version", "exclusions", "review_ref",
            "reviewed_at", "decision_ref", "confirmed_at", "invalidation_policy"} <= attrs["prv.completeness_proof"]
    assert {"release_ref", "manifest_digest", "validation_status", "checks", "errors", "validated_at",
            "actor_ref", "decision_ref"} <= attrs["pub.release_validation"]
    assert {"validation_ref", "manifest_digest", "channel", "scope"} <= attrs["pub.release_activation"]
    assert {"owner_scope", "cardinality", "unit", "unit_policy", "core_conflict"} <= attrs["ext.extension_definition"]
    assert {"actor_ref", "role_ref", "organization_scope", "module_scope", "object_scope",
            "operation_scope", "release_scope", "data_status_scope", "valid_period",
            "authorization_version"} <= attrs["gov.permission_grant"]


def test_contracts_versions_and_core_text_consistent():
    cdir = STAGE03 / "contracts"
    assert len(list(cdir.glob("*.json"))) == 13
    expected_versions = {"fact-acceptance": "1.1.0", "seat-aggregation": "1.1.0", "publication": "1.1.0",
                         "temporal-query": "1.1.0", "access-revocation": "1.1.0",
                         "extension-registration": "1.1.0", "identity-resolution": "1.1.0",
                         "ingestion": "1.1.0"}
    for cid, ver in expected_versions.items():
        c = load_json(cdir / f"{cid}.json")
        assert c["contract_id"] == cid and c["version"] == ver
        for fld in ("mechanism", "inputs", "outputs", "preconditions", "postconditions",
                    "invariants", "allowed_errors", "idempotency", "concurrency",
                    "provenance_evidence", "required_tests", "references", "notes"):
            assert c.get(fld), (cid, fld)
    seat = load_json(cdir / "seat-aggregation.json")
    text = json.dumps(seat, ensure_ascii=False)
    assert "seat-aggregation-v3" in text and "seat-aggregation-v2" in text and "completeness_proof" in text
    fact = load_json(cdir / "fact-acceptance.json")
    ftxt = json.dumps(fact, ensure_ascii=False)
    assert "canonical_version_ref" in ftxt and "NO stored accepted_value" in ftxt
    pub = json.dumps(load_json(cdir / "publication.json"), ensure_ascii=False)
    assert "release_validation" in pub and "active derived only from activation" in pub
    acc = json.dumps(load_json(cdir / "access-revocation.json"), ensure_ascii=False)
    assert "Fail-closed" in acc and "emit-gate" in acc and "residual" in acc.lower()
    temporal = json.dumps(load_json(cdir / "temporal-query.json"), ensure_ascii=False)
    assert "Stage 02" in temporal and "unknown" in temporal.lower()


def test_guard_matches_stage02_temporal_reference_edges():
    import temporal_identity as ti
    cases = [
        ([{"id": "v1", "value": 500000, "valid_from": "2026-01-01", "valid_to": "2027-01-01",
           "recorded_at": "2026-05-01T00:00:00+00:00", "status": "accepted"}], "2026-03-01", "2026-06-01T00:00:00+00:00"),
        ([{"id": "u", "value": 1, "valid_from": None, "valid_to": "2027-01-01",
           "recorded_at": "2026-05-01T00:00:00+00:00", "status": "accepted"}], "2026-03-01", "2026-06-01T00:00:00+00:00"),
        ([{"id": "o", "value": 7, "valid_from": None, "valid_to": "2027-01-01", "open_start": True,
           "recorded_at": "2026-05-01T00:00:00+00:00", "status": "accepted"}], "2020-01-01", "2026-06-01T00:00:00+00:00"),
        ([{"id": "e", "value": 1, "valid_from": "2026-01-01", "valid_to": "2026-01-01",
           "recorded_at": "2026-05-01T00:00:00+00:00", "status": "accepted"}], "2026-01-01", "2026-06-01T00:00:00+00:00"),
    ]
    for versions, valid_at, known_at in cases:
        ref = ti.bitemporal_value_at(versions, valid_at, known_at)
        got = G.bitemporal_value_at(versions, valid_at, known_at)
        assert got["status"] == ref["status"], (got, ref)
        assert got["value"] == ref["value"], (got, ref)
        if ref["status"] == "unknown":
            assert got["reason"] == ref["reason"], (got, ref)


def test_review_artifacts_complete_and_classified():
    own = load_csv(STAGE03 / "canonical-ownership-review.csv")
    model = load_json(STAGE03 / "logical-model.json")
    assert len(own) == len(model["components"]) == 101
    assert all(r["review_status"] == "REVIEWED_OK" for r in own)
    inv = load_csv(STAGE03 / "invariant-test-coverage.csv")
    assert len(inv) == 50
    assert sum(r["classification"] == "executable_reference" for r in inv) == 32
    assert sum(r["classification"] == "conceptual_or_partial" for r in inv) == 18
    mut = load_csv(STAGE03 / "mutation-classification.csv")
    assert len(mut) == 35
    assert all(r["status"] == "KILLED" and r["killed"] == "true" for r in mut)
    assert {r["classification"] for r in mut} == {
        "SEMANTIC_MUTATION", "INTEGRITY_MUTATION", "SECURITY_MUTATION",
        "TRANSACTION_MUTATION", "ERROR_CONTRACT_MUTATION"}
    assert all(r["observable_check"] for r in mut)
    ce = load_csv(STAGE03 / "counterexamples.csv")
    assert {"A", "B", "C", "D", "E", "F"} <= {r["defect_id"] for r in ce}
    defects = {r["defect_id"] for r in load_csv(STAGE03 / "defects-and-fixes.csv")}
    assert {f"D-{i:02d}" for i in range(16, 24)} <= defects


def test_docs_synced_to_model_counts_and_new_contracts():
    for fname in ("independent-review-response.md", "completeness-contract.md",
                  "concurrency-contract.md", "architecture-complexity-review.md"):
        p = STAGE03 / fname
        assert p.exists() and p.stat().st_size > 1000
    comp = (STAGE03 / "architecture-complexity-review.md").read_text(encoding="utf-8")
    assert "101" in comp and "207" in comp and "16" in comp
    for fname in ("temporal-model.md", "provenance-model.md", "publication-protocol.md",
                  "access-control.md", "extension-model.md", "identity-resolution.md",
                  "transaction-model.md", "admission-architecture.md"):
        p = STAGE03 / fname
        assert p.exists()
    response = (STAGE03 / "independent-review-response.md").read_text(encoding="utf-8")
    for tag in ("Defect A", "Defect B", "Defect C", "Defect D", "Defect E", "Defect F"):
        assert tag in response
    # Stage04 scenarios expanded
    scen = load_csv(STAGE03 / "stage04-scenarios.csv")
    assert len(scen) >= 42
    assert any(r["scenario_id"] == "SC-40" for r in scen)
    tree = (STAGE03 / "stage04-test-plan.md").read_text(encoding="utf-8")
    for term in ("EX-19", "warm-up", "S17", "completeness proof", "emit gate", "outbox"):
        assert term.lower() in tree.lower(), term
