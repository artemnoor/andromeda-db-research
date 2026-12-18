"""Crash the pinned 0010 adapter, migrate, and recover the same import.

Run with Python from the product checkout's backend/db_v2 directory.
Only the product's disposable PostgreSQL test fixtures are used.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = "b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0"
ADAPTER = "backend/db_v2/andromeda_db2/adapters/bmstu.py"


def main() -> int:
    product_db = Path.cwd()
    if (
        not (product_db / "tests/conftest.py").is_file()
        or not (product_db.parents[1] / ADAPTER).is_file()
    ):
        raise SystemExit("Run from the product checkout's backend/db_v2 directory")
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    env["PYTHONPATH"] = os.pathsep.join(map(str, (product_db, product_db / "tests")))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    old = subprocess.check_output(["git", "show", f"{BASE}:{ADAPTER}"], cwd=product_db)
    with tempfile.TemporaryDirectory(dir=env.get("ANDROMEDA_DB2_TMP")) as temp:
        target = Path(temp) / "test_old_recovery.py"
        target.write_bytes(Path(__file__).read_bytes())
        target.with_name("old_ingest_adapter.py").write_bytes(old)
        return subprocess.call(
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-vv",
                str(target),
            ],
            cwd=product_db,
            env=env,
        )


if __name__ == "__main__":
    raise SystemExit(main())


if __name__ != "__main__":
    import old_ingest_adapter
    import pytest
    from auth_helpers import setup_org_roles
    from conftest import pg_cluster as pg_cluster  # noqa: PLC0414 - pytest fixture
    from conftest import (
        template_cluster as template_cluster,  # noqa: PLC0414 - pytest fixture
    )
    from test_0512_legacy import _upgrade
    from test_0512_legacy import legacy as legacy  # noqa: PLC0414 - pytest fixture

    from andromeda_db2.adapters.bmstu import (
        BMSTU_ORGANIZATION_ID,
        import_academic_slice,
    )


@pytest.mark.parametrize("with_duplicate", [False, True])
def test_legacy_recovery(legacy, with_duplicate):
    db = legacy
    _upgrade(db.migrator_dsn, db.database, "0010_snapshot")
    roles = setup_org_roles(db, BMSTU_ORGANIZATION_ID)
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
    ):
        duplicates = []

        class Interrupted:
            autocommit = True
            info = i.info
            closed = False
            transaction = i.transaction

            def execute(self, sql, params):
                # A pre-existing independent candidate has precisely the
                # same input as the later, explicitly accepted claim.
                if with_duplicate and "prv.record_claim" in sql and not duplicates:
                    duplicates.append(i.execute(sql, params).fetchone()[0])
                cursor = i.execute(sql, params)
                if "ing.quarantine_row" in sql:
                    raise RuntimeError("interrupted after commit")
                return cursor

        def run(conn):
            adapter = (
                old_ingest_adapter.import_academic_slice
                if conn is not i
                else import_academic_slice
            )
            return adapter(
                product_root=Path.cwd().parents[1],
                importer_conn=conn,
                importer_token=roles["importer"]["token"],
                editor_conn=e,
                editor_token=roles["editor"]["token"],
                reviewer_conn=r,
                reviewer_token=roles["reviewer"]["token"],
            )

        with pytest.raises(RuntimeError, match="interrupted after commit"):
            run(Interrupted())
        assert not i.execute(
            "select 1 from pg_locks where pid=pg_backend_pid() and locktype='advisory'"
        ).fetchall()
        with db.admin() as c:
            rid, qid = c.execute("select run_id,id from ing.quarantine_item").fetchone()
        _upgrade(db.migrator_dsn, db.database, "head")
        result = run(i)
        assert result["resumed"] and result["run_id"] == str(rid)
        assert (
            len(result["quarantine_ids"]) == 21 and str(qid) in result["quarantine_ids"]
        )
        assert result["counts"]["canonical_total"] == 389
        assert len(result["finish_result"]["receipt"]["input_artifacts"]) == 7
        assert run(i)["finish_result"] == result["finish_result"]
        with db.admin() as c:
            assert c.execute("select count(*) from ing.ingestion_run").fetchone() == (
                1,
            )
            assert c.execute("select count(*) from prv.observation").fetchone() == (
                412,
            )
            assert len(duplicates) == int(with_duplicate)
            if with_duplicate:
                assert not c.execute(
                    "SELECT FROM prv.accepted_fact_claim WHERE claim_id=%s",
                    (duplicates[0],),
                ).fetchall()
            assert c.execute("select count(*) from prv.claim").fetchone() == (
                1459 + len(duplicates),
            )
            assert c.execute("select count(*) from prv.evidence_link").fetchone() == (
                1459,
            )
            assert c.execute("select count(*) from prv.accepted_fact").fetchone() == (
                1459,
            )
