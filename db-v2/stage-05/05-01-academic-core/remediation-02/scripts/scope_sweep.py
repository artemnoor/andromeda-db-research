"""Coarse A-only -> B sweep over exported functions. Detailed tests cover valid foreign edges."""
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "re-audit/reproduction-tests"))
import reaudit_helpers as H
import reauditlib as L


def main():
    if os.environ.get("AUDIT_ADMIN_DSN"):
        raise RuntimeError("Only a new disposable PostgreSQL cluster is permitted")
    env = L.AuditEnv()
    results = {}
    try:
        db = env.new_db()
        a, b = H.make_org(db, "probe-a"), H.make_org(db, "probe-b")
        dataset = H.add_full_dataset(db, b, label="probe-b")
        release = H.publish_release(db, b, dataset["components"], key="b")
        assert release["validation"]["status"] == "passed"
        org = b["org_id"]
        a["roles"].update(db.setup_org_roles(a["org_id"], label="service", permissions={"service": ["administer"]}))
        with db.connect("editor", autocommit=True) as c:
            agreement = c.execute(
                """SELECT core.create_joint_agreement(%s,%s,%s,'B agreement',%s,'active',
                   NULL,NULL,false,false,%s,%s,'sweep')""",
                (b["roles"]["editor"]["token"], org, dataset["program"]["entity_id"],
                 b["prov"]["edition_id"], b["prov"]["observation_id"], b["prov"]["decision_id"]),
            ).fetchone()[0]
        entities = {"core.add_campus_version": dataset["campus"]["entity_id"],
                    "core.add_org_unit_version": dataset["unit"]["entity_id"],
                    "core.add_joint_agreement_version": agreement["entity_id"],
                    "prg.add_direction_version": dataset["direction"]["entity_id"]}
        with db.admin() as c:
            api = c.execute("""
                SELECT n.nspname, p.proname, pg_get_function_identity_arguments(p.oid),
                       array_agg(role ORDER BY role)
                  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                  CROSS JOIN unnest(ARRAY['importer','editor','reviewer','reader','service']) role
                 WHERE p.prosecdef AND n.nspname IN ('idn','prv','gov','ing','pub','core','cls','prg')
                   AND has_function_privilege('andromeda_db2_'||role,p.oid,'execute')
                 GROUP BY 1,2,3 ORDER BY 1,2,3""").fetchall()
        with ExitStack() as stack:
            sessions = {k: stack.enter_context(db.connect(k, autocommit=True)) for k in L.LOGIN_ROLES}
            for schema, name, signature, roles in api:
                key = f"{schema}.{name}"
                assert key not in results, "review overloaded function"
                results[key] = {}
                args = [s.split(" ", 1) for s in signature.split(", ")]
                call = sql.SQL("SELECT {}.{}(").format(sql.Identifier(schema), sql.Identifier(name))
                call += sql.SQL(",").join(sql.SQL("%s::" + typ) for _, typ in args) + sql.SQL(")")
                for role in roles:
                    params = {"p_token": a["roles"][role]["token"],
                              "p_operation": "read", "p_module": "academic", "p_kind": "organization",
                              "p_channel": "academic", "p_data_status": "canonical", "p_object_key": org,
                              "p_object_kind": "organization", "p_release_key": "b", "p_org_ids": [org],
                              "p_release_id": release["release_id"], "p_source_id": release["release_id"]
                              if schema == "pub" else org, "p_at": datetime.now(timezone.utc),
                              "p_canonical_target_kind": "organization", "p_predicate": "organization.official_name",
                              "p_entity_id": entities.get(key, org),
                              "p_taxonomy_version_id": dataset["taxonomy"]["version_id"],
                              "p_program_id": dataset["program"]["entity_id"],
                              "p_profile_id": dataset["profile"]["entity_id"],
                              "p_implementation_id": dataset["implementation"]["entity_id"],
                              "p_observation_id": b["prov"]["observation_id"], "p_lease_epoch": 0}
                    values = [params.get(k, org if typ == "uuid" else None) for k, typ in args]
                    conn = sessions[role]
                    try:
                        with conn.transaction(force_rollback=True):
                            value = conn.execute(call, values).fetchone()[0]
                            if key == "gov.current_epoch":
                                outcome = "epoch_metadata"
                            elif (key == "gov.access_allowed" and value is False) or (
                                    key == "gov.access_decision" and value and value != "allowed"):
                                outcome = "deny_decision"
                            else:
                                outcome = "unexpected_return"
                    except psycopg.Error as error:
                        outcome = error.sqlstate
                    results[key][role] = outcome
        print(json.dumps(results, indent=2, sort_keys=True))
        assert all(outcome in {"42501", "28000", "deny_decision", "epoch_metadata", "P0002"}
                   for row in results.values() for outcome in row.values())
    finally:
        env.close()


if __name__ == "__main__":
    main()
