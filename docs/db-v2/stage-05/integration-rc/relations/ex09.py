"""EX-09 / OB-04 technical checks. No external database, human logs or real users."""

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from secrets import token_urlsafe
from threading import Barrier
from uuid import uuid4

from andromeda_db2.catalog_intake import AcademicBinder
from andromeda_db2.portal import Portal, PortalError
from check import __version__, laboratory, need

HERE = Path(__file__).resolve().parent
CARD = "ex09-program"
DIGEST = "0" * 64


def actors(db, org):
    # Issue only after the last permission change, at the common final epoch.
    identities = []
    for i in range(5):
        actor = db.execute(
            """INSERT INTO gov.actor(actor_kind,display_name,external_subject_ref)
            VALUES('editor',%s,%s) RETURNING id""",
            (f"Test {i}", f"sandbox:ex09:{i}"),
        ).fetchone()[0]
        identities.append((actor, token_urlsafe(32)))
        for op in ("edit", "publish", "read"):
            db.execute(
                """WITH d AS (
                   INSERT INTO gov.editorial_decision(organization_id,decision_kind,
                   actor_id,rationale) VALUES(%s,'accept',%s,'EX09 fixture') RETURNING id)
                   INSERT INTO gov.permission_grant(actor_id,permission_code,
                   organization_scope_kind,organization_scope_value,module_scope_kind,
                   module_scope_value,object_scope_kind,operation_scope_kind,
                   operation_scope_value,release_scope_kind,data_status_scope_kind,
                   valid_from,valid_to_open,status,granted_by,decision_id)
                   SELECT %s,%s,'explicit',%s,'explicit','portal','unrestricted',
                   'explicit',%s,'unrestricted','unrestricted',current_date-1,true,
                   'active',%s,id FROM d""",
                (org, actor, actor, op, org, op, actor),
            )
    for actor, token in identities:
        db.execute(
            """INSERT INTO gov.server_session(token_hash,principal_role,actor_id,roles,
               authorization_version,expires_at) VALUES(sha256(convert_to(%s,'UTF8')),
               'rc_editor',%s,ARRAY['editor'],gov.ensure_global_epoch(),
               clock_timestamp()+interval '30 minutes')""",
            (token, actor),
        )
    return identities


def install(box, org, editor, importer, reviewer):
    row = {
        "id": CARD,
        "organization": "ex09",
        "university": "Учебный вуз",
        "program": "course",
        "name": "Обработка данных",
        "code": "01.03.02",
        "campus": None,
        "level": "bachelor",
        "direction": "Прикладная математика",
        "cohort": 2026,
        "coverage": "catalog",
        "admission": [],
        "source": {
            "id": "edition",
            "url": "https://example.test/plan",
            "sha256": DIGEST,
            "observed_at": "2026-03-29T01:30:00+02:00",
            "locator": "row 17",
        },
    }
    bound = AcademicBinder(org, importer, reviewer, editor, box.local["tokens"]).bind(
        [row]
    )
    batch = uuid4()
    receipt = box.portal("importer").stage(org, batch, bound)
    need(not receipt["issue"], "fixture quarantined")
    box.portal("reviewer").review(org, batch, receipt["sha256"], "EX09 fixture")
    return box.portal("curator").install(org, batch, None, uuid4())["release_id"]


def require_error(status, operation, *args):
    try:
        operation(*args)
    except PortalError as exc:
        need(exc.status_code == status, f"unexpected status {exc.status_code}")
        return exc.code
    raise AssertionError("operation should have failed")


