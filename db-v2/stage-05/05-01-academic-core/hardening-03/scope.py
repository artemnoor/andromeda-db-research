"""A-only, invalid-token and mixed-scope sweeps over exported functions. Detailed tests cover valid foreign edges."""

import json
import os
import sys
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "re-audit/reproduction-tests")
)
import reaudit_helpers as H
import reauditlib as L


def main():
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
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
        a["roles"].update(
            db.setup_org_roles(
                a["org_id"], label="service", permissions={"service": ["administer"]}
            )
        )
        with db.connect("editor", autocommit=True) as c:
            agreement = c.execute(
                """SELECT core.create_joint_agreement(%s,%s,%s,'B agreement',%s,'active',
                   NULL,NULL,false,false,%s,%s,'sweep')""",
                (
                    b["roles"]["editor"]["token"],
                    org,
                    dataset["program"]["entity_id"],
                    b["prov"]["edition_id"],
                    b["prov"]["observation_id"],
                    b["prov"]["decision_id"],
                ),
            ).fetchone()[0]
        entities = {
            "core.add_campus_version": dataset["campus"]["entity_id"],
            "core.add_org_unit_version": dataset["unit"]["entity_id"],
            "core.add_joint_agreement_version": agreement["entity_id"],
            "prg.add_direction_version": dataset["direction"]["entity_id"],
        }
        with db.admin() as c:
            api = c.execute(
                """
                SELECT n.nspname, p.proname, pg_get_function_identity_arguments(p.oid),
                       array_agg(role ORDER BY role)
                  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                  CROSS JOIN unnest(ARRAY['importer','editor','reviewer','reader','service']) role
                 WHERE p.prosecdef AND n.nspname IN ('idn','prv','gov','ing','pub','core','cls','prg')
                   AND has_function_privilege('andromeda_db2_'||role,p.oid,'execute')
                 GROUP BY 1,2,3 ORDER BY 1,2,3"""
            ).fetchall()
        with ExitStack() as stack:
            sessions = {
                k: stack.enter_context(db.connect(k, autocommit=True))
                for k in L.LOGIN_ROLES
            }
            for schema, name, signature, roles in api:
                key = f"{schema}.{name}"
                assert key not in results, "review overloaded function"
                results[key] = {}
                args = [s.split(" ", 1) for s in signature.split(", ")]
                call = sql.SQL("SELECT {}.{}(").format(
                    sql.Identifier(schema), sql.Identifier(name)
                )
                call += sql.SQL(",").join(
                    sql.SQL("%s::" + typ) for _, typ in args
                ) + sql.SQL(")")
                for role in roles:
                    params = {
                        "p_token": a["roles"][role]["token"],
                        "p_operation": "read",
                        "p_module": "academic",
                        "p_kind": "organization",
                        "p_channel": "academic",
                        "p_data_status": "canonical",
                        "p_object_key": org,
                        "p_object_kind": "organization",
                        "p_release_key": "b",
                        "p_org_ids": [org],
                        "p_release_id": release["release_id"],
                        "p_source_id": release["release_id"]
                        if schema == "pub"
                        else org,
                        "p_at": datetime.now(UTC),
                        "p_canonical_target_kind": "organization",
                        "p_predicate": "organization.official_name",
                        "p_entity_id": entities.get(key, org),
                        "p_taxonomy_version_id": dataset["taxonomy"]["version_id"],
                        "p_program_id": dataset["program"]["entity_id"],
                        "p_profile_id": dataset["profile"]["entity_id"],
                        "p_implementation_id": dataset["implementation"]["entity_id"],
                        "p_observation_id": b["prov"]["observation_id"],
                        "p_lease_epoch": 0,
                    }
                    results[key][role] = {}
                    cases = {"foreign": {}}
                    if "p_token" in dict(args):
                        cases["invalid"] = {"p_token": "invalid-session"}
                        other = "reviewer" if role != "reviewer" else "editor"
                        cases["principal_mismatch"] = {
                            "p_token": a["roles"][other]["token"]
                        }
                    if "p_org_ids" in dict(args):
                        cases["mixed"] = {"p_org_ids": [a["org_id"], org]}
                        cases["mixed_reverse"] = {"p_org_ids": [org, a["org_id"]]}
                    for case, overrides in cases.items():
                        params_case = params | overrides
                        values = [
                            params_case.get(k, org if typ == "uuid" else None)
                            for k, typ in args
                        ]
                        conn = sessions[role]
                        try:
                            with conn.transaction(force_rollback=True):
                                value = conn.execute(call, values).fetchone()[0]
                                if key == "gov.current_epoch":
                                    outcome = "epoch_metadata"
                                elif (
                                    key == "gov.access_allowed" and value is False
                                ) or (
                                    key == "gov.access_decision"
                                    and value
                                    and value != "allowed"
                                ):
                                    outcome = "deny_decision"
                                else:
                                    outcome = "unexpected_return"
                        except psycopg.Error as error:
                            outcome = error.sqlstate
                        results[key][role][case] = outcome
        print(json.dumps(results, indent=2, sort_keys=True))
        for api_name, row in results.items():
            for granted_role, outcomes in row.items():
                for case, outcome in outcomes.items():
                    if api_name == "gov.current_epoch":
                        expected = "epoch_metadata"
                    elif api_name in ("gov.access_decision", "gov.access_allowed"):
                        expected = "deny_decision"
                    elif case in ("invalid", "principal_mismatch"):
                        expected = "28000"
                    else:
                        expected = "42501"
                    assert outcome == expected, (
                        api_name,
                        granted_role,
                        case,
                        outcome,
                        expected,
                    )
        assert results["prv.resolve_legacy_claim"]["reviewer"]["foreign"] == "42501"
    finally:
        env.close()


if __name__ == "__main__":
    main()
