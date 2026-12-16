"""Restore the typed academic release and its guarded reader after controlled WAL replay."""
import re
import shutil
import time

from integrated042 import ORG, CHANNEL, STAGE, activate, isolated, json, project, read, rejected, setup, success
from recovery import await_promotion, cli, restore_copy


def state(conn):
    sql = {
        "manifests": "SELECT version,digest FROM r041.release ORDER BY version",
        "head": "SELECT version FROM r041.release_head",
        "projection": "SELECT version,components FROM r041.projection",
        "evidence_digests": "SELECT id,digest FROM r041.evidence ORDER BY id",
        "typed_receipts": "SELECT revision,digest FROM r042.receipt ORDER BY revision",
        "official_row_anchor": "SELECT subject,quantity,canonical_digest FROM r042.pool_row_anchor",
    }
    return {key: conn.execute(query).fetchall() for key, query in sql.items()}


def run(cluster):
    with cluster.connect(autocommit=True) as control:
        sessions, rows, _, _ = setup(cluster, control)
        activate(sessions, "official-slice", "early")
        project(sessions, "early")
        expected_initial = state(control)
        dump = cluster.base / "typed.dump"
        cli(cluster, "pg_dump", "-Fc", "-f", dump, "postgres")
        control.execute("CREATE DATABASE typed_restore")
        start = time.perf_counter()
        cli(cluster, "pg_restore", "--exit-on-error", "-d", "typed_restore", dump)
        with cluster.connect(db="typed_restore") as recovered:
            assert state(recovered) == expected_initial
        logical = time.perf_counter() - start
        backup = cluster.base / "typed-backup"
        cli(cluster, "pg_basebackup", "-D", backup, "-X", "stream", "-c", "fast")
        cluster.command("pg_verifybackup", backup)
        control.execute("SELECT pg_switch_wal()")
        activate(sessions, "changed-fixture", "middle")
        project(sessions, "middle")
        activate(sessions, "official-slice", "return")
        project(sessions, "return")
        expected = state(control)
        view = read(sessions, "official-slice")
        lsn, segment, target_at = success(control, """WITH t AS MATERIALIZED
              (SELECT pg_create_restore_point('stage04_target') AS p,clock_timestamp() AS ts)
              SELECT p::text,pg_walfile_name(p),ts FROM t""")
        with sessions.connect("reviewer") as reviewer:
            reviewer.execute("SELECT a041.revoke_release(%s,%s,'official-slice')", (ORG, CHANNEL))
        after_revoke = success(control, "SELECT clock_timestamp()")[0]
        assert read(sessions, "official-slice")["status"] == "stale"
        control.execute("SELECT pg_switch_wal()")
        archive = cluster.base / "typed-wal"
        archive.mkdir()
        for item in (cluster.data / "pg_wal").iterdir():
            if item.is_file() and re.fullmatch(r"[0-9A-F]{24}", item.name):
                shutil.copyfile(item, archive / item.name)
        assert not (backup / "pg_wal" / segment).exists()
        target = restore_copy(cluster, backup, archive, "typed-pitr")
        start = time.perf_counter()
        try:
            target.start()
            await_promotion(target, expected, state)
            pitr = time.perf_counter() - start
            sessions.cluster = target
            assert read(sessions, "official-slice") == view
            with sessions.connect("reader") as reader:
                query = "SELECT a041.narrow_pool(%s,'official-slice',%s)"
                assert success(reader, query, (ORG, rows["pool"][1]["external_key"]))[0]["value"] == 2
                assert rejected(reader, "SELECT * FROM r042.pool_row_anchor")["sqlstate"] == "42501"
            with target.connect(autocommit=True) as conn:
                conn.execute("DELETE FROM r041.projection")
            assert read(sessions, "official-slice") == {"status": "not_ready"}
            with sessions.connect("projector") as projector:
                assert success(projector, "SELECT a041.rebuild_projection(%s,%s)", (ORG, CHANNEL))[0] == "official-slice"
            assert read(sessions, "official-slice") == view
        finally:
            if (target.data / "postmaster.pid").exists():
                target.stop()
        return {"logical_bytes": dump.stat().st_size, "logical_rto_seconds": logical,
                "pitr_rto_seconds": pitr, "pitr_target_lsn": lsn, "controlled_rpo_transactions": 1,
                "controlled_target_to_later_commit_seconds": (after_revoke - target_at).total_seconds(),
                "live_source_revoked_before_restore": True, "typed_receipts_manifests_source_digests_parity": True,
                "restored_scram_reader_only": True, "narrow_pool_after_restore": 2, "rebuild_parity": True}


if __name__ == "__main__":
    with isolated() as fresh:
        result = run(fresh)
    (STAGE / "raw-results/recovery042.json").write_text(json.dumps(result, indent=2) + "\n",
                                                       encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))
