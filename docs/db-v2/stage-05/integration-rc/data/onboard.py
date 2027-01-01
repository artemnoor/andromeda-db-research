"""Two dated additions to a fresh SPbPU catalog with the installed wheel and real local PDFs."""

import argparse
import hashlib
import json
import tempfile
from contextlib import ExitStack
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_DNS, UUID, uuid5

from andromeda_db2.catalog_intake import AcademicBinder, canonical
from andromeda_db2.portal import Portal
from andromeda_db2.sandbox import Sandbox, need
from andromeda_db2.sandbox.integrity import snapshot

from prepare import polytechnic_rows
from spb_check import check_cards, check_pdf

OWNER = str(uuid5(NAMESPACE_DNS, "rc.spb.andromeda.test"))


def digest(body):
    return hashlib.sha256(canonical(body).encode()).hexdigest()


def deliver(sandbox, rows, previous):
    tokens = sandbox.local["tokens"]
    with ExitStack() as stack:
        connections = [
            stack.enter_context(sandbox.connect(role, autocommit=True))
            for role in ("importer", "reviewer", "editor")
        ]
        bound = AcademicBinder(OWNER, *connections, tokens).bind(rows)
        importer, reviewer, editor = [
            Portal(c, tokens[k]) for c, k in zip(connections, ("importer", "reviewer", "editor"), strict=True)
        ]
        batch = str(uuid5(UUID(OWNER), "delivery:" + digest(bound)))
        command = str(uuid5(UUID(OWNER), "install:" + batch))
        staged = importer.stage(OWNER, batch, bound)
        need(staged["issue"] is None, "SPbPU delivery quarantined")
        decision = reviewer.review(
            OWNER,
            batch,
            staged["sha256"],
            "Verified SPbPU source, route, slots and thresholds against original cells",
        )
        receipt = editor.install(OWNER, batch, previous, command)
        return receipt, decision, batch


def verify_answer(answer, expected, release):
    need(
        answer["release_id"] == release and answer["plan"] is None,
        "Unexpected release or plan",
    )
    for key, value in expected.items():
        if key in {"source", "admission"}:
            continue
        need(answer[key] == value, f"SPbPU field mismatch: {key}")
    (entry,) = answer["admission"]
    (expected_entry,) = expected["admission"]
    need(entry["statement"] == expected_entry["statement"], "SPbPU text mismatch")
    for source in [answer["source"], entry["source"]]:
        for key, value in expected["source"].items():
            if key == "observed_at":
                need(
                    datetime.fromisoformat(source[key]) == datetime.fromisoformat(value),
                    key,
                )
            else:
                need(source[key] == value, key)


def exercise(sandbox, campaigns):
    start = perf_counter()
    sandbox.init_cluster()
    sandbox.prepare_roles()
    sandbox.migrate()
    sandbox.verify()
    sandbox.provision({OWNER})
    public = sandbox.portal()
    auditor = sandbox.portal("auditor")
    result = {
        "postgresql": "16.12",
        "sdk": version("andromeda-db2"),
        "schema": sandbox.schema(),
        "setup_seconds": perf_counter() - start,
        "releases": [],
    }
    previous = None
    original = {}
    for year, file in [(2025, "adm-spb25.pdf"), (2026, "adm-spb.pdf")]:
        since = perf_counter()
        sha = check_pdf(campaigns / file, year)
        rows = [r for r in polytechnic_rows() if r["cohort"] == year]
        checked = check_cards(rows, year)
        parsed = perf_counter()
        receipt, decision, batch = deliver(sandbox, rows, previous)
        need(not receipt["replayed"], "Initial installation replayed")
        release = receipt["release_id"]
        with sandbox.connect() as control:
            typed=control.execute("""SELECT c.card_key,p.entity_id,v.study_form_status,v.study_form,
                v.duration_months,v.delivery_mode FROM portal.card c
                JOIN prg.program_version p ON p.version_id=c.program_version_id
                JOIN prg.implementation_version v ON v.version_id=c.implementation_version_id
                WHERE c.delivery_id=%s""",(batch,)).fetchall()
        route_by_key = {r["id"]:r["route"] for r in rows}
        need(len(typed)==len(rows),"Missing typed route")
        for key,_,status,form,duration,mode in typed:
            route=route_by_key[key]
            need(status=="known" and (form,duration,mode)==(route["study_form"],route["duration_months"],route["delivery_mode"]),
                 "Unbound study form or duration")
        parents=len({t[1] for t in typed})
        need(parents==(2 if year==2026 else 1),"Incorrect parent programme identity count")
        installed = perf_counter()
        before = snapshot(sandbox)
        retry = perf_counter()
        repeated, approved, delivery = deliver(sandbox, rows, previous)
        repeated_seconds = perf_counter() - retry
        need(
            repeated["replayed"]
            and repeated["release_id"] == release
            and approved == decision
            and delivery == batch,
            "Unstable delivery",
        )
        after = snapshot(sandbox)
        need(before["tables"] == after["tables"], "Replay changed application data")
        selected = public.catalog(organization="spb", year=year)
        need(selected["release_id"] == release, "Wrong catalog release")
        need(
            check_cards(selected["items"], year) == checked,
            "Unexpected filtered catalog",
        )
        answers = {}
        for row in rows:
            key = row["id"]
            answer = public.program(key)
            verify_answer(answer, row, release)
            need(auditor.history(key, release) == answer, "Release not reproducible")
            answers[key] = answer
        need(
            check_cards(list(answers.values()), year) == checked,
            "Unexpected public answer",
        )
        original.update(answers)
        current = public.catalog()
        need(
            len(current["items"]) == len(original) and {c["id"] for c in current["items"]} == original.keys(),
            "Catalog lost previous edition",
        )
        result["releases"].append(
            dict(
                year=year,
                source_sha256=sha,
                input_sha256=digest(rows),
                **checked,
                visible=len(original),
                typed_routes=len(typed),parent_programs=parents,
                release=release,
                manifest=receipt["manifest_sha256"],
                answer_sha256=digest(answers),
                replayed=True,
                unchanged_tables=after["count"],
                tables_sha256=after["sha256"],
                verification_seconds=parsed - since,
                delivery_seconds=installed - parsed,
                replay_seconds=repeated_seconds,
                total_seconds=perf_counter() - since,
            )
        )
        previous = release
    for key, first in original.items():
        need(
            auditor.history(key, first["release_id"]) == first,
            "Changed historical answer",
        )
        need(
            public.program(key) == dict(first, release_id=previous),
            "Changed current answer",
        )
    result["control"] = {
        "manually_mapped_routes": len(original),
        "reviewed_input_rows": sum(r["rows"] for r in result["releases"]),
        "known_positions": sum(r["known"] for r in result["releases"]),
        "unresolved": 0,
    }
    result.update(
        history_equal=len(original),
        current_equal=len(original),
        seconds=perf_counter() - start,
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaigns", type=Path, required=True)
    parser.add_argument("--tmp", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.tmp.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.tmp.resolve(), prefix="spb-") as home:
        sandbox = Sandbox(Path(home) / "isolated", creating=True)
        try:
            result = exercise(sandbox, args.campaigns)
        finally:
            sandbox.stop()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print("PASS", result["sdk"], result["schema"], result["history_equal"], "answers")


if __name__ == "__main__":
    main()
