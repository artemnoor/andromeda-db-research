"""Two independent physical recoveries after the same online backup (Windows)."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from runpy import run_path
from time import perf_counter, sleep
from uuid import uuid4

import andromeda_db2
import psycopg
from andromeda_db2.sandbox import Sandbox, need
from andromeda_db2.sandbox.integrity import snapshot, verify_projections

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scale"))
from seed import seed

RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]


def elapsed(start):
    return round(perf_counter() - start, 3)


def discard(root, folder):
    need(folder.resolve() == folder and folder.parent == root, "unsafe cleanup")
    need(not (folder / "pg/postmaster.pid").exists(), "server still running")
    for attempt in range(20):
        try:
            shutil.rmtree(folder)
            return
        except PermissionError:
            if attempt == 19:
                raise
            sleep(0.25)


def stop(box):
    if (box.pg / "postmaster.pid").exists():
        # A failed startup in recovery may not accept connections yet.
        try:
            box.stop()
        except (RuntimeError, psycopg.OperationalError):
            pid = box.pg / "postmaster.pid"
            if pid.exists():
                need(box.pg.resolve() == box.pg, "unsafe directory")
                box.tool("pg_ctl", "-D", box.pg, "-m", "immediate", "-w", "stop")
    need(not (box.pg / "postmaster.pid").exists(), "shutdown failed")


def configure(box, extra):
    need(not (box.pg / "postmaster.pid").exists(), "running server")
    with (box.pg / "postgresql.conf").open("a", encoding="ascii") as f:
        f.write("\n" + extra + "\n")


def mark(box, label, archive):
    box.verify()
    with box.connect(autocommit=True) as db:
        lsn, segment = db.execute(
            "SELECT p,pg_walfile_name(p) FROM pg_create_restore_point(%s) p", (label,)
        ).fetchone()
        db.execute("SELECT pg_switch_wal()")
        start = perf_counter()
        while elapsed(start) < 30:
            last, failures = db.execute(
                "SELECT last_archived_wal,failed_count FROM pg_stat_archiver"
            ).fetchone()
            need(not failures, "archive command failed")
            if last == segment and (archive / segment).stat().st_size == 16 * 1024**2:
                return lsn, segment
            sleep(0.1)
        raise TimeoutError("archive")


def identity(box):
    box.verify()
    with box.connect() as db:
        ident, recovery, schema = db.execute("""
            SELECT system_identifier,pg_is_in_recovery(),version_num
            FROM pg_control_system(), db2_meta.alembic_version_db2
        """).fetchone()
        need(not recovery and schema == RELEASE.head, "bad target")
        return ident


def publish(box, key, prior, label):
    cmd = (
        key,
        prior["release_id"],
        str(uuid4()),
        {
            "locator": "Sheet " + label,
            "note": "Synthetic locator update",
            "source_sha256": prior["source"]["sha256"],
        },
    )
    receipt = box.portal("curator").publish(*cmd)
    confirmed = perf_counter()
    card = box.portal().program(key)
    need(
        not receipt["replayed"]
        and receipt["release_id"] == card["release_id"]
        and card["source"]["locator"] == "Sheet " + label
        and card["source"]["sha256"] == prior["source"]["sha256"],
        "bad publication",
    )
    return cmd, receipt, card, confirmed


def restore(root, source, ident, target, key, initial, changes, expected, lsn):
    box = Sandbox(root / target, creating=True)
    port = box.local["port"]
    box.local = dict(source.local, port=port)
    box.persist()
    start = perf_counter()
    try:
        box.tool("pg_verifybackup", root / "base")
        shutil.copytree(root / "base", box.pg)
        configure(
            box,
            rf"""
