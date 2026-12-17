"""Independent input control: exact SHAs/diff, clean six-migration deploy, schema inventory."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
TESTS = Path(__file__).resolve().parents[1] / "reproduction-tests"
sys.path.insert(0, str(TESTS))

import psycopg
import reauditlib as L


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(root), *args], text=True, encoding="utf-8").strip()


def run_alembic(migrator_dsn: str, database: str, target: str = "head") -> subprocess.CompletedProcess:
    root = L.product_root() / "backend" / "db_v2"
    env = os.environ.copy()
    env.update({
        "ANDROMEDA_DB2_ENVIRONMENT": "test",
        "ANDROMEDA_DB2_EXPECTED_DATABASE": database,
        "ANDROMEDA_DB2_URL": migrator_dsn,
        "PYTHONUTF8": "1",
        "PYTHONPATH": str(root),
    })
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(root / "alembic.ini"), "upgrade", target],
        cwd=str(root), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
    )


def schema_fingerprint(admin_dsn: str) -> dict:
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


def main():
    product = L.product_root()
    research = ROOT
    out = {}
    # 1. Exact versions and diff boundaries.
    out["versions"] = {
        "product_head": git(product, "rev-parse", "HEAD"),
        "product_initial": git(product, "rev-parse", "8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a"),
        "product_remediated": git(product, "rev-parse", "91ea1b6bb0a4df5ab4060fc0755f631302c85037"),
        "research_head": git(research, "rev-parse", "HEAD"),
        "research_base": git(research, "rev-parse", "69530c7ea92b43dd23d1712ee0dcd809e3e03231"),
        "initial_audit": git(research, "rev-parse", "8b179039ef55f6ce20a91ba5f6bb8393d03c1093"),
    }
    assert out["versions"]["product_head"] == out["versions"]["product_remediated"]
    assert out["versions"]["research_head"] == out["versions"]["research_base"]
    diff_names = git(
        product, "diff", "--name-status",
        "8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a",
        "91ea1b6bb0a4df5ab4060fc0755f631302c85037",
    ).splitlines()
    out["remediation_diff_files"] = diff_names
    out["remediation_diff_only_db_v2_or_gitattributes"] = all(
        ("\tbackend/db_v2/" in line) or line.endswith("\t.gitattributes") for line in diff_names
    )
    out["remediation_diff_stat"] = git(
        product, "diff", "--shortstat",
        "8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a",
        "91ea1b6bb0a4df5ab4060fc0755f631302c85037",
    )
    # 2. Migrations 0001-0005 blob identity.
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
    before = tree_hashes("8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a")
    after = tree_hashes("91ea1b6bb0a4df5ab4060fc0755f631302c85037")
    historical = [p for p in before if any(f"/{n:04d}_" in p for n in range(1, 6))]
    out["migrations_0001_0005_unchanged"] = all(before[p] == after.get(p) for p in historical)
    out["migrations_0001_0005_blobs"] = {p: before[p] for p in sorted(historical)}
    out["migration_0006_present"] = any(p.endswith("0006_remediation.sql") for p in after)
    # 3. Clean deploy of six migrations, repeat no-op, schema inventory and guard.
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
                       WHERE cl.relkind='r' AND n.nspname = ANY(%s::text[])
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
        # Target guard negative checks through deploy_isolated.py.
        script = product / "backend" / "db_v2" / "scripts" / "deploy_isolated.py"
        guard_env = os.environ.copy()
        guard_env["PYTHONUTF8"] = "1"
        guard_env["PYTHONPATH"] = str(product / "backend" / "db_v2")
        guard_cases = [
            ("production_env", ["--admin-dsn", env.admin_postgres, "--database", "andromeda_db2_test_guard_x", "--environment", "production"], "environment must be test or ci"),
            ("non_loopback", ["--admin-dsn", "postgresql://postgres:x@203.0.113.5:5432/postgres", "--database", "andromeda_db2_test_guard_x", "--environment", "test"], "loopback"),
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
    print(json.dumps(out, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
