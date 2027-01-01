"""Compare verified 05.3.2 and RC in-memory mappings. Run from Product/backend."""
from __future__ import annotations

import argparse
import gc
import hashlib
import importlib.util
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from andromeda_api.application.compat_import import project
from andromeda_api.application.importer import mapping
from andromeda_db2.compat import canonical

BASE = "a7c11392fc5bf749ede102a0c50358064ba52855"
SOURCE = "backend/services/api/src/andromeda_api/application/importer/mapping.py"
PIN = "8fb542a3e3dd8c2c6b7fa1b9bbfaeccc2feaf4be3b1a9255a90f825d4b37c015"


def baseline(path):
    raw = subprocess.check_output(["git", "show", f"{BASE}:{SOURCE}"])
    if hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != PIN:
        raise RuntimeError("baseline module mismatch")
    path.write_bytes(raw)
    spec = importlib.util.spec_from_file_location("baseline_mapping", path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = result
    spec.loader.exec_module(result)
    return result


def measure(mapper):
    gc.collect()
    start = time.perf_counter()
    mapped = mapper.project_bundle("data/bmstu-2026")
    duration = time.perf_counter() - start
    start = time.perf_counter()
    records = project(mapped)
    projection = time.perf_counter() - start
    digest = hashlib.sha256()
    for table in sorted(mapped.table_rows):
        digest.update(table.encode())
        for row in mapped.table_rows[table]:
            digest.update(json.dumps(row, default=str, sort_keys=True, ensure_ascii=False).encode())
    return {
        "mapper_seconds": round(duration, 3), "dto_seconds": round(projection, 3),
        "data": {
            "table_rows": sum(map(len, mapped.table_rows.values())),
            "table_sha256": digest.hexdigest(), "dto_rows": len(records),
            "dto_sha256": hashlib.sha256(canonical(records).encode()).hexdigest(),
            "bundle_sha256": mapped.input_digest,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        previous = baseline(Path(work) / "baseline_mapping.py")
        report = {"baseline": BASE, "python": sys.version.split()[0], "trials": {}}
        expected = None
        for name, mapper in (("before", previous), ("after", mapping)):
            runs = [measure(mapper) for _ in range(3)]
            expected = expected or runs[0]["data"]
            if any(row.pop("data") != expected for row in runs):
                raise RuntimeError("inconsistent table rows or HTTP projection")
            report["trials"][name] = {
                "runs": runs, "mapper_median_seconds": statistics.median(r["mapper_seconds"] for r in runs),
            }
        report.update(data=expected, status="PASS")
        (args.out / "mapper.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("PASS")


if __name__ == "__main__":
    main()
