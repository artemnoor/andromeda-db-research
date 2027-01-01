"""Independent synthetic contract checks. No external DSN accepted."""

import hashlib
import json
import os
import re
import sys
import tempfile
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
product = Path(sys.argv[1]).resolve() / "backend/db_v2"
sys.path[:0] = [str(product), str(product / "tests")]

import conftest
import psycopg
from andromeda_db2.extensions import put_revision
from andromeda_db2.extensions.registry import Registry
from andromeda_db2.resolution import Review
from helpers import DisposableCluster
from test_0513_audit import _joint
from test_registry_approval import ASSET, VALUES, registry
from test_remediation_migration_upgrade import _upgrade
from test_resolution import DAY, KIND, PROP, UNTIL, make_case

results = {}
expected = {
    "late_contradiction": "stale_evidence",
    "vocabulary_decision_for_name": "decision_scope_mismatch",
    "policy_decision_for_earlier_name": "decision_scope_mismatch",
    "schema_decision_for_asset": "decision_scope_mismatch",
    "book_decision_for_asset": "decision_scope_mismatch",
    "ordinary_receipt_in_review_window": "reviewed_receipt_required",
    "code_case": "stale_or_unknown_vocabulary_code",
    "archive_during_write": "stale_or_unknown_vocabulary_code",
    "new_write_after_archive": "stale_or_unknown_vocabulary_code",
    "partner_scope": "reviewed_receipt_required",
    "two_joint_policies": "joint_priority_conflict",
    "unapplied_decision": "reviewed_receipt_required",
    "reuse_applied_decision": "reviewed_receipt_required",
    "blank_rationale": "invalid_review",
    "mixed_observation_fragment": "inconsistent_evidence_fragment",
    "change_priority": "changed_resolution_target",
    "replay_proposal_type": "idempotency_conflict",
    "replay_review_kind": "idempotency_conflict",
}


def check(key, passed, observed):
    results[key] = {"status": "PASS" if passed else "FAIL", "observed": observed}


def rejected(key, error):
    reason = error.diag.message_primary or ""
    safe = re.fullmatch(r"[a-z_]{1,70}", reason)
    check(
        key,
        error.sqlstate in ("23514", "42501", "P0001", "22023")
        and bool(safe)
        and expected.get(key, reason) == reason,
        {"state": error.sqlstate, "reason": reason if safe else "unexpected"},
    )


def reject(key, attempt):
    try:
        attempt()
    except psycopg.Error as error:
        rejected(key, error)
    else:
        check(key, False, "committed")


def replacement(c, predecessor):
    im = c.importer
    obs = c.records[0]["observation_id"]
    newer = im.connection.execute(
        """SELECT prv.record_claim(%s,%s,'organization',%s,%s,'Example University',
          NULL,NULL,NULL,NULL,'known',%s,%s,%s,%s,false,false,%s)""",
        (im.token, c.org, c.org, PROP, obs, str(uuid4()), DAY, UNTIL, predecessor),
    ).fetchone()[0]
    im.connection.execute(
        """SELECT prv.link_evidence(%s,%s,%s,%s,NULL,'supports','primary',NULL,'available')""",
        (im.token, c.org, newer, obs),
    )


def priority(db, stack):
    c = make_case(db, stack)
    c.policy((2, 1))
    first = c.claim(1)
    assert c.propose()["outcome"] == "not_canonical"
    try:
        replacement(c, first)
        second = c.propose(1)
    except psycopg.Error as error:
        rejected("cross_source", error)
    else:
        candidates = c.reviewer.history(c.task, operation="decide")["revisions"][-1][
            "candidates"
        ]
        retained = str(first) in {x["claim_id"] for x in candidates}
        applied = False
        if second["outcome"] == "ready":
            c.reviewer.review(c.task, 2, True, "Confirm", uuid4())
            applied = bool(c.editor.apply(c.task, 3, uuid4())["receipt_id"])
        check(
            "cross_source",
            retained
            and not applied
            and second["outcome"] == "not_canonical"
            and second["contradiction"]
            and len(candidates) == 2,
            {
                "primary_retained": retained,
                "outcome": second["outcome"],
                "contradiction": second["contradiction"],
                "applied": applied,
            },
        )
    c = make_case(db, stack)
    c.policy()
    older = c.claim(0)
    replacement(c, older)
    assert c.propose()["outcome"] == "ready"
    candidates = c.editor.history(c.task, operation="edit")["revisions"][0][
        "candidates"
    ]
    check(
        "same_source",
        len(candidates) == 1 and str(older) != candidates[0]["claim_id"],
        len(candidates),
    )


