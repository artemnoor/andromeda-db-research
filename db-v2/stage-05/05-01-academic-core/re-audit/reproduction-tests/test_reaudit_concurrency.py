"""Independent re-audit tests: publication concurrency, idempotency, revocation and identity history.

Covers original findings F-08, F-09, F-16 on real PostgreSQL 16.12 connections.
"""
from __future__ import annotations

import secrets
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import psycopg
from psycopg.types.json import Jsonb

import reauditlib as L
import reaudit_helpers as H


def _wait_for_lock_wait(db, fragment: str, timeout: float = 10.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with db.admin() as admin:
            n = admin.execute(
                """SELECT count(*) FROM pg_stat_activity
                   WHERE datname=current_database() AND pid<>pg_backend_pid()
                     AND state='active' AND wait_event_type='Lock'
                     AND query ILIKE %s""",
                (f"%{fragment}%",),
            ).fetchone()[0]
        if n:
            return True
        time.sleep(0.05)
    return False


def _err(fn):
    exc = H.error_of(fn)
    assert exc is not None, "expected database error"
    return exc


def _txt(exc):
    return ((exc.diag.message_primary or "") + " " + (exc.diag.message_detail or ""))


def test_f08_activation_timestamp_after_lock_and_history(fresh_db):
    db = fresh_db
    org = H.make_org(db, "f08-ts")
    ds = H.add_full_dataset(db, org, label="f08-ts")
    r1 = H.publish_release(db, org, ds["components"], key="f08-ts-v1", activate=False)
    r2 = H.publish_release(db, org, ds["components"], key="f08-ts-v2", activate=False)
    assert r1["validation"]["status"] == "passed" and r2["validation"]["status"] == "passed"
    r1_id, r2_id = r1["release_id"], r2["release_id"]
    key1 = "f08-race-" + secrets.token_hex(3)
    blocker = psycopg.connect(db.admin_dsn, autocommit=False)
    try:
        scope = "pub.activate_release:" + r1_id
        blocker.execute(
            "INSERT INTO ing.idempotency_record(scope, idempotency_key, payload_digest, state) "
            "VALUES (%s,%s,%s,'in_progress')",
            (scope, key1, "a" * 64),
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            def activate_r1():
                with db.connect("editor", autocommit=True) as ec:
                    return ec.execute(
                        "SELECT pub.activate_release(%s,%s::uuid,'race R1',%s)",
                        (org["roles"]["editor"]["token"], r1_id, key1),
                    ).fetchone()[0]
            fut = pool.submit(activate_r1)
            assert _wait_for_lock_wait(db, "activate_release"), "R1 did not block on idempotency reservation"
            with db.connect("editor", autocommit=True) as ec:
                res2 = ec.execute(
                    "SELECT pub.activate_release(%s,%s::uuid,'race R2',NULL)",
                    (org["roles"]["editor"]["token"], r2_id),
                ).fetchone()[0]
            assert res2["release_id"] == r2_id
            blocker.rollback()
            res1 = fut.result(timeout=25)
            assert res1["release_id"] == r1_id
    finally:
        blocker.close()
    with db.admin() as admin:
        rows = admin.execute(
            """SELECT release_id, id, activated_at, deactivated_at, status, previous_activation_id
               FROM pub.release_activation WHERE scope_org_id=%s::uuid AND channel='academic'
               ORDER BY activated_at, id""",
            (org["org_id"],),
        ).fetchall()
        assert len(rows) == 2
        by_rel = {str(r[0]): r for r in rows}
        a1, a2 = by_rel[r1_id], by_rel[r2_id]
        assert str(a1[5]) == str(a2[1]), (a1, a2)
        assert a2[4] == "completed" and a1[4] == "active"
        assert a1[2] > a2[2], (a1[2], a2[2])
        assert a2[3] >= a2[2], (a2[2], a2[3])
        mid = a2[2] + (a2[3] - a2[2]) / 2
        assert admin.execute(
            "SELECT count(*) FROM pub.publication_event WHERE release_id = ANY(%s::uuid[])",
            ([r1_id, r2_id],),
        ).fetchone()[0] == 2
        assert admin.execute("SELECT count(*) FROM pub.outbox_event").fetchone()[0] == 2
    with db.connect("reader", autocommit=True) as rc:
        hist_mid = rc.execute(
            "SELECT pub.read_release_at(%s,%s::uuid,'academic',%s)",
            (org["roles"]["reader"]["token"], org["org_id"], mid),
        ).fetchone()[0]
        hist_after = rc.execute(
            "SELECT pub.read_release_at(%s,%s::uuid,'academic',clock_timestamp())",
            (org["roles"]["reader"]["token"], org["org_id"]),
        ).fetchone()[0]
    assert hist_mid["id"] == r2_id, hist_mid
    assert hist_after["id"] == r1_id, hist_after


def test_f08_validate_idempotency_payload_and_positive_concurrency(fresh_db):
    db = fresh_db
    org = H.make_org(db, "f08-idem")
    ds = H.add_full_dataset(db, org, label="f08-idem")
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        rid = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','f08-idem',NULL,NULL,NULL)",
            (org["roles"]["editor"]["token"], org["org_id"]),
        ).fetchone()[0])
        ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,'organization',%s::uuid)",
                   (org["roles"]["editor"]["token"], rid, org["org_version_id"]))
        dec = H.create_decision(db, org, "publish", "f08-idem")
        first = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'f08-val-key')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ).fetchone()[0]
        assert first["status"] == "failed"
        for k, r in ds["components"]:
            if k == "organization":
                continue
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (org["roles"]["editor"]["token"], rid, k, r))
        exc = _err(lambda: rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'f08-val-key')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ))
        assert "idempotency_conflict" in _txt(exc), _txt(exc)
        second = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'f08-val-key-2')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ).fetchone()[0]
        assert second["status"] == "passed", second
    # Concurrent same-key activation is idempotent and emits one event/outbox row.
    key = "f08-same-key"
    barrier = Barrier(2)
    def job():
        with db.connect("editor", autocommit=True) as ec:
            barrier.wait(timeout=10)
            return ec.execute(
                "SELECT pub.activate_release(%s,%s::uuid,'same key concurrent',%s)",
                (org["roles"]["editor"]["token"], rid, key),
            ).fetchone()[0]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: job(), [1, 2]))
    assert results[0]["activation_id"] == results[1]["activation_id"]
    with db.admin() as admin:
        assert admin.execute(
            "SELECT count(*) FROM pub.release_activation WHERE release_id=%s::uuid AND status='active'", (rid,)
        ).fetchone()[0] == 1
        assert admin.execute(
            "SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid AND event_type='published'", (rid,)
        ).fetchone()[0] == 1
    with db.connect("editor") as ec:
        exc = _err(lambda: ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'DIFFERENT REASON',%s)",
            (org["roles"]["editor"]["token"], rid, key),
        ))
        assert "idempotency_conflict" in _txt(exc), _txt(exc)
        ec.rollback()
    # Failed activation transaction rolls back all state; retry succeeds.
    org2 = H.make_org(db, "f08-rb")
    ds2 = H.add_full_dataset(db, org2, label="f08-rb")
    rel2 = H.publish_release(db, org2, ds2["components"], key="f08-rb-v1", activate=False)
    r2_id = rel2["release_id"]
    with db.connect("editor", autocommit=False) as ec:
        ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'will rollback',%s)",
            (org2["roles"]["editor"]["token"], r2_id, "f08-rb-key"),
        )
        ec.rollback()
    with db.admin() as admin:
        assert admin.execute("SELECT count(*) FROM pub.release_activation WHERE release_id=%s::uuid", (r2_id,)).fetchone()[0] == 0
        assert admin.execute("SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid", (r2_id,)).fetchone()[0] == 0
        assert admin.execute("SELECT count(*) FROM ing.idempotency_record WHERE idempotency_key='f08-rb-key'").fetchone()[0] == 0
    with db.connect("editor", autocommit=True) as ec:
        retry = ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'will rollback',%s)",
            (org2["roles"]["editor"]["token"], r2_id, "f08-rb-key"),
        ).fetchone()[0]
        assert retry["release_id"] == r2_id


