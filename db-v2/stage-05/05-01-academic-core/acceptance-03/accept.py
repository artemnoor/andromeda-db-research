"""Run 21 historical contracts or inventory with explicit versioned pins."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE / "remediation-02"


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
            '"0008_quarantine", "0009_contracts", "0010_snapshot", "0011_hardening", "0012_extension", "0013_registry", "0014_manifest", "0015_receipts", "0016_dependencies", "0017_temporal_basis",',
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
            replace_once(
                replace_once(test.read_text(encoding="utf-8"), old, new),
                '"cls", "prg", "pub"]',
                '"cls", "prg", "pub", "ext"]',
            ),
            encoding="utf-8",
            newline="\n",
        )
        # 0012 tightens F-08. A changed manifest requires BOTH a new
        # validation key and a new decision. Keep all original assertions.
        concurrency = root / "test_reaudit_concurrency.py"
        before = "        second = rc.execute("
        after = """        stale = _err(lambda: rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'f08-val-key-stale')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ))
        assert stale.sqlstate == "23514" and "release_decision_stale" in _txt(stale), _txt(stale)
        dec = H.create_decision(db, org, "publish", rid)
        second = rc.execute("""
        concurrency.write_text(
            replace_once(concurrency.read_text(encoding="utf8"), before, after),
            encoding="utf8",
            newline="\n",
        )
        # Both omitted historical cases positively assert the old defect.
        # Fail if the run loses, skips or duplicates any expected test name.
        expected = json.loads(
            (STAGE / "hardening-03/results/positive.json").read_text(encoding="utf8")
        )
        assert len(expected) == 21 and set(expected.values()) == {"PASSED"}
        (root / "expected_tests.py").write_text(
            "EXPECTED = "
            + repr(sorted(expected))
            + "\n"
            + """passed = []
def pytest_runtest_logreport(report):
    if report.when == "call" and report.passed and not hasattr(report,"wasxfail"):
        passed.append(report.nodeid.split("::")[-1])

def pytest_sessionfinish(session,exitstatus):
    if not exitstatus and sorted(passed) != EXPECTED:
        print("Unexpected acceptance test list",sorted(passed))
        session.exitstatus=1
""",
            encoding="utf8",
        )

        return subprocess.call(
            [
                sys.executable,
                "-m",
                "pytest",
                "-vv",
                "-p",
                "expected_tests",
                "-p",
                "no:cacheprovider",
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


if __name__ == "__main__":
    if not __debug__ or any(
        os.getenv(k)
        for k in (
            "AUDIT_ADMIN_DSN",
            "AUDIT_TEMPLATE_DB",
            "DATABASE_URL",
            "ANDROMEDA_DB2_URL",
        )
    ):
        raise RuntimeError(
            "Only a new disposable PostgreSQL cluster with assertions enabled"
        )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite", choices=["positive", "inventory"], nargs="?", default="positive"
    )
    suite = parser.parse_args().suite
    if suite == "inventory":
        from inventory import inventory

        inventory()
    else:
        sys.exit(positive())
