"""Check the published release against the pair used for the acceptance run.

Only four working journals, the acceptance matrix, the consolidated report
and newly added regular Markdown, CSV or JSON evidence can differ in Research.
Neither branch is checked out or modified. Requires the complete Git history.
"""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

BASE = "docs/db-v2/"
RC = BASE + "stage-05/integration-rc/"
REPORT = RC + "final/"
EDITABLE = {
    BASE + "PROJECT_STATE.md",
    BASE + "DECISIONS.md",
    BASE + "OPEN_QUESTIONS.md",
    BASE + "stage-05/PROGRESS.md",
    RC + "acceptance.csv",
    RC + "REPORT.md",
}


def run(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def require(ok, message):
    if not ok:
        raise ValueError(message)


def commit(repo, value):
    require(re.fullmatch(r"[a-f0-9]{40}", value), "Expected full commit ID")
    actual = run(repo, "rev-parse", "--verify", value + "^{commit}").decode().strip()
    require(actual == value, "Commit differs")
    return actual


def checkout(repo):
    require(
        run(repo, "rev-parse", "--is-shallow-repository").strip() == b"false",
        "Complete clone required",
    )
    require(not run(repo, "status", "--porcelain"), "Uncommitted changes")
    return commit(repo, run(repo, "rev-parse", "HEAD").decode().strip())


def inventory(repo, ref, research):
    raw = run(repo, "ls-tree", "-r", "-z", "--full-tree", ref)
    rows = {}
    frozen = hashlib.sha256()
    count = 0
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        key = name.decode("utf-8")
        rows[key] = meta
        if not research or (key not in EDITABLE and not key.startswith(REPORT)):
            frozen.update(entry + b"\0")
            count += 1
    return rows, {"records": count, "sha256": frozen.hexdigest()}


def verify_delta(before, after):
    require(before.keys() <= after.keys(), "Deletion in the report delta")
    differences = []
    for path, meta in after.items():
        if before.get(path) == meta:
            continue
        require(meta.startswith(b"100644 blob "), "Expected regular evidence files")
        if path not in EDITABLE:
            require(
                path.startswith(REPORT)
                and path not in before
                and PurePosixPath(path).suffix in {".json", ".csv", ".md"},
                "Unexpected input change in Research",
            )
        elif path in before:
            require(before[path].startswith(b"100644 blob "), "Changed mode")
        differences.append(path)
    return sorted(differences)


def verify(product, research, tested_product, tested_research):
    p = checkout(product)
    r = checkout(research)
    require(
        p == commit(product, tested_product), "Product differs from tested revision"
    )
    src = commit(research, tested_research)
    run(research, "merge-base", "--is-ancestor", src, r)
    before, old = inventory(research, src, True)
    after, new = inventory(research, r, True)
    delta = verify_delta(before, after)
    require(old == new, "Frozen Research inputs changed")
    _, code = inventory(product, p, False)
    return {
        "status": "PASS",
        "product": p,
        "product_inputs": code,
        "research_tested": src,
        "research_delivered": r,
        "research_inputs": new,
        "report_only": delta,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--research", required=True, type=Path)
    parser.add_argument("--tested-product", required=True)
    parser.add_argument("--tested-research", required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), indent=2))
