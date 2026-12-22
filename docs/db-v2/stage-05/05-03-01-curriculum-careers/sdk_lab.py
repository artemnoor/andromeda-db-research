"""Run DB 2.0 dev10 on a disposable PG 16.12 cluster, with actual source bytes."""
import argparse
from collections import defaultdict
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
from andromeda_db2.extensions import Contract, Item, Writer, value_at
from andromeda_db2.intake import claim_run
from andromeda_db2.sources import CapturedFile

from lab import ROOT, documents, load, read_json, source_file, verify, write_json
from model import canonical, digest, evaluate, validate_career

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


def scalar(conn, query, values=()):
    return conn.execute(query, values).fetchone()[0]


def authority(fixture, org, doc, artifact, locator="document"):
    with fixture.connect("reviewer", autocommit=True) as reviewer:
        return scalar(reviewer, """SELECT gov.create_decision(%s,%s::uuid,'accept',ARRAY[%s]::text[],
          'Research transcription with supplied source coordinates','{}'::text[],NULL,NULL,%s)""",
          (org["roles"]["reviewer"]["token"], org["org_id"], str(artifact),
           f"curr:accept:{doc['id']}:{doc['sha256']}:{locator}"))


def register(conn, token, org_id, raw, doc):
    data = verify(source_file(raw, doc), doc).read_bytes()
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


def academic(fixture, org, program, edition, provenance, anchors):
    """Use public program commands, with the existing product adapter's fact receipts."""
    from andromeda_db2.adapters.bmstu import _record_version_facts
    from test_m3_academic import create_direction, create_implementation, create_program

    cohort = edition["cohort"]
    if cohort is None:
        return None
    oid, roles = org["org_id"], org["roles"]
    program_states, direction_states = anchors
    pk, dk = program["id"], (oid, program["code"])

    def facts(result, kind, fields):
        with fixture.connect("editor", autocommit=True) as editor, fixture.connect("importer", autocommit=True) as importer:
            _record_version_facts(editor_conn=editor, importer_conn=importer,
                editor_token=roles["editor"]["token"], importer_token=roles["importer"]["token"],
                org_id=oid, kind=kind, entity_id=str(result["entity_id"]),
                version_id=str(result["version_id"]), fields=fields,
                decision_id=provenance["decision_id"], observation_id=provenance["observation_id"],
                key=f"curr-academic:{kind}:{result['entity_id']}")

    if dk not in direction_states:
        direction = create_direction(fixture, oid, roles, provenance,
                                     code=program["code"], name=program["direction"], level="bachelor")
        facts(direction, "direction", {"official_code": program["code"], "name": program["direction"], "status": "active"})
        direction_states[dk] = str(direction["entity_id"])
    if pk not in program_states:
        p = create_program(fixture, oid, roles, provenance, direction_id=direction_states[dk],
                           name=program["name"], year=None)
        facts(p, "program", {"name": program["name"], "program_kind": "main", "status": "active"})
        program_states[pk] = {}
        program_states[pk]["program"] = str(p["entity_id"])
    state = program_states[pk]
    if cohort not in state:
        impl = create_implementation(fixture, oid, roles, provenance, program_id=state["program"],
                                     year=cohort, language=None, language_status="unknown",
                                     campus_state="unknown", idem=f"curr:{pk}:{cohort}")
        facts(impl, "implementation", {"study_form": "очная", "admission_year": cohort, "status": "active"})
        state[cohort] = str(impl["entity_id"])
    return state[cohort]


