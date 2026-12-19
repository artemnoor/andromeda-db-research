"""Independent 0012 checks. Run with the historical audit harness on PYTHONPATH."""

import os

import pytest
import reauditlib as L

from initial.probe import probe
from initial.probe_binding import binding
from initial.probe_interval import interval
from inventory import schemas_for


@pytest.fixture(scope="module")
def lab():
    if not __debug__ or any(
        os.getenv(k)
        for k in (
            "AUDIT_ADMIN_DSN",
            "AUDIT_TEMPLATE_DB",
            "DATABASE_URL",
            "ANDROMEDA_DB2_URL",
        )
    ):
        raise RuntimeError("Only a new disposable PostgreSQL cluster is permitted")
    env = L.AuditEnv()
    try:
        yield env
    finally:
        env.close()


@pytest.fixture
def database(lab):
    db = lab.new_db()
    with db.admin() as c:
        schemas_for(c)
    return db


def test_manual_projection_requires_field_policy_and_receipts(database):
    out = probe(database)
    for label in (
        "empty_period",
        "duplicate_owner",
        "self_successor",
        "missing_predecessor",
        "duplicate_edge",
    ):
        assert out[label] == "23514", (label, out[label])
    unclassified = out["unclassified"]
    assert unclassified["status"] == "failed" and unclassified["unclassified"] == 1, (
        unclassified
    )
    assert "unclassified_evidence" in unclassified["errors"]
    missing = out["missing_scalar_receipt"]
    assert missing["status"] == "failed" and missing["predicate_fields"] == 1, missing
    assert "entry_missing_receipt" in missing["errors"]


def test_decision_cannot_approve_different_release(database):
    assert binding(database) == {"unrelated_uuid": "23514", "matching_uuid": "passed"}


def test_empty_business_interval_preserves_predecessor(database):
    assert interval(database) == {"empty_interval": "23514", "original_visible": True}


def test_cross_channel_temporal_compatibility(database):
    """A closed direction must never support an active program even through an external root."""
    import reaudit_helpers as H
    from andromeda_db2 import operations_publication as pub

    db = database
    org = H.make_org(db, "dependency")
    oid = org["org_id"]
    et, rt = (org["roles"][role]["token"] for role in ("editor", "reviewer"))
    obs, dec = org["prov"]["observation_id"], org["prov"]["decision_id"]
    with (
        db.connect("editor", autocommit=True) as ec,
        db.connect("reviewer", autocommit=True) as rc,
        db.admin(autocommit=True) as c,
    ):
        direction = ec.execute(
            """SELECT prg.create_direction(%s,%s,'bachelor','02.03.01','Audit Direction',
                   NULL,NULL,'closed',NULL,NULL,false,false,%s,%s,NULL)""",
            (et, oid, obs, dec),
        ).fetchone()[0]
        program = ec.execute(
            """SELECT prg.create_program(%s,%s,%s,'Audit Program','main','active',
                   2026,'Audit program',NULL,NULL,false,false,%s,%s,NULL)""",
            (et, oid, direction["entity_id"], obs, dec),
        ).fetchone()[0]
        H.record_receipts_for_refs(
            db,
            org,
            [
                ("direction", direction["version_id"]),
                ("program", program["version_id"]),
            ],
        )
        install_lab(c)
        c.execute(
            """INSERT INTO pub.lab_item VALUES
            ('lab','ext_lab',gen_random_uuid(),gen_random_uuid(),%s,ARRAY[%s::uuid],NULL,NULL,true,true,clock_timestamp(),
             NULL,%s,%s,'{"title":"Test"}',jsonb_build_array(jsonb_build_object('kind','program','id',%s::uuid)))""",
            (oid, oid, obs, dec, program["entity_id"]),
        )
        rid = pub.create_release(ec, et, oid, "lab", "dependency")
        refs = [(k, v) for k, v, _ in pub.plan_full_release(ec, et, rid)]
        assert {k for k, _ in refs} == {
            "ext_lab",
            "organization",
            "direction",
            "program",
        }
        pub.add_manifest_entries(ec, et, rid, refs)
        assert (
            c.execute(
                "SELECT cardinality(pub._manifest_temporal_errors(%s,clock_timestamp()))",
                (rid,),
            ).fetchone()[0]
            == 1
        )
        decision = pub.create_decision(rc, rt, oid, "publish", "approval", [rid])
        result = pub.validate_release(rc, rt, rid, decision, policy_key="probe")
        assert result["status"] == "failed"
        assert [x.split(":")[0] for x in result["errors"]] == [
            "manifest_temporal_incompatibility"
        ]


