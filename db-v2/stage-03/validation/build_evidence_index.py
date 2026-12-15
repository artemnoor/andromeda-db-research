# -*- coding: utf-8 -*-
"""Build evidence/evidence-index.json mapping Stage 03 claims/checks to artifacts/logs."""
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
        ("EV-S03-01", "Stage02 quality gate fresh pytest 334 passed", ["raw-results/stage02-quality-gate-pytest-raw.txt", "raw-results/stage02-quality-gate-pytest.xml"], ["tests/test_stage02_regression.py"]),
        ("EV-S03-02", "Stage02 checksums 0 errors and model validation 0 issues", ["raw-results/stage02-checksums-verify.txt", "raw-results/stage02-model-validation-rerun.txt"], ["validation/validate_logical_model.py"]),
        ("EV-S03-03", "Logical model validator 0 issues", ["raw-results/logical-model-validation.json", "logical-model.json", "logical-model.schema.json"], ["validation/validate_logical_model.py"]),
        ("EV-S03-04", "Validator negative tests 22 passed", ["raw-results/validator-negative-tests.log"], ["tests/test_validator_negative.py"]),
        ("EV-S03-05", "Guard + Stage02 regression tests passed", ["raw-results/stage03-full-pytest-raw.txt", "raw-results/stage03-full-pytest.xml"], ["tests/test_logical_guards.py", "tests/test_stage02_regression.py"]),
        ("EV-S03-06", "Guard mutation testing 20/20 killed", ["raw-results/mutation-testing/summary.json", "raw-results/mutation-testing"], ["validation/mutation_testing.py"]),
        ("EV-S03-07", "Isolated PostgreSQL prototype 13/13 checks passed (attempt1 failed preserved)", ["raw-results/prototypes/pg-smoke-results.json", "raw-results/prototypes/pg-smoke-results-attempt1-failed.json", "raw-results/prototypes/pg-smoke-raw.log"], ["prototypes/pg_smoke.py", "prototypes/pg_smoke_schema.sql"]),
        ("EV-S03-08", "Build/coverage summary (96 concepts/671 attrs/190 rels/204 logical/50/66/48/87/30)", ["raw-results/build-summary.json", "raw-results/build-stage03.log"], ["validation/build_stage03.py", "validation/build_research_scenario_mapping.py"]),
        ("EV-S03-09", "Contracts 13 JSON + registry", ["contracts/README.md", "contracts/seat-aggregation.json", "contracts/publication.json", "contracts/access-revocation.json"], ["validation/build_contracts.py"]),
        ("EV-S03-10", "Traceability CSV package", ["requirements-traceability.csv", "invariant-enforcement.csv", "problem-traceability.csv", "hypothesis-adoption.csv", "research-scenario-mapping.csv", "open-obligations.csv", "compatibility-matrix.csv", "stage04-scenarios.csv"], ["tests/test_validator_negative.py"]),
        ("EV-S03-11", "Independent architecture review and defects/fixes", ["architecture-review.md", "defects-and-fixes.csv", "FINAL_REVIEW.md"], ["validation/validate_logical_model.py"]),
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
        "stage": "03",
        "generated_at": "2026-12-15",
        "note": "Evidence index references local Stage03 artifacts/logs; checksums.sha256 is the authoritative file integrity manifest.",
        "evidence": out,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote evidence index with {len(out)} entries")

if __name__ == "__main__":
    main()
