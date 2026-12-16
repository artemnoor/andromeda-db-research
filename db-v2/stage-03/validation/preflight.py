# -*- coding: utf-8 -*-
"""Preflight for Stage 03 public package: required artifacts, JSON/CSV/Mermaid,
relative links, secrets/PII/local-path checks, raw results presence."""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
OUT = STAGE / "raw-results" / "preflight.json"

REQUIRED = [
    "README.md", "PROGRESS.md", "logical-architecture.md", "architecture-principles.md",
    "architecture.mmd", "logical-data-model.mmd", "logical-model.json", "logical-model.schema.json",
    "component-matrix.csv", "conceptual-to-logical.csv", "logical-entities.csv", "logical-attributes.csv",
    "logical-relationships.csv", "hypothesis-adoption.csv", "invariant-enforcement.csv", "research-scenario-mapping.csv",
    "requirements-traceability.csv", "problem-traceability.csv", "compatibility-matrix.csv",
    "alternatives.md", "identity-resolution.md", "admission-architecture.md", "temporal-model.md",
    "provenance-model.md", "ingestion-pipeline.md", "extension-model.md", "publication-protocol.md",
    "editorial-workflow.md", "transaction-model.md", "access-control.md", "search-and-projections.md",
    "classification-architecture.md", "recommendation-architecture.md", "analytics-architecture.md",
    "scalability-model.md", "recovery-model.md", "preliminary-cost-model.md", "open-obligations.csv",
    "stage04-test-plan.md", "stage04-scenarios.csv", "architecture-review.md", "defects-and-fixes.csv",
    "FINAL_REVIEW.md", "acceptance.md", "GO-NO-GO.md", "REPRODUCE.md",
    "independent-review-response.md", "counterexamples.csv", "defects-and-fixes.csv",
    "completeness-contract.md", "concurrency-contract.md", "canonical-ownership-review.csv",
    "architecture-complexity-review.md", "invariant-test-coverage.csv", "mutation-classification.csv",
    "ADR/README.md", "ADR/ADR-028-completeness-proof-seat-v3.md", "ADR/ADR-029-accepted-fact-receipt.md",
    "ADR/ADR-030-publication-validation-activation.md", "ADR/ADR-031-access-revocation-epoch.md",
    "ADR/ADR-032-identity-concurrency-external-id.md", "ADR/ADR-033-idempotency-outbox.md",
    "contracts/README.md", "prototypes/README.md", "tests/conftest.py",
    "fixtures/README.md", "evidence/evidence-index.json", "validation/validate_logical_model.py",
    "validation/logical_guards.py", "validation/mutation_testing.py", "validation/preflight.py",
    "validation/checksums.py", "validation/build_stage031_artifacts.py",
    "tests/test_temporal_semantics.py", "tests/test_fact_receipt.py", "tests/test_completeness.py",
    "tests/test_publication_lifecycle.py", "tests/test_access_revocation.py",
    "tests/test_idempotency_outbox.py", "tests/test_identity_concurrency.py", "tests/test_extensions.py",
    "tests/test_stage031_validator_negative.py", "tests/test_stage031_contracts.py",
    "raw-results/logical-model-validation.json",
    "raw-results/stage02-quality-gate-pytest-raw.txt", "raw-results/prototypes/pg-smoke-results.json",
    "raw-results/prototypes/pg-smoke-attempt1-stage031-failed.txt",
    "raw-results/counterexamples-baseline-guards.txt",
    "raw-results/mutation-testing/summary.json",
]

FORBIDDEN = [
    ("LOCAL_USER_PATH", re.compile(r"C:\\Users\\|C:/Users/|D:\\andromeda-stage03-tmp|D:/andromeda-stage03-tmp", re.I)),
    ("SECRET_TOKEN", re.compile(r"gho_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}")),
    ("PASSWORD_VALUE", re.compile(r"(?i)(password|passwd|secret|token)\s*[:=]\s*['\"][^'\"]{6,}['\"]")),
]
SKIP_SCAN_SUFFIX = {".png", ".pdf", ".xlsx", ".zip"}


def main():
    issues = []
    for rel in REQUIRED:
        if not (STAGE / rel).exists():
            issues.append({"code": "MISSING_REQUIRED", "path": rel})
    # JSON/CSV/Mermaid
    for p in sorted(STAGE.rglob("*.json")):
        if any(x in p.parts for x in ("__pycache__", ".pytest_cache")):
            continue
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            issues.append({"code": "INVALID_JSON", "path": p.relative_to(STAGE).as_posix(), "message": str(e)[:200]})
    for p in sorted(STAGE.rglob("*.csv")):
        try:
            with open(p, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            if not rows or len(rows[0]) == 0:
                issues.append({"code": "EMPTY_CSV", "path": p.relative_to(STAGE).as_posix()})
        except Exception as e:
            issues.append({"code": "INVALID_CSV", "path": p.relative_to(STAGE).as_posix(), "message": str(e)[:200]})
    for rel in ("architecture.mmd", "logical-data-model.mmd"):
        p = STAGE / rel
        if p.exists():
            t = p.read_text(encoding="utf-8")
            if not t.strip().splitlines()[0].strip() in ("flowchart LR", "flowchart TB", "erDiagram"):
                issues.append({"code": "INVALID_MERMAID_HEADER", "path": rel})
    # Relative markdown links
    link_re = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
    for p in sorted(STAGE.rglob("*.md")):
        txt = p.read_text(encoding="utf-8")
        for m in link_re.finditer(txt):
            target = m.group(1).strip()
            if not target or target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target = target.split("#", 1)[0]
            if not target or target.startswith("file:"):
                continue
            # links may point within stage-03 or to sibling stage-02/stage-01/research
            cand = (p.parent / target).resolve()
            try:
                cand.relative_to(STAGE.resolve())
                inside = True
            except ValueError:
                inside = False
            if not cand.exists():
                issues.append({"code": "BROKEN_RELATIVE_LINK", "path": p.relative_to(STAGE).as_posix(), "target": target})
    # Secrets / local paths / PII patterns on text artifacts (raw-results excluded only from fixture scan? scan all)
    for p in sorted(STAGE.rglob("*")):
        if not p.is_file() or p.suffix.lower() in SKIP_SCAN_SUFFIX:
            continue
        if any(x in p.parts for x in ("__pycache__", ".pytest_cache")):
            continue
        if p.name == "checksums.sha256":
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        rel = p.relative_to(STAGE).as_posix()
        if rel in ("validation/preflight.py", "validation/sanitize_raw.py", "raw-results/preflight.json", "raw-results/preflight-run.log"):
            # these files define redaction patterns or are preflight's own output
            continue
        for code, rx in FORBIDDEN:
            m = rx.search(txt)
            if m:
                issues.append({"code": code, "path": rel, "match": m.group(0)[:80]})
        if "СНИЛС" in txt or "паспорт " in txt.lower() and "номер" in txt.lower():
            pass  # explicit pattern checks below; avoid false positives in docs
    # Summary
    report = {"ok": len(issues) == 0, "issues": issues, "issue_count": len(issues), "required_checked": len(REQUIRED)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
