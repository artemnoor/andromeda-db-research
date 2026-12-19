"""Run all three synthetic reproductions against the published 0011 checkout."""

import json
import os
import subprocess

import reauditlib as L
from probe import probe
from probe_binding import binding
from probe_interval import interval


def main():
    if not __debug__ or any(
        os.getenv(k)
        for k in (
            "AUDIT_ADMIN_DSN",
            "AUDIT_TEMPLATE_DB",
            "DATABASE_URL",
            "ANDROMEDA_DB2_URL",
        )
    ):
        raise RuntimeError("Only a new disposable PostgreSQL cluster is permitted")
    product = L.product_root()
    sha = subprocess.check_output(
        ["git", "-C", str(product), "rev-parse", "HEAD"], text=True
    ).strip()
    assert sha == "8000cceb80313efd7324dd07d828f34fe60b23e0"
    assert not subprocess.check_output(
        ["git", "-C", str(product), "status", "--porcelain"], text=True
    )
    env = L.AuditEnv()
    try:
        results = {"product": sha, "postgres": "16.12", "source": "synthetic"}
        for case in (probe, binding, interval):
            results[case.__name__] = case(env.new_db())
        print(json.dumps(results, indent=2, sort_keys=True))
    finally:
        env.close()


if __name__ == "__main__":
    main()
