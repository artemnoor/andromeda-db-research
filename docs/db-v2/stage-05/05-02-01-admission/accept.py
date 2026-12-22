"""Reproduce the Stage 05.2.1 lab results. No product or external database writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
PG = ROOT / "postgres"


def compare(name, args):
    baseline = "results" if name == "run" else name.removesuffix("_check") + "-results"
    expected = json.loads((PG / (baseline + ".json")).read_text(encoding="utf-8"))
    result = subprocess.run([sys.executable, "-B", PG / (name + ".py"), *args],
                            capture_output=True, timeout=600, env=dict(os.environ, PYTHONIOENCODING="utf8"))
    if result.returncode:
        # Do not log DSNs or unfiltered SDK diagnostics.
        raise RuntimeError(f"{name} exited with code {result.returncode}")
    actual = json.loads(result.stdout)
    if name == "debit":
        for data in (actual, expected):
            for entry in data["benchmarks"]:
                del entry["elapsed_ms"]
    if name == "ledger":
        for data in (actual, expected):
            for entry in data["large"]:
                del entry["prepare_ms"], entry["verify_publish_ms"]
    if actual != expected:
        keys = sorted(k for k in actual.keys() | expected.keys() if actual.get(k) != expected.get(k))
        raise ValueError(f"{name} changed fields {keys}")
    print(f"PASS {name}", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("product", type=Path)
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    product = args.product.resolve()
    cache = args.cache.resolve()
    if subprocess.check_output(["git", "-C", product, "rev-parse", "HEAD"]).decode().strip() != (
            "e436fbbfe73434d4b07b6c9a3fbc1d198abf7036"):
        raise ValueError("Unexpected product revision")
    for name in ("run", "shared", "constraints", "debit", "ledger"):
        compare(name, [])
    compare("release", [product])
    with tempfile.TemporaryDirectory() as work:
        compare("source_check", [cache, product, work])
        target = "candidate-exams.csv"
        if hashlib.sha256((Path(work)/target).read_bytes()).digest() != hashlib.sha256((PG/target).read_bytes()).digest():
            raise ValueError("Exam projection changed")
    print("PASS 7/7")


if __name__ == "__main__":
    main()