def import_document(fixture, org, raw, doc, entries, programs, links, anchors):
    started = perf_counter()
    oid, roles = org["org_id"], org["roles"]
    tokens = {r: v["token"] for r, v in roles.items() if isinstance(v, dict)}
    with fixture.connect("importer", autocommit=True) as imp, fixture.connect("editor", autocommit=True) as edit:
        artifact, doc_version = register(imp, tokens["importer"], oid, raw, doc)
        decision = authority(fixture, org, doc, artifact)
        prepared = []
        for edition, rows in entries:
            coordinate = f"edition:{edition['cohort']}"
            obs = observe(imp, tokens["importer"], oid, artifact, doc_version, coordinate,
                          canonical({"rows": len(rows), "first": rows[0]["locator"], "last": rows[-1]["locator"]}),
                          doc["retrieved_at"])
            impl = academic(fixture, org, programs[edition["program"]], edition,
                          {"observation_id": str(obs), "decision_id": str(decision)}, anchors)
            prepared.append((edition, rows, impl, obs))
        revision = doc["sha256"]
        args = (imp, tokens["importer"], oid, f"curr:{doc['id']}", revision, revision, [artifact])
        with claim_run(*args) as run:
            if run.result is not None:
                raise RuntimeError("fresh import unexpectedly replayed")
            wi = run.writer(imp, tokens["importer"], "ingest")
            we = run.writer(edit, tokens["editor"], "edit")
            writer = Writer(oid, we, tokens["editor"], wi, tokens["importer"])
            result = {}
            quarantined = 0
            for edition, rows, impl, obs in prepared:
                paths = evaluate(edition, links["teaching"], links["requirements"], "career-skills-v1")
                fields = dict(plan_key=edition["plan"], status=edition["status"],
                              source_sha=edition["source_sha256"], payload=canonical(
                                  {"edition": edition["id"], "records": rows}),
                              career_payload=canonical(paths))
                if impl:
                    fields["implementation"] = impl
                if edition["cohort"] is not None:
                    fields["cohort"] = edition["cohort"]
                key = f"{edition['plan']}:{edition['cohort']}"
                # Batch-scoped command keys are stable across retries of this source.
                item = Item(SCHEMA, key, fields, obs, decision, valid_from_open=True, valid_to_open=True)
                result[key] = writer.write([item])[key]
                for n, row in enumerate(rows, 1):
                    if row["category"] not in ("unparsed", "excluded_page") and not (n == 1 and edition["status"] == "outline"):
                        continue
                    problem = observe(wi, tokens["importer"], oid, artifact, doc_version,
                                      row["locator"], canonical({"category": row["category"]}), doc["retrieved_at"])
                    scalar(wi, """SELECT ing.quarantine_row(%s,%s::uuid,%s::uuid,%s,%s,%s,%s,%s,%s::uuid)""",
                           (tokens["importer"], oid, run.run_id, f"plan-{edition['cohort']}", n, row["locator"],
                            "layout_needs_review" if edition["status"] != "outline" else "full_plan_unavailable", Jsonb({"reason": row.get("reason", row["category"])}), problem))
                    quarantined += 1
            counts = {"canonical_total": len(result)}
            closed = run.finish(edit, tokens["editor"], "succeeded", counts)
        with claim_run(*args) as repeated:
            assert repeated.result == closed
        return result, closed, quarantined, round((perf_counter()-started)*1000, 3)


def experiment(fixture, raw, control, inputs):
    from remediation_helpers import make_org

    assert version("andromeda-db2") == "0.3.0.dev10"
    with fixture.admin() as admin:
        server = scalar(admin, "SHOW server_version_num")
        migration = scalar(admin, "SELECT version_num FROM db2_meta.alembic_version_db2")
        assert (server, migration) == ("160012", "0023_adm_disclosure")
        admin.execute("SET LOCAL ROLE andromeda_db2_owner")
        SCHEMA.install(admin)
    evidence = {"postgres": server, "sdk": version("andromeda-db2"), "migration": migration,
                "imports": [], "releases": {}}
    grouped = defaultdict(lambda: defaultdict(list))
    parse_timings = {}
    for edition, rows in load(raw, control, set(inputs), parse_timings):
        grouped[edition["organization"]][edition["document"]].append((edition, rows))
    source_index = {x["id"]: x for x in documents(control)}
    programs = read_json(ROOT / "data/programs.json") + read_json(ROOT / "data/additional-programs.json") + (read_json(ROOT / "data/control-programs.json") if control else [])
    programs = {p["id"]: p for p in programs}
    links = read_json(ROOT / "data/career.json")
    if control:
        links["teaching"] += read_json(ROOT / "data/control-career.json")
    validate_career(links, list(source_index.values()))
    organization = {key: make_org(fixture, key) for key in grouped}
    anchors = ({}, {})
    for org_key, by_doc in grouped.items():
        org = organization[org_key]
        oid = org["org_id"]
        tokens = {r: v["token"] for r, v in org["roles"].items() if isinstance(v, dict)}
        stored = {}
        for source_id, entries in by_doc.items():
            revisions, receipt, quarantine, duration = import_document(fixture, org, raw,
                source_index[source_id], entries, programs, links, anchors)
            stored.update(revisions)
            evidence["imports"].append(dict(organization=org_key, source=source_id, extract_ms=parse_timings[source_id],
                run_id=receipt.get("run_id"), quarantined=quarantine, edition_count=len(entries),
                replayed=True, duration_ms=duration))
        with fixture.connect("editor", autocommit=True) as editor, fixture.connect("reviewer", autocommit=True) as review, fixture.connect("reader", autocommit=True) as reader:
            def publish(key):
                release = pub.publish_release(editor, tokens["editor"], review, tokens["reviewer"], oid,
                            CHANNEL, key, valid_on=DAY, policy_key=SCHEMA.kind, policy_version="1")
                if release["validation"]["status"] != "passed":
                    raise RuntimeError(f"release validation: {release['validation']}")
                return release
            first = publish(f"curr-first-{org_key}")
            release_id = first["release_id"]
            launch = perf_counter()
            old_view = pub.read_release(reader, tokens["reader"], release_id)
            active = pub.read_active_release(reader, tokens["reader"], oid, CHANNEL)
            assert active["id"] == old_view["id"] == release_id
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
            assert pub.verify_release(reader, tokens["reader"], release_id)["valid"]
            evidence["releases"][org_key] = dict(id=release_id, manifest=first["validation"]["manifest_digest"],
                semantic_digest=digest(sorted(samples)), entry_counts=first["entry_counts"], read_ms=round(read_ms,3),
                query_ms=round(query_ms, 4), reverse_rows=len(reverse), forward_rows=len(forward))
            if org_key == next(iter(grouped)):
                replay_history(fixture, org, raw, source_index, by_doc, stored,
                               editor, reader, tokens, release_id, old_view, publish, evidence)
            other = next((o for k, o in organization.items() if k != org_key), None)
            if other:
                try:
                    denied = pub.read_release(reader, other["roles"]["reader"]["token"], release_id)
                except psycopg.errors.InsufficientPrivilege:
                    denied = None
                assert denied is None
                evidence["isolation_verified"] = True
    return evidence


