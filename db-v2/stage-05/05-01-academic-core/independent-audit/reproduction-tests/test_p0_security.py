"""Independent P0 security tests: cross-organization write/identity/grant escalation."""
from __future__ import annotations

import secrets
import uuid
from datetime import date, timedelta

import psycopg

import auditlib as L


def test_finding_audit_p0_cross_org_editor_writes_foreign_identity_and_joint_objects(fresh_db):
    db = fresh_db
    a = db.setup_org(label="sec-a")
    b = db.setup_org(label="sec-b")
    ds_a = L.add_full_dataset(db, a, label="sec-a")
    ds_b = L.add_full_dataset(db, b, label="sec-b")
    a_tok = a["roles"]["editor"]["token"]
    a_org = a["org_id"]
    b_org = b["org_id"]
    prov_a = a["prov"]
    prov_b = b["prov"]

    # 1) Rename / add designation to B organization using only A edit permission.
    with db.connect("editor", autocommit=True) as c:
        desig = c.execute(
            """SELECT core.add_designation(%s,%s::uuid,'organization',%s::uuid,
                'FORGED-BY-A','official','ru',NULL,NULL,false,false,'active',NULL,
                %s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, b_org, prov_a["observation_id"], prov_a["decision_id"],
             "sec-forged-desig-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        row = admin.execute(
            "SELECT organization_id, subject_kind, subject_id, designation_value FROM core.entity_designation WHERE id=%s::uuid",
            (desig,),
        ).fetchone()
        assert str(row[0]) == a_org and row[1] == "organization" and str(row[2]) == b_org and row[3] == "FORGED-BY-A"

    # 2) Rename B identity through idn.rename_entity with A permission/decision.
    with db.connect("reviewer", autocommit=True) as rc:
        rename_dec = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'rename',ARRAY[%s]::text[],
                'A reviewer decision to rename B','{}'::text[],NULL,NULL,%s)""",
            (a["roles"]["reviewer"]["token"], a_org, b_org, "sec-rename-b-" + secrets.token_hex(3)),
        ).fetchone()[0])
    with db.connect("editor", autocommit=True) as c:
        renamed = c.execute(
            """SELECT idn.rename_entity(%s,%s::uuid,'organization',%s::uuid,'B renamed by A',
                'official','ru',NULL,NULL,false,false,NULL,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, b_org, rename_dec, prov_a["observation_id"],
             "sec-rename-b-op-" + secrets.token_hex(3)),
        ).fetchone()[0]
    assert renamed["change_id"]

    # 3) Register external identifier inside B's scope attributed to A.
    with db.connect("editor", autocommit=True) as c:
        ext = c.execute(
            """SELECT idn.register_external_identifier(%s,%s::uuid,'sec-scheme','sec-issuer',
                'organization',%s::uuid,%s::uuid,'organization',%s,'organization',%s::uuid,
                NULL,NULL,false,false,'unverified',%s::uuid,NULL,%s,clock_timestamp())""",
            (a_tok, a_org, b_org, b_org, "POISON-" + secrets.token_hex(4), b_org,
             prov_b["observation_id"], "sec-ext-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        row = admin.execute(
            "SELECT organization_id, organization_scope_id, subject_id, value FROM idn.external_identifier WHERE id=%s::uuid",
            (ext["id"],),
        ).fetchone()
        assert str(row[0]) == a_org and str(row[1]) == b_org and str(row[2]) == b_org

    # 5) A editor creates joint program claiming B as partner without B consent.
    with db.connect("editor", autocommit=True) as c:
        joint = c.execute(
            """SELECT prg.create_joint_program(p_token=>%s,p_organization_id=>%s::uuid,
                p_direction_id=>%s::uuid,p_name=>'Unilateral joint program',
                p_partner_organization_ids=>ARRAY[%s::uuid],p_agreement_title=>'Unilateral agreement',
                p_document_edition_id=>%s::uuid,p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,
                p_idempotency_key=>%s)""",
            (a_tok, a_org, ds_a["direction"]["entity_id"], b_org, prov_a["edition_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "sec-joint-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        owners = admin.execute(
            "SELECT organization_id FROM prg.program_owner WHERE program_id=%s::uuid ORDER BY organization_id",
            (joint["entity_id"],),
        ).fetchall()
        assert {str(x[0]) for x in owners} == {a_org, b_org}
        parts = admin.execute(
            "SELECT participant_organization_id FROM core.joint_agreement_participant WHERE agreement_id=%s::uuid",
            (joint["agreement_id"],),
        ).fetchall()
        assert {str(x[0]) for x in parts} == {a_org, b_org}

    # 6) A editor adds A as co-owner of B program and A as participant of B implementation.
    with db.connect("editor", autocommit=True) as c:
        added_owner = c.execute(
            """SELECT prg.add_program_owner(%s,%s::uuid,%s::uuid,%s::uuid,'partner',
                %s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, ds_b["program"]["entity_id"], a_org,
             prov_a["observation_id"], prov_a["decision_id"],
             "sec-owner-b-" + secrets.token_hex(3)),
        ).fetchone()[0]
        added_participant = c.execute(
            """SELECT prg.add_implementation_participant(%s,%s::uuid,%s::uuid,%s::uuid,'partner',
                'audit',%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, ds_b["implementation"]["entity_id"], a_org,
             prov_a["observation_id"], prov_a["decision_id"],
             "sec-part-b-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        assert admin.execute(
            "SELECT count(*) FROM prg.program_owner WHERE id=%s::uuid AND organization_id=%s::uuid",
            (added_owner, a_org),
        ).fetchone()[0] == 1
        assert admin.execute(
            "SELECT count(*) FROM prg.implementation_participant WHERE id=%s::uuid AND organization_id=%s::uuid",
            (added_participant, a_org),
        ).fetchone()[0] == 1

    # 7) A editor appends a canonical version to B implementation with A provenance/organization.
    with db.connect("editor", autocommit=True) as c:
        impl_v2 = c.execute(
            """SELECT prg.add_implementation_version(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'known',NULL,'unknown',NULL,'active',
                %s::uuid,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, ds_b["implementation"]["entity_id"], ds_b["profile"]["entity_id"],
             ds_b["implementation"]["version_id"], prov_a["observation_id"], prov_a["decision_id"],
             "sec-implv-b-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        row = admin.execute(
            "SELECT organization_id, decision_id FROM prg.implementation_version WHERE version_id=%s::uuid",
            (impl_v2["version_id"],),
        ).fetchone()
        assert str(row[0]) == a_org and str(row[1]) == prov_a["decision_id"]

    # 8) A editor adds C as joint-agreement participant to an A/B joint agreement without C consent.
    c_org = db.setup_org(label="sec-c")
    with db.connect("editor", autocommit=True) as c:
        # Use A's own joint program created above.
        jp = c.execute(
            """SELECT core.add_joint_agreement_participant(%s,%s::uuid,%s::uuid,%s::uuid,'participant','audit',
                NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a_tok, a_org, joint["agreement_id"], c_org["org_id"],
             prov_a["observation_id"], prov_a["decision_id"],
             "sec-jp-c-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        assert admin.execute(
            "SELECT participant_organization_id FROM core.joint_agreement_participant WHERE id=%s::uuid",
            (jp,),
        ).fetchone()[0] == uuid.UUID(c_org["org_id"])

    # 9) Merge B organization identity into A organization using A permission/decision.
    with db.connect("reviewer", autocommit=True) as rc:
        merge_dec = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'merge',ARRAY[%s,%s]::text[],
                'A reviewer decision to merge B into A','{}'::text[],NULL,NULL,%s)""",
            (a["roles"]["reviewer"]["token"], a_org, b_org, a_org, "sec-merge-b-" + secrets.token_hex(3)),
        ).fetchone()[0])
    with db.connect("editor", autocommit=True) as c:
        merged = c.execute(
            """SELECT idn.merge_identity(%s,%s::uuid,'organization',%s::uuid,'organization',%s::uuid,
                %s::uuid,clock_timestamp(),%s)""",
            (a_tok, a_org, b_org, a_org, merge_dec, "sec-merge-b-op-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        ident = admin.execute(
            "SELECT status, merged_into_id FROM idn.identity WHERE entity_kind='organization' AND entity_id=%s::uuid",
            (b_org,),
        ).fetchone()
        assert ident[0] == "merged" and str(ident[1]) == a_org
        assert admin.execute(
            "SELECT idn.canonical_identity('organization',%s::uuid)", (b_org,)
        ).fetchone()[0] == uuid.UUID(a_org)


def test_finding_audit_p0_admin_grant_can_expand_to_foreign_organization(fresh_db):
    db = fresh_db
    a = db.setup_org(label="grant-a", extra_permissions={
        "importer": ["ingest"], "editor": ["edit", "publish"], "reviewer": ["decide"],
        "reader": ["read"], "service": ["administer"],
    })
    b = db.setup_org(label="grant-b", extra_permissions={
        "importer": ["ingest"], "editor": ["edit", "publish"], "reviewer": ["decide"], "reader": ["read"],
    })
    a_org, b_org = a["org_id"], b["org_id"]
    service_tok = a["roles"]["service"]["token"]

    # Service actor granted administer only on A creates an explicit edit grant on B for a new actor.
    with db.admin() as admin:
        target_actor = db.create_actor(admin, "grant-target-" + secrets.token_hex(3), "editor")
        decision_a = str(admin.execute(
            "INSERT INTO gov.editorial_decision(organization_id, decision_kind, actor_id, rationale) "
            "VALUES (%s::uuid,'accept',%s,'grant decision in A') RETURNING id",
            (a_org, a["roles"]["editor"]["actor_id"]),
        ).fetchone()[0])
        admin.commit()
    with db.connect("service", autocommit=True) as sc:
        grant_id = sc.execute(
            """SELECT gov.create_grant(%s,%s::uuid,%s,'unrestricted','unrestricted','explicit:edit',
                'unrestricted','unrestricted',%s::uuid,NULL::text,'edit',%s::date,NULL,false,true,%s::uuid)""",
            (service_tok, a_org, f"explicit:{b_org}", target_actor, date.today() - timedelta(days=1),
             decision_a),
        ).fetchone()[0]
    with db.admin() as admin:
        row = admin.execute(
            "SELECT organization_scope_kind, organization_scope_value, permission_code FROM gov.permission_grant WHERE id=%s::uuid",
            (grant_id,),
        ).fetchone()
        assert row == ("explicit", b_org, "edit")
    # Target actor with the created grant can actually edit B (session issued for editor login role).
    with db.admin() as admin:
        tok = db.issue_token(admin, "editor", str(target_actor), ["editor"], b_org)
    with db.connect("editor", autocommit=True) as ec:
        res = ec.execute(
            """SELECT core.create_org_unit(%s,%s::uuid,'department','Created across org','X','known','active',
                'unknown',NULL,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, b_org, b["prov"]["observation_id"], b["prov"]["decision_id"],
             "grant-escalation-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert res["entity_id"]

    # Service A can also revoke a grant belonging to B by ID (the function only checks administer on A).
    with db.admin() as admin:
        b_reader_grant = str(admin.execute(
            "SELECT id FROM gov.permission_grant WHERE actor_id=%s::uuid AND permission_code='read' LIMIT 1",
            (b["roles"]["reader"]["actor_id"],),
        ).fetchone()[0])
    with db.connect("service", autocommit=True) as sc:
        sc.execute(
            "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'cross-org revocation by A service')",
            (service_tok, a_org, b_reader_grant),
        )
    with db.admin() as admin:
        assert admin.execute(
            "SELECT status FROM gov.permission_grant WHERE id=%s::uuid", (b_reader_grant,)
        ).fetchone()[0] == "revoked"


def test_finding_audit_p0_receipt_accepts_contradictory_failed_observation_and_foreign_scope(fresh_db):
    db = fresh_db
    a = db.setup_org(label="rec-a")
    b = db.setup_org(label="rec-b")
    ds_a = L.add_full_dataset(db, a, label="rec-a")
    ds_b = L.add_full_dataset(db, b, label="rec-b")
    a_org, b_org = a["org_id"], b["org_id"]

    # A importer records two claims about A program: one matching canonical name, one false.
    with db.connect("importer", autocommit=True) as ic:
        claim_match = ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name',
                'Audit Program',NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, ds_a["program"]["entity_id"],
             a["prov"]["observation_id"]),
        ).fetchone()[0]
        claim_false = ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name',
                'SEMANTICALLY FALSE NAME',NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, ds_a["program"]["entity_id"],
             a["prov"]["observation_id"]),
        ).fetchone()[0]
    # Create a genuine failed observation via importer functions in A.
    bad = db.seed_provenance(a_org, a["roles"], label="rec-bad",
                             extraction_status="failed", epistemic_status="extraction_failed",
                             payload=b'{"broken":true}\n', raw_value="BROKEN")
    with db.connect("importer", autocommit=True) as ic:
        claim_failed_obs = ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name',
                'Audit Program',NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, ds_a["program"]["entity_id"],
             bad["observation_id"]),
        ).fetchone()[0]
        # Claim about B program recorded by A importer using A observation.
        b_claim = ic.execute(
            """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name',
                'Audit Program',NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
            (a["roles"]["importer"]["token"], a_org, ds_b["program"]["entity_id"],
             a["prov"]["observation_id"]),
        ).fetchone()[0]
    # Reviewer A decision kind='reject' still accepted by accept_fact (no decision_kind check).
    with db.connect("reviewer", autocommit=True) as rc:
        reject_dec = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'reject',ARRAY['audit']::text[],
                'Rejected item should not authorize acceptance','{}'::text[],NULL,NULL,%s)""",
            (a["roles"]["reviewer"]["token"], a_org, "rec-reject-" + secrets.token_hex(3)),
        ).fetchone()[0])
    with db.connect("editor", autocommit=True) as ec:
        receipt = ec.execute(
            """SELECT prv.accept_fact(%s,%s::uuid,'program',%s::uuid,%s::uuid,'program.name',
                ARRAY[%s::uuid,%s::uuid,%s::uuid],'organization',%s::uuid,%s::uuid,NULL,
                '2026-01-01'::date,'2027-01-01'::date,false,false,NULL,%s)""",
            (a["roles"]["editor"]["token"], a_org, ds_a["program"]["entity_id"],
             ds_a["program"]["version_id"], claim_match, claim_false, claim_failed_obs,
             a_org, reject_dec, "rec-receipt-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert receipt["value_digest"]
    # A editor accepts a fact about B canonical version with B scope, without permission on B.
    with db.connect("editor", autocommit=True) as ec:
        foreign_receipt = ec.execute(
            """SELECT prv.accept_fact(%s,%s::uuid,'program',%s::uuid,%s::uuid,'program.name',
                ARRAY[%s::uuid],'organization',%s::uuid,%s::uuid,NULL,
                '2026-01-01'::date,'2027-01-01'::date,false,false,NULL,%s)""",
            (a["roles"]["editor"]["token"], a_org, ds_b["program"]["entity_id"],
             ds_b["program"]["version_id"], b_claim, b_org, reject_dec,
             "rec-foreign-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert foreign_receipt["value_digest"]
    with db.admin() as admin:
        # Contradictory and failed-observation claims are both attached to accepted receipt.
        attached = admin.execute(
            "SELECT claim_id FROM prv.accepted_fact_claim WHERE accepted_fact_id=%s::uuid",
            (receipt["id"],),
        ).fetchall()
        attached_ids = {str(x[0]) for x in attached}
        assert str(claim_false) in attached_ids and str(claim_failed_obs) in attached_ids
        # Foreign receipt exists in A organization with B scope despite no B permission.
        row = admin.execute(
            "SELECT organization_id, canonical_target_id, status FROM prv.accepted_fact WHERE id=%s::uuid",
            (foreign_receipt["id"],),
        ).fetchone()
        assert str(row[0]) == a_org
        assert str(row[1]) == ds_b["program"]["entity_id"]
        assert row[2] == "accepted"
    # The same reject decision also authorizes ordinary canonical writes (no decision_kind check).
    with db.connect("editor", autocommit=True) as ec:
        unit = ec.execute(
            """SELECT core.create_org_unit(%s,%s::uuid,'department','Unit created with reject decision',
                'RJ','known','active','unknown',NULL,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a_org, a["prov"]["observation_id"], reject_dec,
             "reject-decision-write-" + secrets.token_hex(3)),
        ).fetchone()[0]
        assert unit["entity_id"]