def run():
    with laboratory() as lab, ExitStack() as stack:
        box, owners, migration, e, i, r, _ = lab
        org = owners[0]
        base = install(box, org, e, i, r)
        control = stack.enter_context(box.connect(autocommit=True))
        with control.transaction():
            ids = actors(control, org)
        box.provision(owners)  # refresh existing sandbox readers at the new epoch
        reader, audit = box.portal(), box.portal("auditor")
        original = reader.program(CARD)
        need(original["release_id"] == base, "wrong initial release")
        sessions = [
            stack.enter_context(box.connect("editor", autocommit=True)) for _ in ids
        ]
        need(len({c.info.backend_pid for c in sessions}) == 5, "distinct connections")
        clients = [Portal(c, token) for c, (_, token) in zip(sessions, ids)]
        proposals = [
            (
                CARD,
                base,
                uuid4(),
                {
                    "locator": f"page {k + 1}",
                    "source_sha256": DIGEST,
                    "note": f"Correction {k + 1}",
                },
            )
            for k in range(5)
        ]
        barrier = Barrier(5, timeout=20)

        def compete(k):
            client = clients[k]
            need(client.program(CARD) == original, "different starting card")
            barrier.wait()
            try:
                return client.publish(*proposals[k])
            except PortalError as exc:
                need((exc.status_code, exc.code) == (409, "stale_release"), exc.code)
                return None

        def counts():
            return control.execute(
                """SELECT (SELECT count(*) FROM portal.release),
                   (SELECT count(*) FROM portal.delta), (SELECT count(*) FROM portal.outbox),
                   (SELECT count(*) FROM gov.editorial_decision)"""
            ).fetchone()

        initial = counts()
        need(initial[:3] == (1, 1, 1), "fixture size")
        # Interrupt after all SQL changes, before transaction commit. The same
        # key must remain usable in the subsequent simultaneous race.
        with sessions[0].transaction(force_rollback=True):
            aborted = clients[0].publish(*proposals[0])
            need(aborted["release_id"] != base, "fault injection before write")
            need(counts() == initial, "uncommitted changes visible")
            # Current reads lock the head in SHARE mode until activation ends.
            with box.connect("reader") as blocked:
                blocked.execute("SET LOCAL lock_timeout='140ms'")
                read = Portal(blocked, box.local["tokens"]["public"])
                need(
                    require_error(503, read.program, CARD) == "database_busy",
                    "expected lock timeout",
                )
        need(
            counts() == initial and reader.program(CARD) == original, "rollback failed"
        )
        with ThreadPoolExecutor(5) as pool:
            outcomes = list(pool.map(compete, range(5)))
        (winner,) = [k for k, result in enumerate(outcomes) if result]
        accepted = [(winner, proposals[winner], outcomes[winner])]
        for k, result in enumerate(outcomes):
            if k != winner:
                code = require_error(409, clients[k].publish, *proposals[k])
                need(code == "stale_release", "retry on stale base")

        def verify():
            n = len(accepted)
            need(
                counts() == tuple(v + n for v in initial), "partial or duplicate update"
            )
            rows = control.execute(
                """SELECT a.actor_id,a.command_id,a.previous_id::text,a.id::text,
                   d.locator,d.note,d.decision_id::text FROM portal.release a
                   JOIN portal.delta d USING(revision)
                   JOIN gov.editorial_decision g ON g.id=d.decision_id
                     AND g.actor_id=a.actor_id AND g.id=a.decision_id
                   JOIN portal.outbox o ON o.release_id=a.id AND o.event_type=a.action
                   WHERE a.action='publish' ORDER BY a.revision"""
            ).fetchall()
            need(len(rows) == n, "incomplete audit")
            need(audit.history(CARD, base) == original, "base changed")
            previous = base
            for (k, (_, expected, key, change), receipt), row in zip(accepted, rows):
                release = receipt["release_id"]
                need(not receipt["replayed"] and expected == previous, "broken chain")
                need(
                    row[:-1]
                    == (
                        ids[k][0],
                        key,
                        previous,
                        release,
                        change["locator"],
                        change["note"],
                    ),
                    "wrong actor or edit",
                )
                card = audit.history(CARD, release)
                need(
                    card["editorial"]
                    == {
                        "locator": change["locator"],
                        "note": change["note"],
                        "decision_id": row[-1],
                    }
                    and card["source"]["locator"] == change["locator"],
                    "lost update",
                )
                previous = release
            need(reader.program(CARD) == card, "wrong active card")

        verify()
        for k, result in enumerate(outcomes):
            if not result:
                # Explicit synthetic re-submission, never an automatic retry on new head.
                current = clients[k].program(CARD)
                args = (CARD, current["release_id"], uuid4(), proposals[k][-1])
                accepted.append((k, args, clients[k].publish(*args)))
        for k, args, receipt in accepted:
            need(clients[k].publish(*args) == dict(receipt, replayed=True), "duplicate")
            code = require_error(
                409, clients[k].publish, *args[:-1], dict(args[-1], note="other")
            )
            need(code == "conflict", "key collision mistaken for stale release")
        # Revoke while an authenticated connection remains open.
        actor = ids[winner][0]
        current = clients[winner].program(CARD)
        affected = control.execute(
            """UPDATE gov.permission_grant SET status='revoked', revoked_at=clock_timestamp(), revoked_by=granted_by, revoke_reason='EX09 fixture'
               WHERE actor_id=%s AND permission_code='publish'""",
            (actor,),
        ).rowcount
        need(affected == 1, "wrong grant count")
        try:
            clients[winner].publish(
                CARD, current["release_id"], uuid4(), proposals[winner][-1]
            )
        except PortalError as exc:
            need(exc.status_code == 403, "unexpected revocation outcome")
            denied = exc.status_code
        else:
            raise AssertionError("revocation bypassed")
        box.provision(owners)
        reader, audit = box.portal(), box.portal("auditor")
        verify()
        # Undo by issuing a new release. Preserve the final pre-rollback answer.
        curator = box.portal("curator")
        restore = (CARD, current["release_id"], uuid4(), base)
        restored = curator.rollback(*restore)
        need(
            restored["release_id"] not in (base, current["release_id"])
            and reader.program(CARD)
            == dict(original, release_id=restored["release_id"])
            and audit.history(CARD, current["release_id"]) == current
            and curator.rollback(*restore) == dict(restored, replayed=True)
            and counts() == tuple(v + 6 for v in initial),
            "rollback or replay mismatch",
        )
        return {
            "sdk": __version__,
            "migration": migration,
            "postgres": "16.12",
            "fixture": "synthetic",
            "client": "Portal",
            "actors": 5,
            "sessions": 5,
            "same_base": {"accepted": 1, "stale_409": 4},
            "stale_retries_409": 4,
            "explicit_resubmissions": 4,
            "replays": 5,
            "changed_payload_409": 5,
            "revoked_open_session": denied,
            "verified_releases": 7,
            "precommit_abort": "unchanged",
            "read_during_write_140ms": "503 database_busy",
            "rollback": "restored",
            "lost_updates": 0,
            "partial_commits": 0,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("frontend", type=Path)
    args = parser.parse_args()
    result = {
        "portal": run(),
        "S19": "PARTIAL",
        "human_trial": "BLOCKED",
        "participants": 0,
    }
    result["form"] = json.loads(
        subprocess.check_output(
            ["node", str(HERE / "ex09.cjs")], cwd=args.frontend, timeout=120
        )
    )
    print(json.dumps(result, indent=2))
