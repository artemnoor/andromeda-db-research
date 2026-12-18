"""Run 05.1.2 positive contracts or inventory with explicit versioned pins."""

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE / "remediation-02"
BASE = "b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0"


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Unexpected match count for {before!r}")
    return text.replace(before, after)


def positive():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for f in (STAGE / "re-audit/reproduction-tests").glob("*.py"):
            (root / f.name).write_text(
                f.read_text(encoding="utf-8"), encoding="utf-8", newline="\n"
            )
        patch = (UPSTREAM / "regression-tests/acceptance.patch").read_text(
            encoding="utf-8"
        )
        patch = replace_once(
            patch,
            '"0008_quarantine",',
            '"0008_quarantine", "0009_contracts", "0010_snapshot", "0011_hardening",',
        )
        subprocess.run(
            ["git", "apply", "--whitespace=error", "-"],
            cwd=root,
            check=True,
            input=patch.encode(),
        )
        # F-11 still checks the exact legacy digest. Replay the previous writer
        # on the very same versions, then compare the new UTC envelope too.
        (root / "digest_0513.py").write_bytes(
            (STAGE / "evolution-03/digest_0513.py").read_bytes()
        )
        test = root / "test_reaudit_import_orm.py"
        old = '    assert d1["published"]["validation"]["manifest_digest"] == ('
        new = """    from digest_0513 import compare, UTC
    zones = compare(d1)
    assert zones["UTC"]["different_entries"] == 0
    assert zones["UTC"]["digest"] == d1["published"]["validation"]["manifest_digest"] == UTC
    assert zones["Europe/Moscow"]["digest"] == ("""
        test.write_text(
            replace_once(test.read_text(encoding="utf-8"), old, new),
            encoding="utf-8",
            newline="\n",
        )
        # Keep the original exclusions: two historical checks assert the old defects.
        return subprocess.call(
            [
                sys.executable,
                "-m",
                "pytest",
                "-vv",
                "--tb=short",
                "-W",
                "error::sqlalchemy.exc.SAWarning",
                "--ignore=test_reaudit_migration_upgrade.py",
                "-k",
                "not test_nf08_validate_idempotency_ignores",
                ".",
                str(UPSTREAM / "regression-tests/test_coverage.py"),
            ],
            cwd=root,
        )


def inventory():
    script = UPSTREAM / "scripts/inventory.py"
    source = script.read_text(encoding="utf8")
    digest = hashlib.sha256(source.encode()).hexdigest()
    if digest != "b5e0432364f1dd605ef3e7a04b70b2c5a75b0e3a9ea9cae3365da50dd83e689d":
        raise RuntimeError(
            "Review updated inventory source before changing version pins"
        )
    for before, after in (
        ("91ea1b6bb0a4df5ab4060fc0755f631302c85037", BASE),
        ("range(1,7)", "range(1,11)"),
        ("len(blobs) == 12", "len(blobs) == 30"),
        ("immutable_0001_0006", "immutable_0001_0010"),
        ('== "0008_quarantine"', '== "0011_hardening"'),
    ):
        source = replace_once(source, before, after)
    exec(  # noqa: S102 - pinned audit script
        compile(source, script, "exec"),
        {"__name__": "__main__", "__file__": str(script)},
    )


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError(
            "Only a new disposable PostgreSQL cluster with assertions enabled"
        )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite", choices=["positive", "inventory"], nargs="?", default="positive"
    )
    suite = parser.parse_args().suite
    if suite == "inventory":
        inventory()
    else:
        sys.exit(positive())
