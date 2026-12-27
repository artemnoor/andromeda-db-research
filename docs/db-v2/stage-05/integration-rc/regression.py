"""Run the pinned identities and original acceptance scripts with the installed wheel."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from runpy import run_path

import andromeda_db2

from reconcile import LAB, require, summary

HERE = Path(__file__).resolve().parent
RELEASE = run_path(str(HERE / "release_contract.py"))["RELEASE"]
OLD = HERE.parent / "05-03-02-career-operations"


def run(args):
    require(
        "site-packages" in Path(andromeda_db2.__file__).parts,
        "Install the wheel before regression",
    )
    require(
        version("andromeda-db2") == andromeda_db2.__version__ == RELEASE.sdk,
        "Unexpected SDK",
    )
    out = args.out.resolve()
    product = args.product.resolve(strict=True)
    raw = args.raw.resolve(strict=True)
    holdout = args.holdout.resolve(strict=True)
    require(
        not out.exists() and not any((d / ".git").exists() for d in out.parents),
        "Use new private output",
    )
    out.mkdir(mode=0o700, parents=True)
    temporary = out / "tmp"
    temporary.mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(
            (
                "ANDROMEDA_",
                "PG",
                "PYTHON",
                "ACADEMIC_DATA_",
                "DATABASE_URL",
                "PYTEST",
                "PROF_TEST_",
                "VIRTUAL_ENV",
            )
        )
    }
    env.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        CURRICULUM_RAW=str(raw),
        ANDROMEDA_DB2_PG_BIN=os.environ["ANDROMEDA_DB2_PG_BIN"],
        ANDROMEDA_DB2_PRODUCT_ROOT=str(product),
        TMP=str(temporary),
        TEMP=str(temporary),
        TMPDIR=str(temporary),
        SOURCE_DATE_EPOCH="1751328000",
    )
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
    dstu = raw / "dstu-pe-2024.pdf"
    jobs = [
        (
            "product-tests",
            OLD / "run_product_suite.py",
            "--db2",
            product / "backend/db_v2",
            "--identities",
            LAB / "remediation/results/test-identities.json",
            "--out",
            out / "product-tests",
            "--groups",
            str(args.groups),
        ),
        (
            "research",
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--rootdir=" + str(LAB),
            "--confcutdir=" + str(LAB),
            LAB,
            "--junitxml=" + str(out / "research.xml"),
        ),
        ("verify", "-O", LAB / "verify.py", "--raw", raw, "--out", out / "corpus"),
        (
            "impact",
            "-O",
            LAB / "impact.py",
            "--raw",
            raw,
            "--new-raw",
            holdout,
            "--out",
            out / "impact-current.json",
        ),
        ("dstu", "-O", OLD / "dstu_format_probe.py", dstu, out / "dstu-format.json"),
        (
            "classification",
            "-O",
            LAB / "classification_acceptance.py",
            "--product",
            product,
            "--out",
            out / "classification.json",
        ),
        (
            "projection",
            "-O",
            LAB / "product_projection_acceptance.py",
            "--product",
            product,
            "--raw",
            raw,
            "--out",
            out / "projection.json",
        ),
        (
            "product-corpus",
            "-O",
            HERE / "observe_stress.py",
            "--product",
            product,
            "--raw",
            raw,
            "--new-raw",
            holdout,
            "--stress",
            "--format-probe",
            dstu,
            "--out",
            out / "product-corpus.json",
        ),
    ]

    def process(job):
        name, *params = job
        start = time.perf_counter()
        child_env = env.copy()
        if name in ("research", "product-tests"):
            child_env.update(
                PYTHONPATH=str(HERE / "order"),
                PYTEST_ADDOPTS="-p rc_wheel" + (" -p rc_order" if args.reverse else ""),
            )
        with (out / (name + ".log")).open("wb") as stream:
            rc = subprocess.run(
                [sys.executable, *map(str, params)],
                # A cross-volume output path must not make pytest scan
                # unrelated directories at the root of the source drive.
                cwd=LAB if name == "research" else out,
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=False,
            ).returncode
        data = f"{name} {rc} {time.perf_counter() - start:.3f}"
        print(data, flush=True)
        (out / (name + ".status")).write_text(data + "\n", encoding="ascii")
        return rc

    def research():
        return [process(job) for job in jobs[1:]]

    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(process, jobs[0])
        statuses = research()
        statuses.append(future.result())
    require(not any(statuses), "See individual private logs and statuses")
    output = summary(out)
    tables = json.loads((out / "table-comparisons.json").read_bytes())
    require(
        output["tables"] == len(tables["tables"]) == RELEASE.tables
        and len(tables["comparisons"]) == 27,
        "Missing application tables",
    )
    output["table_names"] = tables["tables"]
    origins = [
        json.loads(p.read_bytes())
        for p in sorted((out / "product-tests").glob("group-*/pytest.sdk.json"))
    ]
    research_sdk = json.loads((out / "research.sdk.json").read_bytes())
    require(
        len(origins) == args.groups
        and sum(x["collected"] for x in origins) == output["tests"]["product"]["total"]
        and research_sdk["collected"] == output["tests"]["research"]["total"]
        and all(
            x["sdk"] == RELEASE.sdk
            and x["exitstatus"] == 0
            and x["origin"] == "site-packages"
            for x in [*origins, research_sdk]
        ),
        "Incomplete wheel origin checks",
    )
    output["sdk_imports"] = {"groups": origins, "research": research_sdk}
    if args.reverse:
        groups = [
            json.loads(path.read_bytes())
            for path in sorted(
                (out / "product-tests").glob("group-*/pytest.order.json")
            )
        ]
        tests = json.loads((out / "research.order.json").read_bytes())
        require(
            sum(g["count"] for g in groups) == output["tests"]["product"]["total"]
            and tests["count"] == output["tests"]["research"]["total"],
            "Partial reverse order",
        )
        output["reversed"] = {"groups": groups, "research": tests}
    (out / "report.json").write_text(
        json.dumps(output, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print("PASS", output["modules"], "modules with", output["tables"], "tables")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("product", "out", "raw", "holdout"):
        cli.add_argument("--" + name, required=True, type=Path)
    cli.add_argument("--groups", type=int, choices=(1, 2, 3, 4), default=3)
    cli.add_argument("--reverse", action="store_true")
    run(cli.parse_args())
