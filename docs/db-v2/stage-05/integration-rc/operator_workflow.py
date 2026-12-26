"""Exercise the installed operator and the real ASGI application in one sandbox."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from andromeda_db2.catalog_intake import AcademicBinder
from andromeda_db2.sandbox import Sandbox, need, reserve_port, runtime

from load import owner, prepare

CARD = "spb-se-2026"
SOURCE = "c8c47a03d0206fc5ca551ce8aadb4cd46cef4f24a8e421cb80de186cd71bbe02"
ORG = owner("spb")
ROLES = {
    "head": ("reader",),
    "stage": ("importer",),
    "diff": ("reader",),
    "review": ("reader", "reviewer"),
    "commit": ("editor",),
}


def packet(path, delivery, cards, organization=ORG):
    path.write_text(
        json.dumps(
            {"organization_id": organization, "delivery_id": delivery, "cards": cards},
            ensure_ascii=False,
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    return path


def invoke(s, work, journal, label, action, *, success=True, **args):
    env = dict(runtime.local_env(), ANDROMEDA_DATA_MODE="db2")
    for role in ROLES[action]:
        key = "ANDROMEDA_DB2_" + (role.upper() + "_" if role != "reader" else "")
        env[key + "DSN"] = s.dsn(role)
        name = "PUBLIC_" if role == "reader" else ""
        env[key + name + "TOKEN"] = s.local["tokens"]["public" if name else role]
    exe = Path(sys.executable).with_name(
        "andromeda-bmstu.exe" if os.name == "nt" else "andromeda-bmstu"
    )
    need(exe.is_file(), "Missing installed ingestion CLI")
    cmd = [str(exe), "db2-catalog", action]
    for key, value in args.items():
        cmd.extend(["--" + key, str(value)])
    begin = time.perf_counter()
    proc = subprocess.run(
        cmd, env=env, cwd=work, capture_output=True, timeout=90, check=False
    )
    stream = proc.stdout + proc.stderr
    need(
        not proc.stderr
        and b"postgresql://" not in stream
        and all(value.encode() not in stream for value in s.local["tokens"].values())
        and s.local["password"].encode() not in stream,
        "Unsafe CLI output " + label,
    )
    reply = json.loads(proc.stdout)
    need(
        (proc.returncode == 0) == success,
        "Unexpected CLI result "
        + label
        + ": "
        + str(reply.get("error", reply.get("issue"))),
    )
    if not success and "issue" not in reply:
        need(set(reply) == {"error"} and reply["error"], "Invalid refusal " + label)
    journal[label] = {
        "seconds": round(time.perf_counter() - begin, 4),
        "exit": proc.returncode,
        "issue": reply.get("error", reply.get("issue")),
    }
    return reply


@contextmanager
def app(s, head):
    port = reserve_port()
    with (
        runtime.serve_api(s, port, head, quiet=True),
        httpx.Client(
            base_url=runtime.origin(port), trust_env=False, timeout=25
        ) as client,
    ):

        def read(release, *, history=False):
            url = "/api/v2/programs/" + CARD
            headers = {}
            if history:
                url += "/history/" + release
                headers["authorization"] = "Bearer " + s.local["tokens"]["auditor"]
            r = client.get(url, headers=headers)
            need(
                r.status_code == 200
                and r.headers.get("x-db-mode") == "db2"
                and r.headers.get("x-request-id")
                and "no-store" in r.headers.get("cache-control", "")
                and r.headers.get("x-release-id") == release
                and r.headers.get("x-source-id") == SOURCE,
                "Missing HTTP trace or wrong release",
            )
            data = r.json()
            need(
                data["release_id"] == release
                and data["id"] == CARD
                and data["source"]["sha256"] == SOURCE,
                "Wrong portal representation",
            )
            return data

        yield read


def initial(s, real):
    # Synthetic omission as a control. The proposal keeps the original unaltered.
    with ExitStack() as stack:
        connections = [
            stack.enter_context(s.connect(k, autocommit=True))
            for k in ("importer", "reviewer", "editor")
        ]
        binder = AcademicBinder(ORG, *connections, s.local["tokens"])
        first = binder.bind([dict(deepcopy(real), admission=[])])
        batch = uuid4()
        receipt = s.portal("importer").stage(ORG, batch, first)
        need(receipt["issue"] is None, "Incomplete control failed")
        s.portal("reviewer").review(
            ORG, batch, receipt["sha256"], "Control without exams"
        )
        old = s.portal("editor").install(ORG, batch, None, uuid4())["release_id"]
        return old, binder.bind([real])


def repair(s, work, call, base):
    """Withdraw an excerpt claim, then publish the dependent cards together."""
    from andromeda_db2.curriculum import CurriculumClient

    from load import read_excerpt
    from operations import credentials, get, outcomes, selection

    target = "nn-rpis-2025"
    organization = owner("nn")
    raw = next(c for c in prepare()["programs"] if c["id"] == target)
    tokens = s.local["tokens"]
    with ExitStack() as stack:
        connections = {
            k: stack.enter_context(s.connect(k, autocommit=True))
            for k in ("importer", "reviewer", "editor", "reader")
        }
        importer, reviewer, editor, reader = (
            CurriculumClient(conn, tokens[role], organization)
            for role, conn in connections.items()
        )
        binder = AcademicBinder(
            organization,
            connections["importer"],
            connections["reviewer"],
            connections["editor"],
            tokens,
        )
        cards = binder.bind([raw])
        events = read_excerpt(importer, cards)
        before = reader.answer(plan="bootstrap")["revision"]
        decision = reviewer.edit_catalog(before, events)
        plan = editor.publish(decision["revision"])
        cards[0]["curriculum_release"] = plan["release"]
        batch = uuid4()
        receipt = s.portal("importer").stage(organization, batch, cards)
        need(receipt["issue"] is None, "Plan binding failed")
        s.portal("reviewer").review(
            organization, batch, receipt["sha256"], "Inspect eight curriculum options"
        )
        old = s.portal("editor").install(organization, batch, base, uuid4())[
            "release_id"
        ]
        port = reserve_port()
        stack.enter_context(runtime.serve_api(s, port, old, quiet=True))
        client = stack.enter_context(
            httpx.Client(base_url=runtime.origin(port), trust_env=False, timeout=30)
        )
        index = "/api/v2/programs"
        url = index + "/" + target
        history = url + "/history/" + old
        card = get(client, url)
        proof = outcomes(client, card)
        first = get(client, index + "?limit=1")
        need(first["next_after"] == target, "Missing continuation")
        cursor = index + "?limit=1&after=" + target + "&expected_release_id=" + old
        need(get(client, cursor)["items"][0]["id"] == CARD, "Wrong second page")
        claim = next(e for e in events if e["kind"] == "claim")
        removal = {
            "sequence": len(events) + 1,
            "key": claim["key"],
            "kind": "claim",
            "action": "revoke",
            "review": "Synthetic withdrawal of the excerpt claim",
        }
        decision = reviewer.edit_catalog(decision["revision"], [*events, removal])
        need(decision["status"] == "accepted", "Unexpected revision")
        get(client, url, 409)
        get(client, index, 503)
        get(client, cursor, 503)
        need(
            get(client, history, headers=credentials(s)) == card,
            "Lost history at revocation",
        )
        need(
            get(client, index + "/" + CARD)["release_id"] == old,
            "Unrelated programme unavailable",
        )
        need(
            call("repair_head", "head") == {"release_id": old}, "Wrong publication base"
        )
        next_plan = editor.publish(decision["revision"])
        need(
            next_plan["status"] == "published"
            and next_plan["release"] != plan["release"],
            "No replacement plan",
        )
        get(client, cursor, 503)
        cards[0]["curriculum_release"] = next_plan["release"]
        delivery = str(uuid4())
        path = packet(work / "repair.json", delivery, cards, organization)
        stage = call("repair_stage", "stage", packet=path)
        proposal = {"packet": path, "expected": old, "sha256": stage["sha256"]}
        diff = call("repair_diff", "diff", **proposal)
        need(
            diff["items"]
            == [{"id": target, "status": "stale_curriculum", "changed_fields": None}],
            "Stale plan reported as missing or unchanged",
        )
        call(
            "repair_review",
            "review",
            rationale="Check old published ID and revoked evidence",
            **proposal,
        )
        get(client, cursor, 503)
        activated = call(
            "repair_commit",
            "commit",
            organization=organization,
            delivery=delivery,
            expected=old,
            command=uuid4(),
        )["release_id"]
        need(activated != old, "Publication missing after review")
        get(client, cursor, 409)
        index_after = get(client, index)
        need(
            index_after["release_id"] == activated
            and [row["id"] for row in index_after["items"]] == [target, CARD],
            "Incomplete catalogue after repair",
        )
        body = {"choices": selection(card, False), "release_id": activated}
        r = client.post(url + "/evaluate", json=body)
        need(
            r.status_code == 200
            and r.headers.get("x-release-id") == activated
            and r.headers.get("x-source-id") == card["source"]["sha256"]
            and r.headers.get("x-db-mode") == "db2"
            and r.headers.get("x-request-id")
            and "no-store" in r.headers.get("cache-control", "")
            and not any(
                g["state"] == "reasoned"
                for item in r.json()["career"]
                for g in item["grounds"]
            ),
            "Current answer retained a withdrawn claim",
        )
        need(
            get(client, history, headers=credentials(s)) == card
            and outcomes(client, card, credentials(s)) == proof,
            "Historical explanation changed",
        )
        return {
            "scope": "synthetic_revocation_on_real_excerpt",
            "id": target,
            "prior": old,
            "current": activated,
            "pages": 2,
            "pending_status": 503,
            "old_cursor_status": 409,
            "supported_before": proof[0]["positive"],
            "supported_after": 0,
            "history_sha256": proof[0]["sha256"],
        }


def run(s, work):
    real = next(c for c in prepare()["programs"] if c["id"] == CARD)
    need(
        real["source"]["sha256"] == SOURCE
        and len(real["admission"]) == 1
        and real["admission"][0]["source"]["sha256"] == SOURCE,
        "SPbPU extract changed",
    )
    exams = real["admission"][0]["exams"]
    need(
        len(exams) == 7 and all(x["minimum"] == 47 for x in exams),
        "Exam thresholds changed",
    )
    s.init_cluster()
    s.prepare_roles()
    s.migrate()
    s.verify()
    s.provision([ORG, owner("nn")])
    old, bound = initial(s, real)
    journal = {}

    def call(*args, **kwargs):
        return invoke(s, work, journal, *args, **kwargs)

    delivery = str(uuid4())
    path = packet(work / "in.json", delivery, bound)
    forged = deepcopy(bound)
    forged[0]["admission"][0]["exams"][0]["minimum"] += 1
    bad = packet(work / "bad.json", str(uuid4()), forged)
    conflict = packet(work / "conflict.json", delivery, forged)
    with app(s, old) as read:
        prior = read(old)
        need(prior["admission"] == [], "Expected control without admissions")
        quarantined = call("quarantine", "stage", success=False, packet=bad)
        need(
            quarantined["issue"] == "unbound_evidence" and not quarantined["replayed"],
            "Missing quarantine",
        )
        repeated = call("repeat_quarantine", "stage", success=False, packet=bad)
        need(repeated == dict(quarantined, replayed=True), "Unstable quarantine")
        receipt = call("stage", "stage", packet=path)
        need(
            not receipt["replayed"]
            and receipt["id"] == delivery
            and receipt["issue"] is None,
            "Unexpected stage",
        )
        replay = call("repeat_stage", "stage", packet=path)
        need(replay == dict(receipt, replayed=True), "Unstable stage")
        call("conflict", "stage", success=False, packet=conflict)
        proposal = {"packet": path, "expected": old, "sha256": receipt["sha256"]}
        rationale = (
            "Verify published SPbPU entrance requirements and seven exam entries"
        )
        command = {
            "organization": ORG,
            "delivery": delivery,
            "expected": old,
            "command": uuid4(),
        }
        call("unapproved", "commit", success=False, **command)
        call("stale_diff", "diff", success=False, **dict(proposal, expected=uuid4()))
        diff = call("diff", "diff", **proposal)
        need(
            diff["release_id"] == old
            and diff["sha256"] == receipt["sha256"]
            and diff["items"]
            == [{"id": CARD, "status": "changed", "changed_fields": ["admission"]}],
            "Operator difference disagrees with source fields: " + str(diff["items"]),
        )
        for key, value in (
            ("packet", conflict),
            ("sha256", "0" * 64),
            ("expected", uuid4()),
        ):
            result = call(
                "wrong_" + key,
                "review",
                success=False,
                rationale=rationale,
                **dict(proposal, **{key: value}),
            )
            if key != "expected":
                need(result["error"] == "digest_mismatch", "Missing digest validation")
        decision = call("review", "review", rationale=rationale, **proposal)
        need(
            UUID(decision["decision_id"])
            and decision["release_id"] == old
            and decision["sha256"] == proposal["sha256"],
            "Review has wrong scope",
        )
        need(
            call("repeat_review", "review", rationale=rationale, **proposal)
            == decision,
            "Unstable review",
        )
        call("stale_commit", "commit", success=False, **dict(command, expected=uuid4()))
        need(read(old) == prior, "Staging or review changed current answer")
        release = call("commit", "commit", **command)
        new = release["release_id"]
        need(new != old and not release["replayed"], "No release")
        after = read(new)
        need(
            after["admission"][0]["exams"] == exams
            and len(after["admission"]) == 1
            and read(old, history=True) == prior,
            "Wrong admission data or history",
        )
        unchanged = call("fresh_diff", "diff", **dict(proposal, expected=new))
        need(
            unchanged["items"]
            == [{"id": CARD, "status": "unchanged", "changed_fields": []}],
            "Unexpected changes after publication: " + str(unchanged["items"]),
        )
    s.stop()
    s.start()
    s.verify()
    with app(s, new) as read:
        replay = call("repeat_commit", "commit", **command)
        need(replay == dict(release, replayed=True), "Unstable release")
        call("superseded", "review", success=False, rationale=rationale, **proposal)
        need(
            read(new) == read(new, history=True) == after
            and read(old, history=True) == prior,
            "Restart lost an answer",
        )
    revision = repair(s, work, call, new)
    expected_errors = {
        "conflict": "conflict",
        "quarantine": "unbound_evidence",
        "repeat_quarantine": "unbound_evidence",
        "stale_commit": "stale_release",
        "stale_diff": "stale_release",
        "superseded": "stale_release",
        "unapproved": "invalid_publication",
        "wrong_expected": "stale_release",
        "wrong_packet": "digest_mismatch",
        "wrong_sha256": "digest_mismatch",
    }
    need(
        {k: v["issue"] for k, v in journal.items() if v["exit"]} == expected_errors,
        "Wrong reason for operator refusal",
    )
    return {
        "status": "PASS",
        "card": CARD,
        "source": SOURCE,
        "initial": "synthetic_omission",
        "exam_rows": len(exams),
        "prior": old,
        "current": new,
        "decision": decision["decision_id"],
        "diff": diff["items"],
        "steps": journal,
        "curriculum_repair": revision,
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        sandbox = Sandbox(work / "postgres", creating=True)
        try:
            result = run(sandbox, work)
        finally:
            sandbox.stop()
    print(json.dumps(result, sort_keys=True))
