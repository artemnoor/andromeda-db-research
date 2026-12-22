"""Reproduce the ADM topology, archive-only recovery and synchronous routing drill."""

import json
import os
import secrets
import sys
import tempfile
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from topology import Lab, PGDATA, REPO, WORK, wait_for

sdk = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(sdk), str(sdk / "tests")]
from helpers import GROUP_FOR_ROLE, LOGIN_ROLES, TestDatabase, run_migrations
from remediation_helpers import add_full_dataset, make_org, publish_release
from test_adm import Lab as AdmissionFixture
from test_adm import u

from andromeda_db2 import __version__, operations_publication as pub
from andromeda_db2.bootstrap import bootstrap_database, create_test_login

DB = "andromeda_db2_test_adm529"


def create_database(lab, primary):
    migrator_password = secrets.token_urlsafe(27)
    lab.secret_values.append(migrator_password)
    admin = primary.admin_dsn()
    initial = bootstrap_database(admin, DB, "test", migrator_password)
    assert conninfo_to_dict(initial["migrator_dsn"].replace("postgresql+psycopg://", "postgresql://"))[
        "sslmode"] == "verify-full"
    migration = run_migrations(initial["migrator_dsn"], DB)
    if migration.returncode:
        message = migration.stderr[-2500:]
        for value in lab.secret_values:
            message = message.replace(value, "<redacted>")
        raise RuntimeError(f"DB 2.0 migration failed: {message}")
    roles = {}
    for role, name in LOGIN_ROLES.items():
        password = secrets.token_urlsafe(26)
        lab.secret_values.append(password)
        roles[role], _ = create_test_login(admin, DB, name, GROUP_FOR_ROLE[role], password)
        options = conninfo_to_dict(roles[role])
        assert options["sslmode"] == "verify-full" and options["channel_binding"] == "require"
    return TestDatabase(primary.admin_dsn(DB), DB, roles, initial["migrator_dsn"])


def assert_connection_rejected(dsn, error_text=None):
    try:
        with psycopg.connect(dsn):
            pass
    except psycopg.OperationalError as exc:
        if error_text is not None:
            assert error_text in str(exc)
    else:
        raise AssertionError("The invalid TLS or routing configuration connected")


def route(lab, db, primary, standby):
    return replace(db, admin_dsn=lab.route(primary, standby, db.admin_dsn),
                   role_dsns={key: lab.route(primary, standby, dsn) for key, dsn in db.role_dsns.items()})


def connect_to(db, node):
    return replace(db, admin_dsn=node.admin_dsn(DB),
                   role_dsns={key: make_conninfo(dsn, port=node.port) for key, dsn in db.role_dsns.items()})


def tls_rejects_plaintext_and_wrong_name(primary):
    dsn = primary.admin_dsn()
    assert_connection_rejected(make_conninfo(dsn, sslmode="disable", channel_binding="disable"),
                               "pg_hba.conf rejects connection")
    assert_connection_rejected(make_conninfo(dsn, host="invalid-adm529.test", hostaddr="127.0.0.1"),
                               "does not match host name")
    with primary.admin() as conn:
        using_tls, protocol = conn.execute(
            "SELECT ssl,version FROM pg_stat_ssl WHERE pid=pg_backend_pid()"
        ).fetchone()
        assert using_tls and protocol in {"TLSv1.2", "TLSv1.3"}
    return protocol


