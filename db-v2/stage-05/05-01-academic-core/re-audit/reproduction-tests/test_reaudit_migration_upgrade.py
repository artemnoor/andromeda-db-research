"""Independent re-audit migration test: full legacy 0005 state -> 0006 upgrade.

Represents a real pre-remediation installation: full BMSTU import on 0005,
draft/validated/historical/retracted/active legacy releases, quarantine rows,
and an ambiguous legacy claim with two organization scopes.
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import secrets
import subprocess
import sys
from collections import Counter
from pathlib import Path

import psycopg
import pytest
from psycopg.types.json import Jsonb

import reauditlib as L
import reaudit_helpers as H

BASELINE_COMMIT = "8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a"


def _run_alembic(migrator_dsn: str, database: str, target: str) -> None:
    root = L.product_root() / "backend" / "db_v2"
    env = os.environ.copy()
    env.update({
        "ANDROMEDA_DB2_ENVIRONMENT": "test",
        "ANDROMEDA_DB2_EXPECTED_DATABASE": database,
        "ANDROMEDA_DB2_URL": migrator_dsn,
        "PYTHONUTF8": "1",
        "PYTHONPATH": str(root),
    })
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(root / "alembic.ini"), "upgrade", target],
        cwd=str(root), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
    )
    assert r.returncode == 0, r.stdout[-2000:] + "\n" + r.stderr[-4000:]


def _schema_fingerprint(admin_dsn: str) -> dict:
    with psycopg.connect(admin_dsn) as c:
        schemas = ["gov", "ing", "idn", "prv", "core", "cls", "prg", "pub", "db2_meta"]
        out = {
            "tables": [r[0] for r in c.execute(
                """SELECT n.nspname||'.'||cl.relname FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                   WHERE cl.relkind IN ('r','v') AND n.nspname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
            "columns": [r[0] for r in c.execute(
                """SELECT n.nspname||'.'||cl.relname||'.'||a.attname||':'||format_type(a.atttypid,a.atttypmod)||':'||a.attnotnull::text
                   FROM pg_attribute a JOIN pg_class cl ON cl.oid=a.attrelid JOIN pg_namespace n ON n.oid=cl.relnamespace
                   WHERE cl.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
                     AND n.nspname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
            "constraints": [r[0] for r in c.execute(
                """SELECT n.nspname||'.'||cl.relname||':'||pc.conname||':'||pc.contype::text||':'||pg_get_constraintdef(pc.oid)
                   FROM pg_constraint pc JOIN pg_class cl ON cl.oid=pc.conrelid JOIN pg_namespace n ON n.oid=cl.relnamespace
                   WHERE n.nspname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
            "indexes": [r[0] for r in c.execute(
                """SELECT schemaname||'.'||indexname||':'||indexdef FROM pg_indexes
                   WHERE schemaname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
            "functions": [r[0] for r in c.execute(
                """SELECT n.nspname||'.'||p.proname||'('||pg_get_function_identity_arguments(p.oid)||')'
                   FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                   WHERE n.nspname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
            "triggers": [r[0] for r in c.execute(
                """SELECT n.nspname||'.'||cl.relname||':'||t.tgname||':'||t.tgenabled::text
                   FROM pg_trigger t JOIN pg_class cl ON cl.oid=t.tgrelid JOIN pg_namespace n ON n.oid=cl.relnamespace
                   WHERE NOT t.tgisinternal AND n.nspname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
            "rls": [r[0] for r in c.execute(
                """SELECT n.nspname||'.'||cl.relname||':'||cl.relrowsecurity::text||':'||cl.relforcerowsecurity::text
                   FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                   WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[]) ORDER BY 1""",
                (schemas,),
            ).fetchall()],
        }
        return {k: hashlib.sha256("\n".join(v).encode()).hexdigest() for k, v in out.items()}


def _load_baseline_adapter(product_root: Path, tmp_path: Path):
    src = subprocess.check_output(
        ["git", "-C", str(product_root), "show",
         f"{BASELINE_COMMIT}:backend/db_v2/andromeda_db2/adapters/bmstu.py"]
    )
    mod_path = tmp_path / "baseline_bmstu.py"
    mod_path.write_bytes(src)
    spec = importlib.util.spec_from_file_location("reaudit_baseline_bmstu", str(mod_path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["reaudit_baseline_bmstu"] = mod
    spec.loader.exec_module(mod)
    root = tmp_path / "baseline_root"
    for rel in mod.PINNED_FILES:
        blob = subprocess.check_output(
            ["git", "-C", str(product_root), "show", f"{BASELINE_COMMIT}:{rel}"]
        )
        if rel.endswith(".py"):
            # The pre-remediation Windows checkout pinned CRLF working-copy hashes.
            blob = blob.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
    return mod, root


def test_reaudit_migration_0005_to_0006_full_legacy_states_and_ambiguity(audit_env, tmp_path):
    product_root = L.product_root()
    sys.path.insert(0, str(product_root / "backend" / "db_v2"))
    from andromeda_db2.bootstrap import bootstrap_database, create_test_login
    old_bmstu, baseline_root = _load_baseline_adapter(product_root, tmp_path)
    bundle = old_bmstu.load_bundle(baseline_root, strict_git=False)
    db_name = "andromeda_db2_test_reaudit_upg_" + secrets.token_hex(3)
    with psycopg.connect(audit_env.admin_postgres, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
    info = bootstrap_database(audit_env.admin_postgres, db_name, "test", secrets.token_urlsafe(24))
    _run_alembic(info["migrator_dsn"], db_name, "0005_publication")
    admin_db = psycopg.conninfo.make_conninfo(audit_env.admin_postgres, dbname=db_name)
    for key, login in L.LOGIN_ROLES.items():
        create_test_login(audit_env.admin_postgres, db_name, login, L.GROUP_FOR_ROLE[key], L.PASSWORDS[key])
    db = L.AuditDB(db_name, admin_db, audit_env.admin_postgres, audit_env.cluster)
    try:
        bmstu_org = old_bmstu.BMSTU_ORGANIZATION_ID
        roles = db.setup_org_roles(bmstu_org, label="legacy-bmstu", permissions={
            "importer": ["ingest"], "editor": ["edit", "publish"],
            "reviewer": ["decide"], "reader": ["read"],
        })
        with db.connect("importer", autocommit=True) as imp, \
             db.connect("editor", autocommit=True) as ed, \
             db.connect("reviewer", autocommit=True) as rev:
            report = old_bmstu.import_academic_slice(
                product_root=baseline_root, importer_conn=imp,
                importer_token=roles["importer"]["token"],
                editor_conn=ed, editor_token=roles["editor"]["token"],
                reviewer_conn=rev, reviewer_token=roles["reviewer"]["token"],
                org_id=bmstu_org, strict_git=False, activate_reader=False,
            )
        components = [(c["kind"], c["ref"]) for c in report["components"]]
        assert len(components) == 1479
        assert report["counts"]["canonical_total"] == 389
        assert report["counts"]["quarantined_total"] == 21
        e_tok = roles["editor"]["token"]
        r_tok = roles["reviewer"]["token"]
        rd_tok = roles["reader"]["token"]

        def make_legacy_release(key, validate=False, activate=False, retract=False):
            with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
                rid = str(ec.execute(
                    "SELECT pub.create_release(%s,%s::uuid,'academic',%s,%s,NULL,%s)",
                    (e_tok, bmstu_org, key, report["bundle_digest"], f"create-{key}"),
                ).fetchone()[0])
                for kind, ref in components:
                    ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                               (e_tok, rid, kind, ref))
                dec = str(rc.execute(
                    """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY[%s]::text[],
                        'legacy release','{}'::text[],NULL,NULL,%s)""",
                    (r_tok, bmstu_org, key, f"dec-{key}"),
                ).fetchone()[0])
                val = None
                if validate or activate or retract:
                    val = rc.execute(
                        "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
                        (r_tok, rid, dec),
                    ).fetchone()[0]
                act = None
                if activate and val.get("status") == "passed":
                    act = ec.execute(
                        "SELECT pub.activate_release(%s,%s::uuid,'legacy activation',NULL)",
                        (e_tok, rid),
                    ).fetchone()[0]
                ret = None
                if retract:
                    rdec = str(rc.execute(
                        """SELECT gov.create_decision(%s,%s::uuid,'retract',ARRAY[%s]::text[],
                            'legacy retract','{}'::text[],NULL,NULL,%s)""",
                        (r_tok, bmstu_org, key, f"rdec-{key}"),
                    ).fetchone()[0])
                    ret = ec.execute(
                        "SELECT pub.retract_release(%s,%s::uuid,'legacy retract',%s::uuid,NULL)",
                        (e_tok, rid, rdec),
                    ).fetchone()[0]
            return rid, val, act, ret

        legacy = {}
        rid, _, _, _ = make_legacy_release("legacy-draft")
        legacy["draft"] = rid
        rid, val, _, _ = make_legacy_release("legacy-validated", validate=True)
        assert val["status"] == "passed"
        legacy["validated"] = rid
        rid, val, act, _ = make_legacy_release("legacy-historical", validate=True, activate=True)
        assert val["status"] == "passed" and act["release_id"] == rid
        legacy["historical"] = rid
        rid, val, act, ret = make_legacy_release("legacy-retracted", validate=True, activate=True, retract=True)
        assert val["status"] == "passed" and ret
        legacy["retracted"] = rid
        rid, val, act, _ = make_legacy_release("legacy-active", validate=True, activate=True)
        assert val["status"] == "passed" and act["release_id"] == rid
        legacy["active"] = rid
        # Ambiguous legacy claim with two organization scopes.
        org_b = db.setup_org(label="legacy-b")
        with db.admin() as admin:
            program_id = str(admin.execute("SELECT id FROM prg.program LIMIT 1").fetchone()[0])
            obs_id = str(admin.execute(
                """SELECT observation_id FROM prv.version_catalog
                   WHERE kind='program' AND entity_id=%s::uuid LIMIT 1""",
                (program_id,),
            ).fetchone()[0])
        with db.connect("importer", autocommit=True) as imp:
            claim_id = str(imp.execute(
                """SELECT prv.record_claim(%s,%s::uuid,'program',%s::uuid,'program.name',
                    'legacy ambiguous claim',NULL,NULL,NULL,NULL,'known',%s::uuid,'v1')""",
                (roles["importer"]["token"], bmstu_org, program_id, obs_id),
            ).fetchone()[0])
            imp.execute(
                """SELECT prv.link_evidence(%s,%s::uuid,%s::uuid,%s::uuid,NULL,'supports','primary',NULL,'available')""",
                (roles["importer"]["token"], bmstu_org, claim_id, obs_id),
            )
        with db.admin() as admin:
            admin.execute(
                """INSERT INTO prv.claim_scope(claim_id, scope_kind, scope_id)
                   VALUES (%s::uuid,'organization',%s::uuid) ON CONFLICT DO NOTHING""",
                (claim_id, org_b["org_id"]),
            )
            admin.commit()
            before = admin.execute(
                """SELECT (SELECT count(*) FROM core.organization), (SELECT count(*) FROM core.org_unit),
                          (SELECT count(*) FROM prg.direction), (SELECT count(*) FROM prg.program),
                          (SELECT count(*) FROM prg.profile), (SELECT count(*) FROM prg.implementation),
                          (SELECT count(*) FROM core.org_relation), (SELECT count(*) FROM ing.quarantine_item),
                          (SELECT count(*) FROM prv.observation), (SELECT count(*) FROM cls.taxonomy_version),
                          (SELECT count(*) FROM cls.taxonomy_category), (SELECT count(*) FROM idn.external_identifier),
                          (SELECT count(*) FROM pub.release), (SELECT count(*) FROM pub.release_manifest_entry),
                          (SELECT count(*) FROM pub.release_activation)"""
            ).fetchone()
            before_prog_hash = admin.execute(
                "SELECT md5(string_agg(version_id::text||name, ',' ORDER BY version_id)) FROM prg.program_version"
            ).fetchone()[0]
        # Upgrade 0005 -> 0006 (head).
        _run_alembic(info["migrator_dsn"], db_name, "head")
        with db.admin() as admin:
            after = admin.execute(
                """SELECT (SELECT count(*) FROM core.organization), (SELECT count(*) FROM core.org_unit),
                          (SELECT count(*) FROM prg.direction), (SELECT count(*) FROM prg.program),
                          (SELECT count(*) FROM prg.profile), (SELECT count(*) FROM prg.implementation),
                          (SELECT count(*) FROM core.org_relation), (SELECT count(*) FROM ing.quarantine_item),
                          (SELECT count(*) FROM prv.observation), (SELECT count(*) FROM cls.taxonomy_version),
                          (SELECT count(*) FROM cls.taxonomy_category), (SELECT count(*) FROM idn.external_identifier),
                          (SELECT count(*) FROM pub.release), (SELECT count(*) FROM pub.release_manifest_entry),
                          (SELECT count(*) FROM pub.release_activation)"""
            ).fetchone()
            after_prog_hash = admin.execute(
                "SELECT md5(string_agg(version_id::text||name, ',' ORDER BY version_id)) FROM prg.program_version"
            ).fetchone()[0]
            assert after == before
            assert after_prog_hash == before_prog_hash
            assert admin.execute("SELECT count(*) FROM ing.quarantine_item").fetchone()[0] == 21
            triggers = admin.execute(
                """SELECT c.relname, t.tgname, t.tgenabled::text
                   FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
                   JOIN pg_namespace n ON n.oid=c.relnamespace
                   WHERE n.nspname='prv' AND NOT t.tgisinternal
                     AND c.relname IN ('source','source_artifact','document','document_edition',
                                       'document_fragment','observation','claim','evidence_link')
                   ORDER BY 1,2"""
            ).fetchall()
            assert len(triggers) >= 8 and all(r[2] == "O" for r in triggers), triggers
            legacy_rows = {
                r[1]: r for r in admin.execute(
                    """SELECT id, release_key, status, coverage_kind, coverage_criteria
                       FROM pub.release ORDER BY release_key"""
                ).fetchall()
            }
            for key in ("legacy-draft", "legacy-validated", "legacy-historical",
                        "legacy-retracted", "legacy-active"):
                assert legacy_rows[key][3] == "legacy_undeclared", key
                assert legacy_rows[key][4] == {}
            assert legacy_rows["legacy-draft"][2] == "draft"
            assert legacy_rows["legacy-retracted"][2] == "retracted"
            report_rows = admin.execute(
                """SELECT check_name, table_name, affected_rows, details
                   FROM db2_meta.remediation_0006_report ORDER BY id"""
            ).fetchall()
            legacy_report = [r for r in report_rows if r[0] == "legacy_release_coverage_undeclared"]
            assert legacy_report and legacy_report[0][2] >= 5
            unresolved_tables = {r[1] for r in report_rows if r[0] == "unresolved_organization_id"}
            assert "prv.observation" in unresolved_tables, unresolved_tables
            # Ambiguous claim with two org scopes is silently assigned one org (defect),
            # while the linked observation becomes ambiguous and stays NULL/reported.
            claim_org = admin.execute(
                "SELECT organization_id FROM prv.claim WHERE id=%s::uuid", (claim_id,)
            ).fetchone()[0]
            assert str(claim_org) in {bmstu_org, org_b["org_id"]}
            unresolved_claim = admin.execute(
                """SELECT count(*) FROM db2_meta.remediation_0006_report
                   WHERE check_name='unresolved_organization_id' AND table_name='prv.claim'"""
            ).fetchone()[0]
            assert unresolved_claim == 0
            assert admin.execute(
                "SELECT organization_id FROM prv.observation WHERE id=%s::uuid", (obs_id,)
            ).fetchone()[0] is None
            # Old stored entry digest used recorded_at; new manifest_content strips it -> mismatch.
            entry = admin.execute(
                """SELECT e.component_kind, e.row_version_ref, e.content_digest,
                          prv.json_digest(pub.manifest_content(e.component_kind,e.row_version_ref))
                   FROM pub.release_manifest_entry e
                   WHERE e.release_id=%s::uuid AND e.component_kind='program' LIMIT 1""",
                (legacy["validated"],),
            ).fetchone()
            assert entry[2] != entry[3]
        # Fail-closed provenance guard rejects the unresolved legacy observation.
        with db.admin() as admin:
            exc_prov = H.error_of(lambda: admin.execute(
                "SELECT prv.require_provenance(%s::uuid,%s::uuid,%s::uuid,clock_timestamp())",
                (obs_id, report["decision_id"], bmstu_org),
            ))
            assert exc_prov is not None and "scope_mismatch" in (
                (exc_prov.diag.message_primary or "") + (exc_prov.diag.message_detail or "")
            )
        # Normative handling after upgrade.
        # Draft legacy release can declare coverage, but revalidation still fails digest/receipts.
        with db.connect("editor", autocommit=True) as ec:
            declared = ec.execute(
                "SELECT pub.set_release_coverage(%s,%s::uuid,'full','{}'::jsonb)",
                (e_tok, legacy["draft"]),
            ).fetchone()[0]
            assert declared["coverage_kind"] == "full"
        with db.connect("reviewer", autocommit=True) as rc:
            dec_draft = H.create_decision(db, {"org_id": bmstu_org, "roles": roles}, "publish", "reval-draft")
            draft_val = rc.execute(
                "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
                (r_tok, legacy["draft"], dec_draft),
            ).fetchone()[0]
            assert draft_val["status"] == "failed"
            assert any(e.startswith("entry_digest_mismatch:") for e in draft_val["errors"])
            assert any(e.startswith("entry_missing_receipt:") for e in draft_val["errors"])
        # Non-draft legacy releases cannot declare coverage or revalidate; read works as legacy_undeclared.
        handling = {}
        for key in ("validated", "historical", "retracted", "active"):
            rid = legacy[key]
            with db.connect("editor", autocommit=True) as ec:
                exc_set = H.error_of(lambda rid=rid: ec.execute(
                    "SELECT pub.set_release_coverage(%s,%s::uuid,'full','{}'::jsonb)", (e_tok, rid)
                ))
                assert exc_set is not None and "release_immutable" in (
                    (exc_set.diag.message_primary or "") + (exc_set.diag.message_detail or "")
                ), key
            with db.connect("reviewer", autocommit=True) as rc:
                dec = H.create_decision(db, {"org_id": bmstu_org, "roles": roles}, "publish", f"reval-{key}")
                exc_val = H.error_of(lambda rid=rid, dec=dec: rc.execute(
                    "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
                    (r_tok, rid, dec),
                ))
                assert exc_val is not None and "invalid_release_transition" in (
                    (exc_val.diag.message_primary or "") + (exc_val.diag.message_detail or "")
                ), key
            with db.connect("reader", autocommit=True) as rd:
                payload = rd.execute("SELECT pub.read_release(%s,%s::uuid)", (rd_tok, rid)).fetchone()[0]
                assert payload["coverage"]["kind"] == "legacy_undeclared"
                assert payload["coverage"]["declared"] is False
                verify = rd.execute("SELECT pub.verify_release(%s,%s::uuid)", (rd_tok, rid)).fetchone()[0]
                assert verify["valid"] is False
                errs = verify["errors"]
                assert "coverage_unverified" in errs
                prefixes = Counter(e.split(":", 1)[0] for e in errs)
                assert prefixes["entry_digest_mismatch"] > 0
                assert prefixes["entry_missing_receipt"] > 0
                handling[key] = {
                    "read_coverage": payload["coverage"]["kind"],
                    "verify_valid": verify["valid"],
                    "digest_mismatch": prefixes["entry_digest_mismatch"],
                    "missing_receipts": prefixes["entry_missing_receipt"],
                }
        with db.connect("reader", autocommit=True) as rd:
            active_payload = rd.execute(
                "SELECT pub.read_active_release(%s,%s::uuid,'academic')", (rd_tok, bmstu_org)
            ).fetchone()[0]
            hist_payload = rd.execute(
                "SELECT pub.read_release_at(%s,%s::uuid,'academic',clock_timestamp())",
                (rd_tok, bmstu_org),
            ).fetchone()[0]
        assert active_payload["id"] == legacy["active"]
        assert active_payload["coverage"]["kind"] == "legacy_undeclared"
        assert hist_payload["id"] == legacy["active"]
        # A successor release can be created (new immutable release), but legacy manifest stays undeclared.
        with db.connect("editor", autocommit=True) as ec:
            successor = str(ec.execute(
                "SELECT pub.create_release(%s,%s::uuid,'academic','legacy-successor',%s,%s::uuid,NULL)",
                (e_tok, bmstu_org, report["bundle_digest"], legacy["active"]),
            ).fetchone()[0])
        assert successor
        # Schema equivalence between upgraded and clean 0006 deployment.
        clean = audit_env.new_db()
        assert _schema_fingerprint(db.admin_dsn) == _schema_fingerprint(clean.admin_dsn)
    finally:
        try:
            with psycopg.connect(audit_env.admin_postgres, autocommit=True) as admin:
                admin.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",
                    (db_name,),
                )
                admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
        except Exception:
            pass
