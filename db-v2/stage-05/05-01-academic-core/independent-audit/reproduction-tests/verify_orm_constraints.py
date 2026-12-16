"""Compare SQLAlchemy metadata with physical constraints/indexes (independent audit)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auditlib as L


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    env = L.AuditEnv()
    db = env.new_db()
    try:
        sys.path.insert(0, str(L.product_root() / "backend" / "db_v2"))
        from andromeda_db2.models import Base
        from sqlalchemy import CheckConstraint, UniqueConstraint
        out = {"orm_constraint_counts": {}, "mismatches": []}
        with db.admin() as admin:
            for t in Base.metadata.tables.values():
                key = f"{t.schema}.{t.name}"
                orm_checks = sum(1 for c in t.constraints if isinstance(c, CheckConstraint))
                orm_uniq = sum(1 for c in t.constraints if isinstance(c, UniqueConstraint))
                orm_idx = len(t.indexes)
                row = admin.execute("""
                    SELECT
                      (SELECT count(*) FROM pg_constraint WHERE conrelid=cl.oid AND contype='c'),
                      (SELECT count(*) FROM pg_constraint WHERE conrelid=cl.oid AND contype='u'),
                      (SELECT count(*) FROM pg_index WHERE indrelid=cl.oid)
                    FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                    WHERE n.nspname=%s AND cl.relname=%s
                """, (t.schema, t.name)).fetchone()
                db_checks, db_uniq, db_idx = row
                out["orm_constraint_counts"][key] = {
                    "checks": orm_checks, "unique": orm_uniq, "indexes": orm_idx,
                    "db_checks": db_checks, "db_unique": db_uniq, "db_indexes": db_idx,
                }
                if orm_checks != db_checks or orm_uniq != db_uniq or orm_idx != db_idx:
                    out["mismatches"].append({
                        "table": key,
                        "check": [db_checks, orm_checks],
                        "unique": [db_uniq, orm_uniq],
                        "indexes": [db_idx, orm_idx],
                    })
        text = json.dumps(out, indent=2)
        if args.output:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            Path(args.output).write_text(text, encoding="utf-8")
        print(text)
    finally:
        env.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