def database_state(db, adm, issued, academic):
    with db.admin(autocommit=True) as conn:
        assert conn.execute("SELECT version_num FROM db2_meta.alembic_version_db2").fetchone()[0] == (
            "0023_adm_disclosure"
        )
        records = conn.execute(
            """SELECT (SELECT count(*) FROM adm.assignment),
                      (SELECT count(*) FROM adm.movement),
                      (SELECT count(*) FROM adm.withdrawal),
                      (SELECT count(*) FROM adm.notice),
                      (SELECT count(*) FROM adm.certificate),
                      (SELECT count(*) FROM adm.receipt WHERE op IN ('commit','withdraw'))"""
        ).fetchone()
    with db.connect("reader", autocommit=True) as reader:
        balance = replace(adm.reader, connection=reader).read("balance")
        payload = pub.read_active_release(reader, adm.reader.token, adm.owner, "academic")
        proof = pub.verify_release(reader, adm.reader.token, academic["release_id"])
        assert proof["valid"] and proof["coverage_verified"] and proof["integrity_verified"]
        assert payload["id"] == academic["release_id"]
    with db.connect("editor", autocommit=True) as editor:
        client = replace(adm.editor, connection=editor)
        cert = client.read("certificate", issued["certificate"])
        events = client.read("outbox")
    return {"records": records, "balance": balance, "academic": payload, "certificate": cert, "outbox": events}


def archived(conn, wal):
    entry = conn.execute("SELECT last_archived_wal FROM pg_stat_archiver").fetchone()[0]
    return entry is not None and len(entry) == 24 and entry >= wal


def mark(conn, name):
    lsn = conn.execute("SELECT pg_create_restore_point(%s)::text", (name,)).fetchone()[0]
    return conn.execute("SELECT pg_walfile_name(%s::pg_lsn)", (lsn,)).fetchone()[0]


def backup_fixture(lab, db, primary, standby):
    with primary.admin() as admin:
        admin.execute(sql.SQL("CREATE ROLE adm529_replication REPLICATION LOGIN PASSWORD {}").format(
            sql.Literal(lab.replication_password)
        ))
    primary.backup("stanza-create")
    primary.backup("check")
    start = perf_counter()
    primary.backup("backup", "--type=full", "--start-fast", timeout=180)
    full_seconds = perf_counter() - start
    meta = json.loads(primary.backup("info", "--output=json").stdout)[0]
    assert meta["cipher"] == "aes-256-cbc" and meta["status"]["code"] == 0
    standby.replica_from(primary)
    with db.admin(autocommit=True) as admin:
        admin.execute("ALTER SYSTEM SET synchronous_standby_names='FIRST 1 (adm_standby)'")
        admin.execute("SELECT pg_reload_conf()")
        wait_for(lambda: admin.execute(
            """SELECT EXISTS(SELECT FROM pg_stat_replication r JOIN pg_stat_ssl s USING(pid)
                WHERE r.application_name='adm_standby' AND r.sync_state='sync'
                  AND r.state='streaming' AND s.ssl)"""
        ).fetchone()[0])
        assert admin.execute("SHOW synchronous_commit").fetchone()[0] == "on"
    return full_seconds


def check_repository_access(lab, repo, primary, network):
    assert repo.run("ls", REPO, user="nobody", check=False).returncode != 0
    assert primary.pg("test", "-d", REPO, check=False).returncode != 0
    outsider = lab.node("unapproved", network)
    outsider.pki()
    outsider.repo_config(repo.alias)
    response = outsider.backup("verify", check=False)
    unauthorized = (response.stdout + response.stderr).lower()
    assert response.returncode != 0 and any(
        text in unauthorized for text in ("access denied", "not authorized")
    ), unauthorized[-650:]


def check_repository_copy(lab, cold):
    assert cold.pg("touch", f"{REPO}/adm529-write-probe", check=False).returncode != 0
    cold.repo_config(password=secrets.token_urlsafe(40))
    cold.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", PGDATA)
    wrong_key = cold.backup("restore", "--type=default", check=False)
    wrong_key_details = (wrong_key.stdout + wrong_key.stderr).lower()
    assert wrong_key.returncode != 0 and any(
        word in wrong_key_details for word in ("decrypt", "cipher", "crypto", "no backup set found")
    )
    assert cold.pg("test", "-f", f"{PGDATA}/PG_VERSION", check=False).returncode != 0
    cold.repo_config()
    cold.backup("verify")


