"""Crash, synchronous standby and replay checks on two disposable loopback PG16 instances."""

import json
import os
import secrets
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from time import monotonic, perf_counter, sleep

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from test_adm import Lab, u

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "05-02-04-adm"))
from pitr import restart


def command(cluster, binary, *args, env=None):
    subprocess.run(
        [cluster._bin(binary), *map(str, args)], env=env, check=True,
        capture_output=True, timeout=120,
    )


def ctl(cluster, operation, *args):
    command(cluster, "pg_ctl", operation, "-D", cluster.data, "-w", *args)


def state(db):
    with db.admin(autocommit=True) as conn:
        return conn.execute(
            """SELECT (SELECT count(*) FROM adm.assignment),
                      (SELECT count(*) FROM adm.movement),
                      (SELECT count(*) FROM adm.notice),
                      (SELECT count(*) FROM adm.certificate),
                      (SELECT count(*) FROM adm.receipt WHERE op='commit')"""
        ).fetchone()


def wait_for(check, seconds=45):
    end = monotonic() + seconds
    while not check():
        if monotonic() >= end:
            raise TimeoutError("Expected local replication state was not reached")
        sleep(0.1)


def run(primary, standby):
    template = template_cluster.__wrapped__(primary)
    db = _make_test_database(template, template["template_db"])
    with ExitStack() as stack:
        lab = Lab(db, stack)
        lab.ready()
        editor, reader, reviewer = lab.editor, lab.reader, lab.reviewer
        rev, plan = editor.prepare()
        assert editor.certify(plan)["status"] == "certified"
        proposal = {k: plan[k] for k in ("plan", "stamp", "projection")}
        with db.admin(autocommit=True) as admin:
            assert [
                admin.execute("SELECT current_setting(%s)", (key,)).fetchone()[0]
                for key in ("fsync", "synchronous_commit", "full_page_writes")
            ] == ["on", "on", "on"]
        initial = state(db)
        assert initial == (0, 0, 0, 0, 0)
        # All SQL writes execute, but the client leaves its transaction open.
        with db.connect("editor", autocommit=False) as inflight:
            unfinished = replace(editor, connection=inflight).command("commit", "after-crash", rev, **proposal)
            assert unfinished["status"] == "published"
            assert state(db) == initial
            start = perf_counter()
            ctl(primary, "stop", "-m", "immediate")
            try:
                inflight.execute("SELECT 1")
            except psycopg.OperationalError:
                pass
            else:
                raise AssertionError("Open transaction survived the crash")
    restart(primary, "")
    assert state(db) == initial
    first_recovery = perf_counter() - start
    with db.connect("editor", autocommit=True) as conn:
        client = replace(editor, connection=conn)
        published = client.command("commit", "after-crash", rev, **proposal)
        assert published["status"] == "published"
        certificate = client.read("certificate", published["certificate"])
        outbox = client.read("outbox")
    assert state(db) == (1, 2, 2, 1, 1)
    start = perf_counter()
    ctl(primary, "stop", "-m", "immediate")
    restart(primary, "")
    with db.connect("editor", autocommit=True) as conn:
        client = replace(editor, connection=conn)
        assert client.command("commit", "after-crash", rev, **proposal) == published
        assert client.read("certificate", published["certificate"]) == certificate
        assert client.read("outbox") == outbox and state(db) == (1, 2, 2, 1, 1)
    second_recovery = perf_counter() - start

    password = secrets.token_urlsafe(24)
    with db.admin(autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE adm_drill_replication REPLICATION LOGIN PASSWORD {}").format(
            sql.Literal(password)
        ))
    replication = make_conninfo(
        host="127.0.0.1", port=primary.port, user="adm_drill_replication",
        application_name="adm_standby", connect_timeout=5,
    )
    standby.base.mkdir()
    start = perf_counter()
    command(primary, "pg_basebackup", "-D", standby.data, "-d", replication, "-w",
            "-R", "-X", "stream", "-c", "fast", env={**os.environ, "PGPASSWORD": password})
    command(primary, "pg_verifybackup", standby.data)
    standby_setup = perf_counter() - start
    with (standby.data / "postgresql.conf").open("a", encoding="ascii") as config:
        config.write(f"\nport={standby.port}\n")
    with (standby.base / "startup.log").open("w", encoding="utf-8") as log:
        subprocess.run(
            [standby._bin("pg_ctl"), "start", "-D", str(standby.data), "-l", str(standby.log), "-w"],
            env={**os.environ, "PGPASSWORD": password}, check=True, stdout=log,
            stderr=subprocess.STDOUT, timeout=120,
        )
    with db.admin(autocommit=True) as admin:
        wait_for(lambda: admin.execute(
            "SELECT EXISTS(SELECT FROM pg_stat_replication WHERE application_name='adm_standby' AND state='streaming')"
        ).fetchone()[0])
        admin.execute("ALTER SYSTEM SET synchronous_standby_names='FIRST 1 (adm_standby)'")
        admin.execute("SELECT pg_reload_conf()")
        wait_for(lambda: admin.execute(
            "SELECT EXISTS(SELECT FROM pg_stat_replication WHERE application_name='adm_standby' AND sync_state='sync')"
        ).fetchone()[0])
    withdrawal = {"certificate": published["certificate"], "person": u(101), "decision": lab.decision}
    with db.connect("reviewer", autocommit=True) as conn:
        conn.execute("SET statement_timeout='15s'")
        returned = replace(reviewer, connection=conn).command(
            "withdraw", "sync-withdraw", published["revision"], **withdrawal
        )
        assert returned["status"] == "released"
    with db.connect("editor", autocommit=True) as conn:
        before = replace(editor, connection=conn).read("outbox")
    with db.connect("reader", autocommit=True) as conn:
        balance = replace(reader, connection=conn).read("balance")
        assert balance["funds"][0]["used"] == 0
    expected = state(db)
    start = perf_counter()
    ctl(primary, "stop", "-m", "immediate")
    assert not (primary.data / "postmaster.pid").exists()
    ctl(standby, "promote")
    recovered = _make_test_database({**template, "cluster": standby}, db.database)
    recovered = replace(recovered, admin_dsn=make_conninfo(db.admin_dsn, port=standby.port))
    with recovered.admin(autocommit=True) as admin:
        assert not admin.execute("SELECT pg_is_in_recovery()").fetchone()[0]
        assert admin.execute("SELECT count(*) FROM pg_stat_wal_receiver").fetchone()[0] == 0
    assert state(recovered) == expected
    with recovered.connect("reader", autocommit=True) as conn:
        assert replace(reader, connection=conn).read("balance") == balance
    with recovered.connect("editor", autocommit=True) as conn:
        client = replace(editor, connection=conn)
        assert client.read("outbox") == before
        assert client.read("certificate", published["certificate"]) == certificate
    with recovered.connect("reviewer", autocommit=True) as conn:
        client = replace(reviewer, connection=conn)
        assert client.command("withdraw", "sync-withdraw", published["revision"], **withdrawal) == returned
    assert state(recovered) == expected
    with recovered.connect("reviewer", autocommit=True) as conn:
        conn.execute("SET statement_timeout='5s'")
        assert replace(reviewer, connection=conn).command(
            "prepare", "after-promotion", returned["revision"], decision=lab.decision, case=u(990),
        )["revision"] == returned["revision"] + 1
    return {
        "input": "synthetic", "postgres": "16.12", "durable_settings": True,
        "inflight_transaction_fully_rolled_back": True,
        "acknowledged_assignment_and_right_spend_survived_restart": True,
        "replay_equal_after_restart_and_promotion": True,
        "crash_to_clean_read_seconds": round(first_recovery, 3),
        "crash_to_verified_replay_seconds": round(second_recovery, 3),
        "standby_base_and_verify_seconds": round(standby_setup, 3),
        "fenced_source_to_promoted_verified_seconds": round(perf_counter() - start, 3),
        "sync_acknowledged_withdrawal_survived_promotion": True,
        "new_command_committed_on_promoted_standby": True,
        "synchronous_standbys": 1, "same_host_and_storage_environment": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm-crash-") as directory:
        primary = DisposableCluster(Path(directory) / "primary")
        standby = DisposableCluster(Path(directory) / "standby")
        try:
            assert primary.port != standby.port
            primary.start()
            report = run(primary, standby)
        finally:
            try:
                standby.stop()
            finally:
                primary.stop()
    print(json.dumps(report, indent=2))
