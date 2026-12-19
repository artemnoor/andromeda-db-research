"""Independent, synthetic 0011 publication probe. Never attach an existing DB."""

import json
import os
from uuid import uuid4

import psycopg
import reaudit_helpers as H
import reauditlib as L
from andromeda_db2 import operations_publication as pub


def probe(db):
    org = H.make_org(db, "probe")
    oid = org["org_id"]
    tokens = {name: org["roles"][name]["token"] for name in ("editor", "reviewer")}
    item, version = uuid4(), uuid4()
    with db.admin(autocommit=True) as c:
        assert c.execute("show server_version").fetchone()[0] == "16.12"
        c.execute("""
            SET ROLE andromeda_db2_owner;
            CREATE TABLE pub.lab_item (LIKE pub.domain_revision);
            CREATE OR REPLACE VIEW pub.domain_revision WITH (security_invoker=true)
                AS SELECT * FROM pub.lab_item;
            INSERT INTO pub.publication_policy(policy_key,policy_version,channel,validator_version,required_components,sealed_digest)
            SELECT 'probe','1','lab','lab-v1',k,
              pub.compute_policy_digest('probe','1','lab','lab-v1',k)
              FROM (VALUES (ARRAY['ext_lab'])) kinds(k);
            RESET ROLE;
            """)
        c.execute(
            """INSERT INTO pub.lab_item VALUES
            ('lab','ext_lab',%s,%s,%s,ARRAY[%s::uuid],NULL,NULL,true,true,clock_timestamp(),
             NULL,%s,%s,'{"title":"Unsupported"}','[]')""",
            (
                version,
                item,
                oid,
                oid,
                org["prov"]["observation_id"],
                org["prov"]["decision_id"],
            ),
        )
        out = {}
        for label, assignment in {
            "empty_period": "valid_from='2030-01-01',valid_to='2030-01-01',valid_from_open=false, valid_to_open=false",
            "duplicate_owner": "owners=owners||owners",
            "self_successor": "supersedes_version_id=version_id",
            "missing_predecessor": "supersedes_version_id=gen_random_uuid()",
            "duplicate_edge": """dependencies=jsonb_build_array(jsonb_build_object('kind',kind,'id',entity_id),
                jsonb_build_object('kind',kind,'id',entity_id))""",
        }.items():
            with c.transaction(force_rollback=True):
                c.execute("UPDATE pub.lab_item SET " + assignment)
                try:
                    with c.transaction():
                        c.execute(
                            "SELECT pub._domain_row('ext_lab',%s)", (version,)
                        ).fetchone()
                    out[label] = "accepted"
                except psycopg.Error as error:
                    out[label] = error.sqlstate
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
    ):
        for key in ["unclassified", "missing_scalar_receipt"]:
            if key == "missing_scalar_receipt":
                with db.admin(autocommit=True) as c:
                    c.execute("""INSERT INTO prv.predicate(code,value_type,applicable_kinds,field_key)
                        VALUES ('ext_lab.title','text',ARRAY['ext_lab'],'title')""")
            rid = pub.create_release(e, tokens["editor"], oid, "lab", key)
            pub.add_manifest_entries(
                e, tokens["editor"], rid, [("ext_lab", str(version))]
            )
            dec = pub.create_decision(
                r, tokens["reviewer"], oid, "publish", "probe", [rid]
            )
            result = pub.validate_release(
                r, tokens["reviewer"], rid, dec, policy_key="probe"
            )
            out[key] = {
                "status": result["status"],
                "errors": [err.split(":")[0] for err in result["errors"]],
            }
            with db.admin() as c:
                evidence = c.execute("SELECT pub._basis_proof(%s)", (rid,)).fetchone()[
                    0
                ]
                out[key].update(
                    {
                        name: evidence[name]
                        for name in [
                            "predicate_fields",
                            "row_fields",
                            "unclassified",
                            "structural_rows",
                        ]
                    }
                )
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
        print(json.dumps(probe(lab.new_db()), indent=2))
    finally:
        lab.close()
