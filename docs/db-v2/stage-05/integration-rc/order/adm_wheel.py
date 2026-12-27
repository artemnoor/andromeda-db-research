"""Run the historical 05.2 wheel inventory, including external SQL probes."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from runpy import run_path

import andromeda_db2

RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]
HERE = Path(__file__).resolve().parent
S05 = HERE.parents[1]
ADM = S05 / "05-02-final-adm"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def identities(path):
    results = set()
    for case in ET.parse(path).iter("testcase"):
        module = case.get("classname").rsplit(".", 1)[-1]
        name = f"{module}::{case.get('name')}"
        require(
            name not in results and len(case) == 0,
            "Duplicate or unsuccessful case " + name,
        )
        results.add(name)
    return results


def main(product):
    require(__debug__ and andromeda_db2.__version__ == RELEASE.sdk, "SDK version")
    require(
        "site-packages" in Path(andromeda_db2.__file__).resolve().parts,
        "Install the wheel",
    )
    source = product / "backend/db_v2"
    earlier = identities(ADM / "evidence/wheel-package.xml")
    require(len(earlier) == 81, "05.2 package changed")
    old_module = S05 / "05-02-11-adm/test_postgres_projection.py"
    scripts = ["test_graphs_standalone.py", "check_dag_requirements.py"]
    with tempfile.TemporaryDirectory(prefix="rc-adm-package-") as raw:
        root = Path(raw)
        tests = root / "tests"
        shutil.copytree(
            source / "tests",
            tests,
            ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache"
            ),
        )
        for path in [
            old_module,
            *(ADM / "probes" / name for name in ["test_boundary.py", *scripts]),
        ]:
            target = tests / path.name
            require(not target.exists(), "Duplicate suite " + path.name)
            shutil.copyfile(path, target)
        ini = (source / "alembic.ini").read_text(encoding="utf-8")
        old = "script_location = %(here)s/andromeda_db2/migrations"
        require(ini.count(old) == 1, "Changed migration layout")
        (root / "alembic.ini").write_text(
            ini.replace(old, "script_location = andromeda_db2:migrations"),
            encoding="utf-8",
        )
        env = dict(
            os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", ANDROMEDA_DB2_TMP=str(root)
        )
        for key in ("PYTHONPATH", "PYTEST_ADDOPTS", "PYTHONOPTIMIZE"):
            env.pop(key, None)
        command = [
            sys.executable,
            "-BI",
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "--rootdir",
            str(root),
            "--confcutdir",
            str(root),
            "--junitxml=observed.xml",
            "tests/test_transport_config.py",
            "tests/test_adm_0023.py",
            "tests/test_adm.py::test_lifecycle",
            "tests/test_postgres_projection.py",
            "tests/test_adm_delivery.py",
            "tests/test_boundary.py",
        ]
        subprocess.run(command, cwd=root, env=env, stdout=sys.stderr, check=True)
        passed = identities(root / "observed.xml")
        require(
            earlier <= passed,
            "Missing historical identities: " + str(sorted(earlier - passed)),
        )
        require(
            sum(x.startswith("test_boundary::") for x in passed) == 5,
            "Missing boundary cases",
        )
        graphs = {}
        for script in scripts:
            proc = subprocess.run(
                [sys.executable, "-B", script],
                cwd=tests,
                env=env,
                stdout=subprocess.PIPE,
                check=True,
                encoding="utf-8",
            )
            require(proc.stdout.startswith("PASS"), "Missing graph completion marker")
            graphs[script] = proc.stdout.strip()
        return {
            "status": "PASS",
            "earlier": len(earlier),
            "passed": len(passed),
            "cases": sorted(passed),
            "graphs": graphs,
            "external_projection_sha256": hashlib.sha256(
                old_module.read_bytes()
            ).hexdigest(),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    print(
        json.dumps(
            main(parser.parse_args().product.resolve(strict=True)), sort_keys=True
        )
    )
