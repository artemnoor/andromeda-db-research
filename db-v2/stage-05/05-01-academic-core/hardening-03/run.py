"""Reproduce the 0011 checks, sequential by default. Write private logs outside Git."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
PREVIOUS = STAGE / "evolution-03"
AUDIT = STAGE / "re-audit"
ORDERS = ("normal", "repeat", "shuffle", "reverse")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    parser.add_argument("logs", type=Path)
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    product = args.product.resolve(strict=True)
    package = product / "backend/db_v2"
    assert (package / "tests/conftest.py").is_file()
    logs = args.logs.resolve()
    if product in (logs, *logs.parents) or HERE.parents[3] in (logs, *logs.parents):
        raise SystemExit("Use a new private log directory outside the repositories")
    logs.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    for name in (
        "DATABASE_URL",
        "AUDIT_ADMIN_DSN",
        "AUDIT_TEMPLATE_DB",
        "ANDROMEDA_DB2_URL",
        "PYTEST_ADDOPTS",
        "PYTEST_PLUGINS",
    ):
        env.pop(name, None)
    env.update(
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        ANDROMEDA_PRODUCT_ROOT=str(product),
        SLICE_OUTPUT=str(logs / "slices.json"),
    )
    jobs = {
        "inventory": [HERE / "accept.py", "inventory"],
        "scope": [HERE / "scope.py"],
        "import": [AUDIT / "scripts/provenance_audit.py"],
        "bench": [HERE / "benchmark.py"],
        "fleet": [PREVIOUS / "fleet.py"],
        "large": [AUDIT / "scripts/benchmark_reaudit.py"],
        "campus": [PREVIOUS / "campus/experiment.py"],
        "pitr": [HERE / "pitr.py"],
        "slices": ["-m", "pytest", "-q", HERE / "slices.py"],
        "delivery": ["-m", "pytest", "-vv", HERE / "delivery.py"],
        "upgrade": [HERE / "upgrade.py"],
        "positive": [HERE / "accept.py", "positive"],
    }
    for order in ORDERS:
        cmd = ["-m", "pytest", "-vv", "-o", "tmp_path_retention_policy=none"]
        if order in ("shuffle", "reverse"):
            cmd += ["-p", "order_0513", "--order-0513", order, "--seed-0513", "513"]
        jobs[order] = [*cmd, "tests"]
    for name in args.names or jobs:
        print(name, flush=True)
        cmd = jobs[name]
        paths = [package, PREVIOUS if name in ORDERS else AUDIT / "reproduction-tests"]
        if name in ("delivery", "slices"):
            paths.insert(0, package / "tests")
        base = Path(tempfile.mkdtemp(dir=logs, prefix=name + "-"))
        env.update(
            PYTHONPATH=os.pathsep.join(map(str, paths)),
            ANDROMEDA_DB2_TMP=str(base),
            TMP=str(base),
            TEMP=str(base),
        )
        prefix = logs / (
            "reviewed-upgrade" if name == "upgrade" else "verified-" + name
        )
        tests = name in (*ORDERS, "positive", "slices", "delivery", "upgrade")
        with (
            prefix.with_suffix(".log" if tests else ".out").open("xb") as out,
            prefix.with_suffix(".err").open("xb") as err,
        ):
            subprocess.run(
                [sys.executable, *cmd],
                env=env,
                cwd=package,
                stdout=out,
                stderr=subprocess.STDOUT if tests else err,
                check=True,
            )
        try:
            base.rmdir()
        except OSError:
            print("Retained temporary output for inspection", file=sys.stderr)


if __name__ == "__main__":
    main()
