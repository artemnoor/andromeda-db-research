"""Upgrade a populated 0022 campaign while retaining earlier artifacts."""

import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from test_adm import Lab, application, manifest
from test_adm_0023 import statistics_row
from test_remediation_migration_upgrade import _upgrade


def stored_state(db):
    with db.admin() as conn:
        return [
            conn.execute(f"SELECT to_jsonb(row) FROM adm.{table} row").fetchall()
            for table in ("campaign", "admission_statistic", "assignment",
                          "certificate", "movement", "receipt", "notice")
        ]


def run(cluster):
    template = template_cluster.__wrapped__(cluster)
    name = "andromeda_db2_test_adm_upgrade"
    initial = cluster.bootstrap(name)
    db = _make_test_database({**template, "migrator_password": initial["migrator_password"]}, name)
    _upgrade(db.migrator_dsn, db.database, "0022_adm_exam_evidence")
    with ExitStack() as stack:
        lab = Lab(db, stack)
        catalog = manifest(lab.org)
        catalog["statistics"] = [statistics_row(1, 0), statistics_row(2, 1, score=220)]
        lab.setup(catalog)
        lab.packet(application(101, 7, 90), 1, 0)
        lab.seal(40, 1, 1)
        lab.seal(41, 0, 2)
        rev, plan = lab.editor.prepare()
        published = lab.editor.commit("before-upgrade", rev, plan)
        assert published["status"] == "published"
        balance = lab.reader.read("balance")
        outbox = lab.editor.read("outbox")
        assert [x["admitted"] for x in lab.reader.read("statistics")] == [0, 1]
        old = stored_state(db)
        for _ in range(2):
            _upgrade(db.migrator_dsn, db.database, "head")
        with db.admin() as conn:
            assert conn.execute("SELECT version_num FROM db2_meta.alembic_version_db2").fetchone()[0] == (
                "0023_adm_disclosure"
            )
        assert stored_state(db) == old
        assert lab.editor.commit("before-upgrade", rev, plan) == published
        assert stored_state(db) == old
        assert lab.reader.read("balance") == balance and lab.editor.read("outbox") == outbox
        assert [x["admitted"] for x in lab.reader.read("statistics")] == [0]
    return {
        "source": "synthetic 0022 with a published allocation", "head": "0023_adm_disclosure",
        "repeated_migration_and_original_command_equal": True, "persisted_rows_equal": True,
        "balance_and_outbox_equal": True, "legacy_empty_marker_retained": True, "unsafe_statistic_withheld": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm-upgrade-") as directory:
        cluster = DisposableCluster(Path(directory))
        try:
            cluster.start()
            report = run(cluster)
        finally:
            cluster.stop()
    print(json.dumps(report, indent=2))
