"""Diagnostic only: apply the reviewed Alembic chain to a disposable PG17 copy.

The service enforces PostgreSQL 16. This helper is ONLY for a disposable local
PG17 cluster/database (e.g. audit_schema_dev on 127.0.0.1:55435) to inspect
the head schema. It monkeypatches verify_server_identity in memory; it does NOT
modify repository files and must never be used against production.

Environment expected:
  ACADEMIC_DATA_ENV=development
  ACADEMIC_DATA_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:55435/audit_schema_dev
Run from the repository root using its Python environment with packages installed.
"""
from __future__ import annotations

import sys

import andromeda_db.connection as connection


def _patched_verify(conn, settings):  # type: ignore[no-untyped-def]
    return {
        "database_name": settings.database_name,
        "database_host": settings.database_host or "<local>",
        "server_major": 17,
        "patched_for_schema_probe": True,
    }


def main() -> int:
    connection.verify_server_identity = _patched_verify
    from alembic import command
    from andromeda_db.migration_config import build_alembic_config
    from andromeda_db.revisions import current_schema_revision
    from sqlalchemy import create_engine
    import os

    dsn = os.environ.get("ACADEMIC_DATA_DATABASE_URL", "")
    if "127.0.0.1:55435" not in dsn or not dsn.endswith("/audit_schema_dev"):
        print("Refusing: this helper is restricted to disposable audit_schema_dev on 127.0.0.1:55435")
        return 2
    command.upgrade(build_alembic_config(), "head")
    engine = create_engine(dsn.replace("+psycopg", "+psycopg"))
    print("MIGRATION_OK revision=", current_schema_revision(engine))
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
