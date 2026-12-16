"""Independent P1 concurrency tests on real PostgreSQL connections."""
from __future__ import annotations

import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg

import auditlib as L


def _wait_for_lock_wait(db, query_fragment: str, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with db.admin() as admin:
            n = admin.execute(
                """SELECT count(*) FROM pg_stat_activity
                   WHERE datname = current_database() AND pid <> pg_backend_pid()
                     AND state = 'active' AND wait_event_type = 'Lock'
                     AND query ILIKE %s""",
                (f"%{query_fragment}%",),
            ).fetchone()[0]
        if n:
            return True
        time.sleep(0.05)
    return False


def test_finding_audit_p1_activation_timestamp_before_lock_inverts_history(fresh_db):
    db = fresh_db
    org = db.setup_org(label="ts-race")
    ds = L.add_full_dataset(db, org, label="ts-race")
    r1 = L.publish_release(db, org, ds["components"], key="ts-race-v1", activate=False)
    r2 = L.publish_release(db, org, ds["components"], key="ts-race-v2", activate=False)
    assert r1["validation"]["status"] == "passed" and r2["validation"]["status"] == "passed"
    r1_id, r2_id = r1["release_id"], r2["release_id"]
    reason1 = "race activation R1"
    key1 = "race-idem-" + secrets.token_hex(3)

    blocker = psycopg.connect(db.admin_dsn, autocommit=False)
    try:
        with psycopg.connect(db.admin_dsn) as q:
            scope = q.execute("SELECT 'pub.activate_release:' || %s::uuid::text", (r1_id,)).fetchone()[0]
            digest = q.execute(
                "SELECT prv.json_digest(jsonb_build_object('release', %s::uuid, 'reason', %s::text))",
                (r1_id, reason1),
            ).fetchone()[0]
        blocker.execute(
            "INSERT INTO ing.idempotency_record(scope, idempotency_key, payload_digest, state) "
            "VALUES (%s,%s,%s,'in_progress')",
            (scope, key1, digest),
        )

        with ThreadPoolExecutor(max_workers=2) as pool:
            def activate_r1():
                with db.connect("editor", autocommit=True) as ec:
                    return ec.execute(
                        "SELECT pub.activate_release(%s,%s::uuid,%s,%s)",
                        (org["roles"]["editor"]["token"], r1_id, reason1, key1),
                    ).fetchone()[0]

            fut1 = pool.submit(activate_r1)
            assert _wait_for_lock_wait(db, "activate_release"), "tx1 did not block on idempotency reservation"
            with db.connect("editor", autocommit=True) as ec:
                result2 = ec.execute(
                    "SELECT pub.activate_release(%s,%s::uuid,%s,NULL)",
                    (org["roles"]["editor"]["token"], r2_id, "race activation R2"),
                ).fetchone()[0]
            assert result2["release_id"] == r2_id
            # Let tx1 proceed after tx2 committed.
            blocker.rollback()
            result1 = fut1.result(timeout=20)
            assert result1["release_id"] == r1_id

        with db.admin() as admin:
            rows = admin.execute(
                """SELECT release_id, id, activated_at, deactivated_at, status, previous_activation_id
                   FROM pub.release_activation WHERE scope_org_id=%s::uuid AND channel='academic'
                   ORDER BY activated_at, id""",
                (org["org_id"],),
            ).fetchall()
            assert len(rows) == 2
            by_rel = {str(r[0]): r for r in rows}
            a1 = by_rel[r1_id]
            a2 = by_rel[r2_id]
            # R1 was serialized AFTER R2 (it deactivated R2), but carries an earlier timestamp.
            assert str(a1[5]) == str(a2[1]), (a1, a2)
            assert a2[4] == "completed" and a1[4] == "active"
            assert a1[2] < a2[2], f"expected inverted activated_at: R1={a1[2]} R2={a2[2]}"
            assert a2[3] < a2[2], f"negative activation interval: R2 {a2[2]}..{a2[3]}"
            mid = a1[2] + (a2[2] - a1[2]) / 2
            with db.connect("reader", autocommit=True) as rc:
                hist = rc.execute(
                    "SELECT pub.read_release_at(%s,%s::uuid,'academic',%s)",
                    (org["roles"]["reader"]["token"], org["org_id"], mid),
                ).fetchone()[0]
                assert hist["id"] == r1_id, hist
    finally:
        blocker.close()


def test_finding_audit_p1_validate_idempotency_replays_failed_result_after_manifest_change(fresh_db):
    db = fresh_db
    org = db.setup_org(label="val-idem")
    ds = L.add_full_dataset(db, org, label="val-idem")
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        release_id = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','val-idem',NULL,NULL,NULL)",
            (org["roles"]["editor"]["token"], org["org_id"]),
        ).fetchone()[0])
        # Incomplete manifest: only organization.
        ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,'organization',%s::uuid)",
                   (org["roles"]["editor"]["token"], release_id, org["org_version_id"]))
        decision = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY['val-idem']::text[],
                'Validate before and after manifest completion','{}'::text[],NULL,NULL,'val-idem-dec')""",
            (org["roles"]["reviewer"]["token"], org["org_id"]),
        ).fetchone()[0])
        first = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'val-key-1')",
            (org["roles"]["reviewer"]["token"], release_id, decision),
        ).fetchone()[0]
        assert first["status"] == "failed"
        # Manifest changes in draft: add the rest of the complete dataset.
        for kind, ref in ds["components"]:
            if kind == "organization":
                continue
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (org["roles"]["editor"]["token"], release_id, kind, ref))
        # Same idempotency key + same decision, but manifest has materially changed.
        second = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'val-key-1')",
            (org["roles"]["reviewer"]["token"], release_id, decision),
        ).fetchone()[0]
        assert second == first, (first, second)
    with db.admin() as admin:
        status = admin.execute("SELECT status FROM pub.release WHERE id=%s::uuid", (release_id,)).fetchone()[0]
        count = admin.execute(
            "SELECT count(*) FROM pub.release_validation WHERE release_id=%s::uuid", (release_id,)
        ).fetchone()[0]
        entries = admin.execute(
            "SELECT count(*) FROM pub.release_manifest_entry WHERE release_id=%s::uuid", (release_id,)
        ).fetchone()[0]
        assert status == "draft" and count == 1 and entries == len(ds["components"])


def test_finding_audit_p1_activation_inflight_completes_after_revocation(fresh_db):
    db = fresh_db
    org = db.setup_org(label="rev-race", extra_permissions={
        "importer": ["ingest"], "editor": ["edit", "publish"], "reviewer": ["decide"],
        "reader": ["read"], "service": ["administer"],
    })
    ds = L.add_full_dataset(db, org, label="rev-race")
    rel = L.publish_release(db, org, ds["components"], key="rev-race-v1", activate=False)
    release_id = rel["release_id"]
    assert rel["validation"]["status"] == "passed"
    with db.admin() as admin:
        grant_id = str(admin.execute(
            "SELECT id FROM gov.permission_grant WHERE actor_id=%s::uuid AND permission_code='publish' LIMIT 1",
            (org["roles"]["editor"]["actor_id"],),
        ).fetchone()[0])
        epoch_before = admin.execute("SELECT gov.ensure_global_epoch()").fetchone()[0]

    # Hold the activation advisory lock so the editor passes authorization and waits.
    blocker = psycopg.connect(db.admin_dsn, autocommit=False)
    try:
        blocker.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('pub:activate:academic:' || %s::text, 0))",
            (org["org_id"],),
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            def activate():
                with db.connect("editor", autocommit=True) as ec:
                    return ec.execute(
                        "SELECT pub.activate_release(%s,%s::uuid,'activation started before revoke',NULL)",
                        (org["roles"]["editor"]["token"], release_id),
                    ).fetchone()[0]

            fut = pool.submit(activate)
            assert _wait_for_lock_wait(db, "activate_release"), "activation did not wait on advisory lock"
            # Revoke publisher grant and commit while activation is in flight.
            with db.connect("service", autocommit=True) as sc:
                sc.execute(
                    "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'revoked during activation')",
                    (org["roles"]["service"]["token"], org["org_id"], grant_id),
                )
            with db.admin() as admin:
                epoch_after = admin.execute("SELECT gov.ensure_global_epoch()").fetchone()[0]
            assert epoch_after > epoch_before
            with db.connect("reader", autocommit=True) as rc:
                allowed = rc.execute(
                    "SELECT gov.access_allowed(%s,'publish',%s::uuid,'publication','release',%s,'academic','published')",
                    (org["roles"]["editor"]["token"], org["org_id"], release_id),
                ).fetchone()[0]
                assert allowed is False
            # Release blocker, activation continues and commits despite revoked permission/stale epoch.
            blocker.rollback()
            result = fut.result(timeout=20)
            assert result["release_id"] == release_id
    finally:
        blocker.close()
    with db.admin() as admin:
        active = admin.execute(
            "SELECT release_id, status FROM pub.release_activation WHERE scope_org_id=%s::uuid AND channel='academic' AND status='active'",
            (org["org_id"],),
        ).fetchall()
        events = admin.execute(
            "SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid AND event_type='published'",
            (release_id,),
        ).fetchone()[0]
        outbox = admin.execute(
            "SELECT count(*) FROM pub.outbox_event o JOIN pub.publication_event e ON e.id=o.publication_event_id WHERE e.release_id=%s::uuid",
            (release_id,),
        ).fetchone()[0]
        assert len(active) == 1 and str(active[0][0]) == release_id
        assert events == 1 and outbox == 1


def test_positive_concurrent_activation_idempotency_and_rollback_retry(fresh_db):
    db = fresh_db
    org = db.setup_org(label="race-pos")
    ds = L.add_full_dataset(db, org, label="race-pos")
    rel = L.publish_release(db, org, ds["components"], key="race-pos-v1", activate=False)
    r_id = rel["release_id"]
    key = "same-activation-key"
    reason = "concurrent same key"
    barrier = Barrier(2)

    def job():
        with db.connect("editor", autocommit=True) as ec:
            barrier.wait(timeout=10)
            return ec.execute(
                "SELECT pub.activate_release(%s,%s::uuid,%s,%s)",
                (org["roles"]["editor"]["token"], r_id, reason, key),
            ).fetchone()[0]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: job(), [1, 2]))
    assert results[0]["activation_id"] == results[1]["activation_id"]
    with db.admin() as admin:
        assert admin.execute(
            "SELECT count(*) FROM pub.release_activation WHERE release_id=%s::uuid AND status='active'", (r_id,)
        ).fetchone()[0] == 1
        assert admin.execute(
            "SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid AND event_type='published'", (r_id,)
        ).fetchone()[0] == 1
        assert admin.execute("SELECT count(*) FROM pub.outbox_event").fetchone()[0] == 1
    # Same key with different payload must conflict and must not add effects.
    with db.connect("editor") as ec:
        err = L.error_of(lambda: ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'DIFFERENT REASON',%s)",
            (org["roles"]["editor"]["token"], r_id, key),
        ))
        assert err is not None and "idempotency_conflict" in err.diag.message_primary
        ec.rollback()
    # Rollback of a failed activation leaves no partial state; retry after rollback succeeds.
    org2 = db.setup_org(label="race-pos2")
    ds2 = L.add_full_dataset(db, org2, label="race-pos2")
    rel2 = L.publish_release(db, org2, ds2["components"], key="race-pos2-v1", activate=False)
    r2_id = rel2["release_id"]
    with db.connect("editor", autocommit=False) as ec:
        ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'will rollback',%s)",
            (org2["roles"]["editor"]["token"], r2_id, "rb-key"),
        )
        ec.rollback()
    with db.admin() as admin:
        assert admin.execute("SELECT count(*) FROM pub.release_activation WHERE release_id=%s::uuid", (r2_id,)).fetchone()[0] == 0
        assert admin.execute("SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid", (r2_id,)).fetchone()[0] == 0
        assert admin.execute("SELECT count(*) FROM ing.idempotency_record WHERE idempotency_key='rb-key'").fetchone()[0] == 0
    with db.connect("editor", autocommit=True) as ec:
        retry = ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'will rollback',%s)",
            (org2["roles"]["editor"]["token"], r2_id, "rb-key"),
        ).fetchone()[0]
        assert retry["release_id"] == r2_id
