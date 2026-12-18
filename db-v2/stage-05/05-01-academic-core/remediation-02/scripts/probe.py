"""Run unchanged against 91ea1b6 and the candidate. PostgreSQL 16.12 lab only."""
import json
import statistics
import os
import time
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "re-audit/reproduction-tests"))
import reaudit_helpers as H
import reauditlib as L


def main():
    if os.environ.get('AUDIT_ADMIN_DSN'):
        raise RuntimeError('Require a fresh disposable cluster')
    product = L.product_root()
    sys.path.insert(0, str(product / "backend/db_v2"))
    from andromeda_db2.adapters.bmstu import BMSTU_ORGANIZATION_ID as org, import_academic_slice
    env = L.AuditEnv()
    data = {"median_ms": {}, "plans": {}}
    try:
        db = env.new_db()
        roles = db.setup_org_roles(org, label="probe", permissions={
            "importer": ["ingest"], "editor": ["edit", "publish"],
            "reviewer": ["decide"], "reader": ["read"]})
        with db.admin(autocommit=True) as admin:
            start_lsn = admin.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
        with db.connect("importer", autocommit=True) as imp, db.connect("editor", autocommit=True) as ed, \
                db.connect("reviewer", autocommit=True) as rev:
            start = time.perf_counter()
            report = import_academic_slice(
                product_root=product, importer_conn=imp, importer_token=roles["importer"]["token"],
                editor_conn=ed, editor_token=roles["editor"]["token"], reviewer_conn=rev,
                reviewer_token=roles["reviewer"]["token"], org_id=org, activate_reader=False)
            data["import_seconds"] = time.perf_counter() - start
        refs = [(c["kind"], c["ref"]) for c in report["components"]]
        release = H.publish_release(db, {"org_id": org, "roles": roles}, refs, key="probe")
        assert release["validation"]["status"] == "passed"
        rid = release["release_id"]
        data["digest"] = release["validation"]["manifest_digest"]
        with db.admin(autocommit=True) as admin:
            data["wal_bytes_import_publish"] = admin.execute(
                "SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), %s::pg_lsn)::bigint", (start_lsn,)
            ).fetchone()[0]
            data["quarantine_cross_org"] = admin.execute("""
                SELECT count(*) FROM ing.quarantine_item q JOIN ing.ingestion_run r ON r.id=q.run_id
                JOIN prv.observation o ON o.id=q.observation_id
                WHERE o.organization_id IS DISTINCT FROM r.organization_id""").fetchone()[0]
            assert data["quarantine_cross_org"] == 0
        orgs = [org]
        for i in range(1, 5):
            other = H.make_org(db, f"fixture-{i}")["org_id"]
            H.grant_all(db, other, roles["reader"]["actor_id"], "read")
            orgs.append(other)
        token = db.issue_token_for("reader", roles["reader"]["actor_id"], ["reader"], org)

        def sample(conn, label, query, args, n=31):
            times = []
            for _ in range(n + 1):
                t = time.perf_counter_ns()
                result = conn.execute(query, args).fetchone()[0]
                times.append((time.perf_counter_ns() - t) / 1e6)
                assert result is not None
            data["median_ms"][label] = statistics.median(times[1:])
            return result

        with db.connect("reader", autocommit=True) as rd, db.admin(autocommit=True) as c:
            data["postgres"] = c.execute("SHOW server_version").fetchone()[0]
            data["schema"] = c.execute("SELECT version_num FROM db2_meta.alembic_version_db2").fetchone()[0]
            data["database_bytes"] = c.execute("SELECT pg_database_size(current_database())").fetchone()[0]
            for size in [1, 2, 5]:
                sample(rd, f"authorize_{size}", """SELECT gov.authorize_joint(%s,'read',%s::uuid[],
                        'academic','organization',%s,'not_applicable','canonical')""", (token, orgs[:size], org))
            sample(rd, "history", "SELECT prv.canonical_history_checked(%s,'organization',%s)", (token, org))
            assert str(sample(rd, "identity", "SELECT idn.resolve_identity_at_checked(%s,'organization',%s,now())",
                              (token, org))) == org
            for key, query, params, count in [
                ("snapshot", "SELECT count(*) FROM pub._required_full_snapshot(%s,now())", (org,), 1479),
                ("provenance", "SELECT cardinality(pub._collect_provenance_errors(%s))", (rid,), 0),
                ("release_orgs", "SELECT cardinality(pub.release_required_orgs(%s))", (rid,), 1),
            ]:
                assert sample(c, key, query, params, 3) == count
                data["plans"][key] = c.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query, params).fetchone()[0]
            data["structural_rows"] = dict(c.execute("""
                SELECT e.component_kind, count(*) FROM pub.release_manifest_entry e
                JOIN LATERAL pub.entry_provenance(e.component_kind,e.row_version_ref) p ON true
                JOIN prv.observation o ON o.id=p.observation_id AND o.extraction_status='ok'
                JOIN prv.document_fragment f ON f.id=o.fragment_id AND f.fragment_digest=o.raw_value_digest
                JOIN prv.document_edition ed ON ed.id=f.edition_id AND ed.organization_id=o.organization_id
                JOIN prv.source_artifact a ON a.id=o.artifact_id AND a.id=f.artifact_id AND a.sha256 IS NOT NULL
                JOIN prv.source s ON s.id=a.source_id AND s.organization_id=o.organization_id
                JOIN gov.editorial_decision d ON d.id=p.decision_id AND d.organization_id=o.organization_id
                WHERE e.release_id=%s AND d.status='effective' AND f.availability_status='available'
                  AND e.content_digest=prv.json_digest(pub.manifest_content(e.component_kind,e.row_version_ref))
                  AND NOT EXISTS (SELECT FROM prv.accepted_fact af WHERE af.canonical_version_id=e.row_version_ref)
                GROUP BY 1""", (rid,)).fetchall())
            assert sum(data["structural_rows"].values()) == 897
        print(json.dumps(data, sort_keys=True, indent=2))
    finally:
        env.close()


if __name__ == "__main__":
    main()
