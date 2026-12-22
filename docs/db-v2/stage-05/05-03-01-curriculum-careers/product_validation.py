"""Exercise the installed Curriculum SDK on the registered plans in PostgreSQL 16.12."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
import json
import os
import secrets
import subprocess
import sys
import tempfile
from time import perf_counter
from uuid import uuid4

from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.errors import InvalidParameterValue
from sqlalchemy.engine import URL

import andromeda_db2
from andromeda_db2.bootstrap import create_test_login
from andromeda_db2.curriculum import BinarySource, CurriculumClient, PDF, UnsupportedDocument

from lab import documents, load, programs, reviewed, source_file, write_json
from product_adapter import RegisteredPlanAdapter, capture


def demand(condition, message):
    if not condition:
        raise RuntimeError(message)


def table_state(db):
    with db.admin() as conn:
        tables = conn.execute("""SELECT schemaname,tablename FROM pg_tables
            WHERE schemaname NOT IN ('pg_catalog','information_schema','db2_meta') ORDER BY 1,2""").fetchall()
        return {f"{schema}.{table}": conn.execute(sql.SQL("""
            SELECT count(*), coalesce(md5(string_agg(fingerprint,'' ORDER BY fingerprint)),md5(''))
            FROM (SELECT md5(to_jsonb(row)::text) AS fingerprint FROM {} AS row) grouped
        """).format(sql.Identifier(schema, table))).fetchone() for schema, table in tables}


def add_org(db, label, setup_org_roles, seed_provenance):
    org = str(uuid4())
    roles = setup_org_roles(db, org, read=True)
    prov = seed_provenance(db, org, roles, label=label)
    tokens = {name: data["token"] for name, data in roles.items() if isinstance(data, dict)}
    with db.connect("editor", autocommit=True) as conn:
        conn.execute("""SELECT core.create_organization(%s,%s::uuid,%s,'university',NULL,
            'https://example.test','active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tokens["editor"], org, label, prov["observation_id"], prov["decision_id"], f"lab:{label}"))
    return org, roles, prov


def academic_versions(db, org, tokens, provenance, by_program, registry):
    versions = {}
    anchor = (provenance["observation_id"], provenance["decision_id"])
    with db.connect("editor", autocommit=True) as conn:
        for key, cohorts in by_program.items():
            program = registry[key]
            direction = conn.execute("""SELECT prg.create_direction(p_token=>%s,p_organization_id=>%s::uuid,
                p_level_code=>'bachelor',p_official_code=>%s,p_name=>%s,
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
                (tokens["editor"], org, program["code"], program["direction"], *anchor,
                 f"curr-direction:{program['code']}:{program['direction']}")).fetchone()[0]["entity_id"]
            definition = conn.execute("""SELECT prg.create_program(p_token=>%s,p_organization_id=>%s::uuid,
                p_direction_id=>%s::uuid,p_name=>%s,
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
                (tokens["editor"], org, direction, program["name"], *anchor, f"curr-program:{key}")).fetchone()[0]
            versions[key] = {}
            for year in sorted(cohorts):
                versions[key][year] = conn.execute("""SELECT prg.create_implementation(p_token=>%s,
                    p_organization_id=>%s::uuid,p_program_id=>%s::uuid,p_admission_year=>%s::integer,
                    p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
                    (tokens["editor"], org, definition["entity_id"], year, *anchor, f"curr-cohort:{key}:{year}"),
                ).fetchone()[0]["version_id"]
    return versions


def selection(document, *selected):
    return dict(document=document, cohort=2025, selection={
        "Б1.В.ДВ.01": ["План!A63:CY63"],
        "Б1.В.ДВ.02": [f"План!A{row}:CY{row}" for row in selected],
        "Б1.В.ДВ.03": ["План!A71:CY71"],
    })


def verified_opportunities(responses):
    return {
        (edition["source_key"], edition["cohort"], item["requirement"]["role_key"],
         item["requirement"]["function_code"], basis["plan_locator"], basis["sha256"])
        for response in responses.values() for edition in response["editions"] for item in edition["career"]
        for basis in item["grounds"] if basis["extent"] == "partial"
    }


def independent_opportunities(corpus, ledger):
    return {
        (edition["document"], edition["cohort"], answer["requirement"]["role"],
         answer["requirement"]["function"], answer["plan_row"], answer["basis"]["chain"]["teaching"]["sha256"])
        for edition, _ in corpus for answer in ledger.evaluate(edition) if answer["state"] == "reasoned"
    }


def exercise_org(db, docs, registry, corpus, ledger, raw, new_raw, setup, restart, stress):
    org, roles, provenance = setup
    tokens = {role: db.issue_token_for(role, data["actor_id"], [role], org)
              for role, data in roles.items() if isinstance(data, dict)}

    def deliver(key, source, adapter=None):
        with db.connect("importer", autocommit=True) as conn:
            return CurriculumClient(conn, tokens["importer"], org).deliver(key, source, adapter)

    by_program = {}
    for edition, _ in corpus:
        if edition["cohort"] is not None:
            by_program.setdefault(edition["program"], set()).add(edition["cohort"])
    roots = {record["id"]: new_raw if record.get("corpus") == "holdout" else raw for record in docs}
    bindings = academic_versions(db, org, tokens, provenance, by_program, registry)
    indexes = {}
    results = []
    supplies = {}
    for record in docs:
        print(f"apply {record['id']}", flush=True)
        source = capture(source_file(roots[record["id"]], record), record)
        adapter = (RegisteredPlanAdapter(record, registry[record["program"]], bindings[record["program"]])
                   if record["adapter"] != "itmo_grid" else None)
        first = table_state(db) if stress else None
        start = perf_counter()
        if stress:
            with db.connect("importer", autocommit=True) as conn, conn.transaction(force_rollback=True):
                provisional = CurriculumClient(conn, tokens["importer"], org).deliver(record["id"], source, adapter)
                demand(provisional["status"] == "accepted", f"provisional {record['id']}")
            demand(table_state(db) == first, f"rollback changed application tables for {record['id']}")
        t1 = perf_counter()
        receipt = deliver(record["id"], source, adapter)
        demand(receipt["status"] == "accepted" and not receipt["replayed"], f"initial delivery {record['id']}")
        demand(deliver(record["id"], source, adapter) == dict(receipt, replayed=True), f"replay {record['id']}")
        indexes[record["id"]] = receipt
        supplies[record["id"]] = (source, adapter)
        results.append({"document": record["id"], "source_sha256": receipt["sha256"],
                        "editions": len(receipt["editions"]), "coverage": "outline" if adapter is None else "parsed",
                        "rollback_ms": (t1-start)*1000, "apply_and_replay_ms": (perf_counter()-t1)*1000})

    if stress:
        before = table_state(db)
        restart()
        for key, (source, adapter) in supplies.items():
            demand(deliver(key, source, adapter) == dict(indexes[key], replayed=True), f"restart replay {key}")
            with ThreadPoolExecutor(max_workers=2) as pool:
                batch = list(pool.map(lambda unused: deliver(key, source, adapter), range(2)))
            demand(all(receipt == dict(indexes[key], replayed=True) for receipt in batch), f"concurrent replay {key}")
        demand(table_state(db) == before, "replays changed the application table state")

    all_sources = {d["id"]:d for d in documents(True, True)}

    def reference(key):
        if key not in indexes:
            record = all_sources[key]
            folder = new_raw if record.get("corpus") == "holdout" else raw
            captured = capture(source_file(folder, record), record)
            indexes[key] = deliver(key, captured)
        return indexes[key]["document"]

    events = []
    requirement_keys = {}
    for requirement in ledger.inputs["links"]["requirements"]:
        role = requirement["role"]
        key = f"{role}:{requirement['function']}:{requirement['locator']}"
        events.append(dict(sequence=len(events)+1, action="accept", kind="requirement", key=key,
                           role=role, function=requirement["function"], document=reference(requirement["document"]),
                           locator=requirement["locator"], statement=requirement["interpretation"],
                           review="Registered professional standard"))
        requirement_keys[key] = events[-1]["sequence"]

    for edition, _ in corpus:
        receipt = indexes[edition["document"]]
        matching_edition = next((e["id"] for e in receipt["editions"] if e["cohort"]==edition["cohort"]), None)
        if matching_edition is None:
            continue
        for claim in ledger.evaluate(edition):
            if claim["state"] != "reasoned":
                continue
            content = claim["content"]
            requirement = claim["requirement"]
            key = f"{requirement['role']}:{requirement['function']}:{requirement['locator']}"
            extra = content.get("corroboration")
            proof = dict(corroboration_document=reference(extra["document"]),
                         corroboration_locator=extra["locator"]) if extra else {}
            events.append(dict(sequence=len(events)+1, action="accept", kind="claim", key=claim["identity"],
                               requirement_sequence=requirement_keys[key], edition=matching_edition,
                               plan_locator=claim["plan_row"], document=reference(content["content"]),
                               locator=content["content_locator"], extent="partial", outcome=content["outcome"],
                               review=claim["basis"]["event"]["review"], **proof))

    if "nn-rpis-plan-2025" in indexes:
        policy = b'{"synthetic":true,"rule":"fixture compatibility policy"}'
        artifact = BinarySource(source_key="synthetic-policy", edition="v1", publisher="Synthetic control",
                                origin="https://example.test/compatibility", observed_at=datetime(2026,1,1,tzinfo=UTC),
                                media_type="application/json", payload=policy, expected_sha256=sha256(policy).hexdigest())
        ref = deliver("synthetic-policy", artifact)["document"]
        edition = indexes["nn-rpis-plan-2025"]["editions"][0]["id"]
        events.append(dict(sequence=len(events)+1, action="accept", kind="compatibility", key="synthetic-exclusion",
                           edition=edition, left_group="Б1.В.ДВ.01", left_option="План!A63:CY63",
                           right_group="Б1.В.ДВ.02", right_option="План!A66:CY66", verdict="exclude",
                           synthetic=True, document=ref, locator="fixture:1", review="Synthetic exclusion"))

    with (db.connect("reader", autocommit=True) as rd, db.connect("reviewer", autocommit=True) as rv,
          db.connect("editor", autocommit=True) as wr):
        reader = CurriculumClient(rd, tokens["reader"], org)
        editor = CurriculumClient(rv, tokens["reviewer"], org)
        publisher = CurriculumClient(wr, tokens["editor"], org)
        previous = reader.answer(plan="bootstrap")["revision"]
        current = editor.edit_catalog(previous, events)["revision"]
        published = publisher.publish(current)
        release = published["release"]
        forward = {key: reader.answer(plan=f"{key}:plan") for key in by_program}
        backward = {event["role"]: reader.answer(role=event["role"])
                    for event in events if event["kind"]=="requirement"}
        expected = independent_opportunities(corpus, ledger)
        demand(verified_opportunities(forward) == verified_opportunities(backward) == expected,
               "stored Product grounds differ from independently evaluated registered evidence")
        result = {"supplies": results, "release": release, "revision": current, "forward": forward, "reverse": backward,
                  "projection": published["projection"], "independent_grounds": len(expected)}
        if "nn-rpis-plan-2025" not in indexes:
            return result
        request = selection(indexes["nn-rpis-plan-2025"]["document"], 66)
        plan = "nn-rpis:plan"
        role = next(e["role"] for e in events if e.get("function")=="B/01.5")
        before = reader.answer(plan=plan, request=request)
        reverse = reader.answer(role=role, request=request)
        blocked = next(x for x in before["editions"] if x["cohort"]==2025)
        demand(blocked["global_compatibility"]=="known_conflict" and not blocked["career"], "synthetic restriction")
        demand(blocked == next(x for x in reverse["editions"] if x["id"]==blocked["id"]), "reverse restriction")
        original = deepcopy(events)
        events.append(dict(sequence=len(events)+1, action="revoke", kind="compatibility", key="synthetic-exclusion",
                           review="Withdraw only the synthetic exclusion"))
        revised = editor.edit_catalog(current, events)["revision"]
        demand(reader.answer(plan=plan, request=request)["status"]=="stale", "old response remained current")
        demand(publisher.publish(current)["status"]=="stale", "stale activation accepted")
        demand(reader.answer(plan=plan, request=request, release=release)==before, "release history changed")
        try:
            editor.edit_catalog(revised, original)
        except InvalidParameterValue as error:
            demand(error.diag.message_primary == "immutable_catalog_prefix", "unexpected rejection")
        else:
            raise RuntimeError("catalog prefix rewritten")
        result["projection_after_rule_withdrawal"] = publisher.publish(revised)["projection"]
        result["route_after_withdrawal"] = {
            str(rows): next(x for x in reader.answer(plan=plan,
                    request=selection(indexes["nn-rpis-plan-2025"]["document"], *rows))["editions"] if x["cohort"]==2025)
            for rows in [(66,), (67,), (66,67)]
        }
        result["synthetic_historical_conflict"] = blocked
        with tempfile.TemporaryDirectory() as work:
            path = Path(work)/"selection.json"
            write_json(path, request)
            command_line = [sys.executable, "-m", "andromeda_db2.curriculum", "--organization", org,
                            "--plan", plan, "--selection", str(path)]
            env = dict(os.environ, ANDROMEDA_DB2_CURRICULUM_DSN=db.role_dsns["reader"],
                       ANDROMEDA_DB2_CURRICULUM_TOKEN=tokens["reader"])
            output = subprocess.run(command_line, capture_output=True, check=True, encoding="utf-8", env=env)
            demand(json.loads(output.stdout)==reader.answer(plan=plan, request=request), "CLI differs from SDK")
        return result



def format_probe(db, source_path, setup):
    # This optional source is outside the accepted plan count.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent/"05-03-02-career-operations"))
    from dstu_format_probe import DOCUMENT, inspect_bytes

    org, roles, _ = setup
    token = db.issue_token_for("importer", roles["importer"]["actor_id"], ["importer"], org)
    source = BinarySource.from_file(source_path, source_key=DOCUMENT["source"], edition="2024",
                                    publisher="Донской государственный технический университет", origin=DOCUMENT["origin"],
                                    observed_at=datetime(2026, 12, 22, tzinfo=UTC), media_type=PDF,
                                    expected_sha256=DOCUMENT["sha256"])

    class SplitSemesterProbe:
        version = "dstu-split-semester-control-v1"
        result = None

        def parse(self, document):
            self.result = inspect_bytes(document.payload)
            raise UnsupportedDocument("unresolved code readings in the compared halves")

    adapter = SplitSemesterProbe()
    with db.connect("importer", autocommit=True) as conn:
        ingestion = CurriculumClient(conn, token, org)
        first = ingestion.deliver("dstu-format-control", source, adapter)
        replay = ingestion.deliver("dstu-format-control", source, adapter)
    demand(first["status"]=="quarantined" and first["issue"]=="unsupported_observations"
           and first["editions"]==[] and replay==dict(first,replayed=True),
           "ambiguous split-semester PDF did not keep its original quarantine")
    return {"record": first, "replay": replay, "control": adapter.result}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("product", "raw", "new-raw", "out"):
        parser.add_argument(f"--{argument}", required=True, type=Path)
    parser.add_argument("--stress", action="store_true")
    parser.add_argument("--format-probe", type=Path, help="Registered DSTU PDF outside the accepted plan count")
    parser.add_argument("--organization", action="append", help="Limit a diagnostic run to accepted organization keys")
    args = parser.parse_args()
    product = args.product.resolve()
    demand(product not in Path(andromeda_db2.__file__).resolve().parents, "install the SDK outside the checkout")
    sys.path.insert(0, str(product/"backend/db_v2/tests"))
    from auth_helpers import setup_org_roles, seed_provenance
    from helpers import DisposableCluster, GROUP_FOR_ROLE, LOGIN_ROLES, TestDatabase

    all_docs = [record for record in documents(True, True) if record.get("adapter")]
    registry = programs(True, True)
    if args.organization:
        all_docs = [record for record in all_docs if registry[record["program"]]["organization"] in args.organization]
    grouped = {registry[record["program"]]["organization"] for record in all_docs}
    demand(bool(grouped), "no registered sources in the selected organizations")
    print(f"extracting {len(all_docs)} registered plans", flush=True)
    pairs = load(args.raw, True, include={record["id"] for record in all_docs}, new_raw=args.new_raw)
    ledger = reviewed(args.raw, True, args.new_raw)
    with tempfile.TemporaryDirectory(prefix="stage0532-curriculum-") as home:
        cluster = DisposableCluster(Path(home))
        name = "andromeda_db2_test_curriculum"
        try:
            cluster.start()
            deployed = cluster.bootstrap(name)
            os.environ.update(ANDROMEDA_DB2_ENVIRONMENT="test", ANDROMEDA_DB2_EXPECTED_DATABASE=name,
                              ANDROMEDA_DB2_URL=deployed["migrator_dsn"])
            alembic = Config()
            alembic.set_main_option("script_location", str(Path(andromeda_db2.__file__).parent/"migrations"))
            command.upgrade(alembic, "head")
            dsns = {}
            for role, user in LOGIN_ROLES.items():
                _, password = create_test_login(cluster.admin_dsn(), "postgres", user, GROUP_FOR_ROLE[role],
                                                secrets.token_urlsafe(24))
                dsns[role] = URL.create("postgresql", username=user, password=password, host="127.0.0.1",
                                       port=cluster.port, database=name).render_as_string(hide_password=False)
            db = TestDatabase(cluster.admin_dsn(name), name, dsns, deployed["migrator_dsn"])
            result = {}
            experimental = add_org(db, "dstu-control", setup_org_roles, seed_provenance) if args.format_probe else None
            setup = {label: add_org(db, label, setup_org_roles, seed_provenance) for label in sorted(grouped)}

            def restart():
                cluster.stop()
                subprocess.run([cluster._bin("pg_ctl"), "-D", str(cluster.data), "-l",str(cluster.log), "-w","start"],
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)

            for label in sorted(grouped):
                result[label] = exercise_org(db, [d for d in all_docs if registry[d["program"]]["organization"] == label],
                                             registry, [(e,r) for e,r in pairs if e["organization"]==label],
                                             ledger, args.raw, args.new_raw, setup[label], restart, args.stress)
            with db.admin() as connection:
                version = int(connection.execute("SHOW server_version_num").fetchone()[0])
            demand(version==160012,"PostgreSQL 16.12 is required")
            probe = format_probe(db, args.format_probe, experimental) if experimental else None
            write_json(args.out, {"sdk": andromeda_db2.__version__, "postgres": version, "organizations": result,
                                  "stress": args.stress, "application_tables": len(table_state(db)), "format_probe": probe})
        finally:
            cluster.stop()


if __name__ == "__main__":
    main()