port={port}
archive_mode=off
hot_standby=off
restore_command='copy /b "..\\..\\wal\\%f" "%p" >NUL'
recovery_target_name='{target}'
recovery_target_action='promote'
""",
        )
        (box.pg / "recovery.signal").touch(exist_ok=False)

        # pg_ctl may report startup while the server is still replaying WAL.
        deadline = perf_counter() + 90
        attempt = box.start
        while True:
            try:
                attempt()
                break
            except psycopg.OperationalError:
                if (
                    perf_counter() > deadline
                    or not (box.pg / "postmaster.pid").exists()
                ):
                    raise
                sleep(0.25)
                attempt = box.verify
        need(
            identity(box) == ident and not (box.pg / "recovery.signal").exists(),
            "wrong instance",
        )
        with box.connect() as db:
            need(
                db.execute("SELECT pg_last_wal_replay_lsn()").fetchone()[0] == lsn,
                "wrong restore LSN",
            )
        online = elapsed(start)
        count = expected["tables"]["portal.release"][0] - 1
        cards = [initial] + [item[2] for item in changes[:count]]
        need(box.portal().program(key) == cards[-1], "current answer")
        for card in cards:
            need(
                box.portal("auditor").history(key, card["release_id"]) == card,
                "history",
            )
        answers = elapsed(start)

        # This fixture has no v1 publication. Verify the portal chain directly.
        with box.connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            projections = verify_projections(db)
            chain = db.execute(
                """
                SELECT r.id::text, r.previous_id::text, r.action, e.event_type,
                       r.manifest_sha256 = cur.hash(jsonb_build_array(
                           p.manifest_sha256, r.fingerprint,
                           coalesce(b.fingerprint, src.sha256), r.decision_id, r.revision)),
                       r.revision = h.revision
                FROM portal.release r CROSS JOIN portal.head h
                LEFT JOIN portal.outbox e ON e.release_id = r.id
                LEFT JOIN portal.release p ON p.revision = r.revision - 1
                LEFT JOIN portal.delivery b ON b.id = r.delivery_id
                LEFT JOIN portal.delta d ON d.revision = r.revision AND d.card_key = %s
                LEFT JOIN portal.card c ON (c.card_key,c.delivery_id) = (d.card_key,d.delivery_id)
                LEFT JOIN portal.source src ON src.id = c.source_id
                ORDER BY r.revision
            """,
                (key,),
            ).fetchall()
            previous = None
            expected_chain = []
            for card in cards:
                operation = "publish" if previous else "install"
                expected_chain.append(
                    (
                        card["release_id"],
                        previous,
                        operation,
                        operation,
                        True,
                        card == cards[-1],
                    )
                )
                previous = card["release_id"]
            need(chain == expected_chain, "release chain")
        actual = snapshot(box)
        need(actual["tables"] == expected["tables"], "table mismatch")
        with box.connect() as db:
            ids = db.execute(
                "SELECT command_id::text FROM portal.release WHERE action='publish' ORDER BY revision"
            ).fetchall()
        need(ids == [(item[0][2],) for item in changes[:count]], "command set")
        for cmd, receipt, _, _ in changes[:count]:
            replay = box.portal("curator").publish(*cmd)
            need(replay == dict(receipt, replayed=True), "receipt")
        need(snapshot(box)["tables"] == actual["tables"], "replay mutation")
        return {
            "point": target,
            "online_s": online,
            "answers_s": answers,
            "verified_s": elapsed(start),
            "history": len(cards),
            "confirmed_after_backup": len(changes),
            "recovered": len(ids),
            "excluded": len(changes) - len(ids),
            "receipt_replays": count,
            "tables": actual["count"],
            "source_sha256": expected["sha256"],
            "restored_sha256": actual["sha256"],
            "target_lsn_match": True,
            "projection_mismatches": projections,
        }
    finally:
        stop(box)
        discard(root, box.home)


def exercise(root, report):
    source = Sandbox(root / "source", creating=True)
    archive = root / "wal"
    archive.mkdir()
    try:
        report["phase"] = "install"
        source.init_cluster()
        source.prepare_roles()
        report["migration"] = source.migrate()
        ident = identity(source)
        data = seed(source, programs=2)
        key = data["cards"][0]["id"]
        initial = source.portal().program(key)
        need(
            initial["release_id"] == data["releases"][0]
            and initial["admission"][0]["exams"]
            == data["cards"][0]["admission"][0]["exams"],
            "seed",
        )
        source.stop()
        configure(
            source,
            r"""
max_wal_size='64MB'
min_wal_size='32MB'
archive_mode=on
archive_command='if not exist "..\\..\\wal\\%f" (copy /b "%p" "..\\..\\wal\\%f.tmp" >NUL && move /y "..\\..\\wal\\%f.tmp" "..\\..\\wal\\%f" >NUL) else (exit /b 1)'
""",
        )
        source.start()
        source.verify()
        report["phase"] = "backup"
        begin = perf_counter()
        source.tool(
            "pg_basebackup",
            "-h",
            "127.0.0.1",
            "-p",
            source.local["port"],
            "-U",
            "postgres",
            "-w",
            "-D",
            root / "base",
            "-X",
            "stream",
            "-c",
            "fast",
            "--manifest-checksums=SHA256",
            password=True,
        )
        report["base_s"] = elapsed(begin)
        changes, states, segments = [], {}, {}
        prior = initial
        for label in ("A", "B"):
            report["phase"] = "archive_" + label
            changes.append(publish(source, key, prior, label))
            prior = changes[-1][2]
            states[label] = snapshot(source)
            need(
                states[label]["tables"]["portal.release"][0] == len(changes) + 1,
                "publication count",
            )
            need(
                sorted(states[label]["tables"])
                == json.loads(
                    (Path(__file__).resolve().parents[1] / "tables.json").read_bytes()
                ),
                "table inventory",
            )
            segments[label] = mark(source, label, archive)
        need(segments["A"][1] != segments["B"][1], "same segment")
        report["age_at_shutdown_s"] = [elapsed(item[3]) for item in changes]
    finally:
        stop(source)
    discard(root, source.home)
    report["archive_bytes"] = sum(f.stat().st_size for f in archive.iterdir())
    report["restores"] = []
    for label, expected in states.items():
        report["phase"] = "restore_" + label
        report["restores"].append(
            restore(
                root,
                source,
                ident,
                label,
                key,
                initial,
                changes,
                expected,
                segments[label][0],
            )
        )


def main():
    report = {
        "phase": "preflight",
        "sdk": andromeda_db2.__version__,
        "fixture": "synthetic",
    }
    try:
        need(
            os.name == "nt"
            and report["sdk"] == RELEASE.sdk
            and "site-packages" in Path(andromeda_db2.__file__).resolve().parts,
            "wheel required",
        )
        root = Path(tempfile.mkdtemp(prefix="rc-pitr-")).resolve()
        try:
            exercise(root, report)
        finally:
            need(not list(root.glob("*/pg/postmaster.pid")), "running instance")
            shutil.rmtree(root)
        report.update(status="PASS", phase="clean", postgres="16.12")
    except Exception as exc:  # noqa: BLE001
        report.update(status="FAIL", error=type(exc).__name__)
        tb = exc.__traceback__
        while tb:
            if tb.tb_frame.f_code.co_filename == __file__:
                report["line"] = tb.tb_lineno
            tb = tb.tb_next
    print(json.dumps(report, separators=(",", ":")))
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
