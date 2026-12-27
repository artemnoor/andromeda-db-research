"""Verify the reviewed BMSTU inputs under both common Git checkout modes.

Uses a clean checkout's index and new private folders. Converts only a
separate test copy to reproduce the earlier Windows receipt.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from andromeda_api.application.compat_import import project
from andromeda_api.application.importer import mapping
from andromeda_db2.compat import canonical

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = "backend/data/bmstu-2026"
WINDOWS = {
    "README.md",
    "admission_plan_source_comparison.json",
    "manual_review.csv",
    "report.md",
    "user_confirmed_study_plan_links.json",
    "validation_report.json",
}
EXPECTED = {
    "table_rows": 88366,
    "table_sha256": "66ca9dd79b97f62c888445ed8ef2a7f8b2791d1f3753a51cf4049b3964ae69ec",
    "dto_rows": 17936,
    "dto_sha256": "ebc7570133ec00da4f559c562dc185d517c91d5cc8e808419c4f26f719bde0ad",
    "bundle_sha256": "09ad35d134f4dd109e38605dc6e7fed3808c31bdb30d28a316d67aea69fc0a41",
}


def snapshot(folder):
    mapped = mapping.project_bundle(folder)
    records = project(mapped)
    aggregate = hashlib.sha256()
    per_table = {}
    for table in sorted(mapped.table_rows):
        aggregate.update(table.encode())
        unit = hashlib.sha256()
        for row in mapped.table_rows[table]:
            data = json.dumps(
                row, default=str, sort_keys=True, ensure_ascii=False
            ).encode()
            aggregate.update(data)
            unit.update(data)
        per_table[table] = unit.hexdigest()
    stats = {
        "table_rows": sum(map(len, mapped.table_rows.values())),
        "table_sha256": aggregate.hexdigest(),
        "dto_rows": len(records),
        "dto_sha256": hashlib.sha256(canonical(records).encode()).hexdigest(),
        "bundle_sha256": mapped.input_digest,
    }
    return stats, per_table, mapped.raw_file_hashes


def inspect(product, root):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(product), *args])

    keys = git("ls-files", "-z", "--", BUNDLE).decode().rstrip("\0").split("\0")
    assert len(keys) == len(set(keys)) == 35
    assert {f"{BUNDLE}/{f}" for f in WINDOWS} <= set(keys)
    assert all(
        rel.startswith(BUNDLE + "/") and ".." not in Path(rel).parts for rel in keys
    )
    versions = {}
    for style in ("false", "true"):
        folder = root / style
        folder.mkdir()
        git(
            "-c",
            "core.autocrlf=" + style,
            "checkout-index",
            "--prefix=" + folder.as_posix() + "/",
            "--",
            *keys,
        )
        for rel in keys:
            blob = (folder / rel).read_bytes()
            assert b"\r" not in blob and blob == git("show", ":" + rel)
        versions[style] = snapshot(folder / BUNDLE)
    assert versions["true"] == versions["false"]
    current, tables, files = versions["false"]
    assert current == EXPECTED

    changed = shutil.copytree(root / "false" / BUNDLE, root / "legacy" / "bmstu-2026")
    for key in WINDOWS:
        sample = changed / key
        sample.write_bytes(sample.read_bytes().replace(b"\n", b"\r\n"))
    earlier, prior_tables, prior_files = snapshot(changed)
    assert earlier == json.loads((ROOT / "api/mapper.json").read_bytes())["data"]
    assert current["dto_sha256"] == earlier["dto_sha256"]
    assert tables.keys() == prior_tables.keys() and files.keys() == prior_files.keys()
    diff = sorted(k for k in files if files[k] != prior_files[k])
    assert diff and set(diff) <= WINDOWS
    return {
        "status": "PASS",
        "scope": "Git index, separate directories, public bundle, no database",
        "files": len(keys),
        "autocrlf": sorted(versions),
        "both": current,
        "earlier": earlier,
        "changed_in_control": sorted(WINDOWS),
        "changed_in_manifest": diff,
        "changed_tables": sorted(k for k in tables if tables[k] != prior_tables[k]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(prefix="bmstu-eol-") as directory:
        print(
            json.dumps(
                inspect(args.product.resolve(strict=True), Path(directory)), indent=2
            )
        )
