"""Run the 0027 audit on the current head, including both 0033 lock orders.

Usage: python -B registry.py PRODUCT PRIVATE_TEMP
Only synthetic fixtures in a new disposable PostgreSQL cluster are accepted.
"""

import hashlib
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

if len(sys.argv) != 3 or not __debug__:
    raise SystemExit("Run with assertions enabled: python -B registry.py PRODUCT PRIVATE_TEMP")

# The archived module initializes Product imports from argv[1].
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "independent/review27"))
import audit
from audit import ASSET, check, conftest, put_revision, reject


def digest():
    hashes = audit.digest()
    sdk = audit.product / "andromeda_db2"
    for path in [
        Path(__file__),
        sdk / "sql/0033_vocabulary_order.sql",
        sdk / "migrations/versions/0033_vocabulary_order.py",
        sdk / "extensions/client.py",
        audit.product / "tests/conftest.py",
        audit.product / "tests/helpers.py",
        audit.product / "tests/test_remediation_migration_upgrade.py",
    ]:
        key = "validation/registry.py" if path == Path(__file__) else path.name
        hashes[key] = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return hashes


def wait_for_blocker(db, name, waiting, holding, task):
    deadline = monotonic() + 15
    with db.admin(autocommit=True) as observer:
        while monotonic() < deadline and not task.done():
            if observer.execute(
                "SELECT %s = ANY(pg_blocking_pids(%s))", (holding, waiting)
            ).fetchone()[0]:
                check(name, True, "confirmed_by_pg_blocking_pids")
                return
            sleep(0.02)
    check(name, False, "completed_early" if task.done() else "blocker_not_seen")


def definitions(db, stack):
    # Preserve the non-racing part of review27.definitions unchanged.
    r = stack.enter_context(contextmanager(audit.registry.__wrapped__)(db))
    one = r.publish()
    approval = r.approve(one)
    r.write("original")
    reject("code_case", lambda: r.write("upper", "CODE1"))
    for name, decision in (("schema", approval), ("book", one)):
        reject(
            name + "_decision_for_asset",
            lambda name=name, decision=decision: put_revision(
                r.editor,
                r.org["roles"]["editor"]["token"],
                r.org["org_id"],
                ASSET.kind,
                {"name": "code1"},
                observation_id=r.org["prov"]["observation_id"],
                decision_id=decision["decision_id"],
                schema_version=1,
                key=name,
                valid_from_open=True,
                valid_to_open=True,
            ),
        )
    old = r.reader.read("objects")
    history = r.reader.history(ASSET.kind)
    r.reader.connection.execute("SET DateStyle TO 'SQL, DMY'")
    same = [old == r.reader.read("objects"), history == r.reader.history(ASSET.kind)]
    check("registry_datestyle", all(same), same)

    # 0033 holds the shared registry epoch through writer commit. A synchronous
    # archive inside this transaction would only test its own lock timeout.
    reviewer = r.reviewer.connection
    reviewer.execute("SET lock_timeout='30s'")
    command = uuid4()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with r.editor.transaction():
            stored = r.write("inflight")
            waiter = reviewer.info.backend_pid
            archive = pool.submit(r.publish, None, 1, command)
            wait_for_blocker(db, "archive_waits_for_write", waiter, r.editor.info.backend_pid, archive)
        receipt = archive.result(timeout=30)

    current = r.reader.read("objects")
    check(
        "archive_committed",
        receipt["status"] == current["status"] == "archived"
        and receipt["version"] == current["version"] == 2 and current["values"] == [],
        current["status"],
    )
    reject("new_write_after_archive", lambda: r.write("later"))
    previous = r.reader.read("objects", version=1)
    intact = previous == old and previous["values"][0]["code"] == "code1"
    check("historical_vocabulary", intact, intact)
    replay = [r.write("inflight") == stored, r.publish(None, 1, command) == receipt]
    check("write_and_archive_replay", all(replay), replay)
    with db.admin() as admin:
        bindings = admin.execute(
            """SELECT d.definition_id::text, f.vocabulary_id::text
               FROM ext.definition_binding d JOIN ext.field_vocabulary f USING(definition_id)
               WHERE d.version_id=%s AND f.field_key='name'""",
            (stored["version_id"],),
        ).fetchall()
    pinned = bindings == [(str(approval["definition_id"]), str(one["vocabulary_id"]))]
    check("original_binding_after_archive", pinned, pinned)


def archive_first(db):
    # The original stale-code rejection still applies when archival wins.
    with contextmanager(audit.registry.__wrapped__)(db) as r:
        r.approve(r.publish())
        reviewer = r.reviewer.connection
        r.editor.execute("SET lock_timeout='30s'")
        with ThreadPoolExecutor(max_workers=1) as pool:
            with reviewer.transaction():
                receipt = r.publish(None, 1)
                waiter = r.editor.info.backend_pid
                write = pool.submit(r.write, "withdrawn")
                wait_for_blocker(db, "write_waits_for_archive", waiter, reviewer.info.backend_pid, write)
            reject("archive_during_write", lambda: write.result(timeout=30))
        assert receipt["status"] == r.reader.read("objects")["status"] == "archived"
        with db.admin() as admin:
            counts = admin.execute(
                """SELECT (SELECT count(*) FROM ext.revision),
                          (SELECT count(*) FROM ext.definition_binding),
                          (SELECT count(*) FROM ing.idempotency_record
                           WHERE scope LIKE 'ext.put_revision:%')"""
            ).fetchone()
        check("failed_write_leaves_no_receipt_or_binding", counts == (0, 0, 0), counts)


@contextmanager
def isolated_db(template):
    with contextmanager(conftest.db.__wrapped__)(template) as db:
        with db.admin() as admin:
            assert admin.execute("SELECT current_database()").fetchone()[0] == db.database
        yield db


def main():
    before = digest()
    with tempfile.TemporaryDirectory(dir=sys.argv[2]) as work:
        cluster = audit.DisposableCluster(Path(work))
        try:
            cluster.start()
            template = conftest.template_cluster.__wrapped__(cluster)
            with isolated_db(template) as db, ExitStack() as stack:
                audit.priority(db, stack)
                audit.late_evidence(db, stack)
                audit.decisions(db, stack)
                definitions(db, stack)
                audit.joint_scope(db, stack)
                audit.extra_cases(db, stack)
                audit.approval_scope(db, stack)
                audit.review_metadata(db, stack)
            with isolated_db(template) as db:
                archive_first(db)
            audit.upgraded_legacy_link(template)
        finally:
            cluster.stop()
    assert before == digest()
    required = set(audit.expected) | {
        "cross_source", "same_source", "registry_datestyle", "unranked_coowner",
        "approved_replay", "sql_metadata_history", "upgraded_mixed_link",
        "archive_waits_for_write", "write_waits_for_archive", "archive_committed",
        "historical_vocabulary", "write_and_archive_replay", "original_binding_after_archive",
        "failed_write_leaves_no_receipt_or_binding",
    }
    for missing in required - audit.results.keys():
        check(missing, False, "missing")
    print(json.dumps({"inputs_lf_sha256": before, "synthetic": audit.results}, indent=2))
    return int(any(row["status"] != "PASS" for row in audit.results.values()))


if __name__ == "__main__":
    sys.exit(main())
