"""Verify that ADM write access remains closed until redundancy is rebuilt."""

import json
import os
import sys
import tempfile
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from time import perf_counter

from psycopg import sql
from psycopg.conninfo import make_conninfo

stage09 = Path(__file__).resolve().parents[1] / "05-02-09-adm"
sys.path.insert(0, str(stage09))
from acceptance import (DB, AdmissionFixture, assert_connection_rejected, connect_to, create_database,
                        database_state, make_org, route, u)
from topology import Lab, PGDATA, WORK, wait_for

from remediation_helpers import add_full_dataset, publish_release

GUARD = (
    "local all all peer\n"
    "hostnossl all all all reject\n"
    "hostnossl replication all all reject\n"
    "hostssl all postgres all scram-sha-256\n"
    "hostssl replication adm529_replication all scram-sha-256\n"
    "host all all all reject\n"
)


def new_db(lab, alias, network, *, fenced=False):
    node = lab.node(alias, network, pg=True, mounts=[(lab.volume(alias), PGDATA, False)])
    node.pki()
    node.pgconf()
    ordinary_rules = node.pg("cat", f"{WORK}/pg_hba.conf").stdout
    config = node.pg("cat", f"{WORK}/postgresql.conf").stdout
    # Keep the quorum requirement on the prospective primary before it starts.
    config += "\nsynchronous_standby_names='FIRST 1 (adm_standby)'\n" if fenced else ""
    node.text("postgresql.conf", config + "\ninclude '/work/write-route.conf'\n")
    node.text("write-route.conf", f"default_transaction_read_only={'on' if fenced else 'off'}\n")
    if fenced:
        node.text("pg_hba.conf", GUARD)
    return node, ordinary_rules


def sync_peer(conn):
    return conn.execute(
        """SELECT count(*) FROM pg_stat_replication r JOIN pg_stat_ssl s USING(pid)
           WHERE r.application_name='adm_standby' AND r.sync_state='sync'
             AND r.state='streaming' AND s.ssl"""
    ).fetchone()[0] == 1


def stop_node(lab, node):
    lab.docker("stop", "--time", "0", node.container)
    assert lab.docker("inspect", "--format", "{{.State.Running}}", node.container).stdout.strip() == "false"


def promote(node):
    node.pg("pg_ctl", "-D", PGDATA, "-w", "-t", "20", "promote")
    with node.admin(DB) as conn:
        assert conn.execute("SELECT NOT pg_is_in_recovery()").fetchone()[0]
        assert conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"


def assert_application_fenced(db, node):
    assert_connection_rejected(make_conninfo(node.admin_dsn(DB), target_session_attrs="read-write"), "read-only")
    isolated = connect_to(db, node)
    for role, dsn in isolated.role_dsns.items():
        if role in {"importer", "editor", "reviewer", "reader", "service"}:
            assert_connection_rejected(dsn, "pg_hba.conf rejects connection")


def open_after_rebuild(node, ordinary_rules):
    with node.admin(DB) as conn:
        assert sync_peer(conn)
        assert conn.execute("SHOW synchronous_commit").fetchone()[0] == "on"
        node.text("pg_hba.conf", ordinary_rules)
        node.text("write-route.conf", "default_transaction_read_only=off\n")
        conn.execute("SELECT pg_reload_conf()")
    with node.admin(DB) as conn:
        wait_for(lambda: conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "off")
        assert sync_peer(conn)


def ledger(node):
    # A supervisor can reconcile the read-only copy while all app roles stay fenced.
    with node.admin(DB) as conn:
        return [
            conn.execute(
                sql.SQL("SELECT to_jsonb(x) FROM {}.{} x ORDER BY to_jsonb(x)::text").format(
                    sql.Identifier(schema), sql.Identifier(table),
                )
            ).fetchall()
            for schema, table in (
                ("adm", "assignment"), ("adm", "movement"), ("adm", "withdrawal"),
                ("adm", "certificate"), ("adm", "notice"), ("adm", "receipt"),
                ("pub", "release_activation"),
            )
        ]


def run(lab, stack):
    net = lab.network("rejoin")
    first, _ = new_db(lab, "first", net)
    second, second_rules = new_db(lab, "second", net, fenced=True)
    first.init()
    db = create_database(lab, first)
    org = make_org(db, "adm5210")
    dataset = add_full_dataset(db, org, label="adm5210")
    academic = publish_release(db, org, dataset["components"], key="adm5210-redundancy")
    adm = AdmissionFixture(db, stack, org)
    adm.ready()
    with first.admin() as conn:
        conn.execute(sql.SQL("CREATE ROLE adm529_replication REPLICATION LOGIN PASSWORD {}").format(
            sql.Literal(lab.replication_password)
        ))
    second.replica_from(first)
    with first.admin(DB) as conn:
        conn.execute("ALTER SYSTEM SET synchronous_standby_names='FIRST 1 (adm_standby)'")
        conn.execute("SELECT pg_reload_conf()")
        wait_for(lambda: sync_peer(conn))
    rev, plan = adm.editor.prepare()
    issued = adm.editor.commit("adm5210-publish", rev, plan)
    assert issued["status"] == "published"
    old_state = database_state(db, adm, issued, academic)
    old_ledger = ledger(first)
    checkpoint = perf_counter()
    stop_node(lab, first)
    promote(second)
    assert_application_fenced(db, second)
    assert ledger(second) == old_ledger

    third, _ = new_db(lab, "third", net, fenced=True)
    third.replica_from(second)
    with second.admin(DB) as conn:
        wait_for(lambda: sync_peer(conn))
    open_after_rebuild(second, second_rules)

    recovered = route(lab, db, first, second)
    assert database_state(recovered, adm, issued, academic) == old_state
    with recovered.connect("editor", autocommit=True) as conn:
        assert replace(adm.editor, connection=conn).commit("adm5210-publish", rev, plan) == issued
    with recovered.connect("reviewer", autocommit=True) as conn:
        client = replace(adm.reviewer, connection=conn)
        out = client.command("withdraw", "adm5210-withdraw", issued["revision"], person=u(101),
                             certificate=issued["certificate"], decision=adm.decision)
        assert out["status"] == "released"
    restored_redundancy_seconds = perf_counter() - checkpoint
    after_state = database_state(recovered, adm, issued, academic)
    assert after_state["records"] == (1, 4, 1, 4, 1, 2)
    after_ledger = ledger(second)

    second_failure = perf_counter()
    stop_node(lab, second)
    promote(third)
    assert_application_fenced(db, third)
    assert ledger(third) == after_ledger
    return {
        **lab.versions(),
        "data": "synthetic",
        "physical_hosts": 1,
        "promotion_did_not_open_adm_without_replacement": True,
        "rejected_app_role_connections_before_quorum": 5,
        "read_write_route_rejected_promoted_but_fenced_node": True,
        "verified_tls_sync_peer_before_reopening": True,
        "reopen_through_original_application_route": True,
        "first_failure_to_rebuild_verified_write_seconds": round(restored_redundancy_seconds, 3),
        "first_and_second_failures_acknowledged_commands_lost": 0,
        "second_failure_to_read_only_reconciliation_seconds": round(perf_counter() - second_failure, 3),
        "app_remained_fenced_after_second_failure": True,
        "compared_ledgers_receipts_and_academic_activation": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions for the drill")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm5210-") as directory:
        with ExitStack() as stack:
            result = run(Lab(directory, os.environ.get("ANDROMEDA_ADM_IMAGE", "andromeda-adm-0529:accepted"), stack), stack)
    print(json.dumps(result, indent=2))
