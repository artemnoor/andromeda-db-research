"""Run the same final acceptance cases against an old and a current clean tree.

Usage: python replay_0012.py OLD_PRODUCT PRODUCT NEW_PRIVATE_DIRECTORY
The expected failures are confined to the pinned 0012 source.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from inventory import PUBLISHED_12
from run import checksum, lab_environment, private_directory, versions

CASES = {
    "registry": (
        "test_point_read_opens_only_referenced_storage",
        "test_long_reader_does_not_block_installing_an_unrelated_type",
    ),
    "names": ("test_short_field_names_in_import_reuse_and_publication",),
    "agreement_scope": (
        "test_partner_leaves_implementation_after_non_contiguous_correction",
        "test_non_adjacent_transitive_replacements_preserve_earlier_snapshots",
    ),
}


def outcomes(log, status):
    names = re.findall(r"::(test_\w+(?:\[\w+\])?) (PASSED|FAILED)\s+\[", log)
    expected = {
        CASES["registry"][0],
        CASES["registry"][1],
        *(f"{CASES['names'][0]}[{label}]" for label in ("x", "v", "t", "xvt")),
        *(f"{CASES['agreement_scope'][0]}[{label}]" for label in ("False", "True")),
        CASES["agreement_scope"][1],
    }
    assert len(names) == len(expected) and dict(names) == dict.fromkeys(
        expected, status
    ), names
    assert "9 " + ("passed" if status == "PASSED" else "failed") + " in " in log
    assert not re.search(r" (?:ERROR|SKIPPED|XFAIL|XPASS)\s+\[", log)
    if status == "FAILED":
        for marker in (
            "LockNotAvailable",
            "cannot delete from scalar",
            "NoDataFound",
            "AssertionError",
        ):
            assert marker in log, marker
    return dict(names)


def compare(old, new, dest):
    starts = [versions(root, False) for root in (old, new)]
    assert starts[0]["product"] == PUBLISHED_12
    assert starts[1]["product"] != PUBLISHED_12
    assert starts[0]["research"] == starts[1]["research"]
    logs = private_directory(dest)
    if any(logs.iterdir()):
        raise FileExistsError("Use an empty private output directory")
    result = {"files": {}, "runs": []}
    with tempfile.TemporaryDirectory(dir=logs) as tmp:
        args = []
        for suffix, tests in CASES.items():
            name = "test_0513_" + suffix + ".py"
            path = Path(tmp) / name
            shutil.copyfile(new / "backend/db_v2/tests" / name, path)
            result["files"][name] = checksum(path)
            args.extend(f"{path}::{test}" for test in tests)
        for root, revision, expected in zip(
            (old, new), starts, ("FAILED", "PASSED"), strict=True
        ):
            package = root / "backend/db_v2"
            env, parent = lab_environment(root, logs)
            with tempfile.TemporaryDirectory(dir=parent) as work:
                env.update(
                    PYTHONPATH=os.pathsep.join(map(str, (package / "tests", package))),
                    TMP=work,
                    TEMP=work,
                    ANDROMEDA_DB2_TMP=work,
                )
                logpath = logs / (expected.lower() + ".log")
                with logpath.open("xb") as capture:
                    run = subprocess.run(
                        [
                            sys.executable,
                            "-B",
                            "-m",
                            "pytest",
                            "-p",
                            "no:cacheprovider",
                            "-p",
                            "conftest",
                            "-vv",
                            "--tb=short",
                            *args,
                        ],
                        cwd=package,
                        env=env,
                        stdout=capture,
                        stderr=subprocess.STDOUT,
                        timeout=900,
                        check=False,
                    )
                assert run.returncode == (1 if expected == "FAILED" else 0)
                data = outcomes(logpath.read_text(encoding="utf-8"), expected)
                result["runs"].append({"trees": revision, "tests": data})
                print(revision["product"], len(data), expected, flush=True)
    assert starts == [versions(root, False) for root in (old, new)]
    with (logs / "cases.json").open("x", encoding="utf8", newline="\n") as out:
        json.dump(result, out, sort_keys=True, indent=2)
        out.write("\n")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "current", "logs"):
        cli.add_argument(name, type=Path)
    params = cli.parse_args()
    compare(
        params.previous.resolve(strict=True),
        params.current.resolve(strict=True),
        params.logs,
    )
