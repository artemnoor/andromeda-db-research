# -*- coding: utf-8 -*-
import ast
import csv
import json
import re
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
REQUIRED = ["README.md", "PROGRESS.md", "domain-scope.md", "domain-boundaries.md", "glossary.md", "domain-model.md", "entities.csv", "attributes.csv", "relationships.csv", "business-invariants.csv", "lifecycle-model.md", "identity-model.md", "temporal-semantics.md", "admission-model.md", "curriculum-model.md", "provenance-semantics.md", "uncertainty-model.md", "extensibility-model.md", "semantic-contract.md", "entity-justification.csv", "invariant-coverage.csv", "test-coverage.csv", "counterexamples.csv", "independent-review-response.md", "model-complexity-review.md", "t45-limited-validation.md", "conceptual-erd.mmd", "domain-model.json", "domain-model.schema.json", "as-is-to-to-be.csv", "problem-traceability.csv", "requirements-traceability.csv", "research-scenario-mapping.csv", "alternatives.md", "university-validation.md", "evidence-register.csv", "defects-and-fixes.csv", "FINAL_REVIEW.md", "acceptance.md", "GO-NO-GO.md", "REPRODUCE.md"]


def test_required_artifacts_exist():
    missing = [x for x in REQUIRED if not (STAGE / x).exists()]
    assert not missing, missing
    empty = [x for x in REQUIRED if (STAGE / x).is_file() and (STAGE / x).stat().st_size == 0]
    assert not empty, empty


def test_csv_headers_and_no_empty_ids():
    for name in ["entities.csv", "attributes.csv", "relationships.csv", "business-invariants.csv", "requirements-traceability.csv", "problem-traceability.csv", "as-is-to-to-be.csv", "evidence-register.csv", "research-scenario-mapping.csv", "research-hypotheses-mapping.csv"]:
        with open(STAGE / name, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        assert rows, name
        first = rows[0]
        id_col = next((c for c in first if c.endswith("_id")), "id" if "id" in first else None)
        assert id_col, (name, list(first))
        assert all(r[id_col].strip() for r in rows), (name, id_col)


def test_test_references_exist():
    funcs = {}
    for p in (STAGE / "tests").glob("test_*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        funcs[p.name] = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    with open(STAGE / "requirements-traceability.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    missing = []
    for row in rows:
        for ref in row["tests"].split(";"):
            ref = ref.strip()
            if not ref:
                continue
            if "::" in ref:
                fn, test = ref.split("::", 1)
                if fn not in funcs or test not in funcs[fn]:
                    missing.append(ref)
            elif ref not in funcs:
                missing.append(ref)
    assert not missing, missing


def test_evidence_digests_are_empty_or_sha256():
    with open(STAGE / "evidence-register.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 31
    assert len({r["id"] for r in rows}) == 31
    for r in rows:
        assert r["sha256"] == "" or re.fullmatch(r"[0-9a-f]{64}", r["sha256"]), (r["id"], r["sha256"])


def test_mermaid_is_strict_enough():
    lines = (STAGE / "conceptual-erd.mmd").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "erDiagram"
    for line in lines[1:]:
        if line.strip():
            assert line.startswith("  "), line
    assert any("||--o{" in x for x in lines)
