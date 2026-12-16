"""Independent P1 identity/temporal checks."""
from __future__ import annotations

import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier

import psycopg

import auditlib as L


def _decision(db, org, kind, label):
    with db.connect("reviewer", autocommit=True) as rc:
        return str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,%s,ARRAY[%s]::text[],
                'audit temporal decision','{}'::text[],NULL,NULL,%s)""",
            (org["roles"]["reviewer"]["token"], org["org_id"], kind, label,
             f"dec-{label}-{secrets.token_hex(3)}"),
        ).fetchone()[0])


def test_finding_audit_p1_unmerge_uses_clock_not_effective_at_for_redirect(fresh_db):
    db = fresh_db
    a = db.setup_org(label="unm-a")
    b = db.setup_org(label="unm-b")
    with db.admin() as admin:
        now = admin.execute("SELECT clock_timestamp()").fetchone()[0]
    merge_dec = _decision(db, b, "merge", "unm-merge")
    unmerge_dec = _decision(db, b, "unmerge", "unm-unmerge")
    eff_merge = now - timedelta(days=2)
    eff_unmerge = now - timedelta(days=1)
    with db.connect("editor", autocommit=True) as ec:
        merged = ec.execute(
            """SELECT idn.merge_identity(%s,%s::uuid,'organization',%s::uuid,'organization',%s::uuid,
                %s::uuid,%s,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], b["org_id"], a["org_id"],
             merge_dec, eff_merge, "unm-merge-op-" + secrets.token_hex(3)),
        ).fetchone()[0]
        unmerged = ec.execute(
            """SELECT idn.unmerge_identity(%s,%s::uuid,%s::uuid,%s::uuid,%s,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], merged["change_id"],
             unmerge_dec, eff_unmerge, "unm-unmerge-op-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        redirect = admin.execute(
            "SELECT valid_from, valid_to, active FROM idn.identity_redirect WHERE change_id=%s::uuid AND relation_kind='merge'",
            (merged["change_id"],),
        ).fetchone()
        change = admin.execute(
            "SELECT effective_at, change_kind FROM idn.identity_change WHERE id=%s::uuid",
            (unmerged["change_id"],),
        ).fetchone()
        assert redirect[2] is False
        # Redirect end uses clock_timestamp (now), not the supplied effective_at (now - 1 day).
        assert redirect[1] > eff_unmerge + timedelta(hours=12), (redirect, eff_unmerge)
        assert abs((redirect[1] - now).total_seconds()) < 600
        assert change[0] == eff_unmerge
    # At now - 12h the recorded change says the merge was already undone, but historical
    # resolution still follows the merge because redirect.valid_to is in the future.
    with db.admin() as admin:
        resolved = admin.execute(
            "SELECT idn.resolve_identity_at('organization',%s::uuid,%s)",
            (b["org_id"], eff_unmerge + timedelta(hours=12)),
        ).fetchone()[0]
        assert resolved == uuid.UUID(a["org_id"])


def test_positive_temporal_identity_overlap_unknown_and_reciprocal_merge(fresh_db):
    db = fresh_db
    org = db.setup_org(label="pos-temporal")
    a_org, roles, prov = org["org_id"], org["roles"], org["prov"]
    ds = L.add_full_dataset(db, org, label="pos-temporal")
    # Program temporal versions: supersedes chain, retro correction, overlap, unknown/open.
    with db.connect("editor", autocommit=True) as ec:
        base_prog = ec.execute(
            """SELECT prg.create_program(%s,%s::uuid,%s::uuid,'Temporal v1','main','active',
                NULL,NULL,'2026-01-01'::date,'2027-01-01'::date,false,false,
                %s::uuid,%s::uuid,%s)""",
            (roles["editor"]["token"], a_org, ds["direction"]["entity_id"],
             prov["observation_id"], prov["decision_id"], "pos-base-" + secrets.token_hex(3)),
        ).fetchone()[0]
        v1 = base_prog["version_id"]
        t0 = ec.execute("SELECT clock_timestamp()").fetchone()[0]
        v2 = ec.execute(
            """SELECT prg.add_program_version(%s,%s::uuid,%s::uuid,'Version 2','main','active',
                NULL,'correction',%s::uuid,'2026-01-01'::date,'2027-01-01'::date,false,false,
                %s::uuid,%s::uuid,%s)""",
            (roles["editor"]["token"], a_org, base_prog["entity_id"], v1,
             prov["observation_id"], prov["decision_id"], "pos-v2-" + secrets.token_hex(3)),
        ).fetchone()[0]
        # Invalid open-with-value and reversed intervals are rejected.
        for sql, expected in [
            ("""SELECT prg.add_program_version(%s,%s::uuid,%s::uuid,'Bad open','main','active',
                NULL,NULL,NULL::uuid,'2026-01-01'::date,NULL,true,false,%s::uuid,%s::uuid,%s)""", "open_with_value"),
            ("""SELECT prg.add_program_version(%s,%s::uuid,%s::uuid,'Bad reversed','main','active',
                NULL,NULL,NULL::uuid,'2027-01-01'::date,'2026-01-01'::date,false,false,%s::uuid,%s::uuid,%s)""",
             "invalid_interval"),
        ]:
            err = L.error_of(lambda sql=sql: ec.execute(
                sql, (roles["editor"]["token"], a_org, base_prog["entity_id"],
                      prov["observation_id"], prov["decision_id"], "bad-" + secrets.token_hex(3))
            ))
            assert err is not None and expected in err.diag.message_primary, (expected, err)
            ec.rollback()
        # Unknown period program -> canonical_version_at returns unknown, not infinity.
        unk = ec.execute(
            """SELECT prg.create_program(%s,%s::uuid,%s::uuid,'Unknown period','main','active',
                NULL,NULL,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (roles["editor"]["token"], a_org, ds["direction"]["entity_id"],
             prov["observation_id"], prov["decision_id"], "pos-unk-" + secrets.token_hex(3)),
        ).fetchone()[0]
        opn = ec.execute(
            """SELECT prg.create_program(%s,%s::uuid,%s::uuid,'Open ended','main','active',
                NULL,NULL,'2026-01-01'::date,NULL,false,true,%s::uuid,%s::uuid,%s)""",
            (roles["editor"]["token"], a_org, ds["direction"]["entity_id"],
             prov["observation_id"], prov["decision_id"], "pos-open-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        res_old = admin.execute(
            "SELECT prv.canonical_version_at('program',%s::uuid,'2026-06-01'::date,%s)",
            (base_prog["entity_id"], t0),
        ).fetchone()[0]
        res_new = admin.execute(
            "SELECT prv.canonical_version_at('program',%s::uuid,'2026-06-01'::date,clock_timestamp())",
            (base_prog["entity_id"],),
        ).fetchone()[0]
        assert res_old["status"] == "known" and res_old["canonical_json"]["fields"]["name"] == "Temporal v1"
        assert res_new["status"] == "known"
        assert res_new["version_id"] == str(v2["version_id"])
        assert admin.execute(
            "SELECT prv.canonical_version_at('program',%s::uuid,'2026-06-01'::date,clock_timestamp())",
            (unk["entity_id"],),
        ).fetchone()[0]["status"] == "unknown"
        assert admin.execute(
            "SELECT prv.canonical_version_at('program',%s::uuid,'2099-01-01'::date,clock_timestamp())",
            (opn["entity_id"],),
        ).fetchone()[0]["status"] == "known"

    # External identifier classification: duplicate, reuse, unknown, overlap conflict/allow.
    with db.connect("editor", autocommit=True) as ec:
        def reg(subject, value, vf, vt, key, decision=None):
            return ec.execute(
                """SELECT idn.register_external_identifier(%s,%s::uuid,'pos-scheme','pos-issuer',
                    'organization',%s::uuid,%s::uuid,'organization',%s,'organization',%s::uuid,
                    %s::date,%s::date,false,false,'unverified',%s::uuid,%s::uuid,%s,clock_timestamp())""",
                (roles["editor"]["token"], a_org, a_org, a_org, value, subject,
                 vf, vt, prov["observation_id"], decision, key),
            ).fetchone()[0]
        first = reg(a_org, "POS-CODE-1", "2024-01-01", "2025-01-01", "pos-ext-1")
        assert first["outcome"] == "new_scope"
        dup = reg(a_org, "POS-CODE-1", "2024-01-01", "2025-01-01", "pos-ext-2")
        assert dup["outcome"] == "idempotent_duplicate" and dup["id"] == first["id"]
        b = db.setup_org(label="pos-temporal-b")
        reuse = reg(b["org_id"], "POS-CODE-1", "2025-01-01", "2026-01-01", "pos-ext-3")
        assert reuse["outcome"] == "reuse_after_period" and reuse["id"] != first["id"]
        unknown = reg(a_org, "POS-UNKNOWN", None, None, "pos-ext-4")
        assert unknown["outcome"] == "review_required_unknown_period"
        err = L.error_of(lambda: reg(a_org, "POS-CODE-1", "2024-06-01", "2025-06-01", "pos-ext-5"))
        assert err is not None and "overlap_conflict" in err.diag.message_primary
        ec.rollback()
        overlap_dec = _decision(db, org, "resolve", "pos-overlap")
        allowed = reg(a_org, "POS-CODE-1", "2024-06-01", "2025-06-01", "pos-ext-6", overlap_dec)
        assert allowed["outcome"] == "editorial_overlap_allowed"

    # Concurrent reciprocal merge: exactly one commits, no cycle.
    d = db.setup_org(label="pos-merge-d")
    e = db.setup_org(label="pos-merge-e")
    d_dec = _decision(db, d, "merge", "pos-merge-d")
    e_dec = _decision(db, e, "merge", "pos-merge-e")
    barrier = Barrier(2)

    def merge_job(src, tgt, src_org, dec):
        with db.connect("editor") as ec:
            barrier.wait(timeout=10)
            try:
                ec.execute(
                    """SELECT idn.merge_identity(%s,%s::uuid,'organization',%s::uuid,'organization',%s::uuid,
                        %s::uuid,clock_timestamp(),%s)""",
                    (src_org["roles"]["editor"]["token"], src_org["org_id"], src, tgt, dec,
                     "merge-race-" + secrets.token_hex(4)),
                )
                ec.commit()
                return "committed"
            except psycopg.Error as exc:
                ec.rollback()
                return "rejected:" + exc.diag.message_primary

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(
            lambda args: merge_job(*args),
            [(d["org_id"], e["org_id"], d, d_dec), (e["org_id"], d["org_id"], e, e_dec)],
        ))
    assert sum(o == "committed" for o in outcomes) == 1, outcomes
    assert any("already_merged" in o or "cycle_detected" in o for o in outcomes if o.startswith("rejected:"))
    with db.admin() as admin:
        rows = admin.execute(
            "SELECT entity_id, status, merged_into_id FROM idn.identity WHERE entity_id = ANY(%s::uuid[])",
            ([d["org_id"], e["org_id"]],),
        ).fetchall()
        assert sum(r[1] == "merged" for r in rows) == 1
        assert not any(r[0] == r[2] for r in rows)
