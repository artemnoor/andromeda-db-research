"""Run unchanged against 0006 and 0007 with re-audit/reproduction-tests on PYTHONPATH."""
import os

import psycopg
import pytest
from psycopg.types.json import Jsonb
import reaudit_helpers as H
from reauditlib import AuditEnv


@pytest.fixture(scope="module")
def coverage_env():
    if os.environ.get("AUDIT_ADMIN_DSN"):
        pytest.fail("Only a new disposable PostgreSQL cluster is permitted")
    env = AuditEnv()
    try:
        yield env
    finally:
        env.close()


def test_nf01_free_text_is_not_a_selection(coverage_env):
    db = coverage_env.new_db()
    a = H.make_org(db, "prose")
    token = a["roles"]["editor"]["token"]
    with db.connect("editor", autocommit=True) as ec:
        rid = ec.execute("SELECT pub.create_release(%s,%s::uuid,'academic','prose',NULL,NULL,NULL)",
                         (token, a["org_id"])).fetchone()[0]
        with pytest.raises(psycopg.errors.CheckViolation):
            ec.execute("SELECT pub.set_release_coverage(%s,%s,'bounded',%s)",
                       (token, rid, Jsonb({"criteria": "only program two", "scope_org_ids": [a["org_id"]]})))


def test_nf02_partner_includes_direction(coverage_env):
    db = coverage_env.new_db()
    a, b = H.make_org(db, "lead"), H.make_org(db, "partner")
    ds = H.add_full_dataset(db, a, label="lead")
    H.grant_all(db, b["org_id"], a["roles"]["editor"]["actor_id"], "edit")
    with db.connect("editor", autocommit=True) as ec:
        joint = ec.execute(
            """SELECT prg.create_joint_program(
                p_token=>%s,p_organization_id=>%s::uuid,p_direction_id=>%s::uuid,
                p_name=>'Shared',p_partner_organization_ids=>ARRAY[%s::uuid],
                p_agreement_title=>'Shared agreement',p_document_edition_id=>%s::uuid,
                p_first_admission_year=>2026,p_description=>'fixture',
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>'joint')""",
            (a["roles"]["editor"]["token"], a["org_id"], ds["direction"]["entity_id"],
             b["org_id"], a["prov"]["edition_id"], a["prov"]["observation_id"], a["prov"]["decision_id"]),
        ).fetchone()[0]
    with db.admin() as c:
        refs = {(k, str(v)) for k, v in c.execute(
            "SELECT * FROM pub._required_full_snapshot(%s::uuid,clock_timestamp())", (b["org_id"],)
        )}
    assert ("program", str(joint["version_id"])) in refs
    assert ("direction", str(ds["direction"]["version_id"])) in refs


def test_nf03_a_alone_cannot_redeclare_ab(coverage_env):
    db = coverage_env.new_db()
    a, b = H.make_org(db, "scope-a"), H.make_org(db, "scope-b")
    H.grant_all(db, a["org_id"], b["roles"]["editor"]["actor_id"], "edit")
    tok = a["roles"]["editor"]["token"]
    with db.connect("editor", autocommit=True) as ec:
        rid = ec.execute("SELECT pub.create_release(%s,%s::uuid,'academic','scope',NULL,NULL,NULL)",
                         (tok, a["org_id"])).fetchone()[0]
        ec.execute("SELECT pub.add_release_entry(%s,%s,'organization',%s::uuid)",
                   (b["roles"]["editor"]["token"], rid, b["org_version_id"]))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            ec.execute("SELECT pub.set_release_coverage(%s,%s,'full','{}')", (tok, rid))


def test_nf08_new_selection_requires_new_key(coverage_env):
    db = coverage_env.new_db()
    a = H.make_org(db, "retry")
    ds = H.add_full_dataset(db, a, label="retry")
    tok = a["roles"]["editor"]["token"]
    decision = H.create_decision(db, a, "publish", "retry")
    with db.admin() as c:
        old_api = c.execute("SELECT version_num FROM db2_meta.alembic_version_db2").fetchone()[0] == "0006_remediation"
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        rid = ec.execute("SELECT pub.create_release(%s,%s::uuid,'academic','retry',NULL,NULL,NULL)",
                         (tok, a["org_id"])).fetchone()[0]
        ec.execute("SELECT pub.add_release_entry(%s,%s,'organization',%s::uuid)",
                   (tok, rid, a["org_version_id"]))

        def select(n):
            entries = [{"kind": k, "ref": str(v)} for k, v in ds["components"][:n]]
            # Only the wire representation varies. Same selected rows, release and assertion.
            data = {"criteria": entries} if old_api else {"selection": "exact-v1", "entries": entries}
            data["scope_org_ids"] = [a["org_id"]]
            ec.execute("SELECT pub.set_release_coverage(%s,%s,'bounded',%s)", (tok, rid, Jsonb(data)))

        def validate():
            return rc.execute(
                "SELECT pub.validate_release(%s,%s,'academic-core-05.1','1',%s::uuid,'retry')",
                (a["roles"]["reviewer"]["token"], rid, decision),
            ).fetchone()[0]

        select(1)
        first = validate()
        assert first["status"] == "failed"
        assert validate() == first
        select(2)
        with pytest.raises(psycopg.errors.CheckViolation, match="idempotency_conflict"):
            validate()
