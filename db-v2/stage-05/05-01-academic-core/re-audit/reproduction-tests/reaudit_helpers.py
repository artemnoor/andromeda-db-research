"""Independent re-audit helpers: public-API fixtures with mandatory receipts.

Builds on reauditlib's disposable PostgreSQL 16.12 harness.  Receipts are
created only through the product SQL API (record_claim / link_evidence /
accept_fact) using the predicate registry from the database, not via product
test helpers.
"""
from __future__ import annotations

import secrets
from typing import Iterable

import psycopg
from psycopg.types.json import Jsonb

import reauditlib as L


def record_receipts_for_refs(db: L.AuditDB, org: dict, refs: Iterable[tuple[str, str]],
                             *, key_prefix: str | None = None) -> int:
    """Create observation-bound claims/evidence/receipts for version entries in refs.

    Only predicates with a non-null field_key whose canonical value is non-null
    are recorded.  This mirrors the publication contract: null/unknown values
    are preserved as canonical fields but do not get a receipt.
    """
    org_id = org["org_id"]
    roles = org["roles"]
    prov = org["prov"]
    prefix = key_prefix or ("reaudit-" + secrets.token_hex(4))
    refs = [(k, str(r)) for k, r in refs]
    if not refs:
        return 0
    with db.admin() as admin:
        preds = admin.execute(
            """SELECT code, value_type, applicable_kinds, field_key
                 FROM prv.predicate WHERE field_key IS NOT NULL ORDER BY code"""
        ).fetchall()
        version_kinds = (
            "organization", "external_organization", "org_unit", "campus", "direction",
            "education_standard", "program", "profile", "implementation",
            "taxonomy_version", "taxonomy_category",
        )
        version_refs = [r for k, r in refs if k in version_kinds]
        catalog = {}
        if version_refs:
            for row in admin.execute(
                """SELECT kind, version_id, entity_id, canonical_json -> 'fields' AS fields
                     FROM prv.version_catalog WHERE version_id = ANY(%s::uuid[])""",
                (version_refs,),
            ).fetchall():
                catalog[(row[0], str(row[1]))] = (str(row[2]), row[3] or {})
    count = 0
    with db.connect("importer", autocommit=True) as imp, \
         db.connect("editor", autocommit=True) as ed:
        for kind, ref in refs:
            info = catalog.get((kind, ref))
            if not info:
                continue
            entity_id, fields = info
            for code, value_type, applicable, field_key in preds:
                if kind not in (applicable or []):
                    continue
                value = fields.get(field_key)
                if value is None:
                    continue
                text_v = str(value) if value_type == "text" else None
                num_v = value if value_type == "number" else None
                bool_v = value if value_type == "boolean" else None
                date_v = value if value_type == "date" else None
                json_v = Jsonb(value) if value_type == "json" else None
                claim_id = str(imp.execute(
                    """SELECT prv.record_claim(
                        p_token=>%s, p_organization_id=>%s::uuid, p_subject_kind=>%s,
                        p_subject_id=>%s::uuid, p_predicate=>%s,
                        p_value_text=>%s, p_value_number=>%s, p_value_boolean=>%s,
                        p_value_date=>%s, p_value_json=>%s, p_epistemic_status=>'known',
                        p_observation_id=>%s::uuid, p_version=>'v1')""",
                    (roles["importer"]["token"], org_id, kind, entity_id, code,
                     text_v, num_v, bool_v, date_v, json_v, prov["observation_id"]),
                ).fetchone()[0])
                imp.execute(
                    """SELECT prv.link_evidence(
                        p_token=>%s, p_organization_id=>%s::uuid, p_claim_id=>%s::uuid,
                        p_observation_id=>%s::uuid, p_fragment_id=>NULL,
                        p_evidence_role=>'supports', p_strength=>'primary',
                        p_quoted_text=>NULL, p_availability_status=>'available')""",
                    (roles["importer"]["token"], org_id, claim_id, prov["observation_id"]),
                )
                ed.execute(
                    """SELECT prv.accept_fact(
                        p_token=>%s, p_organization_id=>%s::uuid,
                        p_canonical_target_kind=>%s, p_canonical_target_id=>%s::uuid,
                        p_canonical_version_id=>%s::uuid, p_predicate=>%s,
                        p_claim_ids=>ARRAY[%s::uuid], p_scope_kind=>'organization',
                        p_scope_id=>%s::uuid, p_decision_id=>%s::uuid,
                        p_policy_ref=>'reaudit-independent-fixture',
                        p_idempotency_key=>%s)""",
                    (roles["editor"]["token"], org_id, kind, entity_id, ref, code,
                     claim_id, org_id, prov["decision_id"],
                     f"{prefix}:{kind}:{ref}:{code}"),
                )
                count += 1
    return count