def check_corrupt_clone(lab, recovernet, repo_volume):
    clone_volume = lab.volume("damaged-copy")
    node = lab.node("verify-damaged", recovernet, mounts=[
        (repo_volume, REPO, True), (clone_volume, "/damaged", False),
    ])
    node.run("cp", "-a", "/repo/.", "/damaged/")
    node.run("sh", "-ec",
             'p=$(find /damaged/backup/adm -type f -name "PG_VERSION*" -print -quit); '
             'test -s "$p"; truncate -s 0 "$p"')
    node.repo_config()
    node.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", PGDATA)
    failed = node.backup("--repo1-path=/damaged", "restore", "--type=default", check=False)
    failure = (failed.stdout + failed.stderr).lower()
    assert failed.returncode != 0 and any(
        word in failure for word in ("checksum", "unexpected end", "crypto", "decompress", "invalid header")
    ), failure[-650:]


def check_missing_target(lab, recovernet, repo_volume):
    node = lab.node("unreachable-target", recovernet, pg=True, mounts=[
        (repo_volume, REPO, True), (lab.volume("missing-target"), PGDATA, False),
    ])
    node.pki()
    node.pgconf()
    node.repo_config()
    node.restore("--type=name", "--target=adm529_absent", "--target-action=promote", start=False)
    lab.docker("exec", "-d", "--user", "postgres", node.container, "postgres", "-D", PGDATA,
               "-c", f"config_file={WORK}/postgresql.conf", "-c", "logging_collector=on",
               "-c", f"log_directory={WORK}", "-c", "log_filename=missing_target.log")

    def failed_closed():
        log = node.pg("cat", f"{WORK}/missing_target.log", check=False).stdout
        return "recovery ended before configured recovery target was reached" in log

    wait_for(failed_closed, seconds=30)
    assert_connection_rejected(make_conninfo(node.admin_dsn(DB), target_session_attrs="read-write"))


