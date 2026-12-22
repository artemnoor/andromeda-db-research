"""Run DB 2.0 dev10 on a disposable PG 16.12 cluster, with actual source bytes."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from importlib.metadata import version
import json
from pathlib import Path
import secrets
import sys
import tempfile
from time import perf_counter

import psycopg
from psycopg.types.json import Jsonb
from sqlalchemy.engine import URL

from andromeda_db2 import operations_publication as pub
from andromeda_db2.bootstrap import create_test_login
from andromeda_db2.extensions import Contract, value_at
from andromeda_db2.sources import CapturedFile

from atomic_import import import_document, install as install_experiment, require, scalar, tokens_for
from career_catalog import EvidenceCatalog
from lab import documents, load, programs, reviewed, source_file, write_json
from model import digest, evaluate, route_query

DAY = date(2026, 12, 31)
CHANNEL = "curriculum_lab"
SCHEMA = Contract({"kind": "ext_curriculum_edition", "channel": CHANNEL, "version": 1,
    "fields": {
        "implementation": {"type": "reference", "target": "implementation", "required": False},
        "plan_key": {"type": "text", "max_length": 300},
        "cohort": {"type": "integer", "min": 1900, "max": 2200, "required": False},
        "status": {"type": "enum", "values": ["parsed", "outline", "unverified", "unavailable"]},
        "source_sha": {"type": "text", "max_length": 64},
        "payload": {"type": "text", "max_length": 2000000},
        "career_payload": {"type": "text", "max_length": 1000000}}})


def install(fixture):
    install_experiment(fixture, SCHEMA)


def register(conn, token, org_id, doc, data):
    source = scalar(conn, """SELECT prv.register_source(%s,%s::uuid,%s,%s,
          'document_repository','official_primary','unknown',NULL)""",
          (token, org_id, f"curr:{org_id}:{doc['publisher']}", doc["publisher"]))
    content_type = {"pdf": "application/pdf", "html": "text/html",
                    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}[doc["ext"]]
    artifact = scalar(conn, """SELECT prv.ingest_artifact(%s,%s::uuid,%s::uuid,%s,%s,
          %s::timestamptz,%s,%s,'stored','curriculum-source-v1')""",
          (token, org_id, source, doc["url"], doc["final_url"], doc["retrieved_at"], content_type, data))
    edition = scalar(conn, """SELECT prv.register_document_edition(%s,%s::uuid,%s::uuid,
          'source',%s::uuid,%s,'curriculum_plan',%s,NULL,NULL,%s,NULL)""",
          (token, org_id, artifact, source, doc["id"], doc["id"], doc["sha256"]))
    return artifact, edition


def observe(conn, token, org_id, artifact, document, locator, raw_value, observed_at):
    return scalar(conn, """SELECT prv.record_observation(%s,%s::uuid,%s::uuid,%s::uuid,
         'other',%s,%s,%s,'import',%s::timestamptz,'ok','known','curriculum-extractor-v1')""",
         (token, org_id, artifact, document, locator, raw_value, "curriculum-plan", observed_at))


class StaleCareer(ValueError):
    """The pinned publication is older than its governing review snapshot."""


def checked_entries(release):
    for entry in release["entries"]:
        if entry["component_kind"] == SCHEMA.kind:
            data = entry["canonical"]
            yield data.get("fields") or data["canonical_json"]["fields"]


def checked_career(release, ledger):
    paths = {}
    for fields in checked_entries(release):
        payload = json.loads(fields["payload"])
        planned = json.loads(fields["career_payload"])
        edition = payload["edition"]
        if planned != evaluate(edition, ledger):
            raise StaleCareer(f"career snapshot requires regeneration for {edition['id']}")
        paths[edition["id"]] = fields
    return paths


def read_active_career(reader, token, org_id, catalog):
    with catalog.current() as (_, ledger):
        release = pub.read_active_release(reader, token, org_id, CHANNEL)
        if release is None:
            raise StaleCareer("no active career release")
        return release, checked_career(release, ledger)


def publish_career(editor, review, reader, tokens, oid, key, catalog):
    release = pub.publish_release(editor, tokens["editor"], review, tokens["reviewer"], oid,
                                  CHANNEL, key, valid_on=DAY, policy_key=SCHEMA.kind, policy_version="1",
                                  activate=False)
    if release["validation"]["status"] != "passed":
        raise RuntimeError(f"release validation: {release['validation']}")
    with catalog.current() as (_, ledger):
        candidate = pub.read_release(reader, tokens["reader"], release["release_id"])
        checked_career(candidate, ledger)
        pub.activate_release(editor, tokens["editor"], release["release_id"], "checked career snapshot")
    return release


class InjectedBatchAbort(Exception):
    pass


def after_commit_isolation(fixture, attempts, restart):
    """Retry every complete import after a PostgreSQL stop/start and across sessions."""
    from remediation.r4_independent import same_snapshot, snapshot

    before = snapshot(fixture)
    restart()
    for args, result in attempts:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(import_document, *args) for _ in range(2)]
            for job in jobs:
                repeated = job.result()
                require(repeated["replayed"] and stable_import(repeated) == stable_import(result),
                        "restart/concurrent replay changed receipt")
    same_snapshot(before, snapshot(fixture), "all supplies after PostgreSQL restart and concurrent replay")
    return len(before)


def experiment(fixture, raw, control, inputs, new_raw=None, restart=None, *, career_catalog):
    from remediation_helpers import make_org

    require(version("andromeda-db2") == "0.3.0.dev10", "unexpected SDK version")
    with fixture.admin() as admin:
        server = scalar(admin, "SHOW server_version_num")
        migration = scalar(admin, "SELECT version_num FROM db2_meta.alembic_version_db2")
        require((server, migration) == ("160012", "0023_adm_disclosure"), "unexpected server or migration")
    install(fixture)
    evidence = {"postgres": server, "sdk": version("andromeda-db2"), "migration": migration,
                "imports": [], "releases": {}}
    grouped = defaultdict(lambda: defaultdict(list))
    parse_timings = {}
    for edition, rows in load(raw, control, set(inputs), parse_timings, new_raw):
        grouped[edition["organization"]][edition["document"]].append((edition, rows))
    source_index = {x["id"]: x for x in documents(control, new_raw is not None)}
    catalog = programs(control, new_raw is not None)
    ledger = reviewed(raw, control, new_raw)
    require(career_catalog.commit(ledger.inputs, expected_revision=0) == 1, "initial catalog was not persisted")
    pending_revocation = None
    organization = {key: make_org(fixture, key) for key in grouped}
    for org in organization.values():
        org["curriculum_tokens"] = tokens_for(fixture, org)
    import_attempts = []
    releases_read = []
    for org_key, by_doc in grouped.items():
        org = organization[org_key]
        oid = org["org_id"]
        tokens = {r: v["token"] for r, v in org["roles"].items() if isinstance(v, dict)}
        stored = {}
        for source_id, entries in by_doc.items():
            doc = source_index[source_id]
            folder = new_raw if doc.get("corpus") == "holdout" else raw
            args = (fixture, org, folder, doc, entries, catalog, ledger)
            if restart:
                from remediation.r4_independent import same_snapshot, snapshot

                before = snapshot(fixture)

                def abort():
                    raise InjectedBatchAbort(source_id)

                try:
                    import_document(*args, before_commit=abort)
                except InjectedBatchAbort:
                    same_snapshot(before, snapshot(fixture), f"{source_id} rollback before commit")
                else:
                    raise RuntimeError(f"failure injection did not execute for {source_id}")
            initial = import_document(*args)
            import_attempts.append((args, initial))
            repeated = import_document(*args)
            require(repeated["replayed"] and not initial["replayed"], "full adapter did not replay")
            require(stable_import(initial) == stable_import(repeated), "full replay identity changed")
            stored.update(initial["revisions"])
            evidence["imports"].append(dict(organization=org_key, source=source_id, extract_ms=parse_timings[source_id],
                run_id=initial["receipt"]["run_id"], quarantined=initial["quarantine"], edition_count=len(entries),
                replayed=repeated["replayed"], duration_ms=initial["duration_ms"], replay_ms=repeated["duration_ms"]))
        with fixture.connect("editor", autocommit=True) as editor, fixture.connect("reviewer", autocommit=True) as review, fixture.connect("reader", autocommit=True) as reader:
            def publish(key):
                return publish_career(editor, review, reader, tokens, oid, key, career_catalog)

            first = publish(f"curr-first-{org_key}")
            release_id = first["release_id"]
            launch = perf_counter()
            old_view = pub.read_release(reader, tokens["reader"], release_id)
            releases_read.append((tokens["reader"], old_view))
            active, active_career = read_active_career(reader, tokens["reader"], oid, career_catalog)
            require(active["id"] == old_view["id"] == release_id, "release did not activate")
            samples = []
            cached_paths = []
            for key, result in stored.items():
                detail = value_at(reader, tokens["reader"], SCHEMA.kind, result["entity_id"], valid_on=DAY,
                                  known_at=datetime.fromisoformat(result["recorded_at"]))
                data = detail["canonical_json"]["fields"]
                paths = json.loads(data["career_payload"])
                cached_paths.extend(paths)
                samples.append((key, digest(json.loads(data["payload"])), digest(paths)))
            read_ms = (perf_counter()-launch)*1000
            query_begin = perf_counter()
            reverse = [r for r in cached_paths if r["requirement"]["role"] == "programmer"]
            first_program = cached_paths[0]["program"] if cached_paths else None
            forward = [r for r in cached_paths if r["program"] == first_program]
            query_ms = (perf_counter()-query_begin)*1000
            require(pub.verify_release(reader, tokens["reader"], release_id)["valid"], "release invalid")
            evidence["releases"][org_key] = dict(id=release_id, manifest=first["validation"]["manifest_digest"],
                semantic_digest=digest(sorted(samples)), entry_counts=first["entry_counts"], read_ms=round(read_ms,3),
                query_ms=round(query_ms, 4), reverse_rows=len(reverse), forward_rows=len(forward))
            if "nn-rpis-plan-2025" in by_doc:
                value = stored["nn-rpis:plan:2025"]
                details = value_at(reader, tokens["reader"], SCHEMA.kind, value["entity_id"], valid_on=DAY,
                                   known_at=datetime.fromisoformat(value["recorded_at"]))["canonical_json"]["fields"]
                evidence["release_routes"] = release_routes(details)
                active_fields = next(fields for fields in active_career.values() if fields["plan_key"] == "nn-rpis:plan"
                                     and fields["cohort"] == 2025)
                require(evidence["release_routes"] == release_routes(active_fields), "active and historical route differ")
                source = source_index["nn-rpis-plan-2025"]
                entries = by_doc[source["id"]]
                context = (org, raw, source, entries, catalog)
                prior = {f"{entry['plan']}:{entry['cohort']}": stored[f"{entry['plan']}:{entry['cohort']}"]["version_id"]
                         for entry, _ in entries}
                pending_revocation = (oid, tokens, old_view, details, context, prior)
            if "nn-pip-plan-2025" in by_doc:
                doc = source_index["nn-pip-plan-2025"]
                evidence["synthetic_history"] = replay_history(fixture, org, raw, doc, by_doc[doc["id"]], catalog,
                    ledger, stored, reader, tokens, release_id, old_view, publish, career_catalog)
            other = next((o for k, o in organization.items() if k != org_key), None)
            if other:
                try:
                    denied = pub.read_release(reader, other["roles"]["reader"]["token"], release_id)
                except psycopg.errors.InsufficientPrivilege:
                    denied = None
                require(denied is None, "foreign organization read release")
                evidence["isolation_verified"] = True
    original_documents = {doc["id"] for doc in documents(True) if doc.get("adapter")}
    imported_documents = {key for by_doc in grouped.values() for key in by_doc}
    if restart and control and original_documents <= imported_documents:
        evidence["stored_projection"] = evaluate_released(fixture, releases_read, raw, original_documents)
        if new_raw is not None and imported_documents > original_documents:
            evidence["current_projection"] = evaluate_released(fixture, releases_read, raw,
                                                                imported_documents, new_raw=new_raw)
    if restart:
        # Some editions have acquired a successor by now. Explicit historical
        # replay must still return its original receipt and no side effects.
        count = after_commit_isolation(fixture, import_attempts, restart)
        evidence["stress"] = {"all_supply_rollbacks": len(import_attempts), "post_restart_supplies": len(import_attempts),
                              "concurrent_replays_per_supply": 2, "table_count": count,
                              "operation": "PostgreSQL stop/start on the same isolated database"}
    if pending_revocation is not None:
        evidence["revoked_live_gate"] = revoke_live(fixture, career_catalog, ledger, *pending_revocation)
    return evidence


def evaluate_released(fixture, releases_read, raw, included_documents, *, new_raw=None):
    from impact import run
    from model import compare_vectors

    pairs, paths = [], {}
    ledger = reviewed(raw, True, new_raw)
    for _token, snapshot in releases_read:
        for fields in checked_entries(snapshot):
            row = json.loads(fields["payload"])
            if row["edition"]["document"] not in included_documents:
                continue
            pairs.append((row["edition"], row["records"]))
            paths[row["edition"]["id"]] = json.loads(fields["career_payload"])
    pairs.sort(key=lambda item: (item[0]["document"], item[0]["cohort"] or 0))
    impact = run(pairs, ledger, raw, repeat=3, released=paths, new_raw=new_raw)
    tsu = next(rows for edition, rows in pairs if edition["document"] == "tsu-pe-2025")
    item = next(row for row in tsu if row["credits"] == 17 and "Практикум по программной инженерии" in row["title"])
    reduced = [r for r in tsu if r is not item]
    difference = compare_vectors(tsu, reduced)
    require(len(difference["removed"]) == 1 and difference["removed"][0]["credits"] == 17 and
            difference == compare_vectors(tsu[::-1], reduced[::-1]), "published TSU snapshot comparison differs")
    with fixture.connect("reader", autocommit=True) as reader:
        for token, snapshot in releases_read:
            require(pub.read_release(reader, token, snapshot["id"]) == snapshot,
                    "frozen Product release changed during recomputation")
    return {"tsu_removed": difference["removed"], "history_equal": True, "impact": impact}


def revoke_live(fixture, catalog, ledger, oid, tokens, historical, fields, context, prior):
    data = ledger.inputs
    paths = json.loads(fields["career_payload"])
    target = next(p for p in paths if p["state"] == "reasoned" and p["requirement"]["function"] == "B/01.5")
    events = data["decisions"]
    old = target["basis"]["event"]
    events.append(dict(old, sequence=max(e["sequence"] for e in events)+1,
                      status="revoked", review="synthetic acceptance-only withdrawal"))
    revision = catalog.commit(data, expected_revision=1)
    edition = json.loads(fields["payload"])["edition"]
    with catalog.current() as (observed_revision, current):
        require(observed_revision == revision, "persisted catalog revision not found")
        new = evaluate(edition, current)
    after = next(p for p in new if p["basis"] and p["basis"]["decision_id"] == target["basis"]["decision_id"])
    require(after["state"] == "revoked", "withdrawn decision remains current")
    token = tokens["reader"]
    with (fixture.connect("editor", autocommit=True) as editor,
          fixture.connect("reviewer", autocommit=True) as review,
          fixture.connect("reader", autocommit=True) as reader):
        active_id = pub.read_active_release(reader, token, oid, CHANNEL)["id"]
        for action in (lambda: read_active_career(reader, token, oid, catalog),
                       lambda: publish_career(editor, review, reader, tokens, oid, "synthetic-stale-candidate", catalog)):
            try:
                action()
            except StaleCareer:
                pass
            else:
                raise RuntimeError("stale career accepted")
        require(pub.read_active_release(reader, token, oid, CHANNEL)["id"] == active_id,
                "stale release replaced the active pointer")
        refreshed = import_document(fixture, *context, current, previous=prior,
                                    revision_key=f"synthetic-career-catalog-{revision}")
        require(not refreshed["replayed"], "existing plan did not get a fresh career version")
        published = publish_career(editor, review, reader, tokens, oid, f"career-catalog-{revision}", catalog)
        latest, projections = read_active_career(reader, token, oid, catalog)
        require(latest["id"] == published["release_id"], "refreshed career did not become active")
        current_paths = json.loads(projections[edition["id"]]["career_payload"])
        require(after in current_paths and target not in current_paths, "refreshed release retains withdrawn basis")
        require(pub.read_release(reader, token, historical["id"]) == historical, "historical release changed")
    return {"current_state": after["state"], "active_career_blocked": True, "activation_blocked": True,
            "historical_state": target["state"], "historical_manifest_unchanged": True, "synthetic": True,
            "catalog_revision": revision, "refreshed_release_active": True}


def stable_import(result):
    return {key: result[key] for key in ("revisions", "receipt", "quarantine")}


def release_routes(fields):
    payload = json.loads(fields["payload"])
    career = json.loads(fields["career_payload"])
    group = "Б1.В.ДВ.02"
    result = {}
    for key, chosen in {"mobile": [66], "java": [67], "both": [66, 67]}.items():
        choices = {k: [next(loc for loc in v["options"] if loc.startswith(f"План!A{n}:"))]
                   for k, v in payload["rules"].items() if k != group
                   for n in (63, 71) if any(loc.startswith(f"План!A{n}:") for loc in v["options"])}
        choices[group] = [next(loc for loc in payload["rules"][group]["options"] if loc.startswith(f"План!A{n}:"))
                          for n in chosen]
        route = route_query(payload["edition"], payload["records"], career, choices)
        reverse = [row for row in route["career"] if row["requirement"]["function"] == "B/01.5"]
        result[key] = dict(status=route["status"], forward=route["career"], reverse=reverse, excluded=route["excluded"])
    require(result["both"]["status"] == "incompatible" and not result["both"]["forward"],
            "release permits incompatible choices")
    require(any(r["state"] == "reasoned" for r in result["mobile"]["reverse"]) and
            not result["java"]["reverse"], "release did not filter the selected alternative")
    return result


def replay_history(fixture, org, raw, doc, entries, catalog, ledger, stored,
                   reader, tokens, first_id, first_view, publish, career_catalog):
    from copy import deepcopy
    from hashlib import sha256
    from adapters import extract
    from model import editions

    oid = org["org_id"]
    previous = {f"{edition['plan']}:{edition['cohort']}": stored[f"{edition['plan']}:{edition['cohort']}"]
                for edition, _ in entries}
    key, original = next(iter(previous.items()))
    original_time = datetime.fromisoformat(original["recorded_at"])
    original_view = value_at(reader, tokens["reader"], SCHEMA.kind, original["entity_id"],
                             valid_on=DAY, known_at=original_time)
    # This fixture represents a new physical snapshot. No assertion about a revised official plan is made.
    with tempfile.TemporaryDirectory(prefix="stage0531-correction-") as directory:
        folder = Path(directory)
        replacement = deepcopy(doc)
        payload = source_file(raw, doc).read_bytes() + b"\n"
        replacement["sha256"] = sha256(payload).hexdigest()
        replacement_path = source_file(folder, replacement)
        replacement_path.write_bytes(payload)
        updated_rows = extract(replacement_path, replacement)
        updated = list(editions(catalog[doc["program"]], replacement, updated_rows))
        expected = {k: v["version_id"] for k, v in previous.items()}
        result = import_document(fixture, org, folder, replacement, updated, catalog, ledger,
                                 revision_key="synthetic-v2", previous=expected)
        repeat = import_document(fixture, org, folder, replacement, updated, catalog, ledger,
                                 revision_key="synthetic-v2", previous=expected)
        require(repeat["replayed"] and stable_import(repeat) == stable_import(result), "new revision retry changed")
    changed = result["revisions"][key]
    require(changed["entity_id"] == original["entity_id"] and changed["version_id"] != original["version_id"],
            "successor identity or version differs from contract")
    second = publish("curr-second-synthetic")
    before = value_at(reader, tokens["reader"], SCHEMA.kind, original["entity_id"], valid_on=DAY, known_at=original_time)
    after = value_at(reader, tokens["reader"], SCHEMA.kind, original["entity_id"],
                     valid_on=DAY, known_at=datetime.fromisoformat(changed["recorded_at"]))
    require(pub.read_release(reader, tokens["reader"], first_id) == first_view and before == original_view,
            "old release or fields changed")
    require(read_active_career(reader, tokens["reader"], oid, career_catalog)[0]["id"] == second["release_id"],
            "successor release did not activate")
    require(before["canonical_json"]["fields"]["source_sha"] != after["canonical_json"]["fields"]["source_sha"],
            "successor source did not change")
    return {"original_release": first_id, "correction_release": second["release_id"],
            "old_release_equal": True, "old_fields_equal": True, "different_version": True,
            "original_career_digest": digest(json.loads(before["canonical_json"]["fields"]["career_payload"])),
            "amended_career_digest": digest(json.loads(after["canonical_json"]["fields"]["career_payload"])),
            "first_source_sha256": doc["sha256"], "synthetic_correction_sha256": replacement["sha256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--stress", action="store_true", help="Full failure/restart/concurrent replay per supply")
    parser.add_argument("--new-raw", type=Path)
    parser.add_argument("--inputs", nargs="+", help="Limit to specific plan IDs")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    product = args.product.resolve()
    requested = args.inputs or [d["id"] for d in documents(args.control, args.new_raw is not None) if d.get("adapter")]
    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    from helpers import DisposableCluster, GROUP_FOR_ROLE, LOGIN_ROLES, TestDatabase

    # Product fixture supplies role provisioning and isolated PostgreSQL startup.
    # Alembic imports the installed package because the platform checkout is absent
    # from sys.path and alembic.ini points to the installed migration scripts.
    from alembic import command
    from alembic.config import Config
    import os
    import andromeda_db2

    require(product not in Path(andromeda_db2.__file__).resolve().parents, "SDK resolved to product checkout")
    first_document = next(d for d in documents(args.control, args.new_raw is not None) if d["id"] == requested[0])
    source_root = args.new_raw if first_document.get("corpus") == "holdout" else args.raw
    try:
        CapturedFile.read(source_file(source_root, first_document),
            supplier="probe", dataset="curriculum", edition="v1",
            observed_at=datetime.now(UTC))
    except ValueError as error:
        capture_limit = str(error)
    else:
        raise AssertionError("PDF/XLSX CapturedFile counterexample unexpectedly succeeded")
    with tempfile.TemporaryDirectory(prefix="stage0531-") as home:
        cluster = DisposableCluster(Path(home))
        name = "andromeda_db2_test_curriculum"
        try:
            cluster.start()
            deployed = cluster.bootstrap(name)
            os.environ.update(ANDROMEDA_DB2_ENVIRONMENT="test", ANDROMEDA_DB2_EXPECTED_DATABASE=name,
                              ANDROMEDA_DB2_URL=deployed["migrator_dsn"])
            alembic = Config()
            alembic.set_main_option("script_location", str(Path(andromeda_db2.__file__).parent / "migrations"))
            command.upgrade(alembic, "head")
            dsns = {}
            for role, user in LOGIN_ROLES.items():
                _, password = create_test_login(cluster.admin_dsn(), "postgres", user, GROUP_FOR_ROLE[role], secrets.token_urlsafe(24))
                dsns[role] = URL.create("postgresql", username=user, password=password,
                    host="127.0.0.1", port=cluster.port, database=name).render_as_string(hide_password=False)
            fixture = TestDatabase(cluster.admin_dsn(name), name, dsns, deployed["migrator_dsn"])
            def restart():
                import subprocess

                cluster.stop()
                with (Path(home) / "restart.log").open("w", encoding="utf-8") as log:
                    subprocess.run([cluster._bin("pg_ctl"), "-D", str(cluster.data), "-l", str(cluster.log),
                                    "-w", "start"], check=True, stdout=log, stderr=subprocess.STDOUT, timeout=90)
            evidence = experiment(fixture, args.raw, args.control, requested, args.new_raw,
                                  restart=restart if args.stress else None,
                                  career_catalog=EvidenceCatalog(Path(home) / "review-catalog.sqlite",
                                                                 (args.raw, args.new_raw)))
            evidence["capture_file_counterexample"] = capture_limit
            write_json(args.out, evidence)
        finally:
            cluster.stop()


if __name__ == "__main__":
    main()
