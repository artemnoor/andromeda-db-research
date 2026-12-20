"""One additional external consumer. Write an isolated receipt outside either repository."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
sys.path.insert(0, str(LAB))
from run import lab_environment, private_directory, versions

TEST = "test_campus_feed_on_academic_history"


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("product", type=Path)
    cli.add_argument("logs", type=Path)
    cli.add_argument(
        "--working", action="store_true", help="unpublished development run"
    )
    args = cli.parse_args()
    product = args.product.resolve(strict=True)
    package = product / "backend/db_v2"
    assert (package / "tests/conftest.py").is_file()
    trees = versions(product, args.working)
    logs = private_directory(args.logs)
    env, scratch = lab_environment(product, logs)
    with tempfile.TemporaryDirectory(dir=scratch) as root:
        env.update(
            PYTHONPATH=os.pathsep.join(map(str, [package / "tests", package, LAB])),
            ANDROMEDA_DB2_TMP=root,
            TMP=root,
            TEMP=root,
        )
        with (logs / "feed.log").open("xb") as out:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-p",
                    "no:cacheprovider",
                    "-p",
                    "conftest",
                    "--tb=short",
                    "-vv",
                    "-rP",
                    str(HERE / "test_feed.py") + "::" + TEST,
                ],
                cwd=package,
                env=env,
                stdout=out,
                stderr=subprocess.STDOUT,
                check=True,
            )
    assert versions(product, args.working) == trees
    log = (logs / "feed.log").read_text(encoding="utf-8")
    assert log.count("::" + TEST + " PASSED") == 1 and " 1 passed in " in log
    lines = [
        line.removeprefix("FEED_JSON=")
        for line in log.splitlines()
        if line.startswith("FEED_JSON=")
    ]
    assert len(lines) == 1
    summary = json.loads(lines[0])
    assert summary["campus_entries"] == [2, 6, 7] and summary["receipts"] == 20
    assert summary["verified"] == 5 and summary["confirmed_replays"] == 3
    assert summary["receipt_counts"] == [0, 8, 15]
    with (logs / "feed.json").open("x", encoding="utf-8", newline="\n") as out:
        json.dump(
            {"trees": trees, "observed": summary},
            out,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        out.write("\n")


if __name__ == "__main__":
    main()
