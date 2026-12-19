"""Check whether an explicit publication approval for R1 can be reused for R2."""

import json
import os

import psycopg
import reaudit_helpers as H
import reauditlib as L
from andromeda_db2 import operations_publication as pub


def binding(db):
    org = H.make_org(db, "decision")
    ds = H.add_full_dataset(db, org, label="decision")
    oid = org["org_id"]
    editor = org["roles"]["editor"]["token"]
    reviewer = org["roles"]["reviewer"]["token"]
    with db.admin() as c:
        assert c.execute("show server_version").fetchone()[0] == "16.12"
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
    ):
        other = pub.create_release(e, editor, oid, "academic", "other")
        rid = pub.create_release(e, editor, oid, "academic", "intended")
        pub.add_manifest_entries(e, editor, rid, ds["components"])
        out = {}
        for case, ref in [("unrelated_uuid", other), ("matching_uuid", rid)]:
            if case == "matching_uuid" and out["unrelated_uuid"] == "passed":
                rid = pub.create_release(e, editor, oid, "academic", "control")
                ref = rid
                pub.add_manifest_entries(e, editor, rid, ds["components"])
            decision = pub.create_decision(
                r, reviewer, oid, "publish", "approval", [ref]
            )
            try:
                out[case] = pub.validate_release(r, reviewer, rid, decision)["status"]
            except psycopg.Error as error:
                out[case] = error.sqlstate
        return out


if __name__ == "__main__":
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
    lab = L.AuditEnv()
    try:
        print(json.dumps(binding(lab.new_db()), indent=2))
    finally:
        lab.close()
