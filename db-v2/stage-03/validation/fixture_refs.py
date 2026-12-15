# -*- coding: utf-8 -*-
"""Record read-only Stage 02 fixture references and SHA-256 for Stage 03 fixtures manifest."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
STAGE02 = STAGE03.parent / "stage-02"

def digest(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    items = []
    for rel in [
        "fixtures/admission_places.json", "fixtures/requirements.json", "fixtures/temporal.json",
        "fixtures/provenance.json", "fixtures/career.json", "fixtures/governance.json",
        "fixtures/extensibility.json", "fixtures/real_bmstu_slice.json", "fixtures/real_itmo_slice.json",
        "fixtures/real_urfu_slice.json", "fixtures/negative_instances.json",
    ]:
        p = STAGE02 / rel
        if p.exists():
            items.append({"path": f"db-v2/stage-02/{rel}", "size": p.stat().st_size, "sha256": digest(p), "source": "stage02_read_only"})
    out = {
        "stage03_synthetic_guards": [
            "AP-01b/AP-26 reference checked by tests/test_stage02_regression.py and prototypes/pg_smoke.py",
            "bitemporal D2, conflict claims, identity merge/unmerge cycle, RLS revocation, saved result digest, extension typed values, release activation, idempotency, projection freshness"
        ],
        "note": "Stage 03 does not copy raw/confidential artifacts or product data; Stage 02 fixtures are read-only references.",
        "fixtures": items,
    }
    dest = STAGE03 / "fixtures" / "stage02-fixture-references.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(items)} fixture references")

if __name__ == "__main__":
    main()