def late_evidence(db, stack):
    c = make_case(db, stack)
    c.policy()
    claim = c.claim(0)
    assert c.propose()["outcome"] == "ready"
    c.reviewer.review(c.task, 1, True, "Confirm", uuid4())
    im = c.importer
    im.connection.execute(
        """SELECT prv.link_evidence(%s,%s,%s,%s,NULL,'contradicts','primary',NULL,'available')""",
        (im.token, c.org, claim, c.records[1]["observation_id"]),
    )
    reject("late_contradiction", lambda: c.editor.apply(c.task, 2, uuid4()))


def decisions(db, stack):
    c = make_case(db, stack)
    claim = c.claim(0)
    book = Registry(c.reviewer.connection, c.reviewer.token, c.org).publish(
        "vehicles", "custom", "Vehicle", "Synthetic", 0, VALUES, "Codes", uuid4()
    )

    def receipt(decision):
        return c.editor.connection.execute(
            """SELECT prv.accept_fact(%s,%s,'organization',%s,%s,%s,ARRAY[%s]::uuid[],
                'organization',%s,%s,p_valid_from=>%s,p_valid_to=>%s)""",
            (
                c.editor.token,
                c.org,
                c.org,
                c.base,
                PROP,
                claim,
                c.org,
                decision,
                DAY,
                UNTIL,
            ),
        ).fetchone()[0]

    reject("vocabulary_decision_for_name", lambda: receipt(book["decision_id"]))
    policy = c.reviewer.approve_policy(
        KIND,
        PROP,
        0,
        UNTIL.replace(year=2028),
        UNTIL.replace(year=2029),
        {c.sources[0]: 1},
        "Later",
        uuid4(),
    )
    reject("policy_decision_for_earlier_name", lambda: receipt(policy["decision_id"]))
    c.policy(ver=1)
    reject(
        "ordinary_receipt_in_review_window",
        lambda: receipt(c.records[0]["decision_id"]),
    )


def definitions(db, stack):
    r = stack.enter_context(contextmanager(registry.__wrapped__)(db))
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
    r.reviewer.connection.execute("SET lock_timeout='3s'")

    def pending():
        with r.editor.transaction():
            r.write("inflight")
            r.publish(None, 1)

    reject("archive_during_write", pending)
    assert r.reader.read("objects")["status"] == "archived"
    reject("new_write_after_archive", lambda: r.write("later"))
    assert r.reader.read("objects", version=1)["values"][0]["code"] == "code1"


def joint_scope(db, stack):
    a, b, joint, _ = _joint(db, DAY, UNTIL)
    review = Review(
        stack.enter_context(db.connect("reviewer", autocommit=True)),
        b["roles"]["reviewer"]["token"],
        b["org_id"],
    )
    review.approve_policy(
        "program",
        "program.name",
        0,
        DAY,
        UNTIL,
        {b["prov"]["source_id"]: 1},
        "Partner sources",
        uuid4(),
    )
    im = stack.enter_context(db.connect("importer", autocommit=True))
    ed = stack.enter_context(db.connect("editor", autocommit=True))
    access = a["roles"]["importer"]["token"]
    org = a["org_id"]
    obs = a["prov"]["observation_id"]
    entity = joint["entity_id"]
    claim = im.execute(
        """SELECT prv.record_claim(%s,%s,'program',%s,'program.name','Shared',
          NULL,NULL,NULL,NULL,'known',%s,%s,%s,%s)""",
        (access, org, entity, obs, str(uuid4()), DAY, UNTIL),
    ).fetchone()[0]
    im.execute(
        """SELECT prv.link_evidence(%s,%s,%s,%s,NULL,'supports','primary',NULL,'available')""",
        (access, org, claim, obs),
    )

    def save():
        return ed.execute(
            """SELECT prv.accept_fact(%s,%s,'program',%s,%s,'program.name',
               ARRAY[%s]::uuid[],'organization',%s,%s,p_valid_from=>%s,p_valid_to=>%s)""",
            (
                a["roles"]["editor"]["token"],
                org,
                entity,
                joint["version_id"],
                claim,
                b["org_id"],
                a["prov"]["decision_id"],
                DAY,
                UNTIL,
            ),
        ).fetchone()[0]

    reject("partner_scope", save)

    editor = Review(ed, a["roles"]["editor"]["token"], b["org_id"])

    def propose():
        return editor.propose(
            uuid4(),
            "program",
            UUID(entity),
            "program.name",
            DAY,
            UUID(joint["version_id"]),
            0,
            "Joint",
            uuid4(),
        )

    first = propose()
    check("unranked_coowner", first["outcome"] == "unranked", first["outcome"])
    other = Review(review.connection, a["roles"]["reviewer"]["token"], a["org_id"])
    other.approve_policy(
        "program",
        "program.name",
        0,
        DAY,
        UNTIL,
        {a["prov"]["source_id"]: 1},
        "Lead",
        uuid4(),
    )
    reject("two_joint_policies", propose)


