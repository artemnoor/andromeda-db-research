"""Independent P0 audit tests for publication security and manifest completeness.

Each test reproduces a confirmed Stage 05.1 defect against PostgreSQL 16.12
through the application roles. Tests assert the observed (defective) behaviour
so that the finding remains reproducible; see findings.csv for classification.
"""
from __future__ import annotations

import json
import secrets
import uuid

import psycopg

import auditlib as L


def test_finding_audit_p01_cross_org_manifest_leaks_data_and_bypasses_scope_checks(fresh_db):
    db = fresh_db
    a = db.setup_org(label="p01-a")
    b = db.setup_org(label="p01-b")
    ds_a = L.add_full_dataset(db, a, label="p01-a")
    ds_b = L.add_full_dataset(db, b, label="p01-b")

    # B data that is not covered by program/implementation/joint ownership lookup.
    # Add B's standard and an extra B designation/relation to cover more families.
    with db.connect("editor", autocommit=True) as bc:
        std = bc.execute(
            """SELECT prg.create_education_standard(%s,%s::uuid,'STD-B-1','v1','Foreign B standard',
                'bachelor',%s::uuid,'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], b["prov"]["edition_id"],
             b["prov"]["observation_id"], b["prov"]["decision_id"],
             "p01-b-standard-" + secrets.token_hex(3)),
        ).fetchone()[0]

    # A editor (edit/publish on A only) creates an A release and adds B components.
    a_editor = a["roles"]["editor"]["token"]
    a_reviewer = a["roles"]["reviewer"]["token"]
    a_reader = a["roles"]["reader"]["token"]
    refs = list(ds_a["components"]) + [
        ("organization", b["org_version_id"]),
        ("org_unit", ds_b["unit"]["version_id"]),
        ("campus", ds_b["campus"]["version_id"]),
        ("direction", ds_b["direction"]["version_id"]),
        ("education_standard", str(std["version_id"])),
        ("taxonomy_version", ds_b["taxonomy"]["version_id"]),
        ("taxonomy_category", ds_b["taxonomy"]["category_id"]),
        ("designation", ds_b["designation_id"]),
        ("org_relation", ds_b["org_relation_id"]),
    ]
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        release_id = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','p01-leak',NULL,NULL,NULL)",
            (a_editor, a["org_id"]),
        ).fetchone()[0])
        for kind, ref in refs:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (a_editor, release_id, kind, ref))
        dec = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY['p01-leak']::text[],
                'A reviewer validates release containing B components','{}'::text[],NULL,NULL,'p01-dec')""",
            (a_reviewer, a["org_id"]),
        ).fetchone()[0])
        # Validation by A reviewer without any decision/permission on B.
        val = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
            (a_reviewer, release_id, dec),
        ).fetchone()[0]
        assert val["status"] == "passed", val
        # Activation by A editor without publish on B.
        act = ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'cross-org activation',NULL)",
            (a_editor, release_id),
        ).fetchone()[0]
        assert act["release_id"] == release_id

    # The internal scope estimator sees only A.
    with db.admin() as admin:
        required = admin.execute(
            "SELECT pub.release_required_orgs(%s::uuid)", (release_id,)
        ).fetchone()[0]
        assert [str(x) for x in required] == [a["org_id"]], required
        # Confirm B canonical rows exist and belong to B.
        b_org_name = admin.execute(
            "SELECT official_name FROM core.organization_version WHERE version_id=%s::uuid",
            (b["org_version_id"],),
        ).fetchone()[0]
        b_unit_name = admin.execute(
            "SELECT name FROM core.org_unit_version WHERE version_id=%s::uuid",
            (ds_b["unit"]["version_id"],),
        ).fetchone()[0]
        b_campus_name = admin.execute(
            "SELECT name FROM core.campus_version WHERE version_id=%s::uuid",
            (ds_b["campus"]["version_id"],),
        ).fetchone()[0]
        b_direction_code = admin.execute(
            "SELECT official_code FROM prg.direction_version WHERE version_id=%s::uuid",
            (ds_b["direction"]["version_id"],),
        ).fetchone()[0]
        b_standard_code = admin.execute(
            "SELECT standard_code FROM prg.education_standard_version WHERE version_id=%s::uuid",
            (std["version_id"],),
        ).fetchone()[0]

    # Reader with read only on A receives B's canonical data through every read route.
    with db.connect("reader", autocommit=True) as r:
        payload = r.execute("SELECT pub.read_release(%s,%s::uuid)", (a_reader, release_id)).fetchone()[0]
        active = r.execute(
            "SELECT pub.read_active_release(%s,%s::uuid,'academic')",
            (a_reader, a["org_id"]),
        ).fetchone()[0]
        hist = r.execute(
            "SELECT pub.read_release_at(%s,%s::uuid,'academic',clock_timestamp())",
            (a_reader, a["org_id"]),
        ).fetchone()[0]
        ver = r.execute("SELECT pub.verify_release(%s,%s::uuid)", (a_reader, release_id)).fetchone()[0]
        assert ver["valid"] is True and ver["entries_checked"] == len(refs)

        entries = payload["entries"]
        def has_value(kind, field, expected):
            return any(
                e["component_kind"] == kind and e["canonical"]["fields"].get(field) == expected
                for e in entries
            )
        assert has_value("organization", "official_name", b_org_name)
        assert has_value("org_unit", "name", b_unit_name)
        assert has_value("campus", "name", b_campus_name)
        assert has_value("direction", "official_code", b_direction_code)
        assert has_value("education_standard", "standard_code", b_standard_code)
        # read_active_release and read_release_at return the same full foreign payload.
        assert active["id"] == release_id and len(active["entries"]) == len(refs)
        assert hist["id"] == release_id and len(hist["entries"]) == len(refs)
        # emit_gate with A-only permission succeeds for the same reader.
        epoch = r.execute("SELECT gov.current_epoch(%s::uuid)", (a["org_id"],)).fetchone()[0]
        gate = r.execute(
            """SELECT gov.emit_gate(%s,%s,'read',%s::uuid,'publication','release',%s,'p01-leak','published')""",
            (a_reader, epoch, a["org_id"], release_id),
        ).fetchone()[0]
        assert gate is True


