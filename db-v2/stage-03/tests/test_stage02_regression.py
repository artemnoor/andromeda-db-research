# -*- coding: utf-8 -*-
"""Regression link to accepted Stage 02 semantic engines (read-only imports)."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
STAGE02 = STAGE03.parent / "stage-02"
VALIDATION02 = STAGE02 / "validation"
STAGE03_VALIDATION = STAGE03 / "validation"
for p in (str(VALIDATION02), str(STAGE03_VALIDATION)):
    if p not in sys.path:
        sys.path.insert(0, p)


def test_stage02_quality_gate_checksum_and_fresh_test_log():
    # Stage 03 must not alter Stage 02; quality gate rerun log is recorded separately.
    stage02_manifest = STAGE02 / "checksums.sha256"
    assert stage02_manifest.exists()
    # Verify a representative set via Stage 02 checksum tool without writing.
    sys.path.insert(0, str(VALIDATION02))
    import checksums  # type: ignore
    errors = checksums.verify_manifest()
    assert errors == [], errors
    log = STAGE03 / "raw-results" / "stage02-quality-gate-pytest-raw.txt"
    assert log.exists()
    text = log.read_text(encoding="utf-8", errors="replace")
    assert "334 passed" in text and "failed" not in text.split("passed")[-1]


def test_stage02_model_version_unchanged_and_counts():
    m = json.loads((STAGE02 / "domain-model.json").read_text(encoding="utf-8"))
    assert m["model_version"] == "2.0.1-stage02.1"
    assert m["counts"]["entities"] == 96
    assert m["counts"]["attributes"] == 671
    assert m["counts"]["relationships"] == 190
    assert m["counts"]["invariants"] == 50
    assert m["counts"]["requirements"] == 66


def test_stage02_reference_engines_api_and_seat_fixture():
    import place_aggregation as pa  # type: ignore
    import requirement_engine as re_  # type: ignore
    import temporal_identity as ti  # type: ignore
    assert callable(pa.aggregate_places)
    assert callable(re_.evaluate_rule_set)
    assert callable(ti.bitemporal_value_at)
    fixture = json.loads((STAGE02 / "fixtures" / "admission_places.json").read_text(encoding="utf-8"))
    assert len(fixture["cases"]) == 33
    # Run independent aggregator on all fixture queries and compare expected outcomes.
    checked = 0
    for case in fixture["cases"]:
        for q in case["queries"]:
            query = {k: v for k, v in q.items() if not k.startswith("expected_")}
            # aggregator takes query with query_kind/target_ids/context; fixture query may carry extra fields
            res = pa.aggregate_places(case["allocations"], query, case.get("overlaps") or [])
            assert res["status"] == q["expected_status"], (case["id"], q, res)
            if "expected_value" in q:
                assert res.get("value") == q["expected_value"], (case["id"], q, res)
            checked += 1
    assert checked >= 57


def test_stage03_seat_contract_matches_stage02_rule_version_and_fields():
    import place_aggregation as pa  # type: ignore
    contract = json.loads((STAGE03 / "contracts" / "seat-aggregation.json").read_text(encoding="utf-8"))
    assert "seat-aggregation-v2" in contract["mechanism"] or "seat-aggregation-v2" in json.dumps(contract, ensure_ascii=False)
    # Stage 02 reference aggregator version is checked in its implementation fixtures; verify
    # key contract fields match Stage 02 semantic contract text, not a divergent reimplementation.
    sc = (STAGE02 / "semantic-contract.md").read_text(encoding="utf-8")
    for term in ("query_kind", "union_completeness", "coverage_completeness", "seat-aggregation-v2"):
        assert term in sc
        assert term in json.dumps(contract, ensure_ascii=False)
    # Logical guard must reject query without query_kind (same as aggregator).
    import logical_guards as G
    with pytest.raises(G.GuardError):
        G.validate_seat_query({"target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})
    with pytest.raises(Exception):
        pa.aggregate_places([], {"target_ids": ["P1"], "context": {"campaign_ref": "C1", "as_of": "2026-06-01"}})


def test_stage03_contract_does_not_weaken_stage02_invariants():
    # 50 invariants in Stage 02 must be exactly the same ids referenced by Stage 03 enforcement.
    import csv
    with open(STAGE02 / "business-invariants.csv", encoding="utf-8-sig", newline="") as f:
        inv02 = {r["rule_id"] for r in csv.DictReader(f)}
    with open(STAGE03 / "invariant-enforcement.csv", encoding="utf-8-sig", newline="") as f:
        inv03 = {r["invariant_id"] for r in csv.DictReader(f)}
    assert inv02 == inv03 and len(inv03) == 50
    # logical-model projection coverage
    model = json.loads((STAGE03 / "logical-model.json").read_text(encoding="utf-8"))
    assert len(model["conceptual_projection"]) == 96
    assert len(model["logical_relationships"]) >= 190
