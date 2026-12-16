# -*- coding: utf-8 -*-
"""Build evidence/evidence-index.json mapping Stage 03.1 claims/checks to artifacts/logs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    items = [
        ("EV-S03-01", "Stage02 quality gate fresh pytest 334 passed / 0 failed / 0 skipped",
         ["raw-results/stage02-quality-gate-pytest-raw.txt", "raw-results/stage02-quality-gate-pytest.xml"],
         ["tests/test_stage02_regression.py"]),
        ("EV-S03-02", "Stage02 checksums 0 errors and model validation 0 issues",
         ["raw-results/stage02-checksums-verify.txt", "raw-results/stage02-model-validation-rerun.txt"],
         ["validation/validate_logical_model.py"]),
        ("EV-S03-03", "Logical model validator 0 issues (101 components/207 relationships/42 scenarios)",
         ["raw-results/logical-model-validation.json", "logical-model.json", "logical-model.schema.json"],
         ["validation/validate_logical_model.py"]),
        ("EV-S03-04", "Validator negative tests 41 passed (22 old + 19 new Stage 03.1 content checks)",
         ["raw-results/validator-negative-tests.log"],
         ["tests/test_validator_negative.py", "tests/test_stage031_validator_negative.py"]),
        ("EV-S03-05", "Full Stage03.1 pytest 167 passed (A-F + guards + contracts + Stage02 regression + validator negative)",
         ["raw-results/stage03-full-pytest-raw.txt", "raw-results/stage03-full-pytest.xml"],
         ["tests/test_temporal_semantics.py", "tests/test_fact_receipt.py", "tests/test_completeness.py",
          "tests/test_publication_lifecycle.py", "tests/test_access_revocation.py",
          "tests/test_idempotency_outbox.py", "tests/test_identity_concurrency.py",
          "tests/test_extensions.py", "tests/test_stage031_contracts.py"]),
        ("EV-S03-06", "Classified mutation testing 35/35 killed (20 old + 15 new M21-M35)",
         ["raw-results/mutation-testing/summary.json", "mutation-classification.csv", "raw-results/mutation-testing"],
         ["validation/mutation_testing.py"]),
        ("EV-S03-07", "Isolated PostgreSQL 16.12 prototype 18/18 checks (server_version=16.12; historical PG17 + failed attempts preserved)",
         ["raw-results/prototypes/pg-smoke-results.json", "raw-results/prototypes/pg-smoke-raw.log",
          "raw-results/prototypes/pg-smoke-results-stage03-pg17.json",
          "raw-results/prototypes/pg-smoke-results-attempt1-failed.json",
          "raw-results/prototypes/pg-smoke-attempt1-stage031-failed.txt"],
         ["prototypes/pg_smoke.py", "prototypes/pg_smoke_schema.sql"]),
        ("EV-S03-08", "Build/coverage summary (96 concepts/671 attrs/190 rels/101 logical/207 relationships/50/66/48/87/42)",
         ["raw-results/build-summary.json", "raw-results/build-stage03.log"],
         ["validation/build_stage03.py", "validation/build_research_scenario_mapping.py"]),
        ("EV-S03-09", "Contracts 13 JSON + registry (8 updated to 1.1.0)",
         ["contracts/README.md", "contracts/seat-aggregation.json", "contracts/publication.json",
          "contracts/access-revocation.json", "contracts/fact-acceptance.json",
          "contracts/temporal-query.json", "contracts/extension-registration.json"],
         ["validation/build_contracts.py"]),
        ("EV-S03-10", "Traceability CSV package (incl. invariant-test-coverage 50, canonical-ownership-review 101)",
         ["requirements-traceability.csv", "invariant-enforcement.csv", "invariant-test-coverage.csv",
          "canonical-ownership-review.csv", "problem-traceability.csv", "hypothesis-adoption.csv",
          "research-scenario-mapping.csv", "open-obligations.csv", "compatibility-matrix.csv",
          "stage04-scenarios.csv"],
         ["tests/test_stage031_contracts.py", "validation/build_stage031_artifacts.py"]),
        ("EV-S03-11", "Independent review response, counterexamples, defects/fixes D-01..D-23",
         ["independent-review-response.md", "counterexamples.csv", "defects-and-fixes.csv",
          "architecture-review.md", "architecture-complexity-review.md", "FINAL_REVIEW.md",
          "raw-results/counterexamples-baseline-guards.txt"],
         ["validation/validate_logical_model.py"]),
        ("EV-S03-12", "Stage 03.1 completeness contract, concurrency contract, ADR-028..033",
         ["completeness-contract.md", "concurrency-contract.md",
          "ADR/ADR-028-completeness-proof-seat-v3.md", "ADR/ADR-029-accepted-fact-receipt.md",
          "ADR/ADR-030-publication-validation-activation.md", "ADR/ADR-031-access-revocation-epoch.md",
          "ADR/ADR-032-identity-concurrency-external-id.md", "ADR/ADR-033-idempotency-outbox.md"],
         ["tests/test_completeness.py", "tests/test_access_revocation.py"]),
        ("EV-S03-13", "Stage 04 expanded program EX-01..EX-28 + warm-up/windows/repeats/S17 protocol + 42 scenarios",
         ["stage04-test-plan.md", "stage04-scenarios.csv", "open-obligations.csv"],
         ["tests/test_stage031_contracts.py"]),
    ]
    out = []
    for eid, desc, paths, refs in items:
        entries = []
        for rel in paths:
            p = STAGE / rel
            if p.is_file():
                entries.append({"path": rel, "size": p.stat().st_size, "sha256": sha256(p)})
            elif p.is_dir():
                entries.append({"path": rel + "/", "type": "directory"})
            else:
                entries.append({"path": rel, "missing": True})
        out.append({"evidence_id": eid, "description": desc, "artifacts": entries, "checks": refs})
    dest = STAGE / "evidence" / "evidence-index.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({
        "stage": "03.1",
        "generated_at": "2026-12-16",
        "note": "Evidence index references local Stage03/03.1 artifacts/logs; checksums.sha256 is the authoritative file integrity manifest.",
        "evidence": out,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote evidence index with {len(out)} entries")


if __name__ == "__main__":
    main()
