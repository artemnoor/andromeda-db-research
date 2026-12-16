"""Independent Stage 05.1 performance benchmark (isolated PostgreSQL 16.12).

Usage:
  set ANDROMEDA_PRODUCT_ROOT=<product clone>
  set ANDROMEDA_DB2_PG_BIN=<PostgreSQL 16.12 bin>
  python benchmark_performance.py [--output raw-results/m3/performance.json]

Creates its own disposable cluster/template through auditlib.AuditEnv, imports the
pinned BMSTU public bundle, builds/validates/activates the 1479-entry release,
measures timings/WAL/DB size, and measures validation scaling with additional
unreferenced external_organization manifest entries.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auditlib as L


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    out = {"environment": {}, "timings_s": {}, "wal_bytes": {}, "db_size_bytes": {}, "scaling": []}
    env = L.AuditEnv()
    db = env.new_db()
    try:
        sys.path.insert(0, str(L.product_root() / "backend" / "db_v2"))
        from andromeda_db2.adapters.bmstu import BMSTU_ORGANIZATION_ID, import_academic_slice

        with db.admin() as admin:
            out["environment"]["server_version"] = admin.execute("SHOW server_version").fetchone()[0]
            out["environment"]["server_version_num"] = admin.execute("SHOW server_version_num").fetchone()[0]
            lsn0 = admin.execute("SELECT pg_current_wal_lsn()::text").fetchone()[0]
            size0 = admin.execute("SELECT pg_database_size(current_database())").fetchone()[0]
        roles = db.setup_org_roles(BMSTU_ORGANIZATION_ID, label="bench", permissions={
            "importer": ["ingest"], "editor": ["edit", "publish"], "reviewer": ["decide"], "reader": ["read"],
        })
        t = time.perf_counter()
        with db.connect("importer", autocommit=True) as imp, \
             db.connect("editor", autocommit=True) as ed, \
             db.connect("reviewer", autocommit=True) as rev:
            report = import_academic_slice(
                product_root=L.product_root(), importer_conn=imp,
                importer_token=roles["importer"]["token"],
                editor_conn=ed, editor_token=roles["editor"]["token"],
                reviewer_conn=rev, reviewer_token=roles["reviewer"]["token"],
                org_id=BMSTU_ORGANIZATION_ID, activate_reader=False,
            )
        out["timings_s"]["import"] = time.perf_counter() - t
        out["import_counts"] = report["counts"]
        refs = [(c["kind"], c["ref"]) for c in report["components"]]
        out["component_count"] = len(refs)
        with db.connect("editor", autocommit=True) as ec, \
             db.connect("reviewer", autocommit=True) as rc, \
             db.connect("reader", autocommit=True) as rd:
            t = time.perf_counter()
            release_id = str(ec.execute(
                "SELECT pub.create_release(%s,%s::uuid,'academic','bench-v1',%s,NULL,NULL)",
                (roles["editor"]["token"], BMSTU_ORGANIZATION_ID, report["bundle_digest"]),
            ).fetchone()[0])
            add_times = []
            t_add = time.perf_counter()
            for kind, ref in refs:
                t_one = time.perf_counter()
                ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                           (roles["editor"]["token"], release_id, kind, ref))
                add_times.append(time.perf_counter() - t_one)
            out["timings_s"]["manifest_build_total"] = time.perf_counter() - t
            out["timings_s"]["add_entries_total"] = time.perf_counter() - t_add
            out["add_entry_stats_s"] = {
                "min": min(add_times), "median": sorted(add_times)[len(add_times) // 2],
                "max": max(add_times), "mean": sum(add_times) / len(add_times),
            }
            t = time.perf_counter()
            decision = str(rc.execute(
                """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY['bench-v1']::text[],
                    'benchmark publication','{}'::text[],NULL,NULL,%s)""",
                (roles["reviewer"]["token"], BMSTU_ORGANIZATION_ID, "bench-dec"),
            ).fetchone()[0])
            out["timings_s"]["decision"] = time.perf_counter() - t
            t = time.perf_counter()
            val = rc.execute(
                "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
                (roles["reviewer"]["token"], release_id, decision),
            ).fetchone()[0]
            out["timings_s"]["validate"] = time.perf_counter() - t
            out["validation_status"] = val.get("status")
            out["validation_errors"] = val.get("errors", [])[:5]
            out["manifest_digest"] = val.get("manifest_digest")
            t = time.perf_counter()
            ec.execute("SELECT pub.activate_release(%s,%s::uuid,'benchmark activation',NULL)",
                       (roles["editor"]["token"], release_id)).fetchone()
            out["timings_s"]["activate"] = time.perf_counter() - t
            t = time.perf_counter()
            payload = rd.execute("SELECT pub.read_release(%s,%s::uuid)",
                                 (roles["reader"]["token"], release_id)).fetchone()[0]
            out["timings_s"]["read_release"] = time.perf_counter() - t
            out["read_entries"] = len(payload["entries"])
            t = time.perf_counter()
            ver = rd.execute("SELECT pub.verify_release(%s,%s::uuid)",
                             (roles["reader"]["token"], release_id)).fetchone()[0]
            out["timings_s"]["verify_release"] = time.perf_counter() - t
            out["verify_valid"] = ver.get("valid")
            out["verify_entries"] = ver.get("entries_checked")
        with db.admin() as admin:
            t = time.perf_counter()
            admin.execute("SELECT pub.compute_manifest_digest(%s::uuid)", (release_id,)).fetchone()
            out["timings_s"]["compute_manifest_digest"] = time.perf_counter() - t
            t = time.perf_counter()
            errs = admin.execute(
                "SELECT pub._collect_manifest_errors(%s::uuid,'academic-core-05.1','1',%s::uuid)",
                (release_id, BMSTU_ORGANIZATION_ID),
            ).fetchone()[0]
            out["timings_s"]["collect_manifest_errors"] = time.perf_counter() - t
            t = time.perf_counter()
            perrs = admin.execute("SELECT pub._collect_provenance_errors(%s::uuid)", (release_id,)).fetchone()[0]
            out["timings_s"]["collect_provenance_errors"] = time.perf_counter() - t
            out["helper_errors_counts"] = {"manifest": len(errs or []), "provenance": len(perrs or [])}
            lsn1 = admin.execute("SELECT pg_current_wal_lsn()::text").fetchone()[0]
            size1 = admin.execute("SELECT pg_database_size(current_database())").fetchone()[0]
            wal = admin.execute("SELECT pg_wal_lsn_diff(%s::pg_lsn, %s::pg_lsn)", (lsn1, lsn0)).fetchone()[0]
            out["wal_bytes"] = {"total_import_release": int(wal)}
            out["db_size_bytes"] = {"before": int(size0), "after": int(size1), "delta": int(size1 - size0)}
            out["top_table_sizes_bytes"] = admin.execute("""
                SELECT n.nspname||'.'||cl.relname, pg_total_relation_size(cl.oid)
                FROM pg_class cl JOIN pg_namespace n ON n.oid=cl.relnamespace
                WHERE n.nspname IN ('gov','ing','idn','prv','core','cls','prg','pub') AND cl.relkind='r'
                ORDER BY pg_total_relation_size(cl.oid) DESC LIMIT 12
            """).fetchall()
            obs_id = str(admin.execute(
                "SELECT id FROM prv.observation WHERE dataset_name='bmstu-2026:universities' LIMIT 1"
            ).fetchone()[0])
            dec_id = report["decision_id"]
        with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
            created_k = 0
            for target_k in (200, 400, 800, 1600):
                while created_k < target_k:
                    created_k += 1
                    ec.execute(
                        """SELECT core.create_external_organization(%s,%s::uuid,%s,'','', '',ARRAY['other']::text[],'active',
                            NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
                        (roles["editor"]["token"], BMSTU_ORGANIZATION_ID, f"Bench foreign org {created_k}",
                         obs_id, dec_id, f"bench-ext-{created_k}"),
                    ).fetchone()
                key = f"bench-scale-{target_k}"
                rel = str(ec.execute(
                    "SELECT pub.create_release(%s,%s::uuid,'academic',%s,%s,NULL,NULL)",
                    (roles["editor"]["token"], BMSTU_ORGANIZATION_ID, key, report["bundle_digest"]),
                ).fetchone()[0])
                t_add = time.perf_counter()
                for kind, ref in refs:
                    ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                               (roles["editor"]["token"], rel, kind, ref))
                with db.admin() as admin:
                    ext_ids = [str(r[0]) for r in admin.execute(
                        "SELECT version_id FROM core.external_organization_version "
                        "WHERE legal_name LIKE 'Bench foreign org %' ORDER BY recorded_at, version_id"
                    ).fetchall()]
                for ev in ext_ids:
                    ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,'external_organization',%s::uuid)",
                               (roles["editor"]["token"], rel, ev))
                add_elapsed = time.perf_counter() - t_add
                dec = str(rc.execute(
                    """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY[%s]::text[],
                        'benchmark scale','{}'::text[],NULL,NULL,%s)""",
                    (roles["reviewer"]["token"], BMSTU_ORGANIZATION_ID, key, f"bench-scale-dec-{key}"),
                ).fetchone()[0])
                t_val = time.perf_counter()
                v = rc.execute(
                    "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
                    (roles["reviewer"]["token"], rel, dec),
                ).fetchone()[0]
                val_elapsed = time.perf_counter() - t_val
                out["scaling"].append({
                    "entries": len(refs) + target_k, "base": len(refs),
                    "extra_external_orgs": target_k, "add_seconds": round(add_elapsed, 4),
                    "validate_seconds": round(val_elapsed, 4), "status": v.get("status"),
                    "error_count": len(v.get("errors", [])),
                })
        with db.admin() as admin:
            explains = {}
            for name, sql, params in [
                ("compute_manifest_digest",
                 "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT pub.compute_manifest_digest(%s::uuid)",
                 (release_id,)),
                ("collect_manifest_errors",
                 "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT pub._collect_manifest_errors(%s::uuid,'academic-core-05.1','1',%s::uuid)",
                 (release_id, str(BMSTU_ORGANIZATION_ID))),
                ("collect_provenance_errors",
                 "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT pub._collect_provenance_errors(%s::uuid)",
                 (release_id,)),
                ("version_catalog_lookup",
                 "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT count(*) FROM prv.version_catalog "
                 "WHERE kind='program' AND version_id=(SELECT version_id FROM prg.program_version LIMIT 1)", ()),
            ]:
                row = admin.execute(sql, params).fetchone()[0][0]
                explains[name] = {"execution_time_ms": row.get("Execution Time"),
                                  "planning_time_ms": row.get("Planning Time")}
            out["explain_analyze"] = explains
    finally:
        env.close()
    text = json.dumps(out, indent=2, default=str)
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