def test_f08_activation_and_retract_blocked_by_inflight_revocation(fresh_db):
    db = fresh_db
    org = H.make_org(db, "f08-rev")
    ds = H.add_full_dataset(db, org, label="f08-rev")
    rel = H.publish_release(db, org, ds["components"], key="f08-rev-v1", activate=False)
    rid = rel["release_id"]
    assert rel["validation"]["status"] == "passed"
    with db.admin() as admin:
        service_actor = db.create_actor(admin, "f08-service-" + secrets.token_hex(3), "service")
        grant_id = str(admin.execute(
            "SELECT id FROM gov.permission_grant WHERE actor_id=%s::uuid AND permission_code='publish' LIMIT 1",
            (org["roles"]["editor"]["actor_id"],),
        ).fetchone()[0])
        admin.commit()
    H.grant_all(db, org["org_id"], service_actor, "administer", module_scope="explicit:access")
    service_token = db.issue_token_for("service", service_actor, ["service"], org["org_id"])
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
                        "SELECT pub.activate_release(%s,%s::uuid,'activation before revoke',NULL)",
                        (org["roles"]["editor"]["token"], rid),
                    ).fetchone()[0]
            fut = pool.submit(activate)
            assert _wait_for_lock_wait(db, "activate_release"), "activation did not wait on advisory lock"
            with db.connect("service", autocommit=True) as sc:
                sc.execute(
                    "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'revoked during activation')",
                    (service_token, org["org_id"], grant_id),
                )
            blocker.rollback()
            exc = None
            try:
                fut.result(timeout=25)
            except psycopg.Error as err:
                exc = err
            assert exc is not None and any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), (
                None if exc is None else _txt(exc)
            )
    finally:
        blocker.close()
    with db.admin() as admin:
        assert admin.execute("SELECT count(*) FROM pub.release_activation WHERE release_id=%s::uuid", (rid,)).fetchone()[0] == 0
        assert admin.execute("SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid", (rid,)).fetchone()[0] == 0
        assert admin.execute("SELECT status FROM pub.release WHERE id=%s::uuid", (rid,)).fetchone()[0] == "validated"
    # Retract race: restore an active release and repeat with a fresh publish grant.
    org2 = H.make_org(db, "f08-rev-retract")
    ds2 = H.add_full_dataset(db, org2, label="f08-rev-retract")
    rel2 = H.publish_release(db, org2, ds2["components"], key="f08-rev-retract-v1", activate=True)
    rid2 = rel2["release_id"]
    with db.admin() as admin:
        service_actor2 = db.create_actor(admin, "f08-service2-" + secrets.token_hex(3), "service")
        grant2 = str(admin.execute(
            "SELECT id FROM gov.permission_grant WHERE actor_id=%s::uuid AND permission_code='publish' LIMIT 1",
            (org2["roles"]["editor"]["actor_id"],),
        ).fetchone()[0])
        admin.commit()
    H.grant_all(db, org2["org_id"], service_actor2, "administer", module_scope="explicit:access")
    service_token2 = db.issue_token_for("service", service_actor2, ["service"], org2["org_id"])
    retract_dec = H.create_decision(db, org2, "retract", "f08-retract")
    blocker = psycopg.connect(db.admin_dsn, autocommit=False)
    try:
        blocker.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('pub:activate:academic:' || %s::text, 0))",
            (org2["org_id"],),
        )
        with ThreadPoolExecutor(max_workers=1) as pool:
            def retract():
                with db.connect("editor", autocommit=True) as ec:
                    return ec.execute(
                        "SELECT pub.retract_release(%s,%s::uuid,'retract before revoke',%s::uuid,NULL)",
                        (org2["roles"]["editor"]["token"], rid2, retract_dec),
                    ).fetchone()[0]
            fut = pool.submit(retract)
            assert _wait_for_lock_wait(db, "retract_release"), "retract did not wait on advisory lock"
            with db.connect("service", autocommit=True) as sc:
                sc.execute(
                    "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'revoked during retract')",
                    (service_token2, org2["org_id"], grant2),
                )
            blocker.rollback()
            exc = None
            try:
                fut.result(timeout=25)
            except psycopg.Error as err:
                exc = err
            assert exc is not None and any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), (
                None if exc is None else _txt(exc)
            )
    finally:
        blocker.close()
    with db.admin() as admin:
        assert admin.execute("SELECT status FROM pub.release WHERE id=%s::uuid", (rid2,)).fetchone()[0] == "validated"
        assert admin.execute("SELECT status FROM pub.release_activation WHERE release_id=%s::uuid", (rid2,)).fetchone()[0] == "active"
        assert admin.execute(
            "SELECT count(*) FROM pub.publication_event WHERE release_id=%s::uuid AND event_type='retracted'", (rid2,)
        ).fetchone()[0] == 0


