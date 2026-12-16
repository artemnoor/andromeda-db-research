"""Reproduce the accepted stages without changing their evidence files."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "stage-04/raw-results"
BASE = "4c4bc7c90c3bf6fa4ac1e79b2e3e80deb35a031f"
PRODUCT = "70d780f3d0c59f3ca2b6b8428136d039af93cfd7"


def sanitize(value, *extra_paths):
    source_paths = (ROOT.parent, Path.home(), os.environ.get("ANDROMEDA_UNIVERSITY_DOCS"),
                    os.environ.get("ANDROMEDA_PRODUCT_ROOT"), os.environ.get("PG_BIN"),
                    os.environ.get("ANDROMEDA_STAGE03_PG_TMP"), *extra_paths)
    for path in source_paths:
        if path:
            normalized = str(path).replace("\\", "/")
            value = value.replace(normalized, "<local>").replace(normalized.replace("/", "\\"), "<local>")
    return "\n".join(line.rstrip() for line in value.splitlines()).rstrip() + ("\n" if value else "")


def sanitize_smoke(directory):
    raw = directory / "pg-smoke-raw.log"
    (directory / "pg-smoke-raw.txt").write_text(sanitize(raw.read_text(encoding="utf-8")), encoding="utf-8")
    raw.unlink()


def run(name, *args, cwd=ROOT):
    env = dict(os.environ, PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    proc = subprocess.run(args, cwd=cwd, env=env, capture_output=True, encoding="utf-8", errors="replace")
    safe = sanitize(proc.stdout + proc.stderr)
    (OUT / f"{name}.txt").write_text(safe, encoding="utf-8")
    print(name, proc.returncode, *safe.splitlines()[-1:])
    return proc.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--without-smoke", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    records = {"python": platform.python_version(), "os": platform.platform(),
               "logical_cpus": os.cpu_count(), "free_bytes": shutil.disk_usage(ROOT).free,
               "dependencies": {p: importlib.metadata.version(p) for p in
                                ("pytest", "hypothesis", "jsonschema", "openpyxl", "PyMuPDF", "psycopg", "psutil")}}
    ancestor = run("base-ancestry", "git", "merge-base", "--is-ancestor", BASE, "HEAD")
    product = os.environ.get("ANDROMEDA_PRODUCT_ROOT")
    if product:
        product_head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=product, text=True).strip()
        if product_head != PRODUCT:
            raise SystemExit("Incorrect public product SHA")
        records["product"] = product_head
    tests = {}
    for number, validator, switch in (("02", "validate_model.py", "--json"),
                                       ("03", "validate_logical_model.py", "")):
        stage = ROOT / f"stage-{number}"
        tests[f"stage{number}-checksums"] = run(f"stage{number}-checksums", sys.executable,
                                               "validation/checksums.py", "--verify", cwd=stage)
        tests[f"stage{number}-model"] = run(f"stage{number}-model", sys.executable,
                                           f"validation/{validator}", *([switch] if switch else []), cwd=stage)
        tests[f"stage{number}-pytest"] = run(f"stage{number}-pytest", sys.executable, "-m", "pytest",
                                            "tests", "-q", "-p", "no:cacheprovider", cwd=stage)
    if not args.without_smoke:
        if not os.environ.get("PG_BIN"):
            raise SystemExit("Set PG_BIN to PostgreSQL 16.12 binaries")
        sys.path.insert(0, str(ROOT / "stage-03/prototypes"))
        import pg_smoke
        pg_smoke.OUT = OUT / "stage03-smoke"
        pg_smoke.main()
        sanitize_smoke(pg_smoke.OUT)
        smoke = json.loads((pg_smoke.OUT / "pg-smoke-results.json").read_text(encoding="utf-8"))
        tests["stage03-smoke"] = int(not (smoke["is_pg16_12"] and smoke["checks_ok"] == 18))
    records["exit_codes"] = tests
    (OUT / "baseline.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    return int(ancestor != 0 or any(tests.values()))


if __name__ == "__main__":
    raise SystemExit(main())