def make_org(db: L.AuditDB, label: str, *, org_id: str | None = None,
             extra_permissions: dict[str, list[str]] | None = None) -> dict:
    org = db.setup_org(label=label, org_id=org_id, extra_permissions=extra_permissions)
    record_receipts_for_refs(db, org, [("organization", org["org_version_id"])],
                             key_prefix=f"reaudit-org-{label}-{secrets.token_hex(3)}")
    return org


def add_full_dataset(db: L.AuditDB, org: dict, *, label: str = "ds",
                     with_extra_program: bool = False,
                     with_second_unit: bool = False) -> dict:
    out = L.add_full_dataset(
        db, org, label=label, with_extra_program=with_extra_program,
        with_second_unit=with_second_unit,
    )
    record_receipts_for_refs(
        db, org, out["components"],
        key_prefix=f"reaudit-ds-{label}-{secrets.token_hex(3)}",
    )
    return out


def create_decision(db: L.AuditDB, org: dict, kind: str, label: str,
                    *, token: str | None = None, org_id: str | None = None) -> str:
    tok = token or org["roles"]["reviewer"]["token"]
    oid = org_id or org["org_id"]
    with db.connect("reviewer", autocommit=True) as rc:
        return str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,%s,ARRAY[%s]::text[],
                'reaudit decision','{}'::text[],NULL,NULL,%s)""",
            (tok, oid, kind, label, f"reaudit-dec-{kind}-{label}-{secrets.token_hex(3)}"),
        ).fetchone()[0])


def publish_release(db: L.AuditDB, org: dict, refs: Iterable[tuple[str, str]], *,
                    key: str, activate: bool = True,
                    bounded_criteria: dict | None = None,
                    editor_token: str | None = None,
                    editor_org_id: str | None = None,
                    reviewer_token: str | None = None,
                    decision_org_id: str | None = None,
                    policy_key: str = "academic-core-05.1",
                    policy_version: str = "1",
                    decision_kind: str = "publish",
                    idempotency_key: str | None = None,
                    release_key: str | None = None) -> dict:
    org_id = org["org_id"]
    roles = org["roles"]
    e_tok = editor_token or roles["editor"]["token"]
    r_tok = reviewer_token or roles["reviewer"]["token"]
    e_org = editor_org_id or org_id
    d_org = decision_org_id or org_id
    rkey = release_key or key
    refs = [(k, str(r)) for k, r in refs]
    with db.connect("editor", autocommit=True) as ec, \
         db.connect("reviewer", autocommit=True) as rc:
        release_id = str(ec.execute(
            """SELECT pub.create_release(%s,%s::uuid,'academic',%s,NULL,NULL,%s)""",
            (e_tok, e_org, rkey, idempotency_key),
        ).fetchone()[0])
        if bounded_criteria is not None:
            ec.execute(
                "SELECT pub.set_release_coverage(%s,%s::uuid,'bounded',%s::jsonb)",
                (e_tok, release_id, Jsonb(bounded_criteria)),
            )
        for kind, ref in refs:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (e_tok, release_id, kind, ref))
        decision_id = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,%s,ARRAY[%s]::text[],%s,'{}'::text[],NULL,NULL,%s)""",
            (r_tok, d_org, decision_kind, rkey,
             f"Reaudit publication decision for {rkey}",
             f"reaudit-pubdec-{rkey}-{secrets.token_hex(3)}"),
        ).fetchone()[0])
        validation = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,%s,%s,%s::uuid,NULL)",
            (r_tok, release_id, policy_key, policy_version, decision_id),
        ).fetchone()[0]
        activation = None
        if activate and validation.get("status") == "passed":
            activation = ec.execute(
                "SELECT pub.activate_release(%s,%s::uuid,'reaudit activation',NULL)",
                (e_tok, release_id),
            ).fetchone()[0]
    return {"release_id": release_id, "decision_id": decision_id,
            "validation": validation, "activation": activation}


def grant_all(db: L.AuditDB, org_id: str, actor_id: str, permission: str, *,
              organization_scope: str | None = None, module_scope: str = "unrestricted",
              object_scope: str = "unrestricted", operation_scope: str | None = None,
              release_scope: str = "unrestricted",
              data_status_scope: str = "unrestricted",
              valid_from=None, valid_to=None) -> str:
    with db.admin() as admin:
        gid = db.insert_grant(
            admin, organization_id=org_id, actor_id=actor_id, permission=permission,
            module_scope=module_scope, object_scope=object_scope,
            operation_scope=operation_scope or f"explicit:{permission}",
            release_scope=release_scope, data_status_scope=data_status_scope,
            organization_scope=organization_scope or f"explicit:{org_id}",
            valid_from=valid_from, valid_to=valid_to,
        )
        admin.commit()
    return gid


def error_of(fn):
    try:
        fn()
    except psycopg.Error as exc:
        return exc
    return None
