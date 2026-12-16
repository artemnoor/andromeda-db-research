"""Logical backup/restore and real WAL replay to a named PG16.12 restore point."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time

import psycopg

from cluster import Cluster, isolated
from lab import HERE, deploy, success


def cli(cluster, name, *args):
    return cluster.command(name, "-h", "127.0.0.1", "-p", cluster.port, "-U", "postgres",
                           *args, env=dict(os.environ, PGPASSWORD=cluster.password))


def state(conn):
    return {
        "facts": conn.execute("SELECT id,name FROM lab.organization ORDER BY id").fetchall(),
        "manifest": conn.execute("SELECT * FROM lab.recovery_manifest ORDER BY id").fetchall(),
        "missing_source": success(conn, """SELECT array_agg(m.id ORDER BY m.id) FROM lab.recovery_manifest m
                LEFT JOIN lab.asset a ON a.id=m.asset WHERE a.id IS NULL""")[0],
        "projection": conn.execute("SELECT * FROM lab.recovery_projection ORDER BY name").fetchall(),
        "reader_grant": success(conn, """SELECT has_table_privilege('stage04_reader','lab.recovery_projection','SELECT')""")[0],
    }


def restore_copy(source, backup, archive, name):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    standby = Cluster(source.base / name, port, source.password)
    shutil.copytree(backup, standby.data)
    script = source.base / "copy_wal.py"
    script.write_text(
        "import pathlib, shutil, sys\n"
        "archive, name, destination = sys.argv[1:]\n"
        "source = pathlib.Path(archive) / name\n"
        "if not source.is_file():\n    raise SystemExit(1)\n"
        "shutil.copyfile(source, destination)\n", encoding="ascii")
    python = "py -3" if os.name == "nt" else f'"{sys.executable}"'
    command = f'{python} "{script.as_posix()}" "{archive.as_posix()}" "%f" "%p"'
    with (standby.data / "postgresql.conf").open("a", encoding="utf-8") as conf:
        conf.write(f"\nport={port}\nrestore_command='{command}'\n"
                   "recovery_target_name='stage04_target'\nrecovery_target_action='promote'\n"
                   "recovery_target_timeline='current'\n")
    (standby.data / "recovery.signal").touch()
    return standby


def await_promotion(cluster, expected, read_state=state):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        try:
            with cluster.connect(autocommit=True) as conn:
                if success(conn, "SELECT pg_is_in_recovery()") == (False,):
                    assert read_state(conn) == expected
                    return
        except psycopg.OperationalError:
            if not (cluster.data / "postmaster.pid").exists():
                break
        time.sleep(0.1)
    raise RuntimeError("Recovered cluster failed to promote")


def run():
    output = {}
    with isolated() as source:
        with source.connect(autocommit=True) as conn:
            deploy(conn)
            conn.execute("""INSERT INTO lab.organization VALUES ('before','before');
                INSERT INTO lab.asset VALUES ('source',NULL,NULL);
                CREATE TABLE lab.recovery_manifest(id text PRIMARY KEY,asset text NOT NULL);
                INSERT INTO lab.recovery_manifest VALUES ('baseline','source');
                CREATE MATERIALIZED VIEW lab.recovery_projection AS SELECT name FROM lab.organization;
                GRANT USAGE ON SCHEMA lab TO stage04_reader;
                GRANT SELECT ON lab.recovery_projection TO stage04_reader""")
            baseline = state(conn)
            dump = source.base / "logical.dump"
            cli(source, "pg_dump", "-Fc", "-f", dump, "postgres")
            conn.execute("CREATE DATABASE logical_restore")
            start = time.perf_counter()
            cli(source, "pg_restore", "--exit-on-error", "-d", "logical_restore", dump)
            with source.connect(db="logical_restore", autocommit=True) as restored:
                assert state(restored) == baseline
                restored.execute("DROP MATERIALIZED VIEW lab.recovery_projection")
                restored.execute("""CREATE MATERIALIZED VIEW lab.recovery_projection AS
                                  SELECT name FROM lab.organization;
                                  GRANT SELECT ON lab.recovery_projection TO stage04_reader""")
                assert state(restored) == baseline
                restored.execute("DELETE FROM lab.asset WHERE id='source'")
                assert state(restored)["missing_source"] == ["baseline"]
                restored.execute("""INSERT INTO lab.asset VALUES ('source',NULL,NULL)
                                    ON CONFLICT DO NOTHING""")
                assert state(restored) == baseline
            output["logical"] = {"rto_restore_rebuild_reconcile_seconds": time.perf_counter()-start,
                                 "dump_bytes": dump.stat().st_size, "rpo_measured_commits": 0,
                                 "missing_source_detected": True, "reimport_restored_parity": True,
                                 "state": baseline}
            backup = source.base / "physical"
            cli(source, "pg_basebackup", "-D", backup, "-X", "stream", "-c", "fast")
            source.command("pg_verifybackup", backup)
            # Force replay to fetch the target segment externally, beyond the base backup.
            conn.execute("SELECT pg_switch_wal()")
            conn.execute("INSERT INTO lab.organization VALUES ('target','target')")
            conn.execute("INSERT INTO lab.recovery_manifest VALUES ('target','source')")
            conn.execute("REFRESH MATERIALIZED VIEW lab.recovery_projection")
            exact = state(conn)
            target = datetime.now(timezone.utc)
            lsn, wal = success(conn, """WITH t AS MATERIALIZED
                (SELECT pg_create_restore_point('stage04_target') AS p)
                SELECT p::text,pg_walfile_name(p) FROM t""")
            conn.execute("INSERT INTO lab.organization VALUES ('later','later')")
            later = datetime.now(timezone.utc)
            conn.execute("SELECT pg_switch_wal()")
            archive = source.base / "archived-wal"
            archive.mkdir()
            for item in (source.data / "pg_wal").iterdir():
                if item.is_file() and re.fullmatch(r"[0-9A-F]{24}", item.name):
                    shutil.copyfile(item, archive / item.name)
            assert not (backup / "pg_wal" / wal).exists()
            copy = restore_copy(source, backup, archive, "restored")
            start = time.perf_counter()
            try:
                copy.start()
                await_promotion(copy, exact)
            except (subprocess.CalledProcessError, RuntimeError, AssertionError):
                log = (copy.base / "postgres.log").read_text(encoding="utf-8", errors="replace")
                output["pitr_start_error"] = log.replace(str(source.base), "<cluster>").replace(
                    source.base.as_posix(), "<cluster>")
                (HERE / "raw-results/recovery-attempt-failed.json").write_text(
                    json.dumps(output, indent=2)+"\n", encoding="utf-8")
                raise RuntimeError("PITR startup failed; see saved diagnostic") from None
            finally:
                if (copy.data / "postmaster.pid").exists():
                    copy.stop()
            output["pitr"] = {"archived_segments": len(list(archive.iterdir())),
                              "target_wal": wal, "restore_lsn": lsn,
                              "rto_seconds_including_stop": time.perf_counter()-start,
                              "rpo_intentionally_excluded_commits": 1,
                              "target_to_later_commit_seconds": (later-target).total_seconds(),
                              "state_at_target": exact}
            (archive / wal).unlink()
            loss = restore_copy(source, backup, archive, "loss")
            try:
                loss.start()
                await_promotion(loss, exact)
            except (subprocess.CalledProcessError, RuntimeError):
                log = (loss.base / "postgres.log").read_text(encoding="utf-8", errors="replace")
                assert "recovery ended before configured recovery target was reached" in log
                output["missing_wal"] = "recovery ended before configured recovery target was reached"
            else:
                raise AssertionError("Reached target despite missing WAL segment")
            finally:
                if (loss.data / "postmaster.pid").exists():
                    loss.stop()
    return output


if __name__ == "__main__":
    result = run()
    (HERE / "raw-results/recovery.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
