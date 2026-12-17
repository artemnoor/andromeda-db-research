"""Independent re-audit tests: cross-org isolation, grants, receipts, identity and provenance.

Covers original findings F-05, F-06, F-07, F-15, F-17 and records confirmed
residual defects in F-05/F-15 as characterization checks.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import date, timedelta

import psycopg

import reauditlib as L
import reaudit_helpers as H


def _err(fn):
    exc = H.error_of(fn)
    assert exc is not None, "expected database error"
    return exc


def _txt(exc):
    return ((exc.diag.message_primary or "") + " " + (exc.diag.message_detail or ""))


def test_f05_cross_org_writes_blocked_positive_joint_and_residual_gaps(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f05-a")
    b = H.make_org(db, "f05-b")
    c = H.make_org(db, "f05-c")
    dsa = H.add_full_dataset(db, a, label="f05-a", with_extra_program=True)
    dsb = H.add_full_dataset(db, b, label="f05-b")
    a_tok = a["roles"]["editor"]["token"]
    a_org = a["org_id"]
    b_org = b["org_id"]
    prov_a = a["prov"]
    with db.connect("editor", autocommit=True) as ec:
        # 1) designation on foreign B organization
        exc = _err(lambda: ec.execute(
            """SELECT core.add_designation(%s,%s::uuid,'organization',%s::uuid,'FORGED',
                'official','ru',NULL,NULL,false,false,'active',NULL,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, b_org, prov_a["observation_id"], prov_a["decision_id"],
             "f05-desig-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 2) rename foreign B identity
        rename_dec = H.create_decision(db, a, "rename", "f05-rename")
        exc = _err(lambda: ec.execute(
            """SELECT idn.rename_entity(%s,%s::uuid,'organization',%s::uuid,'B forged',
                'official','ru',NULL,NULL,false,false,NULL,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, b_org, rename_dec, prov_a["observation_id"],
             "f05-rename-op-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 3) external identifier in B scope
        exc = _err(lambda: ec.execute(
            """SELECT idn.register_external_identifier(%s,%s::uuid,'f05-scheme','issuer',
                'organization',%s::uuid,%s::uuid,'organization',%s,'organization',%s::uuid,
                NULL,NULL,false,false,'unverified',%s::uuid,NULL,%s,clock_timestamp())""",
            (a_tok, a_org, b_org, b_org, "POISON-" + secrets.token_hex(3), b_org,
             b["prov"]["observation_id"], "f05-ext-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied", "scope_mismatch")), _txt(exc)
        # 4) unilateral joint program with B
        exc = _err(lambda: ec.execute(
            """SELECT prg.create_joint_program(p_token=>%s,p_organization_id=>%s::uuid,
                p_direction_id=>%s::uuid,p_name=>'Unilateral joint',
                p_partner_organization_ids=>ARRAY[%s::uuid],p_agreement_title=>'Unilateral',
                p_document_edition_id=>%s::uuid,p_observation_id=>%s::uuid,
                p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
            (a_tok, a_org, dsa["direction"]["entity_id"], b_org,
             prov_a["edition_id"], prov_a["observation_id"], prov_a["decision_id"],
             "f05-joint-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 5) A as co-owner of B program / participant of B implementation
        exc = _err(lambda: ec.execute(
            """SELECT prg.add_program_owner(%s,%s::uuid,%s::uuid,%s::uuid,'partner',
                %s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsb["program"]["entity_id"], a_org,
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-owner-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: ec.execute(
            """SELECT prg.add_implementation_participant(%s,%s::uuid,%s::uuid,%s::uuid,
                'partner','audit',%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsb["implementation"]["entity_id"], a_org,
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-part-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 6) append implementation version to B implementation
        exc = _err(lambda: ec.execute(
            """SELECT prg.add_implementation_version(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'known',NULL,'unknown',NULL,'active',
                %s::uuid,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsb["implementation"]["entity_id"], dsb["profile"]["entity_id"],
             dsb["implementation"]["version_id"], prov_a["observation_id"],
             prov_a["decision_id"], "f05-implv-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 7) merge B into A
        merge_dec = H.create_decision(db, a, "merge", "f05-merge")
        exc = _err(lambda: ec.execute(
            """SELECT idn.merge_identity(%s,%s::uuid,'organization',%s::uuid,'organization',
                %s::uuid,%s::uuid,clock_timestamp(),%s)""",
            (a_tok, a_org, b_org, a_org, merge_dec, "f05-merge-op-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 8) campus sharing without B authority
        exc = _err(lambda: ec.execute(
            """SELECT core.add_campus_organization(%s,%s::uuid,%s::uuid,%s::uuid,'user',
                NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsb["campus"]["entity_id"], a_org,
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-campus-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 9) cross-org program relation
        exc = _err(lambda: ec.execute(
            """SELECT prg.create_program_relation(%s,%s::uuid,%s::uuid,%s::uuid,'joint',
                NULL,NULL,false,false,'active',NULL,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsa["program"]["entity_id"], dsb["program"]["entity_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-progrel-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # 10) foreign taxonomy version/category
        exc = _err(lambda: ec.execute(
            """SELECT cls.create_taxonomy_version(%s,%s::uuid,%s::uuid,'v2',%s,clock_timestamp(),
                'published',NULL,NULL,false,false,NULL,%s::uuid,%s::uuid,%s,NULL)""",
            (a_tok, a_org, dsb["taxonomy"]["taxonomy_id"], "0" * 64,
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-taxv-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: ec.execute(
            """SELECT cls.create_taxonomy_category(%s,%s::uuid,%s::uuid,'X','X','X',2,NULL,
                %s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsb["taxonomy"]["version_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-taxc-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
    # State unchanged after blocked vectors.
    with db.admin() as admin:
        assert admin.execute(
            "SELECT count(*) FROM core.entity_designation WHERE subject_id=%s::uuid AND designation_value='FORGED'",
            (b_org,),
        ).fetchone()[0] == 0
        assert admin.execute(
            "SELECT status, merged_into_id FROM idn.identity WHERE entity_kind='organization' AND entity_id=%s::uuid",
            (b_org,),
        ).fetchone() == ("active", None)
        assert admin.execute(
            "SELECT count(*) FROM prg.program_version WHERE name='Unilateral joint'"
        ).fetchone()[0] == 0
        assert admin.execute(
            "SELECT count(*) FROM prg.program_owner WHERE program_id=%s::uuid AND organization_id=%s::uuid",
            (dsb["program"]["entity_id"], a_org),
        ).fetchone()[0] == 0
        assert admin.execute(
            "SELECT count(*) FROM prg.implementation_version WHERE entity_id=%s::uuid",
            (dsb["implementation"]["entity_id"],),
        ).fetchone()[0] == 1
    # Positive joint path with explicit authority on both sides.
    H.grant_all(db, b_org, a["roles"]["editor"]["actor_id"], "edit")
    H.grant_all(db, b_org, a["roles"]["importer"]["actor_id"], "ingest")
    H.grant_all(db, b_org, a["roles"]["reviewer"]["actor_id"], "decide")
    with db.connect("editor", autocommit=True) as ec:
        joint = ec.execute(
            """SELECT prg.create_joint_program(p_token=>%s,p_organization_id=>%s::uuid,
                p_direction_id=>%s::uuid,p_name=>'Authorized joint',
                p_partner_organization_ids=>ARRAY[%s::uuid],p_agreement_title=>'Authorized agreement',
                p_document_edition_id=>%s::uuid,p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,
                p_idempotency_key=>%s)""",
            (a_tok, a_org, dsa["direction"]["entity_id"], b_org,
             prov_a["edition_id"], prov_a["observation_id"], prov_a["decision_id"],
             "f05-joint-ok-" + secrets.token_hex(3)),
        ).fetchone()[0]
        # Adding C still requires C authority.
        exc = _err(lambda: ec.execute(
            """SELECT core.add_joint_agreement_participant(%s,%s::uuid,%s::uuid,%s::uuid,
                'participant','audit',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, joint["agreement_id"], c["org_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-part-c-deny-" + secrets.token_hex(3)),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
    H.grant_all(db, c["org_id"], a["roles"]["editor"]["actor_id"], "edit")
    with db.connect("editor", autocommit=True) as ec:
        ec.execute(
            """SELECT core.add_joint_agreement_participant(%s,%s::uuid,%s::uuid,%s::uuid,
                'participant','audit',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, joint["agreement_id"], c["org_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-part-c-ok-" + secrets.token_hex(3)),
        )
    with db.admin() as admin:
        parts = admin.execute(
            "SELECT participant_organization_id FROM core.joint_agreement_participant WHERE agreement_id=%s::uuid",
            (joint["agreement_id"],),
        ).fetchall()
        assert {str(r[0]) for r in parts} == {a_org, b_org, c["org_id"]}
    # Residual defects in F-05 (characterization): these currently succeed without B authority.
    # a) external identifier in A scope targeting B subject
    with db.connect("editor", autocommit=True) as ec:
        ext = ec.execute(
            """SELECT idn.register_external_identifier(%s,%s::uuid,'f05-gap','issuer',
                'organization',%s::uuid,%s::uuid,'organization',%s,'organization',%s::uuid,
                '2024-01-01'::date,'2025-01-01'::date,false,false,'unverified',%s::uuid,NULL,%s,clock_timestamp())""",
            (a_tok, a_org, a_org, a_org, "FOREIGN-SUBJECT-" + secrets.token_hex(3), b_org,
             prov_a["observation_id"], "f05-gap-ext-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        row = admin.execute(
            "SELECT organization_id, organization_scope_id, subject_id FROM idn.external_identifier WHERE id=%s::uuid",
            (ext["id"],),
        ).fetchone()
    assert str(row[0]) == a_org and str(row[1]) == a_org and str(row[2]) == b_org
    # b) A creates implementation referencing B education standard without B edit
    with db.connect("editor", autocommit=True) as bc:
        std_b = bc.execute(
            """SELECT prg.create_education_standard(%s,%s::uuid,'STD-B-F05','v1','B standard',
                'bachelor',%s::uuid,'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (b["roles"]["editor"]["token"], b_org, b["prov"]["edition_id"],
             b["prov"]["observation_id"], b["prov"]["decision_id"],
             "f05-std-b-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.connect("editor", autocommit=True) as ec:
        impl_foreign_std = ec.execute(
            """SELECT prg.create_implementation(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'known',%s::uuid,'known',NULL,'active',
                NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsa["program"]["entity_id"], dsa["profile"]["entity_id"],
             std_b["entity_id"], prov_a["observation_id"], prov_a["decision_id"],
             "f05-gap-impl-" + secrets.token_hex(3)),
        ).fetchone()[0]
    assert impl_foreign_std["entity_id"]
    # c) A creates joint agreement for A program referencing B document edition
    with db.connect("editor", autocommit=True) as ec:
        agreement = ec.execute(
            """SELECT core.create_joint_agreement(%s,%s::uuid,%s::uuid,'Agreement references B doc',
                %s::uuid,'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, dsa["program"]["entity_id"], b["prov"]["edition_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "f05-gap-agree-" + secrets.token_hex(3)),
        ).fetchone()[0]
    assert agreement["version_id"]


def test_f06_grant_scope_boundaries(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f06-a")
    b = H.make_org(db, "f06-b")
    with db.admin() as admin:
        service_actor = db.create_actor(admin, "f06-service-" + secrets.token_hex(3), "service")
        target_actor = db.create_actor(admin, "f06-target-" + secrets.token_hex(3), "editor")
        admin.commit()
    H.grant_all(db, a["org_id"], service_actor, "administer", module_scope="explicit:access")
    service_token = db.issue_token_for("service", service_actor, ["service"], a["org_id"])
    decision_ok = H.create_decision(db, a, "accept", "f06-grant-ok")
    decision_reject = H.create_decision(db, a, "reject", "f06-grant-reject")
    with db.connect("service", autocommit=True) as sc:
        def create_grant(scope, decision, *, role=None, actor=target_actor, permission="read"):
            return sc.execute(
                """SELECT gov.create_grant(p_token=>%s,p_admin_organization_id=>%s::uuid,
                    p_organization_scope=>%s,p_module_scope=>'unrestricted',p_object_scope=>'unrestricted',
                    p_operation_scope=>'explicit:read',p_release_scope=>'unrestricted',
                    p_data_status_scope=>'unrestricted',p_actor_id=>%s,p_role_code=>%s,
                    p_permission_code=>%s,p_valid_from=>current_date-1,p_valid_to=>NULL,
                    p_valid_from_open=>false,p_valid_to_open=>true,p_decision_id=>%s::uuid)""",
                (service_token, a["org_id"], scope, actor, role, permission, decision),
            ).fetchone()[0]
        exc = _err(lambda: create_grant(f"explicit:{b['org_id']}", decision_ok))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: create_grant("unrestricted", decision_ok))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: create_grant(f"explicit:{a['org_id']}", decision_ok, role="editor", actor=None))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: create_grant(f"explicit:{a['org_id']}", decision_reject))
        assert "invalid_decision" in _txt(exc), _txt(exc)
        own_grant = create_grant(f"explicit:{a['org_id']}", decision_ok)
        with db.admin() as admin:
            b_grant = str(admin.execute(
                "SELECT id FROM gov.permission_grant WHERE actor_id=%s::uuid AND permission_code='read' LIMIT 1",
                (b["roles"]["reader"]["actor_id"],),
            ).fetchone()[0])
        exc = _err(lambda: sc.execute(
            "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'cross-org revoke')",
            (service_token, a["org_id"], b_grant),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        sc.execute(
            "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'authorized revoke')",
            (service_token, a["org_id"], own_grant),
        )
    with db.admin() as admin:
        assert admin.execute("SELECT status FROM gov.permission_grant WHERE id=%s::uuid", (own_grant,)).fetchone()[0] == "revoked"
        assert admin.execute("SELECT status FROM gov.permission_grant WHERE id=%s::uuid", (b_grant,)).fetchone()[0] == "active"


def test_f07_receipt_integrity_and_checked_reads(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f07-a")
    b = H.make_org(db, "f07-b")
    dsa = H.add_full_dataset(db, a, label="f07-a")
    dsb = H.add_full_dataset(db, b, label="f07-b")
    a_org, b_org = a["org_id"], b["org_id"]
    with db.connect("importer", autocommit=True) as ic:
        def claim(subject_kind, subject_id, predicate, text, obs_id, org_id=a_org):
            cid = str(ic.execute(
                """SELECT prv.record_claim(%s,%s::uuid,%s,%s::uuid,%s,%s,
                    NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
                (a["roles"]["importer"]["token"], org_id, subject_kind, subject_id,
                 predicate, text, obs_id),
            ).fetchone()[0])
            ic.execute(
                """SELECT prv.link_evidence(%s,%s::uuid,%s::uuid,%s::uuid,NULL,'supports','primary',NULL,'available')""",
                (a["roles"]["importer"]["token"], org_id, cid, obs_id),
            )
            return cid
        valid = claim("program", dsa["program"]["entity_id"], "program.name", "Audit Program",
                      a["prov"]["observation_id"])
        false = claim("program", dsa["program"]["entity_id"], "program.name", "FALSE NAME",
                      a["prov"]["observation_id"])
        # Failed observation cannot be used to record a claim.
        failed_obs = str(ic.execute(
            """SELECT prv.record_observation(%s,%s::uuid,%s::uuid,%s::uuid,
                'line','failed-1','broken','bmstu-failed','import',clock_timestamp(),
                'failed','extraction_failed','test')""",
            (a["roles"]["importer"]["token"], a_org, a["prov"]["artifact_id"], a["prov"]["edition_id"]),
        ).fetchone()[0])
        exc = _err(lambda: ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name','X',
                NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, dsa["program"]["entity_id"], failed_obs),
        ))
        assert "observation_not_accepted" in _txt(exc), _txt(exc)
        # Predicate applicable_kinds mismatch.
        exc = _err(lambda: ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'organization',%s::uuid,'program.name','X',
                NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, a_org, a["prov"]["observation_id"]),
        ))
        assert "predicate_scope_mismatch" in _txt(exc), _txt(exc)
    reject_dec = H.create_decision(db, a, "reject", "f07-reject")
    accept_dec = H.create_decision(db, a, "accept", "f07-accept")
    with db.connect("editor", autocommit=True) as ec:
        def accept(claims, decision, *, target_kind="program", target_id=None, version_id=None,
                   org_id=a_org, scope_id=None):
            return ec.execute(
                """SELECT prv.accept_fact(p_token=>%s,p_organization_id=>%s::uuid,
                    p_canonical_target_kind=>%s,p_canonical_target_id=>%s::uuid,
                    p_canonical_version_id=>%s::uuid,p_predicate=>'program.name',
                    p_claim_ids=>%s::uuid[],p_scope_kind=>'organization',p_scope_id=>%s::uuid,
                    p_decision_id=>%s::uuid,p_valid_from=>'2026-01-01'::date,
                    p_valid_to=>'2027-01-01'::date,p_idempotency_key=>%s)""",
                (a["roles"]["editor"]["token"], org_id, target_kind,
                 target_id or dsa["program"]["entity_id"],
                 version_id or dsa["program"]["version_id"], claims,
                 scope_id or a_org, decision, "f07-rec-" + secrets.token_hex(4)),
            ).fetchone()[0]
        exc = _err(lambda: accept(f"{{{valid},{false}}}", accept_dec))
        assert "claim_value_mismatch" in _txt(exc), _txt(exc)
        exc = _err(lambda: accept(f"{{{valid}}}", reject_dec))
        assert "invalid_decision" in _txt(exc), _txt(exc)
        exc = _err(lambda: accept(f"{{{valid}}}", accept_dec, target_id=dsb["program"]["entity_id"],
                                  version_id=dsb["program"]["version_id"], org_id=a_org))
        assert any(t in _txt(exc) for t in ("permission_denied", "invalid_scope")), _txt(exc)
        # Reject decision cannot authorize canonical write either.
        exc = _err(lambda: ec.execute(
            """SELECT core.create_org_unit(%s,%s::uuid,'department','Rejected unit','RJ',
                'known','active','unknown',NULL,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a_org, a["prov"]["observation_id"], reject_dec,
             "f07-reject-unit-" + secrets.token_hex(3)),
        ))
        assert "decision_kind_not_allowed" in _txt(exc), _txt(exc)
        receipt = accept(f"{{{valid}}}", accept_dec)
        assert receipt["value_digest"]
    with db.admin() as admin:
        scopes = admin.execute(
            "SELECT scope_kind, scope_id FROM prv.accepted_fact_scope WHERE accepted_fact_id=%s::uuid",
            (receipt["id"],),
        ).fetchall()
        assert any(str(r[1]) == a_org for r in scopes)
        assert admin.execute(
            "SELECT count(*) FROM prv.accepted_fact WHERE canonical_target_id=%s::uuid AND organization_id=%s::uuid",
            (dsb["program"]["entity_id"], a_org),
        ).fetchone()[0] == 0
    # Checked read APIs enforce scope; unchecked helpers are revoked.
    reader_a = db.issue_token_for("reader", a["roles"]["reader"]["actor_id"], ["reader"], a_org)
    reader_b = db.issue_token_for("reader", b["roles"]["reader"]["actor_id"], ["reader"], b_org)
    with db.connect("reader", autocommit=True) as rc:
        known = rc.execute(
            """SELECT prv.accepted_fact_at_checked(%s,'program.name','program',%s::uuid,
                '2026-06-01'::date,clock_timestamp())""",
            (reader_a, dsa["program"]["entity_id"]),
        ).fetchone()[0]
        assert known["status"] == "known" and known["value"] == "Audit Program"
        hist = rc.execute(
            "SELECT prv.canonical_history_checked(%s,'program',%s::uuid)",
            (reader_a, dsa["program"]["entity_id"]),
        ).fetchone()[0]
        assert len(hist) >= 1
        exc = _err(lambda: rc.execute(
            "SELECT prv.canonical_version_at_checked(%s,'program',%s::uuid,'2026-06-01'::date,clock_timestamp())",
            (reader_b, dsa["program"]["entity_id"]),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: rc.execute("SELECT idn.canonical_identity('organization',%s::uuid)", (a_org,)))
        assert exc.sqlstate == "42501" or "permission_denied" in _txt(exc)
        exc = _err(lambda: rc.execute(
            "SELECT prv.canonical_version_at('program',%s::uuid,'2026-06-01'::date,clock_timestamp())",
            (dsa["program"]["entity_id"],),
        ))
        assert exc.sqlstate == "42501" or "permission_denied" in _txt(exc)
    # Synthetic dataset without receipts is rejected by publication provenance checks.
    org_nr = H.make_org(db, "f07-noreceipt")
    ds_nr = L.add_full_dataset(db, org_nr, label="f07-noreceipt")
    res_nr = H.publish_release(db, org_nr, ds_nr["components"], key="f07-noreceipt", activate=False)
    assert res_nr["validation"]["status"] == "failed"
    assert any(e.startswith("entry_missing_receipt:") for e in res_nr["validation"]["errors"])


def test_f15_identity_split_recode_read_helpers_and_residual_target_reuse(fresh_db):
    db = fresh_db
    org = H.make_org(db, "f15-a")
    other = H.make_org(db, "f15-b")
    ds = H.add_full_dataset(db, org, label="f15-a", with_extra_program=True)
    tok = org["roles"]["editor"]["token"]
    org_id = org["org_id"]
    # Split creates new target identities and redirects; resolver exposes target set.
    split_dec = H.create_decision(db, org, "split", "f15-split")
    targets = [str(uuid.uuid4()), str(uuid.uuid4())]
    with db.connect("editor", autocommit=True) as ec:
        res = ec.execute(
            """SELECT idn.split_identity(%s,%s::uuid,'organization',%s::uuid,ARRAY[%s::uuid,%s::uuid],
                %s::uuid,'2026-12-15T00:00:00+00:00'::timestamptz,%s)""",
            (tok, org_id, org_id, targets[0], targets[1], split_dec,
             "f15-split-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert set(map(str, res["target_ids"])) == set(targets)
        exc = _err(lambda: ec.execute(
            """SELECT idn.split_identity(%s,%s::uuid,'organization',%s::uuid,ARRAY[%s::uuid,%s::uuid],
                %s::uuid,'2026-12-15T00:00:00+00:00'::timestamptz,%s)""",
            (tok, org_id, org_id, targets[0], targets[1], split_dec,
             "f15-split2-" + secrets.token_hex(3)),
        ))
        assert "already_split" in _txt(exc), _txt(exc)
    with db.admin() as admin:
        rows = admin.execute(
            "SELECT entity_id, status FROM idn.identity WHERE entity_kind='organization' AND entity_id = ANY(%s::uuid[])",
            (targets,),
        ).fetchall()
        assert len(rows) == 2 and all(r[1] == "active" for r in rows)
        resolved_targets = admin.execute(
            "SELECT idn.resolve_identity_targets_at('organization',%s::uuid,'2026-12-16T00:00:00+00:00'::timestamptz)",
            (org_id,),
        ).fetchone()[0]
        assert {str(x) for x in resolved_targets} == set(targets)
        exc = _err(lambda: admin.execute(
            "SELECT idn.resolve_identity_at('organization',%s::uuid,'2026-12-16T00:00:00+00:00'::timestamptz)",
            (org_id,),
        ))
        assert "ambiguous_identity_split" in _txt(exc), _txt(exc)
    # Residual F-15 defect: split accepts an existing active identity ID as target (reuses old ID).
    existing_target = ds["program2"]["program_entity_id"]
    new_target = str(uuid.uuid4())
    split_prog_dec = H.create_decision(db, org, "split", "f15-split-existing")
    with db.connect("editor", autocommit=True) as ec:
        res_existing = ec.execute(
            """SELECT idn.split_identity(%s,%s::uuid,'program',%s::uuid,ARRAY[%s::uuid,%s::uuid],
                %s::uuid,'2026-12-15T00:00:00+00:00'::timestamptz,%s)""",
            (tok, org_id, ds["program"]["entity_id"], existing_target, new_target,
             split_prog_dec, "f15-split-existing-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert existing_target in [str(x) for x in res_existing["target_ids"]]
    with db.admin() as admin:
        assert admin.execute(
            "SELECT count(*) FROM idn.identity WHERE entity_kind='program' AND entity_id=%s::uuid AND status='active'",
            (existing_target,),
        ).fetchone()[0] == 1
    # Recode uses overlap classification and preserves old identifier history.
    with db.connect("editor", autocommit=True) as ec:
        def reg(value, vf, vt, key):
            return ec.execute(
                """SELECT idn.register_external_identifier(%s,%s::uuid,'f15-scheme','issuer',
                    'organization',%s::uuid,%s::uuid,'organization',%s,'organization',%s::uuid,
                    %s::date,%s::date,false,false,'unverified',%s::uuid,NULL,%s,clock_timestamp())""",
                (tok, org_id, org_id, org_id, value, org_id, vf, vt,
                 org["prov"]["observation_id"], key),
            ).fetchone()[0]
        first = reg("REC-1", "2024-01-01", "2025-01-01", "f15-rec1-" + secrets.token_hex(3))
        second = reg("REC-2", "2024-06-01", "2024-12-01", "f15-rec2-" + secrets.token_hex(3))
    recode_dec = H.create_decision(db, org, "recode", "f15-recode")
    with db.connect("editor", autocommit=True) as ec:
        exc = _err(lambda: ec.execute(
            "SELECT idn.recode_external_identifier(%s,%s::uuid,%s::uuid,'REC-2',%s::uuid,%s::uuid,%s)",
            (tok, org_id, first["id"], recode_dec, org["prov"]["observation_id"],
             "f15-recode-conflict-" + secrets.token_hex(3)),
        ))
        assert "overlap_conflict" in _txt(exc), _txt(exc)
        recoded = ec.execute(
            "SELECT idn.recode_external_identifier(%s,%s::uuid,%s::uuid,'REC-3',%s::uuid,%s::uuid,%s)",
            (tok, org_id, first["id"], recode_dec, org["prov"]["observation_id"],
             "f15-recode-ok-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert recoded["identifier_id"] != first["id"]
    with db.admin() as admin:
        old = admin.execute(
            "SELECT value, retracted_at FROM idn.external_identifier WHERE id=%s::uuid", (first["id"],)
        ).fetchone()
        new = admin.execute(
            "SELECT value, supersedes_id FROM idn.external_identifier WHERE id=%s::uuid",
            (recoded["identifier_id"],),
        ).fetchone()
        assert old[0] == "REC-1" and old[1] is None
        assert new[0] == "REC-3" and str(new[1]) == first["id"]
    # Checked read API enforces scope; unchecked helpers revoked.
    reader_other = db.issue_token_for("reader", other["roles"]["reader"]["actor_id"], ["reader"], other["org_id"])
    reader_org = db.issue_token_for("reader", org["roles"]["reader"]["actor_id"], ["reader"], org_id)
    with db.connect("reader", autocommit=True) as rc:
        checked = rc.execute(
            "SELECT idn.canonical_identity_checked(%s,'organization',%s::uuid)",
            (reader_org, org_id),
        ).fetchone()[0]
        assert str(checked) in {org_id, *targets}
        exc = _err(lambda: rc.execute(
            "SELECT idn.canonical_identity_checked(%s,'organization',%s::uuid)",
            (reader_other, org_id),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        exc = _err(lambda: rc.execute("SELECT idn.canonical_identity('organization',%s::uuid)", (org_id,)))
        assert exc.sqlstate == "42501" or "permission_denied" in _txt(exc)


def test_f17_provenance_org_scope_and_failed_observation_rejection(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f17-a")
    b = H.make_org(db, "f17-b")
    dsa = H.add_full_dataset(db, a, label="f17-a")
    dsb = H.add_full_dataset(db, b, label="f17-b")
    a_org, b_org = a["org_id"], b["org_id"]
    with db.connect("importer", autocommit=True) as ic:
        # Cross-org claim about B subject using A organization/observation.
        exc = _err(lambda: ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name','Audit Program',
                NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, dsb["program"]["entity_id"],
             a["prov"]["observation_id"]),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
        # Cross-org observation using B artifact/edition.
        exc = _err(lambda: ic.execute(
            """SELECT prv.record_observation(%s,%s::uuid,%s::uuid,%s::uuid,
                'line','x','x','cross','import',clock_timestamp(),'ok','known','test')""",
            (a["roles"]["importer"]["token"], a_org, b["prov"]["artifact_id"], b["prov"]["edition_id"]),
        ))
        assert "scope_mismatch" in _txt(exc), _txt(exc)
        # Valid A claim, then cross-org evidence link to B observation.
        claim = str(ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name','Audit Program',
                NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, dsa["program"]["entity_id"],
             a["prov"]["observation_id"]),
        ).fetchone()[0])
        exc = _err(lambda: ic.execute(
            """SELECT prv.link_evidence(%s,%s::uuid,%s::uuid,%s::uuid,NULL,'supports','primary',NULL,'available')""",
            (a["roles"]["importer"]["token"], a_org, claim, b["prov"]["observation_id"]),
        ))
        assert "scope_mismatch" in _txt(exc), _txt(exc)
    with db.admin() as admin:
        missing = admin.execute(
            """SELECT count(*) FROM prv.observation o
               JOIN prv.source_artifact a ON a.id=o.artifact_id
               WHERE o.organization_id IS NULL OR a.organization_id IS NULL"""
        ).fetchone()[0]
        assert missing == 0
        # New provenance rows all carry organization_id.
        for table in ("prv.source", "prv.source_artifact", "prv.document",
                      "prv.document_edition", "prv.document_fragment",
                      "prv.observation", "prv.claim", "prv.evidence_link"):
            nulls = admin.execute(
                f"SELECT count(*) FROM {table} WHERE organization_id IS NULL"
            ).fetchone()[0]
            assert nulls == 0, table
    # require_provenance rejects failed observation / reject decision for canonical writes.
    with db.connect("importer", autocommit=True) as ic:
        failed = str(ic.execute(
            """SELECT prv.record_observation(%s,%s::uuid,%s::uuid,%s::uuid,
                'line','failed-f17','broken','f17-failed','import',clock_timestamp(),
                'failed','extraction_failed','test')""",
            (a["roles"]["importer"]["token"], a_org, a["prov"]["artifact_id"], a["prov"]["edition_id"]),
        ).fetchone()[0])
    reject_dec = H.create_decision(db, a, "reject", "f17-reject")
    with db.connect("editor", autocommit=True) as ec:
        exc = _err(lambda: ec.execute(
            """SELECT core.create_org_unit(%s,%s::uuid,'department','Bad prov','BP','known','active',
                'unknown',NULL,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a_org, failed, a["prov"]["decision_id"],
             "f17-bad-obs-" + secrets.token_hex(3)),
        ))
        assert "observation_not_accepted" in _txt(exc), _txt(exc)
        exc = _err(lambda: ec.execute(
            """SELECT core.create_org_unit(%s,%s::uuid,'department','Bad dec','BD','known','active',
                'unknown',NULL,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a_org, a["prov"]["observation_id"], reject_dec,
             "f17-bad-dec-" + secrets.token_hex(3)),
        ))
        assert "decision_kind_not_allowed" in _txt(exc), _txt(exc)
