"""Inventory and ACL queries from re-audit/scripts/input_control.py, extended for 0008."""
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[5]
audit = Path(__file__).resolve().parents[2] / "re-audit"
sys.path[:0] = [str(audit / "scripts"), str(audit / "reproduction-tests")]
import reauditlib as L
from input_control import git, run_alembic, schema_fingerprint


def main():
    if os.environ.get("AUDIT_ADMIN_DSN"):
        raise RuntimeError("Only a new disposable PostgreSQL cluster is permitted")
    product = L.product_root()
    base = "91ea1b6bb0a4df5ab4060fc0755f631302c85037"
    audit_base = "225493429a0b6e3c83b87435d2ff5c7baefdc2eb"
    out = {"product": git(product, "rev-parse", "HEAD"), "base": base, "audit_base": audit_base}
    git(product, "merge-base", "--is-ancestor", base, "HEAD")
    git(ROOT, "merge-base", "--is-ancestor", audit_base, "HEAD")
    assert not git(ROOT, "diff", audit_base, "--", str(audit))
    files = git(product, "diff", "--name-only", base, "HEAD").splitlines()
    assert files and all(f.startswith("backend/db_v2/") for f in files)
    out["changed"] = files
    assert not git(product, "status", "--porcelain", "--untracked-files=no")
    def tree_hashes(commit: str) -> dict:
        raw = git(product, "ls-tree", "-r", commit,
                  "backend/db_v2/andromeda_db2/sql",
                  "backend/db_v2/andromeda_db2/migrations/versions")
        result = {}
        for line in raw.splitlines():
            meta, path = line.split("\t", 1)
            blob = meta.split()[2]
            result[path] = blob
        return result
    before, after = tree_hashes(base), tree_hashes("HEAD")
    blobs = {k: v for k,v in before.items() if any(f"/{n:04d}_" in k for n in range(1,7))}
    assert len(blobs) == 12 and all(after[k] == v for k,v in blobs.items())
    out["immutable_0001_0006"] = blobs
    env = L.AuditEnv()
    try:
        sys.path.insert(0, str(product / "backend" / "db_v2"))
        from andromeda_db2.bootstrap import bootstrap_database, create_test_login
        db_name = "andromeda_db2_test_inputctl_" + secrets.token_hex(3)
        with psycopg.connect(env.admin_postgres, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
        info = bootstrap_database(env.admin_postgres, db_name, "test", secrets.token_urlsafe(24))
        r1 = run_alembic(info["migrator_dsn"], db_name, "head")
        assert r1.returncode == 0, r1.stdout[-2000:] + r1.stderr[-4000:]
        r2 = run_alembic(info["migrator_dsn"], db_name, "head")
        assert r2.returncode == 0, r2.stdout[-2000:] + r2.stderr[-4000:]
        admin_db = psycopg.conninfo.make_conninfo(env.admin_postgres, dbname=db_name)
        for key, login in L.LOGIN_ROLES.items():
            create_test_login(env.admin_postgres, db_name, login, L.GROUP_FOR_ROLE[key], L.PASSWORDS[key])
        out["deploy"] = {
            "clean_migrate_rc": r1.returncode,
            "repeat_migrate_rc": r2.returncode,
            "alembic_version": None,
            "schema_fingerprint_equal_clean_vs_template": False,
        }
        with psycopg.connect(admin_db) as c:
            q = lambda sql, *p: c.execute(sql, p).fetchone()[0]
            out["deploy"]["alembic_version"] = q(
                "SELECT version_num FROM db2_meta.alembic_version_db2"
            )
            schemas = ["gov", "ing", "idn", "prv", "core", "cls", "prg", "pub"]
            out["schema_inventory"] = {
                "tables": q(
                    "SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace "
                    "WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[])", schemas
                ),
                "views": q(
                    "SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace "
                    "WHERE cl.relkind='v' AND n.nspname = ANY(%s::text[])", schemas
                ),
                "functions": q(
                    "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                    "WHERE n.nspname = ANY(%s::text[])", schemas
                ),
                "security_definer": q(
                    "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                    "WHERE n.nspname = ANY(%s::text[]) AND p.prosecdef", schemas
                ),
                "secdef_without_safe_search_path": q(
                    """SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                       WHERE n.nspname = ANY(%s::text[]) AND p.prosecdef
                         AND NOT EXISTS (
                           SELECT 1 FROM unnest(p.proconfig) cfg WHERE cfg LIKE 'search_path=%%pg_catalog%%pg_temp%%')""",
                    schemas,
                ),
                "public_execute": q(
                    """SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                       CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                       WHERE n.nspname = ANY(%s::text[]) AND acl.grantee = 0 AND acl.privilege_type = 'EXECUTE'""",
                    schemas,
                ),
                "rls_enabled_tables": q(
                    """SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                       WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[]) AND cl.relrowsecurity""",
                    schemas,
                ),
                "rls_forced_tables": q(
                    """SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                       WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[]) AND cl.relforcerowsecurity""",
                    schemas,
                ),
                "tables_not_owned_by_db2_owner": q(
                    """SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                       JOIN pg_roles r ON r.oid=cl.relowner
                       WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[]) AND r.rolname <> 'andromeda_db2_owner'""",
                    schemas,
                ),
                "app_role_table_privileges": q(
                    """SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                       CROSS JOIN unnest(ARRAY['andromeda_db2_importer','andromeda_db2_editor',
                         'andromeda_db2_reviewer','andromeda_db2_reader','andromeda_db2_service']) role
                       CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER']) priv
                       WHERE cl.relkind IN ('r','v') AND n.nspname = ANY(%s::text[])
                         AND has_table_privilege(role, cl.oid, priv)""",
                    schemas,
                ),
                "app_role_column_privileges": q(
                    """SELECT count(*) FROM pg_attribute a JOIN pg_class cl ON cl.oid=a.attrelid
                       JOIN pg_namespace n ON n.oid=cl.relnamespace
                       CROSS JOIN unnest(ARRAY['andromeda_db2_importer','andromeda_db2_editor',
                         'andromeda_db2_reviewer','andromeda_db2_reader','andromeda_db2_service']) role
                       CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) priv
                       WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[]) AND a.attnum>0 AND NOT a.attisdropped
                         AND has_column_privilege(role, cl.oid, a.attnum, priv)""",
                    schemas,
                ),
                "app_role_sequence_privileges": q(
                    """SELECT count(*) FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                       CROSS JOIN unnest(ARRAY['andromeda_db2_importer','andromeda_db2_editor',
                         'andromeda_db2_reviewer','andromeda_db2_reader','andromeda_db2_service']) role
                       WHERE cl.relkind='S' AND n.nspname = ANY(%s::text[])
                         AND (has_sequence_privilege(role, cl.oid, 'USAGE') OR has_sequence_privilege(role, cl.oid, 'SELECT') OR has_sequence_privilege(role, cl.oid, 'UPDATE'))""",
                    schemas,
                ),
                "constraints": {
                    "pk": q("SELECT count(*) FROM pg_constraint pc JOIN pg_namespace n ON n.oid=pc.connamespace WHERE n.nspname = ANY(%s::text[]) AND pc.contype='p'", schemas),
                    "fk": q("SELECT count(*) FROM pg_constraint pc JOIN pg_namespace n ON n.oid=pc.connamespace WHERE n.nspname = ANY(%s::text[]) AND pc.contype='f'", schemas),
                    "check": q("SELECT count(*) FROM pg_constraint pc JOIN pg_namespace n ON n.oid=pc.connamespace WHERE n.nspname = ANY(%s::text[]) AND pc.contype='c'", schemas),
                    "unique": q("SELECT count(*) FROM pg_constraint pc JOIN pg_namespace n ON n.oid=pc.connamespace WHERE n.nspname = ANY(%s::text[]) AND pc.contype='u'", schemas),
                },
                "indexes": q(
                    "SELECT count(*) FROM pg_indexes WHERE schemaname = ANY(%s::text[])", schemas
                ),
                "prv_immutability_triggers_enabled": q(
                    """SELECT count(*) FROM pg_trigger t JOIN pg_class cl ON cl.oid=t.tgrelid
                       JOIN pg_namespace n ON n.oid=cl.relnamespace
                       WHERE n.nspname='prv' AND NOT t.tgisinternal AND t.tgenabled='O'
                         AND t.tgname IN ('source_immutable','source_artifact_immutable','document_immutable',
                           'document_edition_immutable','document_fragment_immutable','observation_immutable',
                           'claim_immutable','evidence_link_immutable')"""
                ),
                "provenance_org_columns_present": q(
                    """SELECT count(*) FROM information_schema.columns
                       WHERE table_schema='prv' AND column_name='organization_id'
                         AND table_name IN ('source','source_artifact','document','document_edition',
                           'document_fragment','observation','claim','evidence_link')"""
                ),
                "release_coverage_columns_present": q(
                    """SELECT count(*) FROM information_schema.columns
                       WHERE table_schema='pub' AND table_name='release'
                         AND column_name IN ('coverage_kind','coverage_criteria','coverage_declared_at')"""
                ),
                "remediation_report_table": q(
                    "SELECT count(*) FROM information_schema.tables WHERE table_schema='db2_meta' AND table_name='remediation_0006_report'"
                ),
                "revoked_unchecked_helpers": {
                    "idn.canonical_identity_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','idn.canonical_identity(text,uuid)','EXECUTE')"
                    ),
                    "prv.canonical_version_at_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','prv.canonical_version_at(text,uuid,date,timestamptz)','EXECUTE')"
                    ),
                    "prv.assert_receipt_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','prv.assert_receipt(uuid)','EXECUTE')"
                    ),
                },
                "checked_api_grants": {
                    "prv.canonical_version_at_checked_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','prv.canonical_version_at_checked(text,text,uuid,date,timestamptz)','EXECUTE')"
                    ),
                    "prv.accepted_fact_at_checked_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','prv.accepted_fact_at_checked(text,text,text,uuid,date,timestamptz)','EXECUTE')"
                    ),
                    "idn.canonical_identity_checked_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','idn.canonical_identity_checked(text,text,uuid)','EXECUTE')"
                    ),
                    "pub.set_release_coverage_editor": q(
                        "SELECT has_function_privilege('andromeda_db2_editor','pub.set_release_coverage(text,uuid,text,jsonb)','EXECUTE')"
                    ),
                    "pub.set_release_coverage_reader": q(
                        "SELECT has_function_privilege('andromeda_db2_reader','pub.set_release_coverage(text,uuid,text,jsonb)','EXECUTE')"
                    ),
                },
            }
        out["deploy"]["schema_fingerprint_equal_clean_vs_template"] = (
            schema_fingerprint(admin_db) == schema_fingerprint(
                psycopg.conninfo.make_conninfo(env.admin_postgres, dbname=env.template)
            )
        )
        out["fingerprint"] = schema_fingerprint(admin_db)
        with psycopg.connect(admin_db) as c:
            out["postgres"] = c.execute("SHOW server_version").fetchone()[0]
            out["api"] = c.execute(
                """SELECT n.nspname||'.'||p.proname, pg_get_function_identity_arguments(p.oid),
                          array_agg(role ORDER BY role)
                     FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                     CROSS JOIN unnest(ARRAY['importer','editor','reviewer','reader','service']) role
                    WHERE p.prosecdef AND n.nspname=ANY(%s::text[])
                      AND has_function_privilege('andromeda_db2_'||role,p.oid,'execute')
                    GROUP BY 1,2 ORDER BY 1,2""", (schemas,)).fetchall()
        # Target guard negative checks through deploy_isolated.py.
        script = product / "backend" / "db_v2" / "scripts" / "deploy_isolated.py"
        guard_env = os.environ.copy()
        guard_env["PYTHONUTF8"] = "1"
        guard_env["PYTHONPATH"] = str(product / "backend" / "db_v2")
        guard_cases = [
            ("production_env", ["--admin-dsn", env.admin_postgres, "--database", "andromeda_db2_test_guard_x", "--environment", "production"], "environment must be test or ci"),
            ("non_loopback", ["--admin-dsn", "postgresql://192.0.2.1/andromeda_db2_test_guard_x", "--database", "andromeda_db2_test_guard_x", "--environment", "test"], "loopback"),
            ("bad_database_name", ["--admin-dsn", env.admin_postgres, "--database", "production_main", "--environment", "test"], "andromeda_db2_(test|ci)"),
        ]
        guard_results = {}
        for label, args, needle in guard_cases:
            r = subprocess.run(
                [sys.executable, str(script), *args], capture_output=True, text=True,
                env=guard_env, timeout=30,
            )
            guard_results[label] = {
                "rc": r.returncode,
                "rejected": r.returncode != 0 and needle in (r.stderr + r.stdout),
            }
        out["deploy"]["guard_rejects"] = guard_results
        with psycopg.connect(env.admin_postgres, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=%s AND pid<>pg_backend_pid()",
                (db_name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
    finally:
        env.close()
    inv = out["schema_inventory"]
    assert inv["tables"] == inv["rls_enabled_tables"]
    assert not any(inv[k] for k in ("app_role_table_privileges", "app_role_column_privileges",
                   "app_role_sequence_privileges", "public_execute", "secdef_without_safe_search_path",
                   "tables_not_owned_by_db2_owner"))
    assert out["deploy"]["alembic_version"] == "0008_quarantine"
    assert out["deploy"]["schema_fingerprint_equal_clean_vs_template"]
    assert all(case["rejected"] for case in guard_results.values())
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
