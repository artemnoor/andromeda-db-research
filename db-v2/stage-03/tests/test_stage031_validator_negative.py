# -*- coding: utf-8 -*-
"""Stage 03.1 negative tests for new semantic/content checks of the validator."""
from __future__ import annotations

import csv
import json

import pytest

import validate_logical_model as V
from test_validator_negative import copy_stage03, load_model, save_model, comp, codes, STAGE02, REPO


def validate_damaged(d):
    return V.validate(d, STAGE02, REPO, check_contracts=True)


def test_validator_new_checks_pass_original():
    r = V.validate(REPO / "db-v2" / "stage-03", STAGE02, REPO)
    assert r["ok"], r["issues"][:5]


def test_receipt_missing_canonical_attr(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "prv.accepted_fact")
    c["logical_attributes"] = [a for a in c["logical_attributes"] if a["name"] != "canonical_version_ref"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "FACT_RECEIPT_ACCEPTED_VALUE_STORED" in codes(r)


def test_receipt_accepted_value_marked_stored(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "prv.accepted_fact")
    for a in c["logical_attributes"]:
        if a["name"] == "accepted_value":
            a["notes"] = "stored column accepted value"
    save_model(d, m)
    r = validate_damaged(d)
    assert "FACT_RECEIPT_ACCEPTED_VALUE_STORED" in codes(r)


def test_seat_aggregate_missing_proof_attr(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "adm.seat_aggregate")
    c["logical_attributes"] = [a for a in c["logical_attributes"] if a["name"] != "completeness_proof_ref"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "SEAT_V3_CONTRACT_MISMATCH" in codes(r)


def test_completeness_proof_missing_status(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "prv.completeness_proof")
    c["lifecycle"]["states"] = [s for s in c["lifecycle"]["states"] if s != "contradictory"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "COMPLETENESS_PROOF_INCOMPLETE" in codes(r)


def test_release_active_status_forbidden(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "pub.release")
    c["lifecycle"]["states"].append("active")
    save_model(d, m)
    r = validate_damaged(d)
    assert "RELEASE_ACTIVE_STATUS_FORBIDDEN" in codes(r)


def test_missing_release_validation_component(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    m["components"] = [c for c in m["components"] if c["logical_id"] != "pub.release_validation"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "PUBLICATION_SPLIT_INCOMPLETE" in codes(r)


def test_activation_missing_validation_ref_attr(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "pub.release_activation")
    c["logical_attributes"] = [a for a in c["logical_attributes"] if a["name"] != "validation_ref"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "PUBLICATION_SPLIT_INCOMPLETE" in codes(r)


def test_grant_missing_scope_attr(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "gov.permission_grant")
    c["logical_attributes"] = [a for a in c["logical_attributes"] if a["name"] != "data_status_scope"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "ACCESS_SCOPE_INCOMPLETE" in codes(r)


def test_extension_missing_cardinality_attr(tmp_path):
    d = copy_stage03(tmp_path); m = load_model(d)
    c = comp(m, "ext.extension_definition")
    c["logical_attributes"] = [a for a in c["logical_attributes"] if a["name"] != "cardinality"]
    save_model(d, m)
    r = validate_damaged(d)
    assert "EXTENSION_CONSTRAINT_INCOMPLETE" in codes(r)


def test_contract_fact_receipt_mismatch(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "contracts" / "fact-acceptance.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    c["mechanism"] = "stores accepted_value independently"
    c["outputs"] = ["accepted_value in receipt"]
    c["postconditions"] = ["accepted_value copied"]
    p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    r = validate_damaged(d)
    assert "CONTRACT_RECEIPT_MISMATCH" in codes(r)


def test_contract_seat_v2_only_mismatch(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "contracts" / "seat-aggregation.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    c.update({
        "mechanism": "seat-aggregation-v2 only",
        "inputs": ["query_kind"],
        "outputs": ["value"],
        "preconditions": ["query_kind"],
        "postconditions": ["exact"],
        "invariants": ["INV-ADM-001"],
        "allowed_errors": ["conflict"],
        "idempotency": {"key": "k"},
        "concurrency": {"isolation": "read"},
        "provenance_evidence": ["input"],
        "required_tests": ["v2 regression"],
        "references": ["seat-aggregation-v2"],
        "notes": "legacy v2 only",
    })
    p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    r = validate_damaged(d)
    assert "CONTRACT_V3_MISMATCH" in codes(r)


def test_contract_publication_mismatch(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "contracts" / "publication.json"
    c = json.loads(p.read_text(encoding="utf-8"))
    c["mechanism"] = "single mutable release row"
    c["outputs"] = ["release"]
    c["postconditions"] = ["active"]
    p.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    r = validate_damaged(d)
    assert "CONTRACT_PUBLICATION_MISMATCH" in codes(r)


def test_ownership_review_missing_row(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "canonical-ownership-review.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = rows[1:]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = validate_damaged(d)
    assert "OWNERSHIP_REVIEW_INCOMPLETE" in codes(r)


def test_invariant_test_coverage_missing_row(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "invariant-test-coverage.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = rows[1:]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = validate_damaged(d)
    assert "INVARIANT_TEST_COVERAGE_INCOMPLETE" in codes(r)


def test_mutation_classification_missing_new_mutant_or_check(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "mutation-classification.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = [r for r in rows if r["mutant_id"] != "M35"]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = validate_damaged(d)
    assert "MUTATION_CLASSIFICATION_INCOMPLETE" in codes(r)
    d2 = copy_stage03(tmp_path / "b")
    p2 = d2 / "mutation-classification.csv"
    with open(p2, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows[0]["observable_check"] = ""
    with open(p2, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r2 = validate_damaged(d2)
    assert "MUTATION_CLASSIFICATION_INCOMPLETE" in codes(r2)


def test_counterexamples_missing_defect(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "counterexamples.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = [r for r in rows if r["defect_id"] != "F"]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = validate_damaged(d)
    assert "COUNTEREXAMPLES_INCOMPLETE" in codes(r)


def test_defects_missing_new_fix(tmp_path):
    d = copy_stage03(tmp_path)
    p = d / "defects-and-fixes.csv"
    with open(p, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    rows = [r for r in rows if r["defect_id"] != "D-16"]
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    r = validate_damaged(d)
    assert "DEFECTS_RESPONSE_INCOMPLETE" in codes(r)


def test_missing_review_artifact_or_keyword(tmp_path):
    d = copy_stage03(tmp_path)
    (d / "concurrency-contract.md").unlink()
    r = validate_damaged(d)
    assert "REVIEW_ARTIFACTS_INCOMPLETE" in codes(r)
    d2 = copy_stage03(tmp_path / "b")
    p = d2 / "completeness-contract.md"
    p.write_text("# Completeness\nOnly complete.\n", encoding="utf-8")
    r2 = validate_damaged(d2)
    assert "REVIEW_ARTIFACTS_INCOMPLETE" in codes(r2)
