"""Run positive re-audit contracts from a temporary copy. Originals stay intact."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parents[1]
AUDIT = HERE.parent / "re-audit/reproduction-tests"


def main():
    if os.environ.get("AUDIT_ADMIN_DSN"):
        raise RuntimeError("Only a new disposable PostgreSQL cluster is permitted")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for f in AUDIT.glob("*.py"):
            (root / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        patch = HERE / "regression-tests/acceptance.patch"
        subprocess.run(["git", "apply", "--whitespace=error", "-"], cwd=root, check=True,
                       input=patch.read_text(encoding="utf-8").encode())
        # The old migration and NF-08 tests deliberately assert the defects.
        # Their replacements are test_0512_legacy and test_coverage.
        args = [sys.executable, "-m", "pytest", "-vv", "--tb=short",
                "--ignore=test_reaudit_migration_upgrade.py", "-k", "not test_nf08_validate_idempotency_ignores",
                ".", str(HERE / "regression-tests/test_coverage.py")]
        return subprocess.call(args, cwd=root)


if __name__ == "__main__":
    sys.exit(main())
