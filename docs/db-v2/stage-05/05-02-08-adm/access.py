"""Verify least-privilege queries and revocation against the ADM SDK."""

import json
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import psycopg

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from remediation_helpers import make_org
from test_adm import Lab, u
from test_adm_0019 import mandate
from test_adm_0021 import catalog_for, offer, ready_packets
from test_m1_foundation import insert_grant


def denied(call, error=psycopg.errors.InsufficientPrivilege):
    try:
        call()
    except error:
        return
    raise AssertionError("Operation succeeded without the required ADM grant")


def run(db, stack):
    org = make_org(db, "access")
    other = make_org(db, "other")
    scope = org["org_id"]
    with db.admin() as admin:
        public = db.create_actor(admin, "adm-public", "editor")
        service = db.create_actor(admin, "adm-revoke", "service")
        grant_id = insert_grant(
            admin, organization_id=scope, actor_id=public, permission="read",
            module_scope="explicit:admission", object_scope=f"explicit:public:{u(1)}",
            release_scope="unrestricted",
        )
        insert_grant(
            admin, organization_id=scope, actor_id=service, permission="administer",
            module_scope="unrestricted", object_scope="unrestricted", release_scope="unrestricted",
        )
    for role, spec in org["roles"].items():
        if isinstance(spec, dict):
            spec["token"] = db.issue_token_for(role, spec["actor_id"], [role], scope)
    lab = Lab(db, stack, org)
    lab.setup(catalog_for(lab, 1, 5))
    assert mandate(lab)["status"] == "accepted"
    ready_packets(lab, [offer(i, [6], 50 + i - 101) for i in range(101, 106)], governed=True)
    result = lab.editor.commit("access", *lab.editor.prepare())
    assert result["status"] == "published"
    public_token = db.issue_token_for("reader", public, ["reader"], scope)
    service_token = db.issue_token_for("service", service, ["service"], scope)

    conn = stack.enter_context(db.connect("reader", autocommit=True))
    client = replace(lab.reader, connection=conn, token=public_token)
    release = client.read("public")
    assert release["status"] == "ready" and len(release["events"]) == 1
    event = release["events"][0]
    assert event["seats"] == 5
    assert set(event) == {"release_code", "predecessor", "operation", "seats", "university", "checksum"}
    tasks = ("statistics", "balance", "history", "enrollment", "allocation",
             "outbox", "envelopes", "certificate", "snapshot", "pending")
    for task in tasks:
        denied(lambda: client.read(task, u(101)))
    denied(lambda: client.query("balance"))
    denied(lambda: replace(client, owner=other["org_id"]).read("public"))
    denied(lambda: replace(client, campaign=u(99)).read("public"))
    for table in ("adm.application", "adm.assignment", "adm.certificate", "prv.observation"):
        denied(lambda: conn.execute(f"SELECT count(*) FROM {table}"))
    denied(lambda: conn.execute(
        "SELECT adm.read21(%s,%s::uuid,%s::uuid,'public',NULL)",
        (public_token, scope, u(1)),
    ))
    denied(lambda: conn.execute(
        "SELECT adm.answer20(%s,%s::uuid,%s::uuid,'deadline',NULL,NULL,NULL,NULL)",
        (public_token, scope, u(1)),
    ))
    denied(lambda: conn.execute(
        "SELECT adm.read_projection(%s::uuid,%s::uuid,'balance')", (scope, u(1)),
    ))
    denied(lambda: conn.execute(
        "SELECT adm.current_answer(%s::uuid,%s::uuid,'balance',NULL,NULL,NULL,NULL)", (scope, u(1)),
    ))
    with db.connect("reader") as old_snapshot:
        old_snapshot.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        denied(lambda: replace(client, connection=old_snapshot).read("public"),
               psycopg.errors.ActiveSqlTransaction)
        old_snapshot.rollback()

    assert lab.reviewer.command(
        "withdraw", "access-withdraw", result["revision"], person=u(101),
        certificate=result["certificate"], decision=lab.decision,
    )["status"] == "released"
    assert client.read("public") == {"status": "withheld"}
    readers = [replace(client, connection=stack.enter_context(db.connect("reader", autocommit=True)))
               for _ in range(4)]
    assert all(c.read("public") == {"status": "withheld"} for c in readers)
    with db.connect("service", autocommit=True) as service_conn:
        service_conn.execute(
            "SELECT gov.revoke_grant(%s,%s::uuid,%s::uuid,'ADM drill')",
            (service_token, scope, grant_id),
        ).fetchone()
    fresh_token = db.issue_token_for("reader", public, ["reader"], scope)
    denied(lambda: replace(client, token=fresh_token).read("public"))

    def check_reuse(session):
        for _ in range(25):
            denied(lambda: session.read("public"))

    with ThreadPoolExecutor(len(readers)) as executor:
        list(executor.map(check_reuse, readers))
    return {
        "data": "synthetic", "public_allowed_seats": 5, "public_fields": sorted(event),
        "protected_tasks_denied": len(tasks) + 1,
        "direct_table_reads_denied": 4, "private_sql_entry_points_denied": 4,
        "other_organization_and_other_campaign_denied": True,
        "repeatable_read_denied": True, "public_withheld_after_withdrawal": True,
        "revocation_preexisting_sessions": 4, "revocation_old_session_checks": 100,
        "revocation_fresh_session_denied": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm-access-") as directory:
        cluster = DisposableCluster(Path(directory))
        try:
            cluster.start()
            template = template_cluster.__wrapped__(cluster)
            with ExitStack() as stack:
                report = run(_make_test_database(template, template["template_db"]), stack)
        finally:
            cluster.stop()
    print(json.dumps(report, indent=2))
