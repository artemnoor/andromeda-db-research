"""Regenerate evidence/checksums.sha256 for the public Stage 01 package.

Run after final artifact edits:
  python db-v2/stage-01/evidence/tools/generate_checksums.py
Paths are relative to the repository root (db-v2/...). Generated reports,
the manifest itself and test/tool scripts are excluded (see verify_artifacts.py).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

STAGE = Path(__file__).resolve().parents[2]
DBV2 = Path(__file__).resolve().parents[3]
REPO = Path(__file__).resolve().parents[4]
EVIDENCE = STAGE / "evidence"
OUT = EVIDENCE / "checksums.sha256"
EXCLUDE = {
    (EVIDENCE / "verification-report.md").resolve(),
    (EVIDENCE / "publication-preflight.md").resolve(),
    OUT.resolve(),
    Path(__file__).resolve(),
    (EVIDENCE / "tools" / "verify_artifacts.py").resolve(),
    (EVIDENCE / "tools" / "publication_preflight.py").resolve(),
    (EVIDENCE / "tools" / "test_verifier_negative.py").resolve(),
    (EVIDENCE / "tools" / "generate_checksums.py").resolve(),
}

def main() -> int:
    lines = []
    for p in sorted(DBV2.rglob("*")):
        if p.is_file() and p.resolve() not in EXCLUDE:
            rel = p.relative_to(REPO).as_posix()
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} checksums to {OUT}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