def install_lab(c):
    c.execute("""
            SET ROLE andromeda_db2_owner;
            CREATE TABLE pub.lab_item (LIKE pub.domain_revision);
            CREATE OR REPLACE VIEW pub.domain_revision WITH (security_invoker=true)
                AS SELECT * FROM pub.lab_item;
            INSERT INTO ext.structural_field VALUES ('ext_lab','title');
            INSERT INTO pub.publication_policy(policy_key,policy_version,channel,validator_version,required_components,sealed_digest)
            SELECT 'probe','1','lab','lab-v1',k,
              pub.compute_policy_digest('probe','1','lab','lab-v1',k)
              FROM (VALUES (ARRAY['ext_lab'])) kinds(k);
            RESET ROLE;
            """)


def test_bounded_only_follows_selected_roots(database):
    import reaudit_helpers as H
    from andromeda_db2 import operations_publication as pub

    db = database
    org = H.make_org(db, "bounded")
    oid = org["org_id"]
    et, rt = (org["roles"][role]["token"] for role in ("editor", "reviewer"))
    obs, dec = org["prov"]["observation_id"], org["prov"]["decision_id"]
    with (
        db.connect("editor", autocommit=True) as ec,
        db.connect("reviewer", autocommit=True) as rc,
        db.admin(autocommit=True) as c,
    ):
        install_lab(c)

        def validate(key, refs=None):
            rid = pub.create_release(ec, et, oid, "lab", key)
            if refs is not None:
                pub.declare_coverage(
                    ec, et, rid, bounded=pub.exact_coverage([oid], refs)
                )
                pub.add_manifest_entries(ec, et, rid, refs)
            dec_id = pub.create_decision(rc, rt, oid, "publish", "approval", [rid])
            result = pub.validate_release(rc, rt, rid, dec_id, policy_key="probe")
            return result["status"], [x.split(":")[0] for x in result["errors"]]

        status, errors = validate("empty")
        assert status == "failed" and "manifest_empty" in errors

        def root(link):
            v = c.execute(
                """INSERT INTO pub.lab_item VALUES
              ('lab','ext_lab',gen_random_uuid(),gen_random_uuid(),%s,ARRAY[%s::uuid],NULL,NULL,true,true,clock_timestamp(),
              NULL,%s,%s,'{"title":"Test"}',CASE WHEN %s THEN
                  jsonb_build_array(jsonb_build_object('kind','organization','id',%s::uuid))
                  ELSE '[]' END) RETURNING version_id""",
                (oid, oid, obs, dec, link, oid),
            ).fetchone()[0]
            return ("ext_lab", str(v))

        plain, linked = root(False), root(True)
        foreign = ("organization", org["org_version_id"])
        assert validate("plain", [plain]) == ("passed", [])
        assert validate("linked", [linked, foreign]) == ("passed", [])
        status, errors = validate("orphan", [plain, foreign])
        assert status == "failed", errors
        assert "bounded_coverage_unreachable" in errors


