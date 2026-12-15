# -*- coding: utf-8 -*-
"""Write/verify SHA-256 checksums for public Stage 02 artifacts."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
MANIFEST = STAGE / "checksums.sha256"
SKIP_DIRS = {".pytest_cache", "__pycache__", ".venv", "node_modules"}


def files():
    for p in sorted(STAGE.rglob("*")):
        if not p.is_file():
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.name == "checksums.sha256":
            continue
        yield p


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest():
    lines = []
    for p in files():
        rel = p.relative_to(STAGE).as_posix()
        lines.append(f"{digest(p)}  {rel}")
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return len(lines)


def verify_manifest():
    errors = []
    listed = set()
    if not MANIFEST.exists():
        return [{"code": "NO_MANIFEST", "path": "checksums.sha256"}]
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        sha, rel = line.split("  ", 1)
        listed.add(rel)
        p = STAGE / rel
        if not p.exists():
            errors.append({"code": "MISSING_FILE", "path": rel})
        elif digest(p) != sha:
            errors.append({"code": "CHECKSUM_MISMATCH", "path": rel})
    for p in files():
        rel = p.relative_to(STAGE).as_posix()
        if rel not in listed:
            errors.append({"code": "UNLISTED_FILE", "path": rel})
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.write:
        n = write_manifest()
        print(f"wrote {n} checksums")
    if args.verify:
        errors = verify_manifest()
        print(f"checksum errors: {len(errors)}")
        for e in errors:
            print(" ", e["code"], e["path"])
        return 0 if not errors else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