def test_f16_emit_gate_lock_capture_lease_and_isolation(fresh_db):
    db = fresh_db
    org = H.make_org(db, "f16")
    other = H.make_org(db, "f16-other")
    with db.admin() as admin:
        actor = db.create_actor(admin, "f16-reader-" + secrets.token_hex(3), "user")
        admin.commit()
    grant_id = H.grant_all(db, org["org_id"], actor, "read", organization_scope="unrestricted")
    reader_token = db.issue_token_for("reader", actor, ["reader"], org["org_id"])
    with db.connect("reader", autocommit=True) as rc:
        epoch = rc.execute("SELECT gov.current_epoch(%s::uuid)", (org["org_id"],)).fetchone()[0]
        lease = rc.execute("SELECT gov.capture_lease(%s,%s::uuid)", (reader_token, org["org_id"])).fetchone()[0]
        assert lease == epoch
        # Explicit-scope reader cannot lease another organization.
        exc = _err(lambda: rc.execute(
            "SELECT gov.capture_lease(%s,%s::uuid)",
            (org["roles"]["reader"]["token"], other["org_id"]),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: rc.execute("SELECT gov.capture_lease(%s,NULL::uuid)", (reader_token,)))
        assert any(t in _txt(exc) for t in ("emit_denied_access", "permission_denied")), _txt(exc)
        gate = rc.execute(
            """SELECT gov.emit_gate(%s,%s,'read',%s::uuid,'academic','program','x',
                'not_applicable','canonical')""",
            (reader_token, epoch, org["org_id"]),
        ).fetchone()[0]
        assert gate is True
    # Revoke of unrestricted grant requires global administer and must serialize on global lock.
    with db.admin() as admin:
        service_actor = db.create_actor(admin, "f16-global-admin-" + secrets.token_hex(3), "service")
        admin.commit()
    H.grant_all(
        db, org["org_id"], service_actor, "administer",
        organization_scope="unrestricted", module_scope="explicit:access",
    )
    service_token = db.issue_token_for("service", service_actor, ["service"], org["org_id"])
    blocker = psycopg.connect(db.admin_dsn, autocommit=False)
    try:
        blocker.execute("SELECT pg_advisory_xact_lock_shared(hashtextextended('gov:access:global',0))")
        with ThreadPoolExecutor(max_workers=1) as pool:
            def revoke():
                with db.connect("service", autocommit=True) as sc:
                    return sc.execute(
                        "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'revoke unrestricted')",
                        (service_token, org["org_id"], grant_id),
                    ).fetchone()[0]
            fut = pool.submit(revoke)
            assert _wait_for_lock_wait(db, "revoke_grant"), "unrestricted revoke did not wait on global lock"
            blocker.rollback()
            fut.result(timeout=25)
    finally:
        blocker.close()
    with db.connect("reader", autocommit=True) as rc:
        exc = _err(lambda: rc.execute(
            """SELECT gov.emit_gate(%s,%s,'read',%s::uuid,'academic','program','x',
                'not_applicable','canonical')""",
            (reader_token, epoch, org["org_id"]),
        ))
        assert any(t in _txt(exc) for t in ("emit_denied_stale_epoch", "emit_denied_revoked", "emit_denied_access")), _txt(exc)
    # Repeatable-read emit must fail closed.
    with db.connect("reader", autocommit=False) as rc:
        rc.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        exc = _err(lambda: rc.execute(
            """SELECT gov.emit_gate(%s,%s,'read',%s::uuid,'academic','program','x',
                'not_applicable','canonical')""",
            (reader_token, epoch, org["org_id"]),
        ))
        assert "emit_denied_isolation" in _txt(exc), _txt(exc)
        rc.rollback()


def test_f09_unmerge_effective_at_and_target_edits_preserved(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f09-a")
    b = H.make_org(db, "f09-b")
    H.grant_all(db, b["org_id"], a["roles"]["editor"]["actor_id"], "edit")
    H.grant_all(db, a["org_id"], b["roles"]["editor"]["actor_id"], "edit")
    with db.admin() as admin:
        now = admin.execute("SELECT clock_timestamp()").fetchone()[0]
    merge_dec = H.create_decision(db, b, "merge", "f09-merge")
    unmerge_dec = H.create_decision(db, b, "unmerge", "f09-unmerge")
    eff_merge = now - timedelta(days=2)
    eff_unmerge = now - timedelta(days=1)
    with db.connect("editor", autocommit=True) as ec:
        merged = ec.execute(
            """SELECT idn.merge_identity(%s,%s::uuid,'organization',%s::uuid,'organization',%s::uuid,
                %s::uuid,%s,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], b["org_id"], a["org_id"],
             merge_dec, eff_merge, "f09-merge-" + secrets.token_hex(3)),
        ).fetchone()[0]
    # Edit target while source is merged; unmerge must not overwrite target edits.
    with db.connect("editor", autocommit=True) as ec:
        ec.execute(
            """SELECT core.add_designation(%s,%s::uuid,'organization',%s::uuid,'Target edit after merge',
                'official','ru',NULL,NULL,false,false,'active',NULL,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], a["org_id"],
             a["prov"]["observation_id"], a["prov"]["decision_id"],
             "f09-target-edit-" + secrets.token_hex(3)),
        )
    with db.connect("editor", autocommit=True) as ec:
        unmerged = ec.execute(
            """SELECT idn.unmerge_identity(%s,%s::uuid,%s::uuid,%s::uuid,%s,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], merged["change_id"],
             unmerge_dec, eff_unmerge, "f09-unmerge-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        redirect = admin.execute(
            """SELECT valid_from, valid_to, active FROM idn.identity_redirect
               WHERE change_id=%s::uuid AND relation_kind='merge'""",
            (merged["change_id"],),
        ).fetchone()
        assert redirect[2] is False
        assert abs((redirect[1] - eff_unmerge).total_seconds()) < 1, (redirect[1], eff_unmerge)
        change = admin.execute(
            "SELECT effective_at FROM idn.identity_change WHERE id=%s::uuid", (unmerged["change_id"],)
        ).fetchone()[0]
        assert change == eff_unmerge
        before = admin.execute(
            "SELECT idn.resolve_identity_at('organization',%s::uuid,%s)",
            (b["org_id"], eff_unmerge - timedelta(hours=12)),
        ).fetchone()[0]
        after = admin.execute(
            "SELECT idn.resolve_identity_at('organization',%s::uuid,%s)",
            (b["org_id"], eff_unmerge + timedelta(hours=12)),
        ).fetchone()[0]
        assert before == uuid.UUID(a["org_id"])
        assert after == uuid.UUID(b["org_id"])
        assert admin.execute(
            """SELECT count(*) FROM core.entity_designation
               WHERE subject_kind='organization' AND subject_id=%s::uuid
                 AND designation_value='Target edit after merge'""",
            (a["org_id"],),
        ).fetchone()[0] == 1


def test_nf08_validate_idempotency_ignores_coverage_criteria_change(fresh_db):
    """Characterization of residual defect NF-08: coverage_criteria omitted from validate idempotency digest."""
    db = fresh_db
    org = H.make_org(db, "nf08-crit")
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        rid = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','nf08-crit',NULL,NULL,NULL)",
            (org["roles"]["editor"]["token"], org["org_id"]),
        ).fetchone()[0])
        ec.execute(
            "SELECT pub.set_release_coverage(%s,%s::uuid,'bounded',%s::jsonb)",
            (org["roles"]["editor"]["token"], rid,
             Jsonb({"criteria": "criteria-one", "scope_org_ids": [org["org_id"]]})),
        )
        ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,'organization',%s::uuid)",
                   (org["roles"]["editor"]["token"], rid, org["org_version_id"]))
        dec = H.create_decision(db, org, "publish", "nf08-crit")
        v1 = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'nf08-key')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ).fetchone()[0]
        assert v1["status"] == "failed"
        ec.execute(
            "SELECT pub.set_release_coverage(%s,%s::uuid,'bounded',%s::jsonb)",
            (org["roles"]["editor"]["token"], rid,
             Jsonb({"criteria": "criteria-two-different", "scope_org_ids": [org["org_id"]]})),
        )
        exc = H.error_of(lambda: rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'nf08-key')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ))
        assert exc is None, "current implementation returns cached result instead of conflict"
        v2 = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,'nf08-key')",
            (org["roles"]["reviewer"]["token"], rid, dec),
        ).fetchone()[0]
        assert v2["status"] == "failed"
    with db.admin() as admin:
        release_criteria = admin.execute(
            "SELECT coverage_criteria FROM pub.release WHERE id=%s::uuid", (rid,)
        ).fetchone()[0]
        rows = admin.execute(
            "SELECT count(*), max(coverage_criteria::text) FROM pub.release_validation WHERE release_id=%s::uuid",
            (rid,),
        ).fetchone()
    assert release_criteria["criteria"] == "criteria-two-different"
    assert rows[0] == 1 and "criteria-one" in rows[1]