def test_installed_channel_grants_and_dependencies(database):
    """Two typed channels in one database. Separate grants by organization and module."""
    import psycopg
    import reaudit_helpers as H
    from andromeda_db2 import operations_publication as pub
    from psycopg.types.json import Jsonb

    db = database
    a, b = H.make_org(db, "channel-a"), H.make_org(db, "channel-b")
    note = {
        "kind": "ext_note",
        "channel": "notes",
        "version": 1,
        "fields": {"text": {"type": "text"}},
    }
    link = {
        "kind": "ext_link",
        "channel": "links",
        "version": 1,
        "fields": {
            "note": {"type": "reference", "target": "ext_note", "evidence": "row"}
        },
    }
    with db.admin(autocommit=True) as c:
        c.execute("set role andromeda_db2_owner")
        for spec in (note, link):
            c.execute("SELECT ext.install(%s)", (Jsonb(spec),))
    for role in L.LOGIN_ROLES:
        with db.connect(role, autocommit=True) as c:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute("SELECT ext.install(%s)", (Jsonb(note),))
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute("SELECT * FROM ext.ext_note_v1")
    with (
        db.connect("editor", autocommit=True) as ec,
        db.connect("reviewer", autocommit=True) as rc,
        db.connect("reader", autocommit=True) as rd,
    ):

        def put(org, kind, fields, key, token=None):
            return ec.execute(
                """SELECT ext.put_revision(%s,%s,%s,%s,%s,%s,%s,1,p_valid_from_open=>true,p_valid_to_open=>true)""",
                (
                    token or org["roles"]["editor"]["token"],
                    org["org_id"],
                    kind,
                    Jsonb(fields),
                    org["prov"]["observation_id"],
                    org["prov"]["decision_id"],
                    key,
                ),
            ).fetchone()[0]

        def describe(token, kind, version=None):
            return ec.execute(
                "SELECT ext.describe(%s,%s,%s,%s)", (token, b["org_id"], kind, version)
            ).fetchone()[0]

        editor = b["roles"]["editor"]["token"]
        current = describe(editor, "ext_note")
        assert current == describe(editor, "ext_note", 1)
        assert current["fields"] == note["fields"] and current["version"] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            describe(a["roles"]["editor"]["token"], "ext_note")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            describe(editor, "ext_unknown")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            describe(editor, "ext_note", 99)
        row = put(b, "ext_note", {"text": "B"}, "first")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            put(b, "ext_note", {"text": "B"}, "first", a["roles"]["editor"]["token"])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            put(a, "ext_link", {"note": row["entity_id"]}, "unrelated")

        def record(revision, fields):
            return ic.execute(
                "SELECT ext.record_fields(%s,%s,%s,%s,%s)",
                (
                    b["roles"]["importer"]["token"],
                    b["org_id"],
                    revision,
                    b["prov"]["observation_id"],
                    Jsonb(fields),
                ),
            ).fetchone()[0]

        def accept(revision, claims):
            return ec.execute(
                "SELECT ext.accept_fields(%s,%s,%s,%s,%s)",
                (
                    b["roles"]["editor"]["token"],
                    b["org_id"],
                    revision,
                    b["prov"]["decision_id"],
                    Jsonb(claims),
                ),
            ).fetchone()[0]

        with db.connect("importer", autocommit=True) as ic:
            for version in (row["version_id"], a["org_version_id"]):
                with pytest.raises(psycopg.errors.InvalidAuthorizationSpecification):
                    ic.execute(
                        "SELECT ext.record_fields('invalid-session',%s,%s,%s,'{}')",
                        (b["org_id"], version, b["prov"]["observation_id"]),
                    )
                with pytest.raises(psycopg.errors.InvalidAuthorizationSpecification):
                    ec.execute(
                        "SELECT ext.accept_fields('invalid-session',%s,%s,%s,'{}')",
                        (b["org_id"], version, b["prov"]["decision_id"]),
                    )

            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                record(a["org_version_id"], {"text": "B"})
            with pytest.raises(
                psycopg.errors.CheckViolation, match="evidence_input_mismatch"
            ):
                record(row["version_id"], {"text": "A"})
            claims = record(row["version_id"], {"text": "B"})
            assert set(claims) == {"ext_note.text"}
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            accept(a["org_version_id"], claims)
        with pytest.raises(psycopg.errors.CheckViolation, match="missing_claim"):
            accept(row["version_id"], {"ext_note.text": a["org_id"]})
        assert set(accept(row["version_id"], claims)) == {"ext_note.text"}
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            put(b, "ext_unknown", {"text": "B"}, "bad")
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            ec.execute(
                "SELECT ext.put_revision(%s,%s,'ext_note','{}',%s,%s,'bad-version',99)",
                (
                    b["roles"]["editor"]["token"],
                    b["org_id"],
                    b["prov"]["observation_id"],
                    b["prov"]["decision_id"],
                ),
            )
        issue = pub.publish_release(
            ec,
            b["roles"]["editor"]["token"],
            rc,
            b["roles"]["reviewer"]["token"],
            b["org_id"],
            "notes",
            "first",
            [("ext_note", row["version_id"])],
            policy_key="ext_note",
        )
        assert issue["validation"]["status"] == "passed"
        rid = issue["release_id"]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            pub.read_release(rd, a["roles"]["reader"]["token"], rid)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            pub.verify_release(rd, a["roles"]["reader"]["token"], rid)
        assert pub.verify_release(rd, b["roles"]["reader"]["token"], rid)["valid"]
        with db.admin(autocommit=True) as c:
            actor = db.create_actor(c, "links only", "user")
            db.insert_grant(
                c,
                organization_id=b["org_id"],
                actor_id=actor,
                permission="edit",
                module_scope="explicit:links",
            )
            db.insert_grant(
                c,
                organization_id=b["org_id"],
                actor_id=actor,
                permission="read",
                module_scope="explicit:links",
            )
            et = db.issue_token(c, "editor", actor, ["editor"], b["org_id"])
            rt = db.issue_token(c, "reader", actor, ["reader"], b["org_id"])
        assert describe(et, "ext_link")["fields"] == link["fields"]
        for version in (1, 99):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                describe(et, "ext_note", version)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            put(b, "ext_note", {"text": "no access"}, "blocked", et)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            put(b, "ext_link", {"note": row["entity_id"]}, "unauthorized-reference", et)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            pub.read_release(rd, rt, rid)
        for query in (
            "SELECT prv.canonical_version_at_checked(%s,'ext_note',%s,current_date,clock_timestamp())",
            "SELECT prv.canonical_history_checked(%s,'ext_note',%s)",
            "SELECT prv.accepted_fact_at_checked(%s,'ext_note.text','ext_note',%s,current_date,clock_timestamp())",
            "SELECT idn.canonical_identity_checked(%s,'ext_note',%s)",
        ):
            for node in (row["entity_id"], a["org_id"]):
                with pytest.raises(psycopg.errors.InvalidAuthorizationSpecification):
                    rd.execute(query, ("invalid-session", node))
            for denied in (rt, a["roles"]["reader"]["token"]):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    rd.execute(query, (denied, row["entity_id"]))
            allowed = db.issue_token_for(
                "reader", b["roles"]["reader"]["actor_id"], ["reader"], b["org_id"]
            )
            actual = rd.execute(query, (allowed, row["entity_id"])).fetchone()[0]
            assert actual
            if "accepted_fact_at_checked" in query:
                assert actual["status"] == "known" and actual["value"] == "B"
                assert actual["canonical_version_id"] == row["version_id"]

        with db.admin(autocommit=True) as c:
            db.insert_grant(
                c,
                organization_id=b["org_id"],
                actor_id=actor,
                permission="edit",
                module_scope="explicit:notes",
            )
            et = db.issue_token(c, "editor", actor, ["editor"], b["org_id"])
        assert put(
            b, "ext_link", {"note": row["entity_id"]}, "authorized-reference", et
        )["version_id"]
