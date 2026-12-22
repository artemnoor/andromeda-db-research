"""Independent R4 acceptance against a supplied Research and Product clone."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from importlib.metadata import version
import json
from multiprocessing import get_context
import os
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile
from threading import Event
from time import monotonic, sleep

from psycopg import sql


class ControlledRollback(Exception):
    pass


def target_modules(research, product):
    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    sys.path.insert(0, str(research / "docs/db-v2/stage-05/05-03-01-curriculum-careers"))
    import sdk_lab
    import lab
    return sdk_lab, lab


def import_args(fixture, org, raw, lab, name="nn-pip-plan-2025"):
    doc = next(d for d in lab.documents() if d["id"] == name)
    entries = lab.load(raw, include={name})
    if not entries or any(edition["document"] != name for edition, _ in entries):
        raise AssertionError("independent input selection failed")
    return fixture, org, raw, doc, entries, lab.programs(), lab.reviewed(raw)


def snapshot(fixture):
    """Fingerprint every full row under one read-only consistent snapshot."""
    with fixture.admin() as admin:
        admin.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        tables = admin.execute("""
            SELECT n.nspname, c.relname
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r', 'p') AND n.nspname !~ '^pg_'
              AND n.nspname <> 'information_schema'
            ORDER BY n.nspname, c.relname
        """).fetchall()
        result = {}
        for namespace, relation in tables:
            statement = sql.SQL(
                "SELECT to_jsonb(t)::text AS row_data FROM ONLY {} t "
                'ORDER BY to_jsonb(t)::text COLLATE "C"'
            ).format(sql.Identifier(namespace, relation))
            rows = admin.execute(statement).fetchall()
            digest = sha256()
            for row, in rows:
                payload = row.encode("utf-8")
                digest.update(len(payload).to_bytes(8, "big"))
                digest.update(payload)
            result[f"{namespace}.{relation}"] = (len(rows), digest.hexdigest())
        return result


def same_snapshot(expected, actual, label):
    different = [table for table in sorted(expected.keys() | actual.keys())
                 if expected.get(table) != actual.get(table)]
    if different:
        raise AssertionError(f"{label} changed full rows of {different}")


def deltas(before, after):
    return {relation: after[relation][0] - before[relation][0]
            for relation in after if relation in before and after[relation] != before[relation]}


def semantic_result(result, replayed):
    if not isinstance(result, dict) or result.get("replayed") is not replayed:
        raise AssertionError(f"expected observed replayed={replayed}")
    return {key: value for key, value in result.items()
            if key not in {"replayed", "duration_ms", "elapsed_ms"}}


def restarted_worker(pipe, research, product, fixture, org, raw):
    try:
        sdk, lab = target_modules(research, product)
        result = sdk.import_document(*import_args(fixture, org, raw, lab))
        pipe.send(("ok", result))
    except BaseException as error:
        pipe.send(("error", f"{type(error).__name__}: {error}"))
    finally:
        pipe.close()


def after_restart(research, product, fixture, org, raw):
    ctx = get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)
    process = ctx.Process(target=restarted_worker,
                          args=(writer, research, product, fixture, org, raw))
    process.start()
    writer.close()
    try:
        if not reader.poll(80):
            raise AssertionError("fresh process did not complete replay")
        status, payload = reader.recv()
        if status != "ok":
            raise AssertionError(payload)
        return payload
    finally:
        reader.close()
        process.join(10)
        if process.is_alive():
            process.terminate()
            process.join(10)
            raise AssertionError("fresh process did not exit after replay")


def pending_advisory_lock(fixture, completed):
    end = monotonic() + 16
    with fixture.admin(autocommit=True) as admin:
        while monotonic() < end and not completed.done():
            waiting = admin.execute("""
                SELECT pid, pg_blocking_pids(pid)
                FROM pg_locks
                WHERE locktype = 'advisory' AND NOT granted
                  AND database = (SELECT oid FROM pg_database WHERE datname=current_database())
                  AND cardinality(pg_blocking_pids(pid)) = 1
            """).fetchone()
            if waiting:
                if waiting[0] == waiting[1][0]:
                    raise AssertionError("waiter and blocker must use distinct backends")
                return
            sleep(0.08)
    if completed.done():
        completed.result()
    raise AssertionError("did not observe concurrent import wait on a different backend")


def race(sdk, fixture, args, before, *, rollback):
    holding = Event()
    release = Event()

    def hold(*_args, **_kwargs):
        holding.set()
        if not release.wait(50):
            raise AssertionError("test timed out waiting to release commit")
        if rollback:
            raise ControlledRollback("failure after writes and before commit")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(sdk.import_document, *args, before_commit=hold)
        try:
            if not holding.wait(30):
                if first.done():
                    first.result()
                raise AssertionError("first importer did not reach the before-commit hook")
            same_snapshot(before, snapshot(fixture), "reader while first transaction is open")
            second = pool.submit(sdk.import_document, *args)
            pending_advisory_lock(fixture, second)
            same_snapshot(before, snapshot(fixture), "reader while second importer waits")
        finally:
            release.set()
        if rollback:
            try:
                first.result(timeout=25)
            except ControlledRollback:
                pass
            else:
                raise AssertionError("the controlled failure unexpectedly committed")
            result = semantic_result(second.result(timeout=25), False)
        else:
            result = semantic_result(first.result(timeout=25), False)
            if semantic_result(second.result(timeout=25), True) != result:
                raise AssertionError("concurrent caller got a different complete receipt")
    return result



def expect_rejection(sdk, fixture, before, args, expected, **kwargs):
    try:
        sdk.import_document(*args, **kwargs)
    except ValueError as error:
        if expected not in str(error):
            raise AssertionError(f"expected rejection containing {expected!r}, got {error!s}") from error
    else:
        raise AssertionError(f"expected rejection containing {expected!r}")
    same_snapshot(before, snapshot(fixture), expected)


def assert_product_receipt(fixture, org, result):
    from andromeda_db2.intake import claim_run

    receipt = result["receipt"]
    with fixture.admin() as admin:
        args = admin.execute("""
            SELECT run_key, source_revision, payload_digest, input_artifacts
            FROM ing.ingestion_run WHERE id=%s
        """, (receipt["run_id"],)).fetchone()
        quarantine = admin.execute("""
            SELECT count(*) FROM ing.quarantine_item WHERE run_id=%s
        """, (receipt["run_id"],)).fetchone()[0]
        if quarantine != result["quarantine"]:
            raise AssertionError("reported quarantine does not match stored items")
        for edition, revision in result["revisions"].items():
            rows = admin.execute("""
                SELECT f.predicate, f.id::text, c.claim_id::text
                FROM prv.accepted_fact f JOIN prv.accepted_fact_claim c ON c.accepted_fact_id=f.id
                WHERE f.canonical_version_id=%s ORDER BY f.predicate
            """, (revision["version_id"],)).fetchall()
            if not rows:
                raise AssertionError(f"edition {edition} lacks accepted facts")
            claims = {predicate: claim for predicate, _, claim in rows}
            receipts = {predicate: fact for predicate, fact, _ in rows}
            if revision.get("claims") != claims or revision.get("receipts") != receipts:
                raise AssertionError(f"edition {edition} omits or changes stored claim/receipt IDs")
    with fixture.connect("importer", autocommit=True) as conn:
        with claim_run(conn, org["curriculum_tokens"]["importer"], org["org_id"], *args) as run:
            if run.result != receipt:
                raise AssertionError("independent Product replay returned a different terminal receipt")


def verify_revision(sdk, lab, original_args, previous_result, prior_snapshot):
    from adapters import extract
    from model import editions

    fixture, org, raw, original, _, programs, reviewed = original_args
    previous = {key: value["version_id"] for key, value in previous_result["revisions"].items()}
    with fixture.admin() as admin:
        old_rows = dict(admin.execute("""
            SELECT v.version_id::text,to_jsonb(v) FROM ext.revision v
            WHERE v.version_id=ANY(%s::uuid[])
        """, (list(previous.values()),)).fetchall())
    with tempfile.TemporaryDirectory(prefix="r4-synthetic-revision-") as source_dir:
        candidate_dir = Path(source_dir)
        copy = lab.source_file(candidate_dir, original)
        copy.write_bytes(lab.source_file(raw, original).read_bytes())
        with ZipFile(copy, "a") as workbook:
            workbook.comment = b"R4 independent synthetic byte revision"
        data = copy.read_bytes()
        candidate = dict(original, sha256=sha256(data).hexdigest(), bytes=len(data))
        candidate_entries = list(editions(programs[candidate["program"]], candidate, extract(copy, candidate)))
        args = fixture, org, candidate_dir, candidate, candidate_entries, programs, reviewed
        expect_rejection(sdk, fixture, prior_snapshot, args, "revision key conflict")
        expect_rejection(sdk, fixture, prior_snapshot, args, "explicit current predecessor",
                         revision_key="r4-synthetic-v2")
        result = semantic_result(sdk.import_document(*args, revision_key="r4-synthetic-v2", previous=previous), False)
        after = snapshot(fixture)
        if result["receipt"]["run_id"] == previous_result["receipt"]["run_id"]:
            raise AssertionError("new revision reused the first run ID")
        for key, value in result["revisions"].items():
            old = previous_result["revisions"][key]
            if value["entity_id"] != old["entity_id"] or value["version_id"] == old["version_id"]:
                raise AssertionError("new revision did not preserve entity and add version")
            with fixture.admin() as admin:
                row = admin.execute("""
                    SELECT to_jsonb(v) FROM ext.revision v WHERE version_id=%s
                """, (value["version_id"],)).fetchone()[0]
                prior_row = admin.execute("""
                    SELECT to_jsonb(v) FROM ext.revision v WHERE version_id=%s
                """, (old["version_id"],)).fetchone()
                if not prior_row or prior_row[0] != old_rows[old["version_id"]]:
                    raise AssertionError("new revision altered the old typed revision")
                if row.get("supersedes_version_id") != old["version_id"]:
                    raise AssertionError(f"new typed revision lacks direct predecessor: {sorted(row)}")
        if semantic_result(sdk.import_document(*args, revision_key="r4-synthetic-v2", previous=previous), True) != result:
            raise AssertionError("new revision replay returned changed receipts")
        if semantic_result(sdk.import_document(*original_args), True) != previous_result:
            raise AssertionError("new revision changed the historical import receipt")
        assert_product_receipt(fixture, org, result)
        same_snapshot(after, snapshot(fixture), "new and historical revision replays")
        return deltas(prior_snapshot, after)


def run_cases(sdk, lab, research, product, raw, fixture):
    from remediation_helpers import make_org
    from atomic_import import tokens_for

    def fail(*_args, **_kwargs):
        raise ControlledRollback("failure after writes and before commit")

    org = make_org(fixture, "r4-independent")
    org["curriculum_tokens"] = tokens_for(fixture, org)
    args = import_args(fixture, org, raw, lab)
    before = snapshot(fixture)
    exhausted = iter(args[4])
    list(exhausted)
    expect_rejection(sdk, fixture, before, (*args[:4], exhausted, *args[5:]), "at least one edition is required")
    try:
        sdk.import_document(*args, before_commit=fail)
    except ControlledRollback:
        pass
    else:
        raise AssertionError("the controlled failure was not propagated")
    same_snapshot(before, snapshot(fixture), "rolled back import")
    actual_receipt = semantic_result(sdk.import_document(*args), False)
    first_committed = snapshot(fixture)
    first_delta = deltas(before, first_committed)
    expected_relations = {"ing.ingestion_run", "prv.source_artifact", "prv.document_edition",
                          "prv.observation", "prv.claim", "prv.accepted_fact",
                          "gov.editorial_decision", "ext.revision"}
    if not all(first_delta.get(relation, 0) > 0 for relation in expected_relations):
        raise AssertionError(f"successful import did not cover expected SQL relations: {first_delta}")
    if first_delta["ing.ingestion_run"] != 1:
        raise AssertionError(f"first real import must commit exactly one run: {first_delta}")
    if semantic_result(sdk.import_document(*args), True) != actual_receipt:
        raise AssertionError("same-process replay differs")
    same_snapshot(first_committed, snapshot(fixture), "same-process replay")
    if semantic_result(after_restart(research, product, fixture, org, raw), True) != actual_receipt:
        raise AssertionError("fresh-process replay differs")
    same_snapshot(first_committed, snapshot(fixture), "fresh-process replay")

    assert_product_receipt(fixture, org, actual_receipt)
    same_snapshot(first_committed, snapshot(fixture), "Product terminal receipt replay")
    revised_deltas = verify_revision(sdk, lab, args, actual_receipt, first_committed)

    concurrent_deltas = {}
    for rollback in (False, True):
        label = "rollback-winner" if rollback else "same-request"
        other_org = make_org(fixture, f"r4-{label}")
        other_org["curriculum_tokens"] = tokens_for(fixture, other_org)
        other_args = import_args(fixture, other_org, raw, lab)
        concurrent_before = snapshot(fixture)
        result = race(sdk, fixture, other_args, concurrent_before, rollback=rollback)
        concurrent_committed = snapshot(fixture)
        current_delta = deltas(concurrent_before, concurrent_committed)
        if current_delta != first_delta:
            raise AssertionError(f"{label} differs in SQL write counts: {current_delta} != {first_delta}")
        if semantic_result(sdk.import_document(*other_args), True) != result:
            raise AssertionError(f"{label} did not persist same result")
        same_snapshot(concurrent_committed, snapshot(fixture), f"{label} later replay")
        concurrent_deltas[label] = current_delta

    outline_org = make_org(fixture, "r4-real-quarantine")
    outline_org["curriculum_tokens"] = tokens_for(fixture, outline_org)
    outline_args = import_args(fixture, outline_org, raw, lab, name="it-ai360-plan")
    before_outline = snapshot(fixture)
    try:
        sdk.import_document(*outline_args, before_commit=fail)
    except ControlledRollback:
        pass
    else:
        raise AssertionError("outline failure did not propagate")
    same_snapshot(before_outline, snapshot(fixture), "rolled back real quarantine")
    outline = semantic_result(sdk.import_document(*outline_args), False)
    first_outline = snapshot(fixture)
    if outline["quarantine"] != 1 or deltas(before_outline, first_outline).get("ing.quarantine_item") != 1:
        raise AssertionError("real outline did not commit exactly one quarantine row")
    assert_product_receipt(fixture, outline_org, outline)
    if semantic_result(sdk.import_document(*outline_args), True) != outline:
        raise AssertionError("outline replay changed the quarantine receipt")
    same_snapshot(first_outline, snapshot(fixture), "real quarantine replay")

    return {"rollback": "full rows unchanged", "same_process": "receipt and full rows equal",
            "fresh_process": "receipt and full rows equal", "tables_checked": len(before),
            "first_commit_deltas": first_delta, "concurrent_commit_deltas": concurrent_deltas,
            "concurrent_visibility": "two distinct backends, no committed state before release",
            "conflict": "changed bytes at same key rejected, full rows unchanged",
            "new_revision": "synthetic ZIP metadata only, entity preserved, version and receipt added",
            "new_revision_deltas": revised_deltas,
            "real_quarantine": "rollback leaves no row, success creates one, replays preserve it",
            "exhausted_iterator": "rejected before writes"}


def main():
    import argparse
    from alembic import command
    from alembic.config import Config
    from andromeda_db2.bootstrap import create_test_login
    import andromeda_db2
    from sqlalchemy.engine import URL

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research", type=Path, required=True)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sdk, lab = target_modules(args.research, args.product)
    from helpers import DisposableCluster, GROUP_FOR_ROLE, LOGIN_ROLES, TestDatabase

    if version("andromeda-db2") != "0.3.0.dev10":
        raise RuntimeError("installed dependency must be dev10")
    if args.product.resolve() in Path(andromeda_db2.__file__).resolve().parents:
        raise RuntimeError("must exercise installed Product, separate from the Product checkout")
    name = "andromeda_db2_test_r4_independent"
    with tempfile.TemporaryDirectory(prefix="r4-independent-") as home:
        cluster = DisposableCluster(Path(home))
        try:
            cluster.start()
            deployed = cluster.bootstrap(name)
            os.environ.update(ANDROMEDA_DB2_ENVIRONMENT="test", ANDROMEDA_DB2_EXPECTED_DATABASE=name,
                              ANDROMEDA_DB2_URL=deployed["migrator_dsn"])
            config = Config()
            config.set_main_option("script_location", str(Path(andromeda_db2.__file__).parent / "migrations"))
            command.upgrade(config, "head")
            dsns = {}
            for role, user in LOGIN_ROLES.items():
                _, password = create_test_login(cluster.admin_dsn(), "postgres", user, GROUP_FOR_ROLE[role])
                dsns[role] = URL.create("postgresql", username=user, password=password, host="127.0.0.1",
                                        port=cluster.port, database=name).render_as_string(hide_password=False)
            fixture = TestDatabase(cluster.admin_dsn(name), name, dsns, deployed["migrator_dsn"])
            sdk.install(fixture)
            outcome = run_cases(sdk, lab, args.research, args.product, args.raw, fixture)
            args.output.write_text(json.dumps(outcome, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(outcome, ensure_ascii=False, indent=2))
        finally:
            cluster.stop()


if __name__ == "__main__":
    main()