def main(lab, stack):
    dbnet = lab.network("db")
    backupnet = lab.network("backups", internal=True)
    recovernet = lab.network("recovery")
    repo_volume = lab.volume("repo")
    repo = lab.node("repo", backupnet, mounts=[(repo_volume, REPO, False)])
    repo.pki()
    repo.repo_server()
    primary = lab.node("primary", dbnet, pg=True, mounts=[(lab.volume("primary"), PGDATA, False)])
    standby = lab.node("standby", dbnet, pg=True, mounts=[(lab.volume("standby"), PGDATA, False)])
    for node in (primary, standby):
        lab.docker("network", "connect", "--alias", node.alias, backupnet, node.container)
        node.pki()
        node.pgconf(archive=True)
        node.repo_config(repo.alias)
    primary.init()
    tls = tls_rejects_plaintext_and_wrong_name(primary)
    db = create_database(lab, primary)
    print("Verified TLS and installed the guarded DB 2.0 schema", file=sys.stderr, flush=True)
    org = make_org(db, "adm529")
    dataset = add_full_dataset(db, org, label="adm529")
    academic = publish_release(db, org, dataset["components"], key="adm529-academic")
    assert academic["validation"]["status"] == "passed"
    adm = AdmissionFixture(db, stack, org)
    adm.ready()
    full_seconds = backup_fixture(lab, db, primary, standby)
    rdb = route(lab, db, primary, standby)
    with rdb.admin(autocommit=True) as conn:
        assert conn.execute("SELECT NOT pg_is_in_recovery()").fetchone()[0]
    check_repository_access(lab, repo, primary, backupnet)
    print("Full encrypted backup, synchronous streaming and repository authorization verified",
          file=sys.stderr, flush=True)
    rev, plan = adm.editor.prepare()
    issued = adm.editor.commit("adm529-publish", rev, plan)
    first_ack = perf_counter()
    assert issued["status"] == "published"
    initial = database_state(db, adm, issued, academic)
    assert initial["records"] == (1, 2, 0, 2, 1, 1)
    with db.admin(autocommit=True) as conn:
        marker_wal = mark(conn, "adm529_checkpoint")
        natural_wait_start = perf_counter()
        wait_for(lambda: archived(conn, marker_wal), seconds=75)
        archive_delay = perf_counter() - natural_wait_start

    # Stop access to the repository while leaving synchronous DB replication up.
    lab.docker("network", "disconnect", backupnet, repo.container)
    copy_start = perf_counter()
    sealed = lab.copy_offline_repository(repo_volume, "sealed")
    copy_seconds = perf_counter() - copy_start
    cold = lab.node("archive-restore", recovernet, pg=True, mounts=[
        (sealed, REPO, True), (lab.volume("restored"), PGDATA, False),
    ])
    cold.pki()
    cold.pgconf()
    check_repository_copy(lab, cold)
    print("Natural WAL archive and separately sealed repository copy verified",
          file=sys.stderr, flush=True)
    withdrawal = {"certificate": issued["certificate"], "person": u(101), "decision": adm.decision}
    out = adm.reviewer.command("withdraw", "adm529-withdraw", issued["revision"], **withdrawal)
    assert out["status"] == "released"
    with db.admin(autocommit=True) as conn:
        failed_before = conn.execute("SELECT failed_count FROM pg_stat_archiver").fetchone()[0]
        lost_wal = conn.execute("SELECT pg_walfile_name(pg_current_wal_insert_lsn())").fetchone()[0]
        conn.execute("SELECT pg_switch_wal()")
        wait_for(lambda: conn.execute(
            "SELECT failed_count>%s FROM pg_stat_archiver", (failed_before,),
        ).fetchone()[0], seconds=45)
        assert not archived(conn, lost_wal)
    after_withdraw = database_state(db, adm, issued, academic)
    assert after_withdraw["records"] == (1, 4, 1, 4, 1, 2)

    # Old primary must remain fenced. The same application DSN excludes a read-only target.
    failover_start = perf_counter()
    lab.docker("stop", "--time", "0", primary.container)
    assert lab.docker("inspect", "--format", "{{.State.Running}}", primary.container).stdout.strip() == "false"
    assert_connection_rejected(rdb.admin_dsn, "read-only")
    standby.pg("pg_ctl", "-D", PGDATA, "-w", "-t", "20", "promote")
    assert database_state(rdb, adm, issued, academic) == after_withdraw
    with rdb.connect("reviewer", autocommit=True) as reviewer:
        client = replace(adm.reviewer, connection=reviewer)
        assert client.command("withdraw", "adm529-withdraw", issued["revision"], **withdrawal) == out
        prepared = client.command("prepare", "adm529-after-promotion", out["revision"], decision=adm.decision, case=u(990))
        assert prepared["revision"] == out["revision"] + 1
    ha_rto = perf_counter() - failover_start
    print("Fenced the source and confirmed an ADM write through the original client route",
          file=sys.stderr, flush=True)

    # Archive-only recovery: the recovering node has no route to either DB data volume.
    recovery_start = perf_counter()
    cold.restore("--type=default")
    recovered = connect_to(db, cold)
    wait_for(lambda: is_primary(cold), seconds=30)
    assert database_state(recovered, adm, issued, academic) == initial
    with recovered.connect("editor", autocommit=True) as editor:
        assert replace(adm.editor, connection=editor).commit("adm529-publish", rev, plan) == issued
    with recovered.connect("reviewer", autocommit=True) as rw:
        restored_write = replace(adm.reviewer, connection=rw).command(
            "prepare", "adm529-restored-write", issued["revision"], decision=adm.decision, case=u(992),
        )
        assert restored_write["revision"] == issued["revision"] + 1
    archive_rto = perf_counter() - recovery_start
    backup_copy_age_at_loss = failover_start - first_ack
    check_corrupt_clone(lab, recovernet, sealed)
    check_missing_target(lab, recovernet, sealed)
    print("Archive-only recovery and damaged archive rejection verified", file=sys.stderr, flush=True)

    # Restore archive reachability on the promoted node and prove a new recoverable timeline.
    lab.docker("network", "connect", "--alias", repo.alias, backupnet, repo.container)
    with rdb.admin(autocommit=True) as admin:
        new_wal = mark(admin, "adm529_after_failover_prebackup")
        admin.execute("SELECT pg_switch_wal()")
        wait_for(lambda: archived(admin, new_wal), seconds=85)
        assert new_wal[:8] != marker_wal[:8]
    standby.backup("check", timeout=120)
    standby.backup("backup", "--type=diff", "--start-fast", timeout=180)
    with rdb.admin(autocommit=True) as admin:
        after_backup = mark(admin, "adm529_after_failover")
        admin.execute("SELECT pg_switch_wal()")
        wait_for(lambda: archived(admin, after_backup), seconds=85)
    current = database_state(rdb, adm, issued, academic)
    lab.docker("network", "disconnect", backupnet, repo.container)
    second_copy = lab.copy_offline_repository(repo_volume, "sealed-post-failover")
    lab.docker("network", "connect", "--alias", repo.alias, backupnet, repo.container)
    pitr = lab.node("timeline-restore", recovernet, pg=True, mounts=[
        (second_copy, REPO, True), (lab.volume("post-failover"), PGDATA, False),
    ])
    pitr.pki()
    pitr.pgconf()
    pitr.repo_config()
    pitr.restore("--type=name", "--target=adm529_after_failover", "--target-action=promote")
    wait_for(lambda: is_primary(pitr), seconds=30)
    restored_timeline = connect_to(db, pitr)
    assert database_state(restored_timeline, adm, issued, academic) == current
    with restored_timeline.connect("reviewer", autocommit=True) as reviewer:
        replay = replace(adm.reviewer, connection=reviewer).command(
            "prepare", "adm529-after-promotion", out["revision"], decision=adm.decision, case=u(990),
        )
        assert replay == prepared
    print("Restored the differential backup through the promoted timeline", file=sys.stderr, flush=True)

    return {
        **lab.versions(),
        "postgres": primary_version(standby),
        "sdk": __version__,
        "pgbackrest": standby.pg("pgbackrest", "version").stdout.strip(),
        "topology": {"failure_domains": "one physical Docker host",
                     "networks": ["db", "backups", "recovery"], "data": "synthetic"},
        "transport": {"db_tls_version": tls, "plaintext_rejected": True, "wrong_name_rejected": True,
                      "client_and_migration_dsns_retain_authenticated_tls": True,
                      "streaming_replication_tls": True},
        "repository": {"repository_private_to_service": True, "database_has_no_repository_mount": True,
                       "restore_uses_separate_read_only_copy": True, "copy_verified": True,
                       "wrong_key_rejected": True, "valid_ca_but_unauthorized_client_rejected": True,
                       "offline_copy_seconds": round(copy_seconds, 3),
                       "cipher": "aes-256-cbc", "corrupt_copy_rejected": True,
                       "missing_target_stopped_recovery": True,
                       "full_seconds": round(full_seconds, 3), "natural_wal_seconds": round(archive_delay, 3)},
        "failover": {"acknowledged_commands_lost": 0, "observed_rpo_seconds": 0,
                     "observed_rto_seconds": round(ha_rto, 3), "primary_fenced": True,
                     "same_client_dsn_reconnected": True, "replay_equal": True},
        "archive_only": {"acknowledged_commands_lost": 1,
                         "last_recovered_ack_age_at_source_loss_seconds": round(backup_copy_age_at_loss, 3),
                         "observed_rto_seconds": round(archive_rto, 3), "outage_detected_by_archiver": True,
                         "retried_publication_equal": True, "academic_and_adm_state_equal": True},
        "post_promotion": {"new_timeline_archived": True, "new_differential_backup_restored": True,
                           "pitr_and_command_replay_equal": True},
    }


def primary_version(node):
    with node.admin() as conn:
        version = conn.execute("SHOW server_version_num").fetchone()[0]
    assert version == "160012"
    return "16.12"


def is_primary(node):
    try:
        with node.admin() as conn:
            return conn.execute("SELECT NOT pg_is_in_recovery()").fetchone()[0]
    except psycopg.OperationalError:
        return False


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions for the acceptance drill")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm529-") as directory:
        with ExitStack() as stack:
            result = main(Lab(directory, os.environ.get("ANDROMEDA_ADM_IMAGE", "andromeda-adm-0529:pg16"), stack), stack)
    print(json.dumps(result, indent=2))
