"""Run the unchanged historical comparison with both Git inputs pinned."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from initial.collect_quiet import reduce
from inventory import BASE
from run import OLD, RESEARCH, git, lab_environment, private_directory, versions
from verify_pack import BASE_RESEARCH, baseline_metadata


def check(product, reference):
    state = versions(product, False)
    if state["product"] != BASE or git(reference, "rev-parse", "HEAD") != BASE_RESEARCH:
        raise ValueError("Expected the published 0011 baseline pair")
    if git(reference, "status", "--porcelain"):
        raise ValueError("Clean historical research tree required")
    return baseline_metadata(state["research"])


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("product", type=Path)
    cli.add_argument("reference", type=Path)
    cli.add_argument("logs", type=Path)
    args = cli.parse_args()
    product = args.product.resolve(strict=True)
    reference = args.reference.resolve(strict=True)
    info = check(product, reference)
    logs = private_directory(args.logs)
    if any(logs.iterdir()):
        raise FileExistsError("Use a new private directory")
    env, _ = lab_environment(product, logs)
    env.pop("PYTHONPATH", None)
    program = reference / OLD.relative_to(RESEARCH) / "run.py"
    subprocess.run(
        [sys.executable, "-B", program, product, logs, *info["jobs"]],
        env=env,
        cwd=product / "backend/db_v2",
        check=True,
    )
    data = reduce(logs)
    if check(product, reference) != info:
        raise ValueError("Git revision changed during baseline run")
    with (logs / "reduced.json").open("x", encoding="utf-8", newline="\n") as dest:
        print(json.dumps({**data, "run": info}, indent=2, allow_nan=False), file=dest)


if __name__ == "__main__":
    main()
