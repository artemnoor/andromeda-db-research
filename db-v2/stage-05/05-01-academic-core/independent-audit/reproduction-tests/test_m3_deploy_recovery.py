"""Independent M3 deployment guard and pg_dump/pg_restore verification."""
from __future__ import annotations

import os
import secrets
import subprocess
import sys

import psycopg

import auditlib as L


def test_guard_rejects_unsafe_targets(fresh_db):
    root = L.product_root()
    script = root / "backend" / "db_v2" / "scripts" / "deploy_isolated.py"
    db = fresh_db
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = str(root / "backend" / "db_v2")
    r1 = subprocess.run(
        [sys.executable, str(script), "--admin-dsn", db.admin_postgres,
         "--database", "andromeda_db2_test_guard_x", "--environment", "production"],
        capture_output=True, text=True, env=env, timeout=30,
    )
    assert r1.returncode != 0 and "environment must be test or ci" in (r1.stderr + r1.stdout)
    r2 = subprocess.run(
        [sys.executable, str(script), "--admin-dsn", "postgresql://postgres:x@203.0.113.5:5432/postgres",
         "--database", "andromeda_db2_test_guard_x", "--environment", "test"],
        capture_output=True, text=True, env=env, timeout=30,
    )
    assert r2.returncode != 0 and "loopback" in (r2.stderr + r2.stdout)
    r3 = subprocess.run(
        [sys.executable, str(script), "--admin-dsn", db.admin_postgres,
         "--database", "production_main", "--environment", "test"],
        capture_output=True, text=True, env=env, timeout=30,
    )
    assert r3.returncode != 0 and "andromeda_db2_(test|ci)" in (r3.stderr + r3.stdout)


def test_pg_dump_restore_preserves_release_and_reads(audit_env, fresh_db, tmp_path):
    db = fresh_db
    org = db.setup_org(label="restore")
    ds = L.add_full_dataset(db, org, label="restore")
    rel = L.publish_release(db, org, ds["components"], key="restore-v1", activate=True)
    assert rel["validation"]["status"] == "passed" and rel["activation"]
    with db.connect("reader", autocommit=True) as r:
        before = r.execute(
            "SELECT pub.read_active_release(%s,%s::uuid,'academic')",
            (org["roles"]["reader"]["token"], org["org_id"]),
        ).fetchone()[0]
        vbefore = r.execute(
            "SELECT pub.verify_release(%s,%s::uuid)",
            (org["roles"]["reader"]["token"], rel["release_id"]),
        ).fetchone()[0]
        assert vbefore["valid"] is True

    restored = f"andromeda_db2_test_restore_{secrets.token_hex(3)}"
    admin_postgres = db.admin_postgres
    pgbin = L.pg_bin()
    dump = tmp_path / "db2.dump"
    subprocess.run(
        [str(pgbin / "pg_dump.exe"), "--format=custom", "--file", str(dump), "--dbname", db.admin_dsn],
        check=True, capture_output=True, timeout=180,
    )
    with psycopg.connect(admin_postgres, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{restored}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{restored}" OWNER andromeda_db2_owner TEMPLATE template0')
    restored_dsn = psycopg.conninfo.make_conninfo(admin_postgres, dbname=restored)
    try:
        r = subprocess.run(
            [str(pgbin / "pg_restore.exe"), "--dbname", restored_dsn, "--clean", "--if-exists", str(dump)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
        )
        assert r.returncode in (0, 1), r.stderr[-2000:]
        assert "FATAL" not in r.stderr
        with psycopg.connect(restored_dsn, autocommit=True) as admin:
            admin.execute("SET ROLE andromeda_db2_owner")
            admin.execute("DELETE FROM db2_meta.environment")
            admin.execute(
                "INSERT INTO db2_meta.environment(environment, database_name) VALUES ('test', current_database())"
            )
            admin.execute("RESET ROLE")
        restored_db = L.AuditDB(restored, restored_dsn, admin_postgres, audit_env.cluster)
        with restored_db.connect("reader", autocommit=True) as rconn:
            after = rconn.execute(
                "SELECT pub.read_active_release(%s,%s::uuid,'academic')",
                (org["roles"]["reader"]["token"], org["org_id"]),
            ).fetchone()[0]
            vafter = rconn.execute(
                "SELECT pub.verify_release(%s,%s::uuid)",
                (org["roles"]["reader"]["token"], rel["release_id"]),
            ).fetchone()[0]
        assert after == before
        assert vafter["valid"] is True and vafter["entries_checked"] == vbefore["entries_checked"]
    finally:
        with psycopg.connect(admin_postgres, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",
                (restored,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{restored}" WITH (FORCE)')
