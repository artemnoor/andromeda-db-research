"""Independent provenance audit on the real pinned BMSTU public slice."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
TESTS = Path(__file__).resolve().parents[1] / "reproduction-tests"
sys.path.insert(0, str(TESTS))

import psycopg
from psycopg.types.json import Jsonb
import reauditlib as L
import reaudit_helpers as H


def main():
    product = L.product_root()
    sys.path.insert(0, str(product / "backend" / "db_v2"))
    from andromeda_db2.adapters.bmstu import (
        BMSTU_ORGANIZATION_ID, DATA_PATHS, import_academic_slice, load_bundle,
        roundtrip_check,
    )
    env = L.AuditEnv()
    out = {}
    try:
        db = env.new_db()
        org_id = BMSTU_ORGANIZATION_ID
        roles = db.setup_org_roles(
            org_id, label="provenance-audit", permissions={
                "importer": ["ingest"], "editor": ["edit", "publish"],
                "reviewer": ["decide"], "reader": ["read"],
            },
        )
        with db.connect("importer", autocommit=True) as imp, \
             db.connect("editor", autocommit=True) as ed, \
             db.connect("reviewer", autocommit=True) as rev:
            report = import_academic_slice(
                product_root=product,
                importer_conn=imp, importer_token=roles["importer"]["token"],
                editor_conn=ed, editor_token=roles["editor"]["token"],
                reviewer_conn=rev, reviewer_token=roles["reviewer"]["token"],
                org_id=org_id, activate_reader=False,
            )
        refs = [(c["kind"], c["ref"]) for c in report["components"]]
        published = H.publish_release(
            db, {"org_id": org_id, "roles": roles}, refs,
            key="provenance-audit-release", activate=True,
            editor_token=roles["editor"]["token"],
            reviewer_token=roles["reviewer"]["token"],
            decision_org_id=org_id,
        )
        val = published["validation"]
        assert val["status"] == "passed", val
        rid = published["release_id"]
        bundle = load_bundle(product, strict_git=False)
        raw_lines = {}
        for family, rel in DATA_PATHS.items():
            raw_lines[family] = (product / rel).read_text(encoding="utf-8-sig").splitlines()
        with db.admin() as admin:
            q = lambda sql, *p: admin.execute(sql, p).fetchone()[0]
            counts = {
                "source_rows_total": report["counts"]["source_rows_total"],
                "canonical_total": report["counts"]["canonical_total"],
                "quarantined_total": report["counts"]["quarantined_total"],
                "observations": q("SELECT count(*) FROM prv.observation"),
                "claims": q("SELECT count(*) FROM prv.claim"),
                "evidence_links": q("SELECT count(*) FROM prv.evidence_link"),
                "accepted_facts": q("SELECT count(*) FROM prv.accepted_fact"),
                "accepted_fact_claims": q("SELECT count(*) FROM prv.accepted_fact_claim"),
                "accepted_fact_scopes": q("SELECT count(*) FROM prv.accepted_fact_scope"),
                "external_identifiers": q("SELECT count(*) FROM idn.external_identifier"),
                "relations": q("SELECT count(*) FROM core.org_relation"),
                "taxonomy_versions": q("SELECT count(*) FROM cls.taxonomy_version"),
                "taxonomy_categories": q("SELECT count(*) FROM cls.taxonomy_category"),
                "release_entries": q("SELECT count(*) FROM pub.release_manifest_entry WHERE release_id=%s::uuid", rid),
                "activation_id": q("SELECT id FROM pub.release_activation WHERE release_id=%s::uuid AND status='active'", rid),
            }
            # All receipt rows pass the database assert_receipt validator.
            checked = admin.execute(
                "SELECT count(*) FROM (SELECT prv.assert_receipt(id) FROM prv.accepted_fact) s"
            ).fetchone()[0]
            chain_ok = q(
                """SELECT count(*) FROM prv.accepted_fact af
                   WHERE af.status='accepted'
                     AND EXISTS (SELECT 1 FROM prv.accepted_fact_claim ac WHERE ac.accepted_fact_id=af.id)
                     AND NOT EXISTS (
                       SELECT 1 FROM prv.accepted_fact_claim ac
                       JOIN prv.claim c ON c.id=ac.claim_id
                       LEFT JOIN prv.observation o ON o.id=c.observation_id
                       WHERE ac.accepted_fact_id=af.id AND (
                         c.subject_kind <> af.canonical_target_kind
                         OR c.subject_id <> af.canonical_target_id
                         OR c.predicate <> af.predicate
                         OR c.organization_id IS DISTINCT FROM af.organization_id
                         OR c.claim_status NOT IN ('candidate','accepted')
                         OR o.id IS NULL OR o.extraction_status <> 'ok'
                         OR o.organization_id IS DISTINCT FROM af.organization_id
                         OR NOT EXISTS (
                           SELECT 1 FROM prv.evidence_link el
                            WHERE el.claim_id=c.id AND el.observation_id=c.observation_id
                              AND el.organization_id=af.organization_id
                              AND el.availability_status='available')
                         OR prv.claim_value_json(c.id) IS DISTINCT FROM
                            prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate)
                       )
                     )
                     AND af.value_digest = prv.json_digest(
                         prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate))
                """
            )
            out["counts"] = counts
            out["all_receipts_assert_receipt_checked"] = checked
            out["complete_chain_count"] = chain_ok
            out["bundle_digest"] = report["bundle_digest"]
            out["manifest_digest"] = val["manifest_digest"]
            out["roundtrip"] = roundtrip_check(admin, org_id, bundle, report)
            out["unknowns_preserved"] = {
                "implementation_study_form_null_not_stated": q(
                    "SELECT count(*) FROM prg.implementation_version WHERE study_form IS NULL AND study_form_status='not_stated'"
                ),
                "implementation_language_null_not_stated": q(
                    "SELECT count(*) FROM prg.implementation_version WHERE language IS NULL AND language_status='not_stated'"
                ),
                "implementation_standard_null_unverified": q(
                    "SELECT count(*) FROM prg.implementation_version WHERE standard_id IS NULL AND standard_state='unverified'"
                ),
                "implementation_campus_unverified": q(
                    "SELECT count(*) FROM prg.implementation_version WHERE campus_state='unverified'"
                ),
                "program_first_admission_year_null": q(
                    "SELECT count(*) FROM prg.program_version WHERE first_admission_year IS NULL"
                ),
                "program_status_unknown": q(
                    "SELECT count(*) FROM prg.program_version WHERE status='unknown'"
                ),
                "direction_level_not_stated": q(
                    "SELECT count(*) FROM prg.direction_version WHERE level_code='not_stated'"
                ),
                "direction_status_unknown": q(
                    "SELECT count(*) FROM prg.direction_version WHERE status='unknown'"
                ),
                "profile_code_null_not_stated": q(
                    "SELECT count(*) FROM prg.profile_version WHERE profile_code IS NULL AND profile_code_status='not_stated'"
                ),
                "org_unit_code_null_not_stated": q(
                    "SELECT count(*) FROM core.org_unit_version WHERE official_code IS NULL AND official_code_status='not_stated'"
                ),
                "unit_unknown_administrative_parent": q(
                    "SELECT count(*) FROM core.org_relation WHERE relation_kind='administrative_subordination' AND target_unknown=true AND to_id IS NULL"
                ),
                "quarantine_rows": q("SELECT count(*) FROM ing.quarantine_item"),
                "quarantine_reasons": {
                    r[0]: r[1] for r in admin.execute(
                        "SELECT reason, count(*) FROM ing.quarantine_item GROUP BY reason ORDER BY reason"
                    ).fetchall()
                },
            }
            # Sample trace across every component kind that has receipts.
            kinds = [r[0] for r in admin.execute(
                """SELECT DISTINCT af.canonical_target_kind FROM prv.accepted_fact af
                   WHERE af.status='accepted' ORDER BY 1"""
            ).fetchall()]
            samples = []
            for kind in kinds:
                row = admin.execute(
                    """SELECT af.id, af.canonical_target_kind, af.canonical_target_id,
                              af.canonical_version_id, af.predicate, af.value_type, af.value_digest,
                              af.organization_id, af.decision_id, af.policy_ref,
                              c.id, c.subject_kind, c.subject_id, c.predicate,
                              c.value_text, c.value_number, c.value_boolean, c.value_date, c.value_json,
                              o.id, o.raw_value, o.extraction_status, o.epistemic_status,
                              o.dataset_name, f.locator_type, f.locator_value,
                              a.id, a.sha256, a.payload, s.source_key,
                              d.decision_kind, d.status, d.organization_id, d.rationale,
                              el.id, el.evidence_role, el.availability_status,
                              prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate),
                              prv.json_digest(prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate)),
                              prv.claim_value_json(c.id),
                              e.content_digest, pub.manifest_content(e.component_kind, e.row_version_ref),
                              prv.canonical_entity(af.canonical_target_kind, af.canonical_version_id),
                              e.row_version_ref, e.component_kind
                         FROM prv.accepted_fact af
                         JOIN prv.accepted_fact_claim ac ON ac.accepted_fact_id=af.id
                         JOIN prv.claim c ON c.id=ac.claim_id
                         JOIN prv.observation o ON o.id=c.observation_id
                         JOIN prv.document_fragment f ON f.id=o.fragment_id
                         JOIN prv.source_artifact a ON a.id=o.artifact_id
                         JOIN prv.source s ON s.id=a.source_id
                         JOIN gov.editorial_decision d ON d.id=af.decision_id
                         JOIN prv.evidence_link el ON el.claim_id=c.id AND el.observation_id=o.id
                         JOIN pub.release_manifest_entry e ON e.release_id=%s::uuid
                           AND e.component_kind=af.canonical_target_kind
                           AND e.row_version_ref=af.canonical_version_id
                        WHERE af.canonical_target_kind=%s AND af.status='accepted'
                        ORDER BY af.predicate, af.id LIMIT 1""",
                    (rid, kind),
                ).fetchone()
                assert row is not None, kind
                (af_id, target_kind, target_id, version_id, predicate, value_type, value_digest,
                 af_org, decision_id, policy_ref, claim_id, claim_subject_kind, claim_subject_id,
                 claim_predicate, v_text, v_num, v_bool, v_date, v_json, obs_id, raw_value,
                 extraction_status, epistemic_status, dataset_name, locator_type, locator_value,
                 artifact_id, artifact_sha, payload, source_key, decision_kind, decision_status,
                 decision_org, rationale, evidence_id, evidence_role, evidence_availability,
                 canonical_value, expected_digest, claim_value, entry_content_digest,
                 manifest_content, canonical_entity_id, entry_ref, entry_kind) = row
                dataset = dataset_name
                family = dataset.split(":", 1)[1] if dataset.startswith("bmstu-2026:") else None
                if family is not None and locator_type == "line":
                    raw_match = raw_lines[family][int(locator_value) - 1] == raw_value
                elif locator_type == "file":
                    raw_match = (product / locator_value).read_text(encoding="utf-8") == raw_value
                else:
                    raw_match = False
                # Verify manifest content digest matches stored entry digest and canonical value.
                manifest_digest_ok = admin.execute(
                    "SELECT prv.json_digest(pub.manifest_content(%s,%s::uuid)) = %s",
                    (entry_kind, entry_ref, entry_content_digest),
                ).fetchone()[0]
                payload_sha_ok = hashlib.sha256(payload).hexdigest() == artifact_sha
                subject_identity_ok = (
                    claim_subject_kind == target_kind and str(claim_subject_id) == str(target_id)
                    and str(target_id) == str(canonical_entity_id)
                )
                samples.append({
                    "kind": kind,
                    "predicate": predicate,
                    "value_type": value_type,
                    "canonical_value": canonical_value,
                    "value_digest": value_digest,
                    "value_digest_valid": value_digest == expected_digest,
                    "subject_identity_ok": subject_identity_ok,
                    "claim_id": str(claim_id),
                    "claim_predicate": claim_predicate,
                    "claim_value_matches_canonical": claim_value == canonical_value,
                    "observation_id": str(obs_id),
                    "observation_extraction_status": extraction_status,
                    "observation_epistemic_status": epistemic_status,
                    "dataset_name": dataset_name,
                    "locator_type": locator_type,
                    "locator_value": locator_value,
                    "source_key": source_key,
                    "artifact_sha256_matches_payload": payload_sha_ok,
                    "raw_value_matches_source_line": raw_match,
                    "raw_value_excerpt": (raw_value or "")[:140],
                    "evidence_role": evidence_role,
                    "evidence_availability": evidence_availability,
                    "decision_kind": decision_kind,
                    "decision_status": decision_status,
                    "decision_organization_matches": str(decision_org) == str(af_org),
                    "policy_ref": policy_ref,
                    "receipt_id": str(af_id),
                    "receipt_scope_ok": admin.execute(
                        "SELECT EXISTS (SELECT 1 FROM prv.accepted_fact_scope s WHERE s.accepted_fact_id=%s::uuid AND s.scope_kind='organization' AND s.scope_id=%s::uuid)",
                        (af_id, af_org),
                    ).fetchone()[0],
                    "manifest_entry_content_digest_matches": manifest_digest_ok,
                    "canonical_target_kind": target_kind,
                    "canonical_target_id": str(target_id),
                    "canonical_version_id": str(version_id),
                })
            out["sample_traces"] = samples
            # Components/receipts coverage breakdown.
            kind_rows = admin.execute(
                """SELECT e.component_kind, count(DISTINCT e.id) AS entries,
                          count(DISTINCT CASE WHEN af.id IS NOT NULL THEN e.id END) AS entries_with_receipts
                     FROM pub.release_manifest_entry e
                     LEFT JOIN prv.accepted_fact af
                       ON af.canonical_target_kind=e.component_kind
                      AND af.canonical_version_id=e.row_version_ref
                      AND af.status='accepted'
                    WHERE e.release_id=%s::uuid
                    GROUP BY e.component_kind ORDER BY e.component_kind""",
                (rid,),
            ).fetchall()
            out["entries_by_kind"] = [
                {"kind": r[0], "entries": r[1], "entries_with_any_receipt": r[2]}
                for r in kind_rows
            ]
            # Predicate coverage by kind.
            pred_rows = admin.execute(
                """SELECT af.canonical_target_kind, count(*), count(DISTINCT af.predicate)
                     FROM prv.accepted_fact af WHERE af.status='accepted'
                    GROUP BY 1 ORDER BY 1"""
            ).fetchall()
            out["receipts_by_kind"] = [
                {"kind": r[0], "receipts": r[1], "distinct_predicates": r[2]} for r in pred_rows
            ]
            # Non-null canonical fields not covered by a predicate registry entry.
            uncov = {}
            version_kinds = ("organization", "external_organization", "org_unit", "campus", "direction",
                             "education_standard", "program", "profile", "implementation",
                             "taxonomy_version", "taxonomy_category")
            pred_by_kind = {}
            for code, vtype, kinds_arr, field_key in admin.execute(
                "SELECT code, value_type, applicable_kinds, field_key FROM prv.predicate WHERE field_key IS NOT NULL"
            ).fetchall():
                for k in kinds_arr:
                    pred_by_kind.setdefault(k, {})[field_key] = code
            for kind in version_kinds:
                fields = admin.execute(
                    """SELECT canonical_json -> 'fields' FROM prv.version_catalog
                       WHERE kind=%s AND version_id = ANY(%s::uuid[])""",
                    (kind, [r[1] for r in refs if r[0] == kind]),
                ).fetchall()
                field_counts = {}
                for (fj,) in fields:
                    for k, v in (fj or {}).items():
                        if v is None or v == "null":
                            continue
                        if k not in pred_by_kind.get(kind, {}):
                            field_counts[k] = field_counts.get(k, 0) + 1
                if field_counts:
                    uncov[kind] = field_counts
            out["non_null_canonical_fields_without_predicate_receipt"] = uncov
            out["no_predicate_component_kinds"] = sorted(
                r[0] for r in admin.execute(
                    """SELECT DISTINCT e.component_kind FROM pub.release_manifest_entry e
                        WHERE e.release_id=%s::uuid AND NOT EXISTS (
                          SELECT 1 FROM prv.predicate p WHERE e.component_kind = ANY(p.applicable_kinds)
                            AND p.field_key IS NOT NULL) ORDER BY 1""",
                    (rid,),
                ).fetchall()
            )
            # Active release read proves manifest/receipt path exposed to reader.
            with db.connect("reader", autocommit=True) as rc:
                active = rc.execute(
                    "SELECT pub.read_active_release(%s,%s::uuid,'academic')",
                    (roles["reader"]["token"], org_id),
                ).fetchone()[0]
            out["active_release_read"] = {
                "id": active["id"],
                "coverage_kind": active["coverage"]["kind"],
                "entries": len(active["entries"]),
            }
    finally:
        env.close()
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