def extra_cases(db, stack):
    c = make_case(db, stack)
    c.policy()
    primary = c.claim(0)
    c.claim(1)
    c.propose()
    editor = c.editor
    reviewer = c.reviewer
    reject("blank_rationale", lambda: reviewer.review(c.task, 1, True, "\t\n", uuid4()))
    first = editor.history(c.task, operation="edit")["revisions"][0]["candidates"]
    wrong = next(x["fragment_id"] for x in first if x["source_id"] == str(c.sources[1]))
    im = c.importer
    try:
        im.connection.execute(
            """SELECT prv.link_evidence(%s,%s,%s,%s,%s,'supports','primary',NULL,'available')""",
            (im.token, c.org, primary, c.records[0]["observation_id"], wrong),
        )
        next_event = len(editor.history(c.task, operation="edit")["events"])
        proposal = c.propose(next_event)
    except psycopg.Error as error:
        rejected("mixed_observation_fragment", error)
    else:
        latest = editor.history(c.task, operation="edit")["revisions"][-1]["candidates"]
        row = next(x for x in latest if x["claim_id"] == str(primary))
        mismatched = any(
            e["observation_id"] == c.records[0]["observation_id"]
            and e["source_id"] == str(c.sources[1])
            for e in row["evidence"]
        )
        check(
            "mixed_observation_fragment",
            not mismatched or proposal["outcome"] != "ready",
            {"source_differs": mismatched, "outcome": proposal["outcome"]},
        )


def approval_scope(db, stack):
    c = make_case(db, stack)
    policy = c.policy()
    claim = c.claim(0)
    assert c.propose()["outcome"] == "ready"
    approved = c.reviewer.review(c.task, 1, True, "Primary confirmed", uuid4())

    def direct():
        return c.editor.connection.execute(
            """SELECT prv.accept_fact(%s,%s,'organization',%s,%s,%s,ARRAY[%s]::uuid[],
               'organization',%s,%s,%s,%s,%s)""",
            (
                c.editor.token,
                c.org,
                c.org,
                c.base,
                PROP,
                claim,
                c.org,
                approved["decision_id"],
                "review:" + policy["policy_id"],
                DAY,
                DAY + timedelta(days=1),
            ),
        ).fetchone()[0]

    reject("unapplied_decision", direct)
    cmd = uuid4()
    applied = c.editor.apply(c.task, 2, cmd)
    reject("reuse_applied_decision", direct)
    replay = c.editor.apply(c.task, 2, cmd)
    view = c.editor.history(c.task, operation="edit")
    check(
        "approved_replay",
        replay == applied
        and [e["action"] for e in view["events"]] == ["proposed", "approved", "applied"]
        and view["events"][-1]["receipt_id"] == applied["receipt_id"],
        [e["action"] for e in view["events"]],
    )


def upgraded_legacy_link(template):
    cluster = template["cluster"]
    name = "andromeda_db2_test_upgrade_" + uuid4().hex[:8]
    cluster.bootstrap(name)
    db = conftest._make_test_database(template, name)
    with db.admin() as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == name
    _upgrade(db.migrator_dsn, name, "0026_compat")
    with ExitStack() as stack:
        c = make_case(db, stack)
        claim = c.claim(0)
        obs = c.records[0]["observation_id"]
        with db.admin() as conn:
            wrong = conn.execute(
                "SELECT fragment_id FROM prv.observation WHERE id=%s",
                (c.records[1]["observation_id"],),
            ).fetchone()[0]
        link = c.importer.connection.execute(
            """SELECT prv.link_evidence(%s,%s,%s,%s,%s,'supports','primary',NULL,'available')""",
            (c.importer.token, c.org, claim, obs, wrong),
        ).fetchone()[0]
        _upgrade(db.migrator_dsn, name, "0027_review")
        c.policy()
        outcome = c.propose()["outcome"]
        row = c.editor.history(c.task, operation="edit")["revisions"][0]["candidates"][
            0
        ]
        detail = next(e for e in row["evidence"] if e["id"] == str(link))
        traced = (
            detail["source_id"] == str(c.sources[0])
            and detail.get("linked_fragment_id") == str(wrong)
            and detail.get("observation_fragment_id")
            == row["fragment_id"]
            != str(wrong)
        )
        with db.admin() as conn:
            retained = conn.execute(
                "SELECT EXISTS(SELECT FROM prv.evidence_link WHERE id=%s AND observation_id=%s AND fragment_id=%s)",
                (link, obs, wrong),
            ).fetchone()[0]
        check(
            "upgraded_mixed_link",
            retained and traced and outcome in ("missing_evidence", "indeterminate"),
            {
                "original_retained": retained,
                "outcome": outcome,
                "both_fragments_traced": traced,
            },
        )


