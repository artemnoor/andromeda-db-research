"""Run independent PostgreSQL 16.12 checks sequentially in private, disposable clusters.

python run.py PRODUCT PRIVATE_LOGS [jobs/groups...] [--working]
python collect.py PRIVATE_LOGS NEW_OUTPUT [same jobs/groups...] [--working]
Omit jobs for all checks. Reuse a log directory only for disjoint job names.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parents[3]
STAGE = HERE.parent
OLD = STAGE / "hardening-03"
PREVIOUS = STAGE / "evolution-03"
AUDIT = STAGE / "re-audit"
ORDERS = ("normal", "reverse", "shuffle", "repeat")
GROUPS = {
    "catalog": ("inventory", "scope"),
    "checks": (
        "positive",
        "review",
        "evidence",
        "ac09",
        "ac10",
        "extra_imports",
        "restore",
        "domains",
        "growth",
        "registry",
        "wheel",
        "upgrade",
        "delivery",
        "slices",
        "campus",
        "pitr",
    ),
    "scale": ("bench", "import", "fleet", "large"),
    "suites": ORDERS,
}
TEST_JOBS = (
    *ORDERS,
    "positive",
    "review",
    "evidence",
    "ac09",
    "ac10",
    "extra_imports",
    "restore",
    "domains",
    "growth",
    "registry",
    "wheel",
    "upgrade",
    "delivery",
    "slices",
    "collection",
)
FIXTURES = (
    "ac09",
    "ac10",
    "extra_imports",
    "restore",
    "domains",
    "growth",
    "registry",
    "wheel",
    "delivery",
    "slices",
)
SEED = 513


def options(description, first, second):
    parser = argparse.ArgumentParser(
        description=description,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\n".join(f"{key} = {' '.join(names)}" for key, names in GROUPS.items())
        + "\ncollection = list product tests without executing them",
    )
    parser.add_argument(first, type=Path)
    parser.add_argument(second, type=Path)
    parser.add_argument("names", nargs="*")
    parser.add_argument(
        "--working",
        action="store_true",
        help="Development checks on uncommitted trees. Cannot certify a clean run.",
    )
    args = parser.parse_intermixed_args()
    names = [job for word in args.names or GROUPS for job in GROUPS.get(word, (word,))]
    if len(set(names)) != len(names) or set(names) - {
        "collection",
        *(job for group in GROUPS.values() for job in group),
    }:
        parser.error("Unknown or duplicate job. See --help.")
    if not __debug__:
        parser.error("Assertions must be enabled.")
    args.names = names
    return args


def git(root, *cmd):
    return subprocess.check_output(
        ["git", "-C", str(root), *cmd], text=True, encoding="utf8"
    ).strip()


def versions(product, working):
    result = {"working": working}
    for name, root in (("product", product), ("research", RESEARCH)):
        result[name] = git(root, "rev-parse", "HEAD")
        if not working and git(root, "status", "--porcelain"):
            raise RuntimeError(f"Clean {name} tree required")
    return result


def commands():
    pytest = ["-m", "pytest", "-p", "no:cacheprovider", "--tb=short"]
    verbose = [*pytest, "-vv"]
    jobs = {
        "inventory": [HERE / "accept.py", "inventory"],
        "scope": [HERE / "scope.py"],
        "positive": [HERE / "accept.py", "positive"],
        "review": [*verbose, HERE / "test_review.py"],
        "evidence": [*verbose, HERE / "test_evidence.py"],
        "ac09": [*verbose, "-rP", HERE / "ac09_bmstu.py"],
        "ac10": [*verbose, "-p", "conftest", HERE / "ac10_upgrade.py"],
        "extra_imports": [
            *verbose,
            "-p",
            "conftest",
            HERE / "recheck_ingest.py",
            HERE / "recheck_ingest_unbound.py",
        ],
        "restore": [
            *verbose,
            "-p",
            "conftest",
            "-rP",
            HERE / "test_restore_extension.py",
        ],
        "domains": [*verbose, "-p", "conftest", "-rP", HERE / "test_domains.py"],
        "growth": [*verbose, "-p", "conftest", "-rP", HERE / "test_growth.py"],
        "registry": [*verbose, "-p", "conftest", "-rP", HERE / "registry.py"],
        "wheel": [*verbose, "-p", "conftest", HERE / "test_wheel.py"],
        "upgrade": [OLD / "upgrade.py"],
        "delivery": [*verbose, OLD / "delivery.py"],
        "slices": [*verbose, OLD / "slices.py"],
        "campus": [HERE / "review_campus.py"],
        "pitr": [OLD / "pitr.py"],
        "bench": [HERE / "benchmark.py"],
        "import": [AUDIT / "scripts/provenance_audit.py"],
        "fleet": [PREVIOUS / "fleet.py"],
        "large": [AUDIT / "scripts/benchmark_reaudit.py"],
        "collection": [*pytest, "--collect-only", "-q", "tests"],
    }
    for name in ORDERS:
        args = [*verbose, "-o", "tmp_path_retention_policy=none"]
        if name in ("shuffle", "reverse"):
            args += ["-p", "order_0513", "--order-0513", name, "--seed-0513", str(SEED)]
        jobs[name] = [*args, "tests"]
    return jobs


def artifacts(name):
    prefix = "verified-" + name
    return [prefix + (".log" if name in TEST_JOBS else ".out"), prefix + ".err"] + (
        ["slice-results.json"] if name == "slices" else []
    )


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def private_directory(path):
    path = path.resolve()
    if any((folder / ".git").exists() for folder in (path, *path.parents)):
        raise SystemExit("Private logs and temporary files must stay outside Git")
    path.mkdir(parents=True, exist_ok=True)
    return path


def lab_environment(product, logs):
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(
            ("PG", "PYTEST_", "AUDIT_", "ANDROMEDA_DB2_")
        ) and key not in {"ANDROMEDA_DB2_PG_BIN", "ANDROMEDA_DB2_TMP"}:
            env.pop(key)
    for key in ("DATABASE_URL", "PYTHONOPTIMIZE", "PYTHONHOME"):
        env.pop(key, None)
    root = private_directory(Path(env.get("ANDROMEDA_DB2_TMP", logs)))
    env.update(
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        ANDROMEDA_PRODUCT_ROOT=str(product),
        SLICE_OUTPUT=str(logs / "slice-results.json"),
    )
    return env, root


def main():
    args = options(__doc__, "product", "logs")
    product = args.product.resolve(strict=True)
    package = product / "backend/db_v2"
    assert (package / "tests/conftest.py").is_file()
    logs = private_directory(args.logs)
    jobs = commands()
    names = args.names.copy()
    # Parallel processes can share a previously completed reference collection.
    if (
        any(n in ORDERS for n in names)
        and "collection" not in names
        and not (logs / "collection.json").exists()
    ):
        names.insert(0, "collection")
    meta = versions(product, args.working)
    if any(n in ORDERS for n in names) and "collection" not in names:
        assert (
            json.loads((logs / "collection.json").read_text(encoding="utf8"))["trees"]
            == meta
        )
    for name in names:
        if any((logs / f).exists() for f in (*artifacts(name), name + ".json")):
            raise SystemExit(
                f"Existing output for {name}. Choose a new private log directory."
            )
    env, root = lab_environment(product, logs)
    for name in names:
        print(name, flush=True)
        paths = [
            package,
            PREVIOUS
            if name in (*ORDERS, "collection")
            else AUDIT / "reproduction-tests",
        ]
        if name in FIXTURES:
            paths.insert(0, package / "tests")
        base = Path(tempfile.mkdtemp(dir=root, prefix=name + "-"))
        env.update(
            PYTHONPATH=os.pathsep.join(map(str, paths)),
            ANDROMEDA_DB2_TMP=str(base),
            TMP=str(base),
            TEMP=str(base),
        )
        files = artifacts(name)
        with (logs / files[0]).open("xb") as out, (logs / files[1]).open("xb") as err:
            result = subprocess.run(
                [sys.executable, *jobs[name]],
                check=False,
                cwd=package,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT if name in TEST_JOBS else err,
            )
        if result.returncode == 0:
            assert versions(product, args.working) == meta
        receipt = {
            "trees": meta,
            "rc": result.returncode,
            "files": {f: checksum(logs / f) for f in files if (logs / f).is_file()},
        }
        with (logs / (name + ".json")).open("x", encoding="utf8") as file:
            json.dump(receipt, file)
        result.check_returncode()
        try:
            base.rmdir()
        except OSError:
            print("Temporary files retained for inspection", file=sys.stderr)


if __name__ == "__main__":
    main()
