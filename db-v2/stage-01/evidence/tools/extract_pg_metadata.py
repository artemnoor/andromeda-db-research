"""Read-only PostgreSQL metadata extractor for the Stage 01 audit.

Usage: python extract_pg_metadata.py <dsn> <output.json>
Only executes SELECT queries against pg_catalog / information_schema.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg


QUERIES = {
    "schemas": """
        select nspname as schema_name, pg_get_userbyid(nspowner) as owner
        from pg_namespace
        where nspname not in ('pg_catalog','information_schema','pg_toast')
        order by 1
    """,
    "tables": """
        select c.oid::regclass::text as regclass,
               n.nspname as schema_name,
               c.relname as table_name,
               case c.relkind when 'r' then 'table' when 'v' then 'view'
                    when 'm' then 'materialized_view' when 'S' then 'sequence'
                    else c.relkind::text end as relkind,
               pg_get_userbyid(c.relowner) as owner,
               c.reltuples::bigint as estimated_rows
        from pg_class c join pg_namespace n on n.oid = c.relnamespace
        where n.nspname not in ('pg_catalog','information_schema','pg_toast')
          and c.relkind in ('r','v','m','S')
        order by n.nspname, c.relname
    """,
    "columns": """
        select table_schema, table_name, ordinal_position, column_name,
               data_type, udt_name, is_nullable, column_default,
               character_maximum_length, numeric_precision, numeric_scale,
               is_generated, generation_expression
        from information_schema.columns
        where table_schema not in ('pg_catalog','information_schema')
        order by table_schema, table_name, ordinal_position
    """,
    "constraints": """
        select con.oid::text as oid,
               n.nspname as schema_name,
               cl.relname as table_name,
               con.conname as constraint_name,
               con.contype as constraint_type,
               pg_get_constraintdef(con.oid, true) as definition,
               con.convalidated as validated,
               con.condeferrable as deferrable,
               con.condeferred as initially_deferred,
               (select array_agg(a.attname order by a.attnum)
                  from unnest(con.conkey) k join pg_attribute a
                    on a.attrelid = con.conrelid and a.attnum = k) as columns,
               case when con.confrelid <> 0 then con.confrelid::regclass::text end as references_table,
               (select array_agg(a.attname order by a.attnum)
                  from unnest(con.confkey) k join pg_attribute a
                    on a.attrelid = con.confrelid and a.attnum = k) as references_columns,
               confdeltype as on_delete, confupdtype as on_update
        from pg_constraint con
        join pg_class cl on cl.oid = con.conrelid
        join pg_namespace n on n.oid = cl.relnamespace
        where n.nspname not in ('pg_catalog','information_schema')
        order by n.nspname, cl.relname, con.conname
    """,
    "indexes": """
        select schemaname as schema_name, tablename as table_name,
               indexname as index_name, indexdef as definition
        from pg_indexes
        where schemaname not in ('pg_catalog','information_schema')
        order by schemaname, tablename, indexname
    """,
    "triggers": """
        select n.nspname as schema_name, c.relname as table_name,
               t.tgname as trigger_name, pg_get_triggerdef(t.oid, true) as definition,
               p.proname as function_name, t.tgenabled as enabled
        from pg_trigger t
        join pg_class c on c.oid = t.tgrelid
        join pg_namespace n on n.oid = c.relnamespace
        join pg_proc p on p.oid = t.tgfoid
        where not t.tgisinternal
          and n.nspname not in ('pg_catalog','information_schema')
        order by n.nspname, c.relname, t.tgname
    """,
    "functions": """
        select n.nspname as schema_name, p.proname as function_name,
               pg_get_function_identity_arguments(p.oid) as arguments,
               pg_get_function_result(p.oid) as result_type,
               l.lanname as language, p.prosecdef as security_definer,
               p.provolatile as volatility,
               pg_get_functiondef(p.oid) as definition
        from pg_proc p
        join pg_namespace n on n.oid = p.pronamespace
        join pg_language l on l.oid = p.prolang
        where n.nspname not in ('pg_catalog','information_schema')
          and p.prokind in ('f','p')
        order by n.nspname, p.proname
    """,
    "views": """
        select n.nspname as schema_name, c.relname as view_name,
               pg_get_viewdef(c.oid, true) as definition
        from pg_class c join pg_namespace n on n.oid = c.relnamespace
        where c.relkind in ('v','m')
          and n.nspname not in ('pg_catalog','information_schema')
        order by n.nspname, c.relname
    """,
    "roles": """
        select rolname, rolsuper, rolcanlogin, rolinherit, rolcreatedb,
               rolcreaterole, rolreplication, rolbypassrls
        from pg_roles
        where rolname not like 'pg_%'
        order by rolname
    """,
    "role_memberships": """
        select r.rolname as role, m.rolname as member
        from pg_auth_members am
        join pg_roles r on r.oid = am.roleid
        join pg_roles m on m.oid = am.member
        order by 1,2
    """,
    "table_privileges": """
        select grantee, table_schema, table_name, privilege_type
        from information_schema.role_table_grants
        where table_schema not in ('pg_catalog','information_schema')
        order by table_schema, table_name, grantee, privilege_type
    """,
    "extensions": """
        select extname, extversion from pg_extension order by 1
    """,
    "version": """
        select current_database() as database,
               current_user as user_name,
               current_setting('server_version') as server_version,
               current_setting('server_version_num') as server_version_num
    """,
    "alembic_version": """
        select version_num from academic_data_alembic_version
    """,
}


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    dsn, out_path = sys.argv[1], Path(sys.argv[2])
    result = {}
    with psycopg.connect(dsn) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            for name, sql in QUERIES.items():
                if name in {"functions"}:
                    # Skip functions belonging to extensions when their schema is public (e.g. btree_gist).
                    cur.execute(sql)
                else:
                    cur.execute(sql)
                cols = [d.name for d in cur.description]
                result[name] = [dict(zip(cols, row)) for row in cur.fetchall()]
    # Normalize non-JSON types
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"wrote {out_path} with {sum(len(v) if isinstance(v, list) else 0 for v in result.values())} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
