"""Fresh application, deterministic resupply, outage, restore, rollback and revocation tests."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from runpy import run_path
from time import perf_counter, sleep
from uuid import uuid4

import httpx
import psutil
from andromeda_db2 import __version__, compat
from andromeda_db2.portal import Portal, PortalError
from andromeda_db2.sandbox import Sandbox, need
from andromeda_db2.sandbox.integrity import diagnostics, snapshot
from andromeda_db2.sandbox.runtime import application, browser

from api.pdf_live import verify_and_withdraw
from api.seat_controls import check_seats, check_withdrawn
from equivalence import compare
from load import load, owner
from timing import measure, stats

RELEASE = run_path(str(Path(__file__).resolve().parent / "release_contract.py"))[
    "RELEASE"
]
LIST = "/api/v2/programs"
KEY = "nn-rpis-2025"
REMOVED = "nn-rpis-2024"
CARD, OLD = (LIST + "/" + k for k in (KEY, REMOVED))
V1 = "/api/v1/programs?limit=1"
WITHDRAWAL_REASON = "Учебная проверка отзыва перед повторной сверкой набора 2024 года"
NOTE = (
    "Для сверки трёх групп выбора Б1.В.ДВ.01–03 используйте лист «План», строки 62–72."
)


def sha(item):
    return hashlib.sha256(
        json.dumps(item, sort_keys=True, default=str).encode()
    ).hexdigest()


def write(path, data):
    path.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
            default=str,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


@contextmanager
def temporary():
    area = tempfile.TemporaryDirectory(prefix="rc-ops-")
    try:
        yield Path(area.name)
    finally:
        # Windows can hold the pg_ctl log briefly after a successful stop.
        for n in range(20):
            try:
                area.cleanup()
                break
            except PermissionError:
                if n == 19:
                    raise
                sleep(0.25)


def get(client, path, status=200, **kwargs):
    response = client.get(path, **kwargs)
    need(
        response.status_code == status,
        f"GET {path} returned {response.status_code}, expected {status}",
    )
    need(
        response.headers.get("x-db-mode") == "db2"
        and response.headers.get("x-request-id")
        and "no-store" in response.headers.get("cache-control", ""),
        "Untraceable read " + path,
    )
    return response.json()


def credentials(s):
    return {"authorization": "Bearer " + s.local["tokens"]["auditor"]}


def selection(card, alternate=False):
    selected = {}
    for group in card["plan"]["choice_groups"]:
        choices = group["options"]
        selected[group["key"]] = [
            choices[1] if alternate and "План!A66:CY66" in choices else choices[0]
        ]
    return selected


def outcomes(client, card, auditor=None):
    original = card["release_id"]
    results = []
    for alternate in (False, True):
        body = {"choices": selection(card, alternate)}
        route = CARD
        if auditor:
            route += "/history/" + original
        else:
            body["release_id"] = original
        r = client.post(route + "/evaluate", json=body, headers=auditor or {})
        r.raise_for_status()
        value = r.json()
        need(
            value["status"] == "locally_compatible"
            and value["global_compatibility"] == "unverified",
            "No global compatibility evidence",
        )
        need(
            value["release_id"] == r.headers["x-release-id"] == original
            and r.headers["x-source-id"] == card["source"]["sha256"],
            "Evaluation trace",
        )
        valid = [
            g
            for item in value["career"]
            for g in item["grounds"]
            if g["state"] == "reasoned"
        ]
        need(
            bool(valid) != alternate and all(g["extent"] == "partial" for g in valid),
            "Changing a selected subject must affect only supported grounds",
        )
        results.append(
            {"selection": body["choices"], "positive": len(valid), "sha256": sha(value)}
        )
    return results


def exercise_browser(s, args, evaluations):
    report = {}
    for label, flags in evaluations:
        started = perf_counter()
        data = browser(
            s,
            args.product,
            args.web_port,
            args.out / (label + ".json"),
            modes=flags,
            check_pdf=label == "applicant",
        )
        need(
            data["result"] == "PASS" and data["forbidden"] == data["pageErrors"] == 0,
            "UI " + label,
        )
        if label == "editor":
            need(
                {
                    "other-reader-conflict",
                    "competing-correction",
                    "restore-conflict",
                    "reset-history",
                    "other-editor-withdrawal",
                    "history-after-withdrawal",
                    "withdrawal-history",
                    "lost-revoke-receipt",
                }
                <= set(data["checks"])
                and data["revokeReplay"]["identical"] is True
                and data["revokeReplay"]["replayed"] is True
                and data["revokeReplay"]["firstRequest"]
                != data["revokeReplay"]["retryRequest"]
                and data["revokeReplay"]["release_id"]
                == data["withdrawal"]["release_id"]
                and [
                    (row["status"], row.get("dropped", False))
                    for row in data["requests"]
                    if row["path"] == OLD + "/revoke"
                ]
                == [(200, True), (200, False)]
                and [
                    row["status"]
                    for row in data["requests"]
                    if row["path"] == OLD + "/publish"
                ]
                == [409]
                and [
                    row["status"]
                    for row in data["requests"]
                    if row["path"] == CARD + "/publish"
                ]
                == [403, 200, 409]
                and [
                    row["status"]
                    for row in data["requests"]
                    if row["path"] == CARD + "/evaluate" and row["status"] >= 400
                ]
                == [409],
                "Independent browser must reject a stale choice and reload",
            )
        org, year = ("spb", "2026") if label == "sources" else ("nn", "2025")
        filters = data.get("filters", [])
        expected = [("organization", org), ("year", year)]
        if label == "sources":
            expected.extend([("pair", "organization"), ("pair", "year")])
        need(
            [(row["field"], row["value"]) for row in filters] == expected
            and all(
                row["stage"] == "complete"
                and type(row["count"]) is int
                and row["count"] > 0
                for row in filters
            )
            and filters[1]["count"] <= filters[0]["count"]
            and (
                label != "sources"
                or (
                    "rapid-filters" in data["checks"]
                    and all(
                        row["count"] == (5 if "full" in flags else 1)
                        for row in filters[1:]
                    )
                )
            ),
            "Missing or inconsistent displayed filter result for " + label,
        )
        report[label] = {
            "checks": data["checks"],
            "filters": filters,
            "requests": len(data["requests"]),
            "exam_rows": data.get("examRows"),
            "page_errors": data["pageErrors"],
            "external": data["forbidden"],
            "seconds": perf_counter() - started,
        }
        if label == "editor":
            report[label]["revokeReplay"] = data["revokeReplay"]
        if label == "applicant":
            import pymupdf

            with pymupdf.open(s.home / "applicant.pdf") as document:
                text = " ".join(" ".join(page.get_text().split()) for page in document)
                need(
                    "title-rules-v1" in text and "Jev" not in text,
                    "Profile classification basis",
                )
                measures = "".join(text.split())
                need(
                    "99,53%" in measures and "15336из15408" in measures,
                    "Rounded-away hours in PDF",
                )
                report[label]["pdf"] = {
                    "pages": len(document),
                    "hours": 15336,
                    "total": 15408,
                    "percent": 99.53,
                    "classifier": "title-rules-v1",
                }
    return report


def in_service(s, args, *, build=False):
    return application(s, args.product, args.api_port, args.web_port, build=build)


def check_withdrawal(s, client, release, args):
    path = OLD + "/history/" + release + "/withdrawal"
    denied = get(client, path, 401)
    need(WITHDRAWAL_REASON not in str(denied), "Public reason disclosure")
    event = get(client, path, headers=credentials(s))
    archive = json.loads((args.out / "editor.json").read_bytes())["withdrawal"]
    need(
        {
            key: event[key]
            for key in ("release_id", "previous_release_id", "decision_id")
        }
        == archive
        and event["release_id"] == release
        and event["id"] == REMOVED
        and event["reason_status"] == "recorded"
        and event["reason"] == WITHDRAWAL_REASON,
        "Browser and service disagree on withdrawal event",
    )
    old = get(
        client, OLD + "/history/" + event["previous_release_id"], headers=credentials(s)
    )
    need(
        old["source"]["sha256"] == event["source_sha256"], "Wrong source for withdrawal"
    )
    sdk = s.portal("auditor").withdrawal(REMOVED, release)
    need(
        sdk == dict(event, recorded_at=sdk["recorded_at"])
        and datetime.fromisoformat(event["recorded_at"])
        == datetime.fromisoformat(sdk["recorded_at"]),
        "Historical event differs through SDK",
    )
    with s.connect() as control:
        actual = control.execute(
            """SELECT d.rationale,r.recorded_at,d.decision_kind,d.status
               FROM portal.release r JOIN gov.editorial_decision d ON d.id=r.decision_id
                 AND d.actor_id=r.actor_id AND d.organization_id=r.organization_id
               JOIN portal.delta e ON e.revision=r.revision AND e.decision_id=d.id
               WHERE r.id=%s AND d.id=%s AND r.previous_id=%s AND e.withdrawn AND e.card_key=%s""",
            (release, event["decision_id"], event["previous_release_id"], REMOVED),
        ).fetchall()
    need(
        actual
        == [
            (
                WITHDRAWAL_REASON,
                datetime.fromisoformat(event["recorded_at"]),
                "retract",
                "effective",
            )
        ],
        "Withdrawal evidence missing in the active database",
    )
    return event


def linked(s, client, prior, after, answers):
    archived = get(
        client, CARD + "/history/" + prior["release_id"], headers=credentials(s)
    )
    need(
        archived == prior and get(client, CARD) == after,
        "Unexpected current or historical data",
    )
    need(
        outcomes(client, prior, credentials(s)) == answers,
        "Historical evaluation changed",
    )
    get(client, OLD, 404)
    absent = get(client, LIST + "?organization=nn")
    need(REMOVED not in [r["id"] for r in absent["items"]], "Stale catalog item")
    return sha(archived)


def failures(s, client, expected, repeats):
    # A reservation alone does not publish a revision. Readers can use the
    # last committed head until the writer enters portal.activate's gate.
    with s.connect() as control:
        control.execute("SELECT FROM portal.head FOR UPDATE")
        need(get(client, CARD) == expected, "Reservation changed the committed view")
    with s.connect() as control:
        control.execute("LOCK TABLE portal.head IN SHARE ROW EXCLUSIVE MODE")
        control.execute("SELECT FROM portal.head FOR UPDATE")
        start = perf_counter()
        error = get(client, CARD, 503)
        need(
            error["error"]["code"] == "database_busy",
            "Timeout did not surface as a database error",
        )
    timeout = perf_counter() - start
    need(get(client, CARD) == expected, "Stale reply after lock timeout")
    # Keep both HTTP processes up, including the live connection pools.
    s.stop()
    try:
        for path in (V1, LIST, CARD):
            get(client, path, 503)
        post = client.post(
            CARD + "/evaluate",
            json={"release_id": expected["release_id"], "choices": {}},
        )
        need(post.status_code == 503, "An evaluation succeeded with PostgreSQL offline")
    finally:
        t = perf_counter()
        s.start()
    need(
        get(client, CARD) == expected and get(client, V1)["items"],
        "Pool failed to recover",
    )
    recovered = perf_counter() - t
    times = []
    for _ in range(repeats):
        start = perf_counter()
        get(client, OLD, 404)
        times.append(1000 * (perf_counter() - start))
        page = get(client, LIST + "?organization=nn&year=2024&q=09.03.04")
        need(
            page["release_id"] == expected["release_id"]
            and not any(item["id"] == REMOVED for item in page["items"]),
            "Withdrawal did not reach filtered search",
        )
        attempt = client.post(
            OLD + "/evaluate",
            json={"release_id": expected["release_id"], "choices": {}},
        )
        need(
            attempt.status_code == 404
            and attempt.headers.get("x-db-mode") == "db2"
            and "no-store" in attempt.headers.get("cache-control", "")
            and attempt.headers.get("x-request-id"),
            "Evaluation exposed an unavailable card",
        )
        get(client, OLD + "/history/" + expected["release_id"] + "/withdrawal", 401)
    return {
        "reservation_read_verified": True,
        "activation_lock": "SHARE ROW EXCLUSIVE",
        "blocked_seconds": timeout,
        "stopped_get_503": 3,
        "stopped_post_503": 1,
        "stale_replies": 0,
        "post_withdrawal": {
            "detail_404": repeats,
            "filtered_absent": repeats,
            "evaluation_404": repeats,
            "unauthenticated_reason_401": repeats,
        },
        "fresh_checks": stats(times),
        "recovery_seconds": recovered,
    }


def publication_decision(s, receipt):
    release = receipt["release_key"]
    (event,) = compat.publication_history(s.dsn("reviewer"), release)
    with s.connect("importer") as db:
        caller = db.execute("SELECT session_user").fetchone()[0]
    need(
        not receipt["replayed"]
        and event["release_key"] == release
        and event["source_bundle_sha256"] == receipt["source_bundle_sha256"]
        and event["projection_sha256"] == receipt["projection_sha256"]
        and event["action"] == "publish"
        and event["status"] == "recorded"
        and event["actor"] == caller
        and event["reason"]
        == "Registered BMSTU bundle and projection verified under the 0026 compatibility policy"
        and event["decision_id"]
        and datetime.fromisoformat(event["occurred_at"])
        == datetime.fromisoformat(receipt["activated_at"]),
        "Compatibility publication disagrees with importer receipt",
    )
    return event


def decision_proof(event):
    return {
        **{k: v for k, v in event.items() if k not in {"actor", "reason"}},
        "reason_sha256": hashlib.sha256(event["reason"].encode()).hexdigest(),
    }


def restore_withdrawn(s, work, publish, pdf):
    release = publish["release_key"]
    events = compat.publication_history(s.dsn("reviewer"), release)
    activation, removal = events
    with s.connect("editor") as db:
        editor = db.execute("SELECT session_user").fetchone()[0]
    need(
        activation == publish
        and removal["actor"] == editor
        and removal["decision_id"] == pdf["decision"]["decision_id"]
        and removal["decision_id"] != activation["decision_id"],
        "Wrong decision or actor after restoration",
    )
    archive = work / "withdrawn.dump"
    before = snapshot(s)
    saved = s.backup(archive)
    fresh = Sandbox(work / "withdrawn", creating=True)
    try:
        restored = fresh.restore(archive)
        after = snapshot(fresh)
        need(
            before["tables"] == after["tables"]
            and saved["sha256"] == restored["sha256"]
            and compat.publication_history(fresh.dsn("reviewer"), release) == events,
            "Backup after withdrawal did not preserve the release journal",
        )
        replayed = compat.withdraw(fresh.dsn("editor"), release, removal["reason"])
        need(
            replayed == {
                "decision_id": removal["decision_id"],
                "release_key": release,
                "replayed": True,
                "withdrawn_at": removal["occurred_at"],
            }
            and snapshot(fresh)["tables"] == after["tables"],
            "A repeated withdrawal wrote new data",
        )
        try:
            with compat.snapshot(fresh.dsn("reader")):
                raise RuntimeError("Backup reopened a withdrawn snapshot")
        except compat.CompatibilityUnavailable:
            pass
        fresh.verify()
        return {
            "tables": after["count"],
            "columns_and_rows": after["sha256"],
            "archive": restored,
            "decision": decision_proof(removal),
            "replayed": replayed["replayed"],
            "unavailable": True,
        }
    finally:
        fresh.stop()


def replay(s, args, before):
    start = perf_counter()
    repeat = load(s, args.product, args.raw, args.holdout)
    need(
        repeat["academic"]["replayed"]
        and repeat["v1"]["replayed"]
        and all(org["replayed"] for org in repeat["v2"].values()),
        "Non-idempotent source delivery",
    )
    seconds = perf_counter() - start
    after = snapshot(s)
    need(
        before["tables"] == after["tables"],
        "Replaying inputs changed the current database",
    )
    return {
        "seconds": seconds,
        "release": repeat["release_id"],
        "visible": repeat["visible"],
        "tables": after["count"],
        "sha256": after["sha256"],
    }


def rollback(s, prior, expected, command):
    response = s.portal("curator").rollback(KEY, expected, command, prior["release_id"])
    need(not response["replayed"], "Incorrect rollback receipt")
    receipt = s.portal("curator").rollback(KEY, expected, command, prior["release_id"])
    need(receipt == dict(response, replayed=True), "Rollback retry changed receipt")
    return response


def check_recovery(
    target,
    args,
    archive,
    prior,
    after,
    answers,
    saved,
    state,
    old,
    missing_command,
    missing_result,
    source,
    activation,
):
    clock = perf_counter()
    restore = target.restore(archive)
    verified = snapshot(target)
    need(
        compat.publication_history(target.dsn("reviewer"), activation["release_key"])
        == [activation],
        "Lost compatibility decision during recovery",
    )
    need(saved["tables"] == verified["tables"], "Restore lost rows or receipts")
    now = diagnostics(target)
    for k in (
        "release_id",
        "programs",
        "organizations",
        "profile_results",
        "v1_records",
        "releases",
    ):
        need(now[k] == state[k], "Restore lost " + k)
    target.provision([])
    try:
        Portal(target.dsn("reader"), old).catalog()
    except PortalError as e:
        need(e.status_code == 401, "Unexpected session rotation result")
    else:
        raise RuntimeError("An archived credential survived rotation")
    rotated = snapshot(target)
    differences = sorted(
        k for k in rotated["tables"] if rotated["tables"][k] != verified["tables"][k]
    )
    need(
        differences == ["gov.server_session"],
        "Unexpected change during rotation " + str(differences),
    )
    need(
        restore["results_sealed"] and now["profile_links_sealed"],
        "Recovered shares were not gated",
    )
    source.start()
    try:
        settled = target.reconcile_results(source)
        need(
            settled["matched"] == state["profile_results"] and settled["changed"] == 0,
            "Share history changed",
        )
    finally:
        source.stop()
    with (
        in_service(target, args) as (api, site, _),
        httpx.Client(base_url=api, trust_env=False, timeout=30) as client,
    ):
        linked(target, client, prior, after, answers)
        event = check_withdrawal(target, client, after["release_id"], args)
        ready = perf_counter() - clock
        ui = exercise_browser(target, args, [("restored", ("readonly", "after"))])
        with target.connect() as db:
            absent = db.execute(
                "SELECT count(*) FROM portal.release WHERE command_id=%s",
                (missing_command,),
            ).fetchone()[0]
        need(
            absent == 0 and sha(after) != missing_result["answer"],
            "Backup does not predate probe",
        )
        t = perf_counter()
        receipt = rollback(target, prior, after["release_id"], missing_command)
        duration = perf_counter() - t
        actual = get(client, CARD)
        need(
            actual == dict(prior, release_id=receipt["release_id"]),
            "Rollback changed unrelated fields",
        )
        need(
            get(
                client,
                CARD + "/history/" + after["release_id"],
                headers=credentials(target),
            )
            == after,
            "Rollback rewrote the intervening publication",
        )
        get(client, OLD, 404)
        with target.connect() as db:
            release = db.execute(
                "SELECT release_key FROM compat.publication"
            ).fetchone()[0]
        get(client, V1)
        seats = check_seats(target, client, release)
        pdf = verify_and_withdraw(target, args.product, site, release)
        seats["withdrawn"] = check_withdrawn(client, release)
        for path in (V1, "/api/v1/release", "/api/v2/prof-test/profiles"):
            get(client, path, 503)
        need(get(client, CARD) == actual, "Unexpected cross-release withdrawal")
    return {
        "compat_decision": decision_proof(activation),
        "withdrawn_restore": restore_withdrawn(target, archive.parent, activation, pdf),
        "archive": restore,
        "share_reconciliation": settled,
        "verified_seconds_to_answers": ready,
        "columns_and_rows": verified["sha256"],
        "tables": verified["count"],
        "rotated": differences,
        "original_session_rejected": True,
        "history": sha(after),
        "withdrawal": event,
        "post_backup_absent": 1,
        "reissued": receipt,
        "rollback_seconds": duration,
        "v1_withdrawal_503": 3,
        "pdf": pdf,
        "seats": seats,
        "ui": ui,
        "status": diagnostics(target),
    }


def scenario(s, args, report, work):
    start = perf_counter()
    s.init_cluster()
    s.prepare_roles()
    report["revision"] = s.migrate()
    need(
        report["revision"] == s.migrate() == RELEASE.head,
        "Incorrect or non-repeatable head",
    )
    report["bootstrap_seconds"] = perf_counter() - start
    full = args.raw is not None
    t = perf_counter()
    loaded = load(s, args.product, args.raw, args.holdout)
    need(
        loaded["cards"] == loaded["visible"] == (40 if full else 8), "Unexpected corpus"
    )
    report["load"] = {
        "seconds": perf_counter() - t,
        "manifest": loaded["manifest"],
        "cards": loaded["cards"],
        "academic": loaded["academic"],
        "v1_seconds": loaded["compat_seconds"],
        "parse_seconds": loaded["parse_seconds"],
        "deliveries": loaded["v2"],
    }
    activation = publication_decision(s, loaded["v1"])
    report["compat_decision"] = decision_proof(activation)
    report["initial"] = diagnostics(s)
    print("Loaded", report["load"]["cards"], flush=True)
    t = perf_counter()
    with (
        in_service(s, args, build=not args.reuse_build) as (api, site, processes),
        httpx.Client(base_url=api, trust_env=False, timeout=30) as client,
    ):
        report["services_seconds"] = perf_counter() - t
        t = perf_counter()
        prior = get(client, CARD)
        report["first_card_ms"] = 1000 * (perf_counter() - t)
        need(not prior["editorial"], "Unclean initial release")
        initial_search = get(client, LIST + "?organization=nn&year=2024&q=09.03.04")
        need(
            REMOVED in [row["id"] for row in initial_search["items"]],
            "Withdrawal control must be visible in the initial filtered search",
        )
        report["origins"] = compare(s, client, full)
        need(
            report["origins"]["subjects"] == (97 if full else 36),
            "Exam evidence coverage",
        )
        answers = outcomes(client, prior)
        report["selections"] = answers
        measured = measure(args.api_port, args.samples)
        report["warm_http"] = measured
        report["process_tree_rss_bytes"] = [
            sum(c.memory_info().rss for c in [p, *p.children(recursive=True)])
            for p in (psutil.Process(child.pid) for child in processes)
        ]
        print("Verified", measured["unique_requests"], "requests", flush=True)
        flags = ("full",) if full else ()
        report["browser"] = exercise_browser(
            s,
            args,
            [
                ("sources", ("spb", *flags)),
                ("applicant", ("readonly", *flags)),
                ("editor", flags),
                ("after", ("readonly", "after", *flags)),
            ],
        )
        after = get(client, CARD)
        need(
            after["source"] == dict(prior["source"], locator="План!A62:CY72")
            and after["editorial"]["note"] == NOTE
            and after["plan"] == prior["plan"],
            "Unexpected editorial change",
        )
        get(client, CARD + "/history/" + prior["release_id"], 401)
        linked(s, client, prior, after, answers)
        # The corrected reference names three specific groups, not the whole plan.
        # Check each heading and option independently of the visible sample answers.
        expected_rows = {
            "Б1.В.ДВ.01": (62, 63, 64),
            "Б1.В.ДВ.02": (65, 66, 67, 68, 69),
            "Б1.В.ДВ.03": (70, 71, 72),
        }
        with s.connect() as control:
            headings = dict(
                control.execute(
                    """SELECT group_key,locator FROM cur.choice_group
                       WHERE organization_id=%s AND edition_id=%s""",
                    (owner("nn"), after["plan"]["id"]),
                ).fetchall()
            )
        # The excerpt has structural locators without the optional observation
        # of a display name. Check all public options and any displayed label
        # against the same edition. Never fill in missing API fields.
        groups = {}
        displayed = {}
        for row in after["plan"]["choice_groups"]:
            key = row["key"]
            if key not in expected_rows:
                continue
            need(key not in groups, "Duplicated group")
            groups[key] = (headings[key], *row["options"])
            if "source_locator" in row:
                need(row["source_locator"] == headings[key], "Group source mismatch")
                displayed[key] = row["source_locator"]
        need(
            groups
            == {
                key: tuple(f"План!A{n}:CY{n}" for n in numbers)
                for key, numbers in expected_rows.items()
            },
            "Correction does not cover the expected group members",
        )
        report["example"] = {
            "verified_groups": groups,
            "displayed_headings": displayed,
            "published": json.loads((args.out / "editor.json").read_bytes())[
                "published"
            ],
            "id": KEY,
            "before": prior["release_id"],
            "after": after["release_id"],
            "document": prior["source"]["sha256"],
            "old_locator": prior["source"]["locator"],
            "locator": after["source"]["locator"],
            "note": after["editorial"]["note"],
            "decision": after["editorial"]["decision_id"],
        }
        with s.connect() as control:
            operations = control.execute("""SELECT r.revision,r.id,r.action,r.manifest_sha256,g.status
                FROM portal.release r JOIN gov.editorial_decision g ON g.id=r.decision_id
                ORDER BY r.revision""").fetchall()
        need(
            [row[2] for row in operations[-2:]] == ["publish", "revoke"]
            and str(operations[-2][1]) == report["example"]["published"]
            and str(operations[-1][1]) == after["release_id"]
            and all(row[-1] == "effective" for row in operations),
            "Missing release evidence",
        )
        report["release_log"] = operations
        report["withdrawal"] = check_withdrawal(s, client, after["release_id"], args)
        report["failures"] = failures(s, client, after, max(100, args.samples))
        linked(s, client, prior, after, answers)
        with httpx.Client(base_url=site, trust_env=False, timeout=10) as proxy:
            need(get(proxy, CARD) == after, "Web proxy returned a different version")
    saved = snapshot(s)
    write(args.out / "table-hashes.json", saved)
    report["resupply"] = replay(s, args, saved)
    need(
        publication_decision(s, loaded["v1"]) == activation,
        "Resupply or restart changed activation",
    )
    with (
        in_service(s, args) as (fresh_api, _, _),
        httpx.Client(base_url=fresh_api, trust_env=False, timeout=30) as fresh,
    ):
        report["restart_history"] = linked(s, fresh, prior, after, answers)
        report["restart_withdrawal"] = check_withdrawal(
            s, fresh, after["release_id"], args
        )
        need(
            report["restart_withdrawal"] == report["withdrawal"],
            "Changed event after restart",
        )
    state = diagnostics(s)
    need(
        state["profile_results"] >= 1 and state["programs"] == loaded["cards"] - 1,
        "Lost history or profile results",
    )
    report["before_backup"] = state
    archive = work / "copy.dump"
    report["backup"] = s.backup(archive)
    finished = perf_counter()
    old = s.local["tokens"]["public"]
    # One deliberately committed operation after the recovery point.
    command = uuid4()
    receipt = rollback(s, prior, after["release_id"], command)
    current = s.portal().program(KEY)
    need(current == dict(prior, release_id=receipt["release_id"]), "Bad pre-loss probe")
    report["later_operation"] = {
        "receipt": receipt,
        "after_dump_seconds": perf_counter() - finished,
        "answer": sha(current),
    }
    s.stop()
    target = Sandbox(work / "restored", creating=True)
    try:
        report["recovery"] = check_recovery(
            target,
            args,
            archive,
            prior,
            after,
            answers,
            saved,
            state,
            old,
            command,
            report["later_operation"],
            s,
            activation,
        )
    finally:
        target.stop()
    need(
        report["recovery"]["withdrawal"] == report["withdrawal"],
        "Lost withdrawal after restore",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--api-port", type=int, default=8181)
    parser.add_argument("--web-port", type=int, default=4181)
    parser.add_argument("--samples", type=int, default=120)
    parser.add_argument(
        "--reuse-build",
        action="store_true",
        help="Require an existing DB2-only web build",
    )
    args = parser.parse_args()
    args.product = args.product.resolve(strict=True)

    args.out = args.out.resolve()
    need(
        args.samples > 0 and (args.raw is None) == (args.holdout is None),
        "Unpaired inputs",
    )
    need(
        not args.out.exists()
        and not any((d / ".git").exists() for d in args.out.parents),
        "Choose a new reports folder outside Git",
    )
    args.out.mkdir(mode=0o700, parents=True)
    start = perf_counter()
    report = {
        "sdk": __version__,
        "mode": "full" if args.raw else "demo",
        "status": "FAIL",
    }
    try:
        with temporary() as root:
            s = Sandbox(root / "source", creating=True)
            try:
                scenario(s, args, report, root)
            finally:
                s.stop()
        report["status"] = "PASS"
    finally:
        report["seconds"] = perf_counter() - start
        write(args.out / "operations.json", report)
    print("PASS", report["mode"], "seconds", round(report["seconds"], 1), flush=True)


if __name__ == "__main__":
    main()
