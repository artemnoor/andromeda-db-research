"""Compare the Product sparse cache with a full reduction of its typed inputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from queue import Queue
from statistics import median
from time import monotonic, perf_counter, sleep

from andromeda_db2.curriculum import CurriculumClient
from psycopg.errors import ForeignKeyViolation

from classification_acceptance import isolated_database
from lab import documents, load, programs, reviewed, source_file, write_json
from model import digest
from product_adapter import RegisteredPlanAdapter, capture
from product_validation import academic_versions, add_org, demand


def full_projection(db, org, release, revision):
    """Read immutable rows and derive the active pairs without the delta implementation."""
    with db.admin() as conn:

        def rows(table):
            from psycopg import sql

            query = sql.SQL(
                "SELECT to_jsonb(row) FROM cur.{} row WHERE organization_id=%s"
            )
            return [
                r[0] for r in conn.execute(query.format(sql.Identifier(table)), (org,))
            ]

        newest = {}
        for row in sorted(rows("edition"), key=lambda item: item["at_revision"]):
            if row["at_revision"] <= revision:
                newest[row["plan_key"], row["cohort"]] = row
        superseded = {
            doc["supersedes_id"]
            for doc in rows("document")
            if doc["supersedes_id"] and doc["at_revision"] <= revision
        }
        editions = {
            e["id"]: e for e in newest.values() if e["document_id"] not in superseded
        }
        events = {}
        for row in sorted(rows("editorial_event"), key=lambda item: item["sequence"]):
            if row["at_revision"] <= revision:
                events[row["kind"], row["subject_key"]] = row
        active = {
            event["sequence"]
            for event in events.values()
            if event["action"] == "accept"
        }
        requirements = {
            r["sequence"]: r
            for r in rows("requirement")
            if r["sequence"] in active and r["document_id"] not in superseded
        }
        claims = rows("claim")
        result = {}
        for edition_id in editions:
            for requirement in requirements:
                observed = sorted(
                    c["sequence"]
                    for c in claims
                    if c["sequence"] in active
                    and (c["edition_id"], c["requirement_sequence"])
                    == (edition_id, requirement)
                    and c["evidence_document_id"] not in superseded
                    and c["corroboration_document_id"] not in superseded
                )
                if observed:
                    result[edition_id, requirement] = observed
        indexed = {
            (r["edition_id"], r["requirement_sequence"]): r["claim_sequences"]
            for r in rows("projection_pair")
            if r["release_id"] == release
        }
        public = [
            (
                editions[id_]["plan_key"],
                editions[id_]["cohort"],
                requirements[req]["function_code"],
                links,
            )
            for (id_, req), links in result.items()
        ]
    demand(
        result == indexed,
        f"full and addressed Product projection differ at revision {revision}",
    )
    return {
        "pairs": len(result),
        "full_pairs_examined": len(editions) * len(requirements),
        "digest": digest(sorted(public)),
    }


def run_cases(db, raw, setup_roles, seed_provenance):
    org, roles, proof = add_org(db, "projection-controls", setup_roles, seed_provenance)
    tokens = {
        name: data["token"] for name, data in roles.items() if isinstance(data, dict)
    }
    program = programs(True)["nn-pip"]
    records = {record["id"]: record for record in documents(True)}
    plan_doc = records["nn-pip-plan-2025"]
    plan = "nn-pip:plan"
    pairs = load(raw, True, {"nn-pip-plan-2025"})
    evidence = reviewed(raw, True)
    accepted = [
        item
        for item in evidence.evaluate(pairs[0][0])
        if item["state"] == "reasoned"
        and item["content"]["content"] == "nn-pip-rpd-154"
    ]
    demand(
        {item["requirement"]["function"] for item in accepted} == {"В/03.4", "А/04.3"},
        "registered RPD does not support both expected educational cases",
    )
    versions = academic_versions(
        db, org, tokens, proof, {"nn-pip": {2025}}, {"nn-pip": program}
    )
    plan_source = capture(source_file(raw, plan_doc), plan_doc)
    teaching = capture(
        source_file(raw, records["nn-pip-rpd-154"]), records["nn-pip-rpd-154"]
    )
    standard = capture(source_file(raw, records["ps-prog"]), records["ps-prog"])
    adapter = RegisteredPlanAdapter(plan_doc, program, versions["nn-pip"])
    cases = {}
    journal = []

    with (
        db.connect("importer", autocommit=True) as ingest,
        db.connect("reviewer", autocommit=True) as decide,
        db.connect("editor", autocommit=True) as publish,
        db.connect("reader", autocommit=True) as read,
    ):
        importer = CurriculumClient(ingest, tokens["importer"], org)
        reviewer = CurriculumClient(decide, tokens["reviewer"], org)
        publisher = CurriculumClient(publish, tokens["editor"], org)
        reader = CurriculumClient(read, tokens["reader"], org)
        receipt = importer.deliver("real-plan", plan_source, adapter)
        edition = receipt["editions"][0]["id"]
        teaching_ref = importer.deliver("real-teaching", teaching)["document"]
        work_ref = importer.deliver("real-work", standard)["document"]

        def update(events):
            revision = reader.answer(plan=plan)["revision"]
            entries = [
                dict(event, sequence=len(journal) + i)
                for i, event in enumerate(events, 1)
            ]
            outcome = reviewer.edit_catalog(revision, [*journal, *entries])
            demand(outcome["status"] == "accepted", "catalog rejected control update")
            journal.extend(entries)

        def publish_case(label):
            stamp = reader.answer(plan=plan)["revision"]
            start = perf_counter()
            outcome = publisher.publish(stamp)
            elapsed = (perf_counter() - start) * 1000
            oracle = full_projection(db, org, outcome["release"], stamp)
            demand(
                outcome["projection"]["pairs"] == oracle["pairs"],
                "reported pair count disagrees",
            )
            cases[label] = {
                **oracle,
                "addressed": outcome["projection"],
                "publish_wall_ms": round(elapsed, 3),
            }
            return outcome["release"]

        def document_change(source, previous, key, parser=None):
            data = source.payload + f"\n% synthetic acceptance change: {key}\n".encode()
            replacement = replace(
                source,
                edition=key,
                payload=data,
                expected_sha256=sha256(data).hexdigest(),
                supersedes=previous,
            )
            return importer.deliver(key, replacement, parser)["document"]

        requirements = []
        claims = []
        for pos, item in enumerate(accepted, 1):
            req = item["requirement"]
            requirements.append(
                {
                    "kind": "requirement",
                    "key": f"req-{pos}",
                    "action": "accept",
                    "review": "registered standard",
                    "role": req["role"],
                    "function": req["function"],
                    "statement": req["interpretation"],
                    "document": work_ref,
                    "locator": req["locator"],
                }
            )
            claims.append(
                {
                    "kind": "claim",
                    "key": f"claim-{pos}",
                    "action": "accept",
                    "review": "registered partial evidence",
                    "edition": edition,
                    "requirement_sequence": pos,
                    "plan_locator": item["plan_row"],
                    "document": teaching_ref,
                    "locator": item["content"]["content_locator"],
                    "extent": "partial",
                    "outcome": item["content"]["outcome"],
                }
            )
        update([*requirements, *claims])
        historical = publish_case("baseline")
        snapshot = reader.answer(plan=plan, release=historical)
        update([dict(claims[0], outcome="Synthetic annotation update for acceptance")])
        publish_case("one_annotation")

        def revoke(claim):
            return {key: claim[key] for key in ("key", "kind")} | {
                "action": "revoke",
                "review": "Synthetic withdrawal",
            }

        update([revoke(claims[0])])
        publish_case("remove_teaching_claim")
        update([claims[0]])
        publish_case("restore_observed_approved_claim")
        try:
            update(
                [
                    dict(
                        claims[0],
                        key="unobserved-control",
                        plan_locator="observations:missing",
                    )
                ]
            )
        except ForeignKeyViolation:
            pass
        else:
            raise RuntimeError("unobserved curriculum row was accepted")
        publish_case("add_unobserved_teaching_claim")
        previous_revision = reader.answer(plan=plan)["revision"]
        started = Queue()

        def attempt_previous_publication():
            with db.connect("editor", autocommit=True) as concurrent:
                previous = CurriculumClient(concurrent, tokens["editor"], org)
                started.put(concurrent.info.backend_pid)
                return previous.publish(previous_revision)

        with ThreadPoolExecutor(max_workers=1) as pool:
            with decide.transaction():
                update([revoke(claims[1])])
                attempt = pool.submit(attempt_previous_publication)
                pid = started.get(timeout=20)
                deadline = monotonic() + 20
                with db.admin() as inspector:
                    while True:
                        state = inspector.execute(
                            "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s",
                            (pid,),
                        ).fetchone()
                        inspector.rollback()
                        if state and state[0] == "Lock":
                            break
                        demand(
                            monotonic() < deadline and not attempt.done(),
                            "publication did not wait for catalog writer",
                        )
                        sleep(0.03)
                demand(
                    reader.answer(plan=plan)["revision"] == previous_revision,
                    "uncommitted revocation was served",
                )
            demand(
                attempt.result(timeout=30)["status"] == "stale",
                "old release activated after committed revocation",
            )
        demand(
            reader.answer(plan=plan)["status"] == "stale",
            "stale current confirmation survived revocation",
        )
        publish_case("decision_revocation")
        cases["decision_revocation"]["concurrent_read_and_publication_verified"] = True
        update([claims[1]])
        publish_case("restore_before_rpd_revision")
        amended_teaching = document_change(teaching, teaching_ref, "rpd-revision")
        demand(
            reader.answer(plan=plan)["status"] == "stale",
            "new RPD did not gate older claims",
        )
        publish_case("rpd_revision")
        demand(
            cases["rpd_revision"]["addressed"]["removed"] == 2,
            "RPD revision did not affect both functions",
        )

        document_change(standard, work_ref, "labor-revision")
        publish_case("labor_revision")
        alias = importer.deliver(
            "labor-alias", replace(standard, source_key="synthetic-alias-of-standard")
        )
        new_requirement_sequence = len(journal) + 1
        update([dict(req, document=alias["document"]) for req in requirements])
        publish_case("replace_labor_document_identity")

        # Synthetic editorial events use the new source as a control, outside the actual career register.
        update(
            [
                dict(
                    claim,
                    document=amended_teaching,
                    requirement_sequence=new_requirement_sequence + i,
                    review="Synthetic projection control",
                )
                for i, claim in enumerate(claims)
            ]
        )
        active = publish_case("rebind_revised_sources")
        info = snapshot["editions"][0]
        request = {
            "document": receipt["document"],
            "cohort": 2025,
            "selection": {
                group["key"]: group["options"][:1] for group in info["choice_groups"]
            },
        }
        before = reader.answer(plan=plan, request=request, release=active)
        bad_scope = reader.answer(
            plan=plan,
            request=request | {"document": "different-publication"},
            release=active,
        )
        stored = full_projection(db, org, active, before["revision"])
        demand(
            bad_scope["editions"][0]["status"] == "invalid_scope",
            "invalid document accepted",
        )
        cases["route_option"] = stored | {
            "selected_status": before["editions"][0]["status"],
            "old_document_status": "invalid_scope",
        }

        class SyntheticRemoval:
            version = "projection-mutation-v1"

            def parse(self, _):
                normalized = adapter.parse(plan_source)[0]
                edited = [
                    row
                    for row in normalized["elements"]
                    if row["locator"] != claims[0]["plan_locator"]
                ]
                return [normalized | {"elements": edited, "supersedes": edition}]

        corrected = document_change(
            plan_source, receipt["document"], "remove-plan-item", SyntheticRemoval()
        )
        publish_case("remove_plan_item")
        document_change(plan_source, corrected, "remove-edition")
        publish_case("remove_edition")
        demand(
            reader.answer(plan=plan)["editions"] == [],
            "unavailable edition remained current",
        )
        demand(
            reader.answer(plan=plan, release=historical) == snapshot,
            "Product history changed",
        )
    samples = [
        case["publish_wall_ms"] for case in cases.values() if "publish_wall_ms" in case
    ]
    return {
        "cases": cases,
        "rpd_functions": sorted(x["requirement"]["function"] for x in accepted),
        "history_preserved": True,
        "median_publish_wall_ms": round(median(samples), 3),
        "classification_case": "classification_acceptance.py",
        "scope": "Actual NN program and sources, with labelled synthetic deltas in a separate catalog",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("product", "raw", "out"):
        parser.add_argument(f"--{argument}", type=Path, required=True)
    args = parser.parse_args()
    with isolated_database(args.product.resolve()) as (
        db,
        setup_roles,
        seed_provenance,
    ):
        write_json(args.out, run_cases(db, args.raw, setup_roles, seed_provenance))


if __name__ == "__main__":
    main()