def replay_history(fixture, org, raw, source_index, by_doc, stored, editor, reader,
                   tokens, first_id, first_view, publish, evidence):
    # Synthetic late editorial correction. The actual source bytes and edition
    # are kept and the unchanged document is observed with a distinct locator.
    doc = source_index[next(iter(by_doc))]
    key, original = next(iter(stored.items()))
    if not key.startswith(by_doc[doc["id"]][0][0]["plan"]):
        raise RuntimeError("mismatched correction source")
    oid = org["org_id"]
    original_view = value_at(reader, tokens["reader"], SCHEMA.kind, original["entity_id"],
                             valid_on=DAY, known_at=datetime.fromisoformat(original["recorded_at"]))
    fields = dict(original_view["canonical_json"]["fields"])
    career_before = json.loads(fields["career_payload"])
    fields["career_payload"] = canonical([dict(v, review_context="synthetic_late_review") for v in career_before])
    with fixture.connect("importer", autocommit=True) as imp:
        fixture_bytes = (canonical({"synthetic": True, "supersedes_source": doc["sha256"],
                                     "late_review": "synthetic_late_review"})+"\n").encode("utf-8")
        captured = CapturedFile(name="synthetic-correction.jsonl", payload=fixture_bytes,
                                supplier="Stage 05.3.1 synthetic correction", dataset="curriculum_lab",
                                edition="v2", observed_at=datetime.fromisoformat(doc["retrieved_at"]))
        stored_correction = captured.store(imp, tokens["importer"], oid)
        artifact = stored_correction.artifact_id
        doc_version = scalar(imp, """SELECT prv.register_document_edition(%s,%s::uuid,%s::uuid,
            'source',%s::uuid,%s,'synthetic_correction',%s,NULL,NULL,'v2',NULL)""",
            (tokens["importer"], oid, artifact, stored_correction.source_id, "Synthetic correction", "curr-synthetic"))
        coord = "synthetic-correction"
        obs = observe(imp, tokens["importer"], oid, artifact, doc_version, coord,
                      fixture_bytes.decode("utf-8").strip(), doc["retrieved_at"])
        decision = authority(fixture, org, dict(doc, sha256=captured.content_digest), artifact, coord)
        correction = Item(SCHEMA, key, fields, obs, decision, valid_from_open=True, valid_to_open=True)
        writer = Writer(oid, editor, tokens["editor"], imp, tokens["importer"])
        changed = writer.revise([correction], previous={key: original}, edition="synthetic-late-1")[key]
    assert changed["entity_id"] == original["entity_id"] and changed["version_id"] != original["version_id"]
    second = publish("curr-second-synthetic")
    assert pub.read_release(reader, tokens["reader"], first_id) == first_view
    assert pub.read_active_release(reader, tokens["reader"], oid, CHANNEL)["id"] == second["release_id"]
    before = value_at(reader, tokens["reader"], SCHEMA.kind, original["entity_id"],
                      valid_on=DAY, known_at=datetime.fromisoformat(original["recorded_at"]))
    after = value_at(reader, tokens["reader"], SCHEMA.kind, original["entity_id"],
                     valid_on=DAY, known_at=datetime.fromisoformat(changed["recorded_at"]))
    assert before["canonical_json"]["fields"]["career_payload"] != after["canonical_json"]["fields"]["career_payload"]
    evidence["synthetic_history"] = {"original_release": first_id, "correction_release": second["release_id"],
         "old_release_equal": True, "old_fields_equal": before == original_view, "different_version": True,
         "first_source_sha256": doc["sha256"], "synthetic_correction_sha256": captured.content_digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--inputs", nargs="+", help="Limit to specific plan IDs")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    product = args.product.resolve()
    requested = args.inputs or [d["id"] for d in documents(args.control) if d.get("adapter")]
    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    from helpers import DisposableCluster, GROUP_FOR_ROLE, LOGIN_ROLES, TestDatabase

    # Product fixture supplies role provisioning and isolated PostgreSQL startup.
    # Alembic imports the installed package because the platform checkout is absent
    # from sys.path and alembic.ini points to the installed migration scripts.
    from alembic import command
    from alembic.config import Config
    import os
    import andromeda_db2

    assert product not in Path(andromeda_db2.__file__).resolve().parents
    try:
        CapturedFile.read(source_file(args.raw, next(
            d for d in documents(args.control) if d["id"] == requested[0])),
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
            evidence = experiment(fixture, args.raw, args.control, requested)
            evidence["capture_file_counterexample"] = capture_limit
            write_json(args.out, evidence)
        finally:
            cluster.stop()


if __name__ == "__main__":
    main()