def review_metadata(db, stack):
    c = make_case(db, stack)
    c.policy()
    c.claim(0)
    cmd = uuid4()

    def submit(event, priority, kind, command):
        return c.editor.propose(
            c.task,
            KIND,
            c.org,
            PROP,
            DAY,
            UUID(c.base),
            event,
            "Metadata",
            command,
            priority=priority,
            proposal_type=kind,
        )

    first = submit(0, "P1", "update", cmd)
    assert first["outcome"] == "ready"
    reject("replay_proposal_type", lambda: submit(0, "P1", "correct", cmd))
    decision = uuid4()

    def send_back(category):
        return c.reviewer.review(
            c.task, 1, False, "Clarify", decision, review_kind=category
        )

    assert send_back("editorial")["action"] == "returned"
    reject("replay_review_kind", lambda: send_back("factual"))
    reject("change_priority", lambda: submit(2, "P4", "correct", uuid4()))
    old = c.editor.history(c.task, operation="edit")
    # Omit the new optional arguments on the SQL path.
    c.editor.connection.execute(
        "SELECT gov.propose_resolution(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (
            c.editor.token,
            c.org,
            c.task,
            KIND,
            c.org,
            PROP,
            DAY,
            c.base,
            2,
            "Clarified",
            uuid4(),
        ),
    )
    c.reviewer.connection.execute(
        "SELECT gov.review_resolution(%s,%s,%s,3,true,'Approved',%s)",
        (c.reviewer.token, c.org, c.task, uuid4()),
    )
    assert c.editor.apply(c.task, 4, uuid4())["receipt_id"]
    new = c.editor.history(c.task, operation="edit")
    metadata = [
        new["target"]["priority"],
        [r["proposal_type"] for r in new["revisions"]],
        [e["review_kind"] for e in new["events"]],
    ]
    check(
        "sql_metadata_history",
        metadata
        == ["P1", ["update", "correct"], [None, "editorial", None, "factual", None]]
        and old == c.editor.history(c.task, operation="edit", through_event=2),
        metadata,
    )


def digest():
    sdk = product / "andromeda_db2"
    inputs = sorted((sdk / "sql").glob("002[567]*.sql")) + [
        sdk / "resolution.py",
        sdk / "extensions/registry.py",
        sdk / "migrations/versions/0027_review.py",
        product / "tests/test_resolution.py",
        product / "tests/test_registry_approval.py",
        product / "tests/test_0513_audit.py",
        Path(__file__),
    ]
    return {
        f.name: hashlib.sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for f in inputs
    }


def audit():
    before = digest()
    with tempfile.TemporaryDirectory(dir=sys.argv[2]) as work:
        cluster = DisposableCluster(Path(work))
        try:
            cluster.start()
            template = conftest.template_cluster.__wrapped__(cluster)
            with (
                contextmanager(conftest.db.__wrapped__)(template) as db,
                ExitStack() as stack,
            ):
                with db.admin() as admin:
                    assert (
                        admin.execute("SELECT current_database()").fetchone()[0]
                        == db.database
                    )
                priority(db, stack)
                late_evidence(db, stack)
                decisions(db, stack)
                definitions(db, stack)
                joint_scope(db, stack)
                extra_cases(db, stack)
                approval_scope(db, stack)
                review_metadata(db, stack)
            upgraded_legacy_link(template)
        finally:
            cluster.stop()
    assert before == digest()
    print(json.dumps({"inputs_lf_sha256": before, "synthetic": results}, indent=2))
    return int(any(row["status"] != "PASS" for row in results.values()))


if __name__ == "__main__":
    sys.exit(audit())
