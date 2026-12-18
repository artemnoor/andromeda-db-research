"""Local Windows PostgreSQL 16.12 PITR drill. Only disposable synthetic databases."""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psycopg

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from helpers import (
    GROUP_FOR_ROLE,
    LOGIN_ROLES,
    DisposableCluster,
    TestDatabase,
    run_migrations,
)
from remediation_helpers import add_full_dataset, make_org, publish_release

from andromeda_db2 import operations_publication as pub
from andromeda_db2.bootstrap import create_test_login

DB = "andromeda_db2_test_pitr"


def restart(cluster, options):
    with (cluster.data / "postgresql.conf").open("a", encoding="ascii") as f:
        f.write("\n" + options + "\n")
    with (cluster.base / "startup.log").open("a", encoding="utf-8") as log:
        subprocess.run(
            [
                cluster._bin("pg_ctl"),
                "-D",
                str(cluster.data),
                "-l",
                str(cluster.log),
                "-w",
                "start",
            ],
            check=True,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
    deadline = time.monotonic() + 60
    while True:
        try:
            assert cluster.server_version_num == "160012"
            break
        except psycopg.OperationalError:
            if (
                time.monotonic() > deadline
                or not (cluster.data / "postmaster.pid").exists()
            ):
                raise
            time.sleep(0.2)


def check_release(rd, token, oid, rid, size):
    payload = pub.read_active_release(rd, token, oid, "academic")
    proof = pub.verify_release(rd, token, rid)
    assert payload["id"] == rid and len(payload["entries"]) == size
    assert proof["valid"] and proof["coverage_verified"] and proof["integrity_verified"]
    assert proof["entries_checked"] == size
    return proof["manifest_digest"], payload


def run(primary, replica, archive):
    primary.start()
    primary.stop()
    archive.mkdir()
    prefix = (str(archive) + os.sep).replace("\\", "\\\\")
    restart(
        primary,
        f"""fsync=on
synchronous_commit=on
full_page_writes=on
wal_level=replica
archive_mode=on
archive_command='copy /Y "%p" "{prefix}%f" > NUL'
""",
    )
    info = primary.bootstrap(DB)
    if run_migrations(info["migrator_dsn"], DB, "test").returncode:
        raise RuntimeError("Migration failed")
    roles = {}
    for role, name in LOGIN_ROLES.items():
        pw = secrets.token_urlsafe(24)
        create_test_login(primary.admin_dsn(), DB, name, GROUP_FOR_ROLE[role], pw)
        roles[role] = psycopg.conninfo.make_conninfo(
            host="127.0.0.1", port=primary.port, user=name, password=pw, dbname=DB
        )
    db = TestDatabase(primary.admin_dsn(DB), DB, roles, info["migrator_dsn"])
    replica.base.mkdir()
    replica.password = primary.password
    with db.admin(autocommit=True) as c:
        assert all(
            c.execute("show " + opt).fetchone()[0] == "on"
            for opt in (
                "fsync",
                "synchronous_commit",
                "full_page_writes",
                "archive_mode",
            )
        )
        head = c.execute(
            "select version_num from db2_meta.alembic_version_db2"
        ).fetchone()[0]
        assert not c.execute("select from pub.release").fetchone()
        c.execute("create table db2_meta.pitr_marker(v int primary key)")
        start = time.perf_counter()
        subprocess.run(
            [
                primary._bin("pg_basebackup"),
                "-h",
                "127.0.0.1",
                "-p",
                str(primary.port),
                "-U",
                "postgres",
                "-w",
                "-D",
                str(replica.data),
                "-X",
                "stream",
                "-c",
                "fast",
            ],
            env={**os.environ, "PGPASSWORD": primary.password},
            check=True,
            timeout=180,
            capture_output=True,
        )
        subprocess.run(
            [primary._bin("pg_verifybackup"), str(replica.data)],
            check=True,
            timeout=120,
            capture_output=True,
        )
        base_s = time.perf_counter() - start
        org = make_org(db, "pitr")
        ds = add_full_dataset(db, org, label="pitr")
        release = publish_release(db, org, ds["components"], key="before-point")
        assert release["activation"] and release["validation"]["status"] == "passed"
        args = (
            org["roles"]["reader"]["token"],
            org["org_id"],
            release["release_id"],
            len(ds["components"]),
        )
        with db.connect("reader") as reader:
            initial = check_release(reader, *args)
            assert initial[0] == release["validation"]["manifest_digest"]
        point = c.execute(
            "select pg_create_restore_point('andromeda_verified')"
        ).fetchone()[0]
        c.execute("insert into db2_meta.pitr_marker values (1)")
        assert c.execute("select count(*) from db2_meta.pitr_marker").fetchone()[0] == 1
        tail = c.execute(
            "select pg_walfile_name(pg_current_wal_insert_lsn())"
        ).fetchone()[0]
        c.execute("select pg_switch_wal()")
        deadline = time.monotonic() + 80
        while not (primary.data / "pg_wal/archive_status" / (tail + ".done")).is_file():
            if time.monotonic() > deadline:
                raise TimeoutError("WAL segment was not archived")
            time.sleep(0.2)
        assert (archive / tail).is_file()
    primary.stop()
    (replica.data / "recovery.signal").touch()
    start = time.perf_counter()
    restart(
        replica,
        f"""port={replica.port}
archive_mode=off
restore_command='copy /Y "{prefix}%f" "%p" > NUL'
recovery_target_name='andromeda_verified'
recovery_target_action='promote'
""",
    )
    with psycopg.connect(replica.admin_dsn(DB), autocommit=True) as c:
        deadline = time.monotonic() + 60
        while c.execute("select pg_is_in_recovery()").fetchone()[0]:
            if time.monotonic() > deadline:
                raise TimeoutError("Recovery did not promote")
            time.sleep(0.2)
        assert c.execute(
            "select pg_last_wal_replay_lsn()>=%s::pg_lsn", (point,)
        ).fetchone()[0]
        assert c.execute("select count(*) from db2_meta.pitr_marker").fetchone()[0] == 0
        assert c.execute("select count(*) from pub.release").fetchone()[0] == 1
        assert c.execute("show fsync").fetchone()[0] == "on"
        assert (
            c.execute(
                "select version_num from db2_meta.alembic_version_db2"
            ).fetchone()[0]
            == head
        )
        c.execute("insert into db2_meta.pitr_marker values (2)")
    with psycopg.connect(roles["reader"], port=replica.port) as rd:
        assert check_release(rd, *args) == initial
    return {
        "postgres": "16.12",
        "head": head,
        "fsync": True,
        "backup_verified": True,
        "before_base_releases": 0,
        "recovered_releases": 1,
        "entries": args[-1],
        "active_payload_equal": True,
        "digest_equal": True,
        "verify_before_after": True,
        "marker_on_primary": 1,
        "marker_at_target": 0,
        "promoted_writable": True,
        "base_and_verify_seconds": round(base_s, 3),
        "start_promote_and_verify_seconds": round(time.perf_counter() - start, 3),
    }


def main():
    if os.name != "nt" or any(
        os.getenv(k)
        for k in ("AUDIT_ADMIN_DSN", "AUDIT_TEMPLATE_DB", "PGSERVICE", "PGHOSTADDR")
    ):
        raise RuntimeError("Windows disposable lab only")
    tmp = Path(os.environ["ANDROMEDA_DB2_TMP"]).resolve()
    if not re.fullmatch(r"[a-zA-Z]:/[A-Za-z0-9._/-]+", tmp.as_posix()):
        raise RuntimeError("Use a short ASCII temporary root")
    root = Path(tempfile.mkdtemp(dir=tmp, prefix="db2-pitr-"))
    primary, replica = (
        DisposableCluster(root / "source"),
        DisposableCluster(root / "restored"),
    )
    try:
        assert primary.port != replica.port
        result = run(primary, replica, root / "archive")
    finally:
        try:
            replica.stop()
        finally:
            primary.stop()
        assert root.parent == tmp and root.name.startswith("db2-pitr-")
        shutil.rmtree(root)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
