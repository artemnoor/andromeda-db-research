"""A-only, invalid-token and mixed-scope sweeps over exported functions. Detailed tests cover valid foreign edges."""

import hashlib
import json
import os
import sys
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from inventory import schemas_for

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "re-audit/reproduction-tests")
)
import reaudit_helpers as H
import reauditlib as L

# SHA-256 over json.dumps(sorted(api)) from the published 0011 inventory.
# Includes argument names, types and all granted roles, not just function names.
OLD_DIGEST = "7c9bde64282940665e59d228e301be58221143b2bcb34c07c1f8355afd6c1b7f"
ADDED = {
    **{
        f"{schema}.materialize_split_{kind}": ["editor"]
        for schema, kinds in {
            "core": ["external_organization", "org_unit", "campus", "joint_agreement"],
            "prg": [
                "direction",
                "education_standard",
                "profile",
                "implementation",
                "joint_program",
            ],
            "cls": ["taxonomy_version", "taxonomy_category"],
        }.items()
        for kind in kinds
    },
    "ing.attach_run": ["editor", "importer", "reviewer"],
    "ext.put_revision": ["editor"],
    "ext.record_fields": ["importer"],
    "ext.accept_fields": ["editor"],
    "ext.describe": ["editor"],
}
ARG_TYPES = {
    "text",
    "text[]",
    "uuid",
    "uuid[]",
    "timestamp with time zone",
    "integer",
    "date",
    "boolean",
    "bigint",
    "numeric",
    "jsonb",
    "bytea",
}


def check_surface(api):
    old = []
    new = {}
    for schema, name, signature, roles, definer in api:
        key = f"{schema}.{name}"
        assert definer, key
        if key in ADDED:
            new[key] = roles
        else:
            old.append([key, signature, roles])
    assert new == ADDED, new
    assert hashlib.sha256(json.dumps(sorted(old)).encode()).hexdigest() == OLD_DIGEST, (
        "historical API or grants changed"
    )


def main():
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
        with db.admin(autocommit=True) as c:
            c.execute("""SET ROLE andromeda_db2_owner;
                SELECT ext.install('{"kind":"ext_probe","channel":"audit","version":1,
                    "fields":{"title":{"type":"text","evidence":"row"}}}'::jsonb);
                RESET ROLE""")
        with db.connect("editor", autocommit=True) as c:
            sample = c.execute(
                """SELECT ext.put_revision(%s,%s,'ext_probe','{"title":"Probe"}',
                  %s,%s,'probe',1)""",
                (
                    b["roles"]["editor"]["token"],
                    org,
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
                       array_agg(role ORDER BY role), p.prosecdef
                  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                  CROSS JOIN unnest(ARRAY['importer','editor','reviewer','reader','service']) role
                 WHERE n.nspname = ANY(%s::text[])
                   AND has_function_privilege('andromeda_db2_'||role,p.oid,'execute')
                 GROUP BY 1,2,3,5 ORDER BY 1,2,3""",
                (schemas_for(c),),
            ).fetchall()
        check_surface(api)
        with ExitStack() as stack:
            sessions = {
                k: stack.enter_context(db.connect(k, autocommit=True))
                for k in L.LOGIN_ROLES
            }
            for schema, name, signature, roles, _ in api:
                key = f"{schema}.{name}"
                assert key not in results, "review overloaded function"
                results[key] = {}
                args = [s.split(" ", 1) for s in signature.split(", ")]
                assert all(typ in ARG_TYPES for _, typ in args), (key, signature)
                assert (
                    key == "gov.current_epoch" or dict(args).get("p_token") == "text"
                ), key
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
                    if key == "ing.attach_run":
                        params["p_operation"] = {
                            "editor": "edit",
                            "importer": "ingest",
                            "reviewer": "decide",
                        }[role]
                    if schema == "ext":
                        params.update(
                            p_kind="ext_probe",
                            p_key="probe",
                            p_claims=Jsonb({}),
                            p_schema_version=1,
                            p_entity_id=None
                            if key == "ext.put_revision"
                            else sample["entity_id"],
                            p_version_id=sample["version_id"],
                            p_source_id=None,
                            p_change_id=None,
                            p_supersedes_version_id=None,
                            p_partners=[],
                            p_valid_from_open=False,
                            p_valid_to_open=False,
                            p_fields=Jsonb({"title": "Probe"}),
                            p_decision_id=b["prov"]["decision_id"],
                        )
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
                    if key in ("ext.record_fields", "ext.accept_fields"):
                        cases["foreign_missing"] = {"p_version_id": a["org_version_id"]}
                        cases["invalid_missing"] = {
                            "p_token": "invalid-session",
                            "p_version_id": a["org_version_id"],
                        }
                    if key in ("ext.describe", "ext.put_revision"):
                        cases["foreign_unknown"] = {"p_kind": "ext_missing"}
                        cases["invalid_unknown"] = {
                            "p_token": "invalid-session",
                            "p_kind": "ext_missing",
                        }
                    if key in (
                        "prv.canonical_history_checked",
                        "prv.canonical_version_at_checked",
                        "prv.accepted_fact_at_checked",
                        "idn.canonical_identity_checked",
                        "idn.resolve_identity_at_checked",
                        "idn.resolve_identity_targets_at_checked",
                    ):
                        kind_arg = (
                            "p_canonical_target_kind"
                            if key == "prv.accepted_fact_at_checked"
                            else "p_kind"
                        )
                        cases["foreign_unknown"] = {kind_arg: "ext_missing"}
                        cases["invalid_unknown"] = {
                            "p_token": "invalid-session",
                            kind_arg: "ext_missing",
                        }
                    if key == "ext.put_revision":
                        cases["foreign_partner"] = {
                            "p_organization_id": a["org_id"],
                            "p_partners": [org],
                            "p_observation_id": a["prov"]["observation_id"],
                            "p_decision_id": a["prov"]["decision_id"],
                        }
                    for case, overrides in cases.items():
                        params_case = params | overrides
                        values = [
                            params_case.get(k, org if typ == "uuid" else None)
                            for k, typ in args
                        ]
                        conn = sessions[role]
                        try:
                            with conn.transaction(force_rollback=True):
                                row = conn.execute(call, values).fetchone()
                                if row is None:
                                    outcome = "unexpected_empty_return"
                                    results[key][role][case] = outcome
                                    continue
                                value = row[0]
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
                    elif case in (
                        "invalid",
                        "principal_mismatch",
                        "invalid_missing",
                        "invalid_unknown",
                    ):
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