def test_finding_audit_p01_foreign_program_and_implementation_families_validate_but_activate_requires_owner(fresh_db):
    db = fresh_db
    a = db.setup_org(label="p01f-a")
    b = db.setup_org(label="p01f-b")
    ds_a = L.add_full_dataset(db, a, label="p01f-a")
    ds_b = L.add_full_dataset(db, b, label="p01f-b")
    # Build a classifier entry and an education standard owned by B.
    with db.connect("editor", autocommit=True) as bc:
        std_b = bc.execute(
            """SELECT prg.create_education_standard(%s,%s::uuid,'STD-B-CLASS','v1','B classifier standard',
                'bachelor',%s::uuid,'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], b["prov"]["edition_id"],
             b["prov"]["observation_id"], b["prov"]["decision_id"],
             "p01f-b-std-" + secrets.token_hex(3)),
        ).fetchone()[0]
        cls_b = bc.execute(
            """SELECT prg.create_classifier_entry(%s,%s::uuid,'b-classifier','v1','B-01','B classifier',
                'bachelor',%s::uuid,%s::uuid,%s::uuid,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], str(std_b["entity_id"]),
             b["prov"]["observation_id"], b["prov"]["decision_id"],
             "p01f-b-cls-" + secrets.token_hex(3)),
        ).fetchone()[0]

    # Every foreign component family accepted by add_release_entry (no owner check on target object).
    foreign_entries = [
        ("organization", b["org_version_id"]),
        ("org_unit", ds_b["unit"]["version_id"]),
        ("campus", ds_b["campus"]["version_id"]),
        ("direction", ds_b["direction"]["version_id"]),
        ("education_standard", str(std_b["version_id"])),
        ("classifier_entry", str(cls_b)),
        ("program", ds_b["program"]["version_id"]),
        ("program_owner", ds_b["program"]["owner_id"]),
        ("program_unit", ds_b["program_unit_id"]),
        ("profile", ds_b["profile"]["version_id"]),
        ("implementation", ds_b["implementation"]["version_id"]),
        ("implementation_unit", ds_b["implementation_unit_id"]),
        ("implementation_campus", ds_b["implementation_campus_id"]),
        ("designation", ds_b["designation_id"]),
        ("org_relation", ds_b["org_relation_id"]),
        ("taxonomy_version", ds_b["taxonomy"]["version_id"]),
        ("taxonomy_category", ds_b["taxonomy"]["category_id"]),
    ]
    a_editor = a["roles"]["editor"]["token"]
    with db.connect("editor", autocommit=True) as ec:
        draft = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','p01f-add-all',NULL,NULL,NULL)",
            (a_editor, a["org_id"]),
        ).fetchone()[0])
        for kind, ref in foreign_entries:
            entry_id = ec.execute(
                "SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                (a_editor, draft, kind, ref),
            ).fetchone()[0]
            assert entry_id is not None, (kind, ref)

    # Full A + full B manifest validates with only A reviewer permission. Activation is
    # blocked only because B/C appear as program owners/participants, not because of scope validation.
    b2 = db.setup_org(label="p01f-b2")
    with db.connect("editor", autocommit=True) as bc:
        joint = bc.execute(
            """SELECT prg.create_joint_program(
                p_token=>%s, p_organization_id=>%s::uuid, p_direction_id=>%s::uuid,
                p_name=>'Foreign joint program', p_partner_organization_ids=>ARRAY[%s::uuid],
                p_agreement_title=>'B joint agreement (synthetic)', p_document_edition_id=>%s::uuid,
                p_observation_id=>%s::uuid, p_decision_id=>%s::uuid, p_idempotency_key=>%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], ds_b["direction"]["entity_id"],
             b2["org_id"], b["prov"]["edition_id"], b["prov"]["observation_id"],
             b["prov"]["decision_id"], "p01f-joint-" + secrets.token_hex(3)),
        ).fetchone()[0]
    with db.admin() as admin:
        owner_rows = admin.execute(
            "SELECT id FROM prg.program_owner WHERE program_id=%s::uuid ORDER BY id",
            (joint["entity_id"],),
        ).fetchall()
    b_extra = [
        ("organization", b2["org_version_id"]),
        ("program", str(joint["version_id"])),
        ("joint_agreement", str(joint["agreement_version_id"])),
    ] + [("program_owner", str(r[0])) for r in owner_rows]
    # Include B/C org entries so references close.
    refs = list(ds_a["components"]) + foreign_entries + b_extra
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        # Manifest containing joint_agreement fails reference comparison due duplicate lead-org ref.
        rel_joint = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','p01f-joint-all',NULL,NULL,NULL)",
            (a_editor, a["org_id"]),
        ).fetchone()[0])
        for kind, ref in refs:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (a_editor, rel_joint, kind, ref))
        dec_joint = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY['p01f-joint-all']::text[],
                'Validate full foreign manifest with joint agreement','{}'::text[],NULL,NULL,'p01f-dec-j')""",
            (a["roles"]["reviewer"]["token"], a["org_id"]),
        ).fetchone()[0])
        val_joint = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
            (a["roles"]["reviewer"]["token"], rel_joint, dec_joint),
        ).fetchone()[0]
        assert val_joint["status"] == "failed", val_joint
        assert any(e.startswith("manifest_reference_mismatch:joint_agreement:") for e in val_joint["errors"]), val_joint

        # Without the joint agreement entry, full A + full B manifest validates with only A reviewer permission.
        refs_no_joint = [r for r in refs if r[0] != "joint_agreement" and r != ("program", str(joint["version_id"]))]
        refs_no_joint = [r for r in refs_no_joint if not (r[0] == "program" and r[1] == str(joint["version_id"]))]
        # also drop owners belonging to the joint program (they reference it)
        owner_ids = {str(x[0]) for x in owner_rows}
        refs_no_joint = [r for r in refs_no_joint if not (r[0] == "program_owner" and r[1] in owner_ids)]
        rel = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','p01f-all',NULL,NULL,NULL)",
            (a_editor, a["org_id"]),
        ).fetchone()[0])
        for kind, ref in refs_no_joint:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (a_editor, rel, kind, ref))
        dec = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY['p01f-all']::text[],
                'Validate full foreign manifest','{}'::text[],NULL,NULL,'p01f-dec')""",
            (a["roles"]["reviewer"]["token"], a["org_id"]),
        ).fetchone()[0])
        val = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
            (a["roles"]["reviewer"]["token"], rel, dec),
        ).fetchone()[0]
        assert val["status"] == "passed", val
        # Activation with A-only publish permission is denied because B program owners were collected.
        err = L.error_of(lambda: ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'foreign activation',NULL)",
            (a_editor, rel),
        ))
        assert err is not None and "permission_denied" in err.diag.message_primary
        ec.rollback()


def test_finding_audit_p02_read_joint_implementation_omits_agreement_party_scope(fresh_db):
    db = fresh_db
    a = db.setup_org(label="p02j-a")
    b = db.setup_org(label="p02j-b")
    c = db.setup_org(label="p02j-c")
    ds_a = L.add_full_dataset(db, a, label="p02j-a")
    with db.connect("editor", autocommit=True) as ec:
        joint = ec.execute(
            """SELECT prg.create_joint_program(p_token=>%s,p_organization_id=>%s::uuid,
                p_direction_id=>%s::uuid,p_name=>'Joint A-B program',
                p_partner_organization_ids=>ARRAY[%s::uuid],p_agreement_title=>'A-B agreement',
                p_document_edition_id=>%s::uuid,p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,
                p_idempotency_key=>%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], ds_a["direction"]["entity_id"],
             b["org_id"], a["prov"]["edition_id"], a["prov"]["observation_id"],
             a["prov"]["decision_id"], "p02j-joint-" + secrets.token_hex(3)),
        ).fetchone()[0]
        prof = ec.execute(
            """SELECT prg.create_profile(%s,%s::uuid,%s::uuid,'Joint profile','J-1','known','profile',
                'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], joint["entity_id"],
             a["prov"]["observation_id"], a["prov"]["decision_id"],
             "p02j-prof-" + secrets.token_hex(3)),
        ).fetchone()[0]
        impl = ec.execute(
            """SELECT prg.create_implementation(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'unknown',NULL,'unknown',%s::uuid,
                'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], joint["entity_id"], prof["entity_id"],
             joint["agreement_id"], a["prov"]["observation_id"], a["prov"]["decision_id"],
             "p02j-impl-" + secrets.token_hex(3)),
        ).fetchone()[0]
        # A editor unilaterally adds C to the joint agreement after implementation creation;
        # implementation_participant C is NOT auto-copied, and C gave no consent.
        ec.execute(
            """SELECT core.add_joint_agreement_participant(%s,%s::uuid,%s::uuid,%s::uuid,'participant','audit',
                NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], joint["agreement_id"], c["org_id"],
             a["prov"]["observation_id"], a["prov"]["decision_id"],
             "p02j-part-c-" + secrets.token_hex(3)),
        )
    with db.admin() as admin:
        # C is a real joint-agreement participant.
        parts = admin.execute(
            "SELECT participant_organization_id FROM core.joint_agreement_participant WHERE agreement_id=%s::uuid",
            (joint["agreement_id"],),
        ).fetchall()
        assert {str(x[0]) for x in parts} == {a["org_id"], b["org_id"], c["org_id"]}
        # Grant joint-reader read only on A and B.
        reader_actor = db.create_actor(admin, "p02j-reader-" + secrets.token_hex(3), "user")
        for org in (a, b):
            db.insert_grant(admin, organization_id=org["org_id"], actor_id=reader_actor, permission="read")
        admin.commit()
        tok = db.issue_token(admin, "reader", reader_actor, ["reader"], a["org_id"])
        admin.commit()
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute(
            "SELECT prg.read_joint_implementation(%s,%s::uuid)", (tok, impl["entity_id"])
        ).fetchone()[0]
        assert set(payload["organizations"]) == {a["org_id"], b["org_id"]}
        assert c["org_id"] not in payload["organizations"]
        # Confirm reader has no permission on C, yet the agreement party C is omitted from checks.
        allowed_c = rc.execute(
            "SELECT gov.access_allowed(%s,'read',%s::uuid,'academic','implementation',%s,'not_applicable','canonical')",
            (tok, c["org_id"], impl["entity_id"]),
        ).fetchone()[0]
        assert allowed_c is False
        assert any(v["joint_agreement_id"] == str(joint["agreement_id"]) for v in payload["versions"])


def test_finding_audit_p03_manifest_completeness_and_version_consistency_gaps(fresh_db):
    db = fresh_db
    org = db.setup_org(label="p03")
    ds = L.add_full_dataset(db, org, label="p03", with_extra_program=True, with_second_unit=True)
    base_components = list(ds["components"])
    p2 = ds["program2"]
    u2 = ds["unit2"]

    # Baseline complete release passes and activates.
    baseline = L.publish_release(db, org, base_components, key="p03-complete", activate=True)
    assert baseline["validation"]["status"] == "passed", baseline["validation"]

    # (a) Missing one of two programs (and its dependent rows) still validates/activates.
    omit_p2 = [c for c in base_components if c not in set(ds["components2"])]
    res_a = L.publish_release(db, org, omit_p2, key="p03-missing-program", activate=True)
    assert res_a["validation"]["status"] == "passed", res_a["validation"]

    # (b) Missing one of two org_units and its relation still validates.
    omit_u2 = [c for c in base_components if c not in set(ds["components_unit2"])]
    res_b = L.publish_release(db, org, omit_u2, key="p03-missing-unit", activate=False)
    assert res_b["validation"]["status"] == "passed", res_b["validation"]

    # (c) Program P2 included without one of its related profiles (another profile of P2 and
    # P1's profile exist; policy only requires one 'profile' entry globally).
    with db.connect("editor", autocommit=True) as ec:
        extra_profile = ec.execute(
            """SELECT prg.create_profile(%s,%s::uuid,%s::uuid,'Audit Profile P2 extra','P-02X','known',
                'profile','active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (org["roles"]["editor"]["token"], org["org_id"], p2["program_entity_id"],
             org["prov"]["observation_id"], org["prov"]["decision_id"],
             "p03-extra-profile-" + secrets.token_hex(3)),
        ).fetchone()[0]
    res_c = L.publish_release(db, org, base_components, key="p03-missing-related-profile", activate=False)
    assert res_c["validation"]["status"] == "passed", res_c["validation"]
    # The omitted profile really exists as canonical P2 child.
    with db.admin() as admin:
        assert admin.execute(
            "SELECT count(*) FROM prg.profile WHERE id=%s::uuid", (extra_profile["entity_id"],)
        ).fetchone()[0] == 1

    # (d) One of two implementations omitted (implementation kind satisfied by the other).
    omit_impl2 = [c for c in base_components if c not in {
        ("implementation", p2["implementation_version_id"]),
        ("implementation_unit", p2["implementation_unit_id"]),
        ("implementation_campus", p2["implementation_campus_id"]),
    }]
    res_d = L.publish_release(db, org, omit_impl2, key="p03-missing-impl", activate=False)
    assert res_d["validation"]["status"] == "passed", res_d["validation"]

    # (e) Necessary relationship removed: P2 program_owner entry omitted while P1 owner remains.
    no_p2_owner = [c for c in base_components if c != ("program_owner", p2["program_owner_id"])]
    res_e = L.publish_release(db, org, no_p2_owner, key="p03-missing-owner-relation", activate=False)
    assert res_e["validation"]["status"] == "passed", res_e["validation"]

    # (f) Two incompatible versions of one entity included and both accepted (unreferenced P2).
    with db.connect("editor", autocommit=True) as ec:
        p2_v2 = ec.execute(
            """SELECT prg.add_program_version(%s,%s::uuid,%s::uuid,'Audit Program Two INCOMPATIBLE v2',
                'main','active',NULL,'conflicting version',%s::uuid,NULL,NULL,false,false,
                %s::uuid,%s::uuid,%s)""",
            (org["roles"]["editor"]["token"], org["org_id"], p2["program_entity_id"],
             p2["program_version_id"], org["prov"]["observation_id"], org["prov"]["decision_id"],
             "p03-p2-v2-" + secrets.token_hex(3)),
        ).fetchone()[0]
    # Include both P2 versions while all children reference P1 only.
    two_versions = [c for c in base_components if c not in set(ds["components2"])]
    two_versions += [
        ("program", p2["program_version_id"]),
        ("program", str(p2_v2["version_id"])),
    ]
    res_f = L.publish_release(db, org, two_versions, key="p03-two-versions", activate=False)
    assert res_f["validation"]["status"] == "passed", res_f["validation"]

    # (g)/(h) Old/superseded dependent version in manifest: supersede P1 profile, keep old version.
    with db.connect("editor", autocommit=True) as ec:
        prof_v2 = ec.execute(
            """SELECT prg.add_profile_version(%s,%s::uuid,%s::uuid,'Audit Profile v2','P-01B','known',
                'profile','closed',%s::uuid,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (org["roles"]["editor"]["token"], org["org_id"], ds["profile"]["entity_id"],
             ds["profile"]["version_id"], org["prov"]["observation_id"], org["prov"]["decision_id"],
             "p03-prof-v2-" + secrets.token_hex(3)),
        ).fetchone()[0]
        # implementation version now references profile entity; manifest keeps old profile version.
        impl_v2 = ec.execute(
            """SELECT prg.add_implementation_version(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'known',NULL,'unknown',NULL,'closed',
                %s::uuid,NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (org["roles"]["editor"]["token"], org["org_id"], ds["implementation"]["entity_id"],
             ds["profile"]["entity_id"], ds["implementation"]["version_id"],
             org["prov"]["observation_id"], org["prov"]["decision_id"],
             "p03-impl-v2-" + secrets.token_hex(3)),
        ).fetchone()[0]
    old_dep = [c for c in base_components
               if c not in {("profile", ds["profile"]["version_id"]),
                            ("implementation", ds["implementation"]["version_id"])}]
    old_dep += [("profile", ds["profile"]["version_id"]),
                ("implementation", str(impl_v2["version_id"]))]
    res_g = L.publish_release(db, org, old_dep, key="p03-old-dependency", activate=False)
    assert res_g["validation"]["status"] == "passed", res_g["validation"]

    # (i) Temporal incompatibility: direction version with valid_to in the past (and superseded)
    # paired with active 2026 implementation/program. Also mixed organizational scope is already
    # covered by P0.1. Here we prove no temporal consistency check is applied.
    with db.connect("editor", autocommit=True) as ec:
        dir_old = ec.execute(
            """SELECT prg.add_direction_version(%s,%s::uuid,%s::uuid,'bachelor','02.03.01',
                'Audit Direction 2020-2021',NULL::uuid,NULL,'closed',%s::uuid,
                '2020-01-01'::date,'2021-01-01'::date,false,false,
                %s::uuid,%s::uuid,%s)""",
            (org["roles"]["editor"]["token"], org["org_id"], ds["direction"]["entity_id"],
             ds["direction"]["version_id"], org["prov"]["observation_id"], org["prov"]["decision_id"],
             "p03-dir-old-" + secrets.token_hex(3)),
        ).fetchone()[0]
    temporal = [c for c in base_components if c != ("direction", ds["direction"]["version_id"])]
    temporal.append(("direction", str(dir_old["version_id"])))
    res_i = L.publish_release(db, org, temporal, key="p03-temporal-mix", activate=False)
    assert res_i["validation"]["status"] == "passed", res_i["validation"]

    # Confirm reader sees a partial release with no coverage/partial marker.
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute(
            "SELECT pub.read_active_release(%s,%s::uuid,'academic')",
            (org["roles"]["reader"]["token"], org["org_id"]),
        ).fetchone()[0]
        assert payload["id"] == res_a["release_id"]
        assert len(payload["entries"]) == len(omit_p2)
        assert "coverage" not in payload and "scope_declared" not in payload
