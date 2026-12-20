"""Compare the DB 2.0 subtree using the exact project Ruff, never edit either tree."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

import tomllib

VERSION = "0.16.10"
ORIGINAL = "8000cceb80313efd7324dd07d828f34fe60b23e0"
FROZEN = (
    "0001_foundation",
    "0002_org_core",
    "0003_academic",
    "0004_identity_provenance",
    "0005_publication",
    "0006_remediation",
)


def command(root, *args, expected=0):
    p = subprocess.run(
        args, cwd=root, capture_output=True, encoding="utf-8", timeout=120, check=False
    )
    if p.returncode != expected:
        raise ValueError(f"{args[0]} returned {p.returncode}, expected {expected}")
    return p.stdout.strip()


def check(ruff, old, new):
    assert command(new, ruff, "--version") == f"ruff {VERSION}"
    assert command(old, "git", "rev-parse", "HEAD") == ORIGINAL
    assert old != new
    target = command(new, "git", "rev-parse", "HEAD")
    command(new, "git", "merge-base", "--is-ancestor", ORIGINAL, target)
    for repo in (old, new):
        assert not command(repo, "git", "status", "--porcelain")
        project = tomllib.loads(
            (repo / "backend/pyproject.toml").read_text(encoding="utf-8")
        )
        assert f"ruff=={VERSION}" in project["dependency-groups"]["dev"]
    rule = {f"andromeda_db2/migrations/versions/{k}.py": ["F401"] for k in FROZEN}
    source = new / "backend/db_v2"
    config = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["ruff"] == {"lint": {"per-file-ignores": rule}}
    for path in rule:
        name = "backend/db_v2/" + path
        assert command(new, "git", "rev-parse", "HEAD:" + name) == command(
            old, "git", "rev-parse", "HEAD:" + name
        )

    def lint(root, *extra, expected):
        return json.loads(
            command(
                root / "backend",
                ruff,
                "check",
                "db_v2",
                "--no-cache",
                "--output-format=json",
                *extra,
                expected=expected,
            )
        )

    before = lint(old, expected=1)
    after = lint(new, expected=0)
    visible = lint(new, "--config", "lint.per-file-ignores = {}", expected=1)
    assert before and not after and len(visible) == len(rule)
    exceptions = {
        Path(item["filename"]).relative_to(source).as_posix(): item["code"]
        for item in visible
    }
    assert exceptions == {path: "F401" for path in rule}
    for repo in (old, new):
        assert not command(repo, "git", "status", "--porcelain")
    return {
        "tool": "ruff " + VERSION,
        "before": ORIGINAL,
        "product": target,
        "baseline_counts": dict(
            sorted(Counter(item["code"] for item in before).items())
        ),
        "current": len(after),
        "immutable_only": exceptions,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("ruff", "original", "current"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    print(
        json.dumps(
            check(
                *(
                    path.resolve(strict=True)
                    for path in (args.ruff, args.original, args.current)
                )
            ),
            sort_keys=True,
            indent=2,
        )
    )
