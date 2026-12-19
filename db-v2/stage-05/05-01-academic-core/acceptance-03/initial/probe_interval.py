"""Check an empty superseding interval through the public campus writer."""

import json
import os

import psycopg
import reaudit_helpers as H
import reauditlib as L


def interval(db):
    org = H.make_org(db, "period")
    oid = org["org_id"]
    et = org["roles"]["editor"]["token"]
    obs = org["prov"]["observation_id"]
    dec = org["prov"]["decision_id"]
    with db.admin(autocommit=True) as c, db.connect("editor", autocommit=True) as e:
        assert c.execute("show server_version").fetchone()[0] == "16.12"
        campus = e.execute(
            """SELECT core.create_campus(%s,%s,'A','known',null,null,null,null,
            'active',null,null,true,true,%s,%s,null)""",
            (et, oid, obs, dec),
        ).fetchone()[0]

        def selected():
            return [
                str(row[0])
                for row in c.execute(
                    """SELECT row_version_ref
                FROM pub._selection(%s,'academic','2030-01-01',clock_timestamp()) WHERE component_kind='campus'""",
                    (oid,),
                )
            ]

        assert selected() == [campus["version_id"]]
        try:
            e.execute(
                """SELECT core.add_campus_version(%s,%s,%s,'B','known',null,null,null,null,
                'active','2030-01-01','2030-01-01',false,false,%s,%s,%s,null)""",
                (et, oid, campus["entity_id"], campus["version_id"], obs, dec),
            )
            status = "accepted"
        except psycopg.Error as error:
            status = error.sqlstate
        return {
            "empty_interval": status,
            "original_visible": selected() == [campus["version_id"]],
        }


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
        print(json.dumps(interval(lab.new_db()), indent=2))
    finally:
        lab.close()
