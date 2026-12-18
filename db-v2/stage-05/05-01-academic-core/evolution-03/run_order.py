"""Run one whole product suite in a disposable local cluster, one process per order."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path, help="product repository root")
    parser.add_argument("order", choices=("normal", "repeat", "reverse", "shuffle"))
    parser.add_argument("--seed", type=int, default=513)
    args = parser.parse_args()
    root = args.product.resolve(strict=True)
    package = root / "backend/db_v2"
    assert (package / "tests/conftest.py").is_file()
    env = os.environ.copy()
    for name in ("DATABASE_URL", "AUDIT_ADMIN_DSN", "AUDIT_TEMPLATE_DB", "ANDROMEDA_DB2_URL",
                 "PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        env.pop(name, None)
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", ANDROMEDA_PRODUCT_ROOT=str(root),
               PYTHONPATH=os.pathsep.join((str(package), str(Path(__file__).resolve().parent))))
    cmd = [sys.executable, "-m", "pytest", "-vv"]
    if args.order in ("reverse", "shuffle"):
        cmd += ["-p", "order_0513", "--order-0513", args.order, "--seed-0513", str(args.seed)]
    # Only the test fixture may remove its own cluster directory. Do not
    # recursively remove the enclosing directory if a shutdown failed.
    session = tempfile.mkdtemp(prefix="suite-", dir=env.get("ANDROMEDA_DB2_TMP"))
    env.update(ANDROMEDA_DB2_TMP=session, TEMP=session, TMP=session)
    try:
        return subprocess.call([*cmd, "tests"], cwd=package, env=env)
    finally:
        try:
            Path(session).rmdir()
        except OSError:
            print("Temporary suite files retained for inspection", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
