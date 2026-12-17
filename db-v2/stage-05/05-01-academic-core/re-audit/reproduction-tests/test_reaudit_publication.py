"""Independent re-audit tests: publication security, completeness and joint scope.

Covers original findings F-01, F-02, F-03, F-04, F-18 plus confirmed residual
defects (bounded criteria mismatch, partner full snapshot dependency closure,
cross-org coverage declaration).  Synthetic fixtures only; all receipts are
created through public SQL APIs in reaudit_helpers.
"""
from __future__ import annotations

import secrets
import uuid

import psycopg
from psycopg.types.json import Jsonb

import reauditlib as L
import reaudit_helpers as H


def _err(fn):
    exc = H.error_of(fn)
    assert exc is not None, "expected database error"
    return exc


def _txt(exc):
    return ((exc.diag.message_primary or "") + " " + (exc.diag.message_detail or ""))


def test_f01_foreign_components_rejected_and_positive_release(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f01-a")
    b = H.make_org(db, "f01-b")
    dsa = H.add_full_dataset(db, a, label="f01-a")
    dsb = H.add_full_dataset(db, b, label="f01-b")
    # B classifier + standard family
    with db.connect("editor", autocommit=True) as bc:
        std_b = bc.execute(
            """SELECT prg.create_education_standard(%s,%s::uuid,'STD-B-F01','v1','B standard',
                'bachelor',%s::uuid,'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], b["prov"]["edition_id"],
             b["prov"]["observation_id"], b["prov"]["decision_id"],
             "f01-std-" + secrets.token_hex(3)),
        ).fetchone()[0]
        cls_b = bc.execute(
            """SELECT prg.create_classifier_entry(%s,%s::uuid,'b-cls','v1','B-01','B classifier',
                'bachelor',%s::uuid,%s::uuid,%s::uuid,%s)""",
            (b["roles"]["editor"]["token"], b["org_id"], str(std_b["entity_id"]),
             b["prov"]["observation_id"], b["prov"]["decision_id"],
             "f01-cls-" + secrets.token_hex(3)),
        ).fetchone()[0]
    foreign = [
        ("organization", b["org_version_id"]),
        ("campus", dsb["campus"]["version_id"]),
        ("org_unit", dsb["unit"]["version_id"]),
        ("direction", dsb["direction"]["version_id"]),
        ("education_standard", str(std_b["version_id"])),
        ("classifier_entry", str(cls_b)),
        ("program", dsb["program"]["version_id"]),
        ("program_owner", dsb["program"]["owner_id"]),
        ("program_unit", dsb["program_unit_id"]),
        ("profile", dsb["profile"]["version_id"]),
        ("implementation", dsb["implementation"]["version_id"]),
        ("implementation_unit", dsb["implementation_unit_id"]),
        ("implementation_campus", dsb["implementation_campus_id"]),
        ("designation", dsb["designation_id"]),
        ("org_relation", dsb["org_relation_id"]),
        ("taxonomy_version", dsb["taxonomy"]["version_id"]),
        ("taxonomy_category", dsb["taxonomy"]["category_id"]),
    ]
    with db.connect("editor", autocommit=True) as ec:
        rid = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','f01-draft',NULL,NULL,NULL)",
            (a["roles"]["editor"]["token"], a["org_id"]),
        ).fetchone()[0])
        for kind, ref in foreign:
            exc = _err(lambda k=kind, r=ref: ec.execute(
                "SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                (a["roles"]["editor"]["token"], rid, k, r),
            ))
            assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), (kind, _txt(exc))
        with db.admin() as admin:
            assert admin.execute(
                "SELECT count(*) FROM pub.release_manifest_entry WHERE release_id=%s::uuid", (rid,)
            ).fetchone()[0] == 0
    # Positive complete release of A still works.
    pos = H.publish_release(db, a, dsa["components"], key="f01-positive", activate=True)
    assert pos["validation"]["status"] == "passed", pos["validation"]
    assert pos["activation"]["release_id"] == pos["release_id"]
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute(
            "SELECT pub.read_release(%s,%s::uuid)", (a["roles"]["reader"]["token"], pos["release_id"])
        ).fetchone()[0]
    assert payload["coverage"]["kind"] == "full" and payload["coverage"]["declared"] is True
    assert len(payload["entries"]) == len(dsa["components"])


def test_f02_required_orgs_all_routes_and_cross_org_coverage_gap(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f02-a")
    b = H.make_org(db, "f02-b")
    dsa = H.add_full_dataset(db, a, label="f02-a")
    dsb = H.add_full_dataset(db, b, label="f02-b")
    # Separate joint actors with authority on both A and B; A-only roles stay untouched.
    with db.admin() as admin:
        joint_editor = db.create_actor(admin, "f02-joint-editor-" + secrets.token_hex(3), "editor")
        joint_reviewer = db.create_actor(admin, "f02-joint-reviewer-" + secrets.token_hex(3), "editor")
        admin.commit()
    for org_id in (a["org_id"], b["org_id"]):
        H.grant_all(db, org_id, joint_editor, "edit")
        H.grant_all(db, org_id, joint_editor, "publish")
        H.grant_all(db, org_id, joint_reviewer, "decide")
    joint_editor_tok = db.issue_token_for("editor", joint_editor, ["editor"], a["org_id"])
    joint_reviewer_tok = db.issue_token_for("reviewer", joint_reviewer, ["reviewer"], a["org_id"])
    mixed = list(dsa["components"]) + list(dsb["components"])
    bounded_criteria = {
        "criteria": "explicit audited A+B bounded slice for route authorization",
        "scope_org_ids": [a["org_id"], b["org_id"]],
    }
    res = H.publish_release(
        db, a, mixed, key="f02-mixed", activate=True,
        bounded_criteria=bounded_criteria,
        editor_token=joint_editor_tok, editor_org_id=a["org_id"],
        reviewer_token=joint_reviewer_tok, decision_org_id=a["org_id"],
    )
    assert res["validation"]["status"] == "passed", res["validation"]
    assert res["validation"]["coverage_kind"] == "bounded"
    rid = res["release_id"]
    # A-only reviewer cannot validate a mixed-scope draft either.
    with db.connect("editor", autocommit=True) as ec:
        rid_draft = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','f02-mixed-draft',NULL,NULL,NULL)",
            (joint_editor_tok, a["org_id"]),
        ).fetchone()[0])
        for k, r in mixed:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (joint_editor_tok, rid_draft, k, r))
    a_only_dec = H.create_decision(db, a, "publish", "f02-a-only-review")
    with db.connect("reviewer", autocommit=True) as rc:
        exc = _err(lambda: rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
            (a["roles"]["reviewer"]["token"], rid_draft, a_only_dec),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
    with db.admin() as admin:
        required = admin.execute(
            "SELECT pub.release_required_orgs(%s::uuid)", (rid,)
        ).fetchone()[0]
    assert {str(x) for x in required} == {a["org_id"], b["org_id"]}
    # A-only reader cannot use any read route; emit_gate also denies.
    with db.connect("reader", autocommit=True) as rc:
        for sql, params in [
            ("SELECT pub.read_release(%s,%s::uuid)", (a["roles"]["reader"]["token"], rid)),
            ("SELECT pub.verify_release(%s,%s::uuid)", (a["roles"]["reader"]["token"], rid)),
            ("SELECT pub.read_active_release(%s,%s::uuid,'academic')",
             (a["roles"]["reader"]["token"], a["org_id"])),
            ("SELECT pub.read_release_at(%s,%s::uuid,'academic',clock_timestamp())",
             (a["roles"]["reader"]["token"], a["org_id"])),
        ]:
            exc = _err(lambda sql=sql, params=params: rc.execute(sql, params))
            assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), (sql, _txt(exc))
        epoch = rc.execute("SELECT gov.current_epoch(%s::uuid)", (a["org_id"],)).fetchone()[0]
        exc = _err(lambda: rc.execute(
            """SELECT gov.emit_gate(%s,%s,'read',%s::uuid,'publication','release',%s,'f02-mixed','published')""",
            (a["roles"]["reader"]["token"], epoch, a["org_id"], rid),
        ))
        assert any(t in _txt(exc) for t in ("emit_denied_access", "emit_denied_revoked")), _txt(exc)
    # A-only editor cannot activate or retract.
    with db.connect("editor", autocommit=True) as ec:
        exc = _err(lambda: ec.execute(
            "SELECT pub.activate_release(%s,%s::uuid,'A-only activation',NULL)",
            (a["roles"]["editor"]["token"], rid),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
    retract_dec = H.create_decision(db, a, "retract", "f02-retract")
    with db.connect("editor", autocommit=True) as ec:
        exc = _err(lambda: ec.execute(
            "SELECT pub.retract_release(%s,%s::uuid,'A-only retract',%s::uuid,NULL)",
            (a["roles"]["editor"]["token"], rid, retract_dec),
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
    # Reader with read on both A and B succeeds on all routes.
    with db.admin() as admin:
        actor = db.create_actor(admin, "f02-reader-ab-" + secrets.token_hex(3), "user")
        admin.commit()
    H.grant_all(db, a["org_id"], actor, "read")
    H.grant_all(db, b["org_id"], actor, "read")
    tok_ab = db.issue_token_for("reader", actor, ["reader"], a["org_id"])
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute("SELECT pub.read_release(%s,%s::uuid)", (tok_ab, rid)).fetchone()[0]
        assert payload["coverage"]["kind"] == "bounded"
        assert {str(e["canonical"]["organization_id"]) for e in payload["entries"]} >= {a["org_id"], b["org_id"]}
        active = rc.execute(
            "SELECT pub.read_active_release(%s,%s::uuid,'academic')", (tok_ab, a["org_id"])
        ).fetchone()[0]
        assert active["id"] == rid
        ver = rc.execute("SELECT pub.verify_release(%s,%s::uuid)", (tok_ab, rid)).fetchone()[0]
        assert ver["valid"] is True and ver["entries_checked"] == len(mixed), ver
        epoch = rc.execute("SELECT gov.current_epoch(%s::uuid)", (a["org_id"],)).fetchone()[0]
        gate = rc.execute(
            """SELECT gov.emit_gate(%s,%s,'read',%s::uuid,'publication','release',%s,'f02-mixed','published')""",
            (tok_ab, epoch, a["org_id"], rid),
        ).fetchone()[0]
        assert gate is True
    # Residual defect NEW-02: A-only editor can change coverage of a mixed A+B draft.
    with db.connect("editor", autocommit=True) as ec:
        rid2 = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','f02-coverage-gap',NULL,NULL,NULL)",
            (a["roles"]["editor"]["token"], a["org_id"]),
        ).fetchone()[0])
        for k, r in dsa["components"]:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (a["roles"]["editor"]["token"], rid2, k, r))
    # Insert B entries as trusted admin to simulate a draft created by authorized parties.
    with db.admin() as admin:
        for k, r in dsb["components"]:
            digest = admin.execute(
                "SELECT prv.json_digest(pub.manifest_content(%s,%s::uuid))", (k, r)
            ).fetchone()[0]
            eid = admin.execute(
                """INSERT INTO pub.release_manifest_entry
                   (release_id, component_kind, row_version_ref, scope_org_id, content_digest)
                   VALUES (%s::uuid,%s,%s::uuid,%s::uuid,%s) RETURNING id""",
                (rid2, k, r, b["org_id"], digest),
            ).fetchone()[0]
            admin.execute(
                """INSERT INTO pub.release_manifest_reference(entry_id, referenced_kind, referenced_ref)
                   SELECT %s::uuid, ref_kind, ref_id FROM pub.entry_references(%s,%s::uuid)
                   ON CONFLICT DO NOTHING""",
                (eid, k, r),
            )
        admin.commit()
    with db.connect("editor", autocommit=True) as ec:
        # A-only editor token has no edit/publish on B.
        declared = ec.execute(
            "SELECT pub.set_release_coverage(%s,%s::uuid,'bounded',%s::jsonb)",
            (a["roles"]["editor"]["token"], rid2,
             Jsonb({"criteria": "declared by A without B authority",
                    "scope_org_ids": [a["org_id"], b["org_id"]]})),
        ).fetchone()[0]
    assert declared["coverage_kind"] == "bounded"


def test_f03_full_completeness_bounded_and_historical_preservation(fresh_db):
    db = fresh_db
    org = H.make_org(db, "f03")
    ds = H.add_full_dataset(db, org, label="f03", with_extra_program=True, with_second_unit=True)
    base = list(ds["components"])
    p2, u2 = ds["program2"], ds["unit2"]
    full = H.publish_release(db, org, base, key="f03-full", activate=True)
    assert full["validation"]["status"] == "passed", full["validation"]
    assert full["validation"]["coverage_kind"] == "full"
    # Missing mandatory components for full coverage must fail.
    missing_cases = {
        "program": [c for c in base if c not in set(ds["components2"])],
        "unit": [c for c in base if c not in set(ds["components_unit2"])],
        "profile": [c for c in base if c != ("profile", p2["profile_version_id"])],
        "implementation": [c for c in base if c not in {
            ("implementation", p2["implementation_version_id"]),
            ("implementation_unit", p2["implementation_unit_id"]),
            ("implementation_campus", p2["implementation_campus_id"]),
        }],
        "owner": [c for c in base if c != ("program_owner", p2["program_owner_id"])],
        "campus": [c for c in base if c[0] != "campus"],
    }
    for label, refs in missing_cases.items():
        res = H.publish_release(db, org, refs, key=f"f03-missing-{label}", activate=False)
        assert res["validation"]["status"] == "failed", (label, res["validation"])
        assert any(e.startswith("full_coverage_missing:") for e in res["validation"]["errors"]), (
            label, res["validation"]["errors"][:5]
        )
    # Bounded slice with explicit criteria/scope is accepted and clearly bounded.
    slice_refs = [c for c in base if c not in set(ds["components2"])]
    bounded = H.publish_release(
        db, org, slice_refs, key="f03-bounded", activate=True,
        bounded_criteria={"criteria": "audited single-program slice (Program One only)",
                          "scope_org_ids": [org["org_id"]]},
    )
    assert bounded["validation"]["status"] == "passed", bounded["validation"]
    assert bounded["validation"]["coverage_kind"] == "bounded"
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute(
            "SELECT pub.read_release(%s,%s::uuid)", (org["roles"]["reader"]["token"], bounded["release_id"])
        ).fetchone()[0]
    assert payload["coverage"]["kind"] == "bounded" and payload["coverage"]["declared"] is True
    # Residual defect NEW-01: arbitrary criteria are not checked against actual content.
    lie = H.publish_release(
        db, org, slice_refs, key="f03-bounded-lie", activate=False,
        bounded_criteria={"criteria": "ONLY Audit Program Two; explicitly excludes Program One",
                          "scope_org_ids": [org["org_id"]]},
    )
    assert lie["validation"]["status"] == "passed", lie["validation"]
    assert any(k == "program" and r == ds["program"]["version_id"] for k, r in slice_refs)
    assert not any(k == "program" and r == p2["program_version_id"] for k, r in slice_refs)
    # Duplicate version of one entity is rejected at add time.
    p2_v2 = None
    with db.connect("editor", autocommit=True) as ec:
        rid = str(ec.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','f03-dup',NULL,NULL,NULL)",
            (org["roles"]["editor"]["token"], org["org_id"]),
        ).fetchone()[0])
        for k, r in base:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (org["roles"]["editor"]["token"], rid, k, r))
        p2_v2 = str(ec.execute(
            """SELECT (prg.add_program_version(p_token=>%s,p_organization_id=>%s::uuid,
                p_program_id=>%s::uuid,p_name=>'P2 v2',p_program_kind=>'main',p_status=>'active',
                p_first_admission_year=>2026,p_description=>'v2',p_supersedes_version_id=>%s::uuid,
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)->>'version_id')""",
            (org["roles"]["editor"]["token"], org["org_id"], p2["program_entity_id"],
             p2["program_version_id"], org["prov"]["observation_id"], org["prov"]["decision_id"],
             "f03-p2v2-" + secrets.token_hex(3)),
        ).fetchone()[0])
        exc = _err(lambda: ec.execute(
            "SELECT pub.add_release_entry(%s,%s::uuid,'program',%s::uuid)",
            (org["roles"]["editor"]["token"], rid, p2_v2),
        ))
        assert "manifest_duplicate_entity_version" in _txt(exc), _txt(exc)
    # Stale/superseded profile version fails full coverage.
    with db.connect("editor", autocommit=True) as ec:
        new_profile = str(ec.execute(
            """SELECT (prg.add_profile_version(p_token=>%s,p_organization_id=>%s::uuid,
                p_profile_id=>%s::uuid,p_name=>'Profile v2',p_profile_code=>'P-01B',
                p_profile_code_status=>'known',p_profile_kind=>'profile',p_status=>'closed',
                p_supersedes_version_id=>%s::uuid,p_observation_id=>%s::uuid,
                p_decision_id=>%s::uuid,p_idempotency_key=>%s)->>'version_id')""",
            (org["roles"]["editor"]["token"], org["org_id"], ds["profile"]["entity_id"],
             ds["profile"]["version_id"], org["prov"]["observation_id"], org["prov"]["decision_id"],
             "f03-profv2-" + secrets.token_hex(3)),
        ).fetchone()[0])
    stale = [c for c in base if c != ("profile", ds["profile"]["version_id"])]
    stale.append(("profile", ds["profile"]["version_id"]))
    res_stale = H.publish_release(db, org, stale, key="f03-stale", activate=False)
    assert res_stale["validation"]["status"] == "failed"
    assert any(e.startswith("full_coverage_missing:profile:") for e in res_stale["validation"]["errors"])
    assert any(e.startswith("full_coverage_unexpected:profile:") for e in res_stale["validation"]["errors"])
    # Historical release remains valid/readable after new versions are created.
    with db.connect("reader", autocommit=True) as rc:
        old_verify = rc.execute(
            "SELECT pub.verify_release(%s,%s::uuid)",
            (org["roles"]["reader"]["token"], full["release_id"]),
        ).fetchone()[0]
        old_read = rc.execute(
            "SELECT pub.read_release(%s,%s::uuid)",
            (org["roles"]["reader"]["token"], full["release_id"]),
        ).fetchone()[0]
    assert old_verify["valid"] is True, old_verify["errors"][:10]
    old_profile_refs = [e["row_version_ref"] for e in old_read["entries"]
                        if e["component_kind"] == "profile" and e["row_version_ref"] == ds["profile"]["version_id"]]
    assert old_profile_refs, "historical release must keep old profile version"
    # New release must use the new profile version; old one is rejected as stale.
    H.record_receipts_for_refs(db, org, [("profile", new_profile), ("program", p2_v2)],
                               key_prefix="f03-newprof-" + secrets.token_hex(3))
    fresh_refs = [c for c in base
                  if c not in {("profile", ds["profile"]["version_id"]),
                               ("program", p2["program_version_id"])}]
    fresh_refs += [("profile", new_profile), ("program", p2_v2)]
    fresh = H.publish_release(db, org, fresh_refs, key="f03-fresh", activate=False)
    assert fresh["validation"]["status"] == "passed", fresh["validation"]
    # Temporal incompatibility: closed historical direction paired with active 2026 program.
    with db.connect("editor", autocommit=True) as ec:
        old_dir = ec.execute(
            """SELECT prg.add_direction_version(p_token=>%s,p_organization_id=>%s::uuid,
                p_entity_id=>%s::uuid,p_level_code=>'bachelor',p_official_code=>'02.03.01',
                p_name=>'Old direction 2020-2021',p_status=>'closed',
                p_supersedes_version_id=>%s::uuid,p_valid_from=>'2020-01-01'::date,
                p_valid_to=>'2021-01-01'::date,p_observation_id=>%s::uuid,
                p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
            (org["roles"]["editor"]["token"], org["org_id"], ds["direction"]["entity_id"],
             ds["direction"]["version_id"], org["prov"]["observation_id"],
             org["prov"]["decision_id"], "f03-olddir-" + secrets.token_hex(3)),
        ).fetchone()[0]
    H.record_receipts_for_refs(db, org, [("direction", old_dir["version_id"])],
                               key_prefix="f03-olddir-" + secrets.token_hex(3))
    temporal = [c for c in fresh_refs if c != ("direction", ds["direction"]["version_id"])]
    temporal.append(("direction", str(old_dir["version_id"])))
    res_temporal = H.publish_release(db, org, temporal, key="f03-temporal", activate=False)
    assert res_temporal["validation"]["status"] == "failed"
    assert any(e.startswith("manifest_temporal_incompatibility:") for e in res_temporal["validation"]["errors"])


def test_f04_joint_agreement_manifest_and_f18_joint_scope(fresh_db):
    db = fresh_db
    a = H.make_org(db, "f04-a")
    b = H.make_org(db, "f04-b")
    c = H.make_org(db, "f04-c")
    dsa = H.add_full_dataset(db, a, label="f04-a")
    # Cross-org authority for A's actors on B and C.
    H.grant_all(db, b["org_id"], a["roles"]["editor"]["actor_id"], "edit")
    H.grant_all(db, b["org_id"], a["roles"]["editor"]["actor_id"], "publish")
    H.grant_all(db, b["org_id"], a["roles"]["importer"]["actor_id"], "ingest")
    H.grant_all(db, b["org_id"], a["roles"]["reviewer"]["actor_id"], "decide")
    H.grant_all(db, c["org_id"], a["roles"]["editor"]["actor_id"], "edit")
    with db.connect("editor", autocommit=True) as ec:
        joint = ec.execute(
            """SELECT prg.create_joint_program(
                p_token=>%s,p_organization_id=>%s::uuid,p_direction_id=>%s::uuid,
                p_name=>'Joint Program AB',p_partner_organization_ids=>ARRAY[%s::uuid],
                p_agreement_title=>'A-B synthetic agreement',p_document_edition_id=>%s::uuid,
                p_first_admission_year=>2026,p_description=>'joint fixture',
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], dsa["direction"]["entity_id"],
             b["org_id"], a["prov"]["edition_id"], a["prov"]["observation_id"],
             a["prov"]["decision_id"], "f04-joint-" + secrets.token_hex(3)),
        ).fetchone()[0]
        prof = ec.execute(
            """SELECT prg.create_profile(%s,%s::uuid,%s::uuid,'Joint Profile','JP-1','known','profile',
                'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], joint["entity_id"],
             a["prov"]["observation_id"], a["prov"]["decision_id"],
             "f04-prof-" + secrets.token_hex(3)),
        ).fetchone()[0]
        impl = ec.execute(
            """SELECT prg.create_implementation(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'known',NULL,'unknown',%s::uuid,
                'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], joint["entity_id"], prof["entity_id"],
             joint["agreement_id"], a["prov"]["observation_id"], a["prov"]["decision_id"],
             "f04-impl-" + secrets.token_hex(3)),
        ).fetchone()[0]
    H.record_receipts_for_refs(db, a, [
        ("program", joint["version_id"]),
        ("profile", prof["version_id"]),
        ("implementation", impl["version_id"]),
    ], key_prefix="f04-joint-a-" + secrets.token_hex(3))
    H.record_receipts_for_refs(db, b, [("organization", b["org_version_id"])],
                               key_prefix="f04-joint-b-" + secrets.token_hex(3))
    with db.admin() as admin:
        refs = admin.execute(
            "SELECT ref_kind, ref_id FROM pub.entry_references('joint_agreement',%s::uuid)",
            (joint["agreement_version_id"],),
        ).fetchall()
        pairs = [(r[0], str(r[1])) for r in refs]
        assert len(pairs) == len(set(pairs)), pairs
        assert pairs.count(("organization", a["org_id"])) == 1
        assert ("organization", b["org_id"]) in pairs
        assert ("program", joint["entity_id"]) in pairs
        owners = admin.execute(
            "SELECT id, organization_id FROM prg.program_owner WHERE program_id=%s::uuid ORDER BY organization_id",
            (joint["entity_id"],),
        ).fetchall()
        assert {str(r[1]) for r in owners} == {a["org_id"], b["org_id"]}
        req_a = admin.execute(
            "SELECT component_kind, row_version_ref FROM pub._required_full_snapshot(%s::uuid, clock_timestamp()) ORDER BY 1,2",
            (a["org_id"],),
        ).fetchall()
    refs_a = [(r[0], str(r[1])) for r in req_a]
    # Add B organization entry required by A full snapshot (joint owner counterparty).
    if ("organization", b["org_version_id"]) not in refs_a:
        refs_a.append(("organization", b["org_version_id"]))
    published = H.publish_release(db, a, refs_a, key="f04-joint-full", activate=True)
    assert published["validation"]["status"] == "passed", published["validation"]
    with db.admin() as admin:
        reader_actor = db.create_actor(admin, "f18-reader-" + secrets.token_hex(3), "user")
        admin.commit()
    for org_id in (a["org_id"], b["org_id"]):
        H.grant_all(db, org_id, reader_actor, "read")
    tok_ab = db.issue_token_for("reader", reader_actor, ["reader"], a["org_id"])
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute(
            "SELECT pub.read_release(%s,%s::uuid)", (tok_ab, published["release_id"])
        ).fetchone()[0]
        assert any(e["component_kind"] == "joint_agreement" for e in payload["entries"])
    # F-18: C added to agreement after implementation creation; reader needs A+B+C.
    with db.connect("editor", autocommit=True) as ec:
        ec.execute(
            """SELECT core.add_joint_agreement_participant(%s,%s::uuid,%s::uuid,%s::uuid,
                'participant','audit',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (a["roles"]["editor"]["token"], a["org_id"], joint["agreement_id"], c["org_id"],
             a["prov"]["observation_id"], a["prov"]["decision_id"],
             "f18-part-c-" + secrets.token_hex(3)),
        )
    with db.connect("reader", autocommit=True) as rc:
        exc = _err(lambda: rc.execute(
            "SELECT prg.read_joint_implementation(%s,%s::uuid)", (tok_ab, impl["entity_id"])
        ))
        assert any(t in _txt(exc) for t in ("permission_denied", "scope_denied")), _txt(exc)
    H.grant_all(db, c["org_id"], reader_actor, "read")
    tok_abc = db.issue_token_for("reader", reader_actor, ["reader"], a["org_id"])
    with db.connect("reader", autocommit=True) as rc:
        payload = rc.execute(
            "SELECT prg.read_joint_implementation(%s,%s::uuid)", (tok_abc, impl["entity_id"])
        ).fetchone()[0]
    assert c["org_id"] in {str(x) for x in payload["organizations"]}
    # Residual defect NEW-03: full snapshot for partner B omits dependency direction owned by A,
    # making B's full release of the joint program impossible to close.
    with db.admin() as admin:
        req_b = admin.execute(
            "SELECT component_kind, row_version_ref FROM pub._required_full_snapshot(%s::uuid, clock_timestamp()) ORDER BY 1,2",
            (b["org_id"],),
        ).fetchall()
    refs_b = [(r[0], str(r[1])) for r in req_b]
    assert any(k == "program" and r == str(joint["version_id"]) for k, r in refs_b)
    # Give B's actors joint authority on A and C so entry additions reach validation, not authorization.
    for org_id in (a["org_id"], c["org_id"]):
        H.grant_all(db, org_id, b["roles"]["editor"]["actor_id"], "edit")
        H.grant_all(db, org_id, b["roles"]["editor"]["actor_id"], "publish")
        H.grant_all(db, org_id, b["roles"]["reviewer"]["actor_id"], "decide")
    res_b = H.publish_release(
        db, b, refs_b, key="f04-joint-b-full", activate=False,
        editor_token=b["roles"]["editor"]["token"],
        reviewer_token=b["roles"]["reviewer"]["token"],
        decision_org_id=b["org_id"],
    )
    assert res_b["validation"]["status"] == "failed"
    assert any(e.startswith("manifest_reference_not_closed:program:") and "->direction:" in e
               for e in res_b["validation"]["errors"]), res_b["validation"]["errors"][:10]
