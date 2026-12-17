"""Independent compact benchmark: 1479 / 3479 / 10479 entries on PostgreSQL 16.12."""
from __future__ import annotations

import json
import secrets
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
TESTS = Path(__file__).resolve().parents[1] / "reproduction-tests"
sys.path.insert(0, str(TESTS))

import psycopg
from psycopg.types.json import Jsonb
import reauditlib as L
import reaudit_helpers as H

DESIGNATION_PREFIX = "Re-audit benchmark designation"


def add_designations(db, roles, org_id, obs_id, decision_id, start, count):
    tok = roles["editor"]["token"]
    with db.connect("editor", autocommit=True) as ec:
        for i in range(start, start + count):
            ec.execute(
                """SELECT core.add_designation(%s,%s::uuid,'organization',%s::uuid,%s,
                    'official','en',NULL,NULL,false,false,'active',NULL,%s::uuid,%s::uuid,%s)""",
                (tok, org_id, org_id, f"{DESIGNATION_PREFIX} {i}", obs_id, decision_id,
                 f"reaudit-bench-{i}"),
            )


def main():
    product = L.product_root()
    sys.path.insert(0, str(product / "backend" / "db_v2"))
    from andromeda_db2.adapters.bmstu import (
        BMSTU_ORGANIZATION_ID, import_academic_slice,
    )
    env = L.AuditEnv()
    out = {}
    try:
        db = env.new_db()
        org_id = BMSTU_ORGANIZATION_ID
        roles = db.setup_org_roles(
            org_id, label="benchmark", permissions={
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
        base_refs = [(c["kind"], c["ref"]) for c in report["components"]]
        assert len(base_refs) == 1479
        with db.admin() as admin:
            server_version = admin.execute("SHOW server_version").fetchone()[0]
            org_obs = str(admin.execute(
                """SELECT observation_id FROM prv.version_catalog
                   WHERE kind='organization' AND version_id=%s::uuid""",
                (report["organization"]["version_id"],),
            ).fetchone()[0])
        timings = {}
        validations = {}
        e_tok = roles["editor"]["token"]
        r_tok = roles["reviewer"]["token"]
        rd_tok = roles["reader"]["token"]
        created_designations = 0

        def build_and_run(target, refs, designation_ids):
            key = f"reaudit-bench-{target}"
            with db.connect("editor", autocommit=True) as ec, \
                 db.connect("reviewer", autocommit=True) as rc, \
                 db.connect("reader", autocommit=True) as rd, \
                 db.admin() as admin:
                t = time.perf_counter()
                rid = str(ec.execute(
                    "SELECT pub.create_release(%s,%s::uuid,'academic',%s,%s,NULL,NULL)",
                    (e_tok, org_id, key, report["bundle_digest"]),
                ).fetchone()[0])
                timings[f"create_release_{target}"] = time.perf_counter() - t
                t = time.perf_counter()
                for kind, ref in refs:
                    ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                               (e_tok, rid, kind, ref))
                for did in designation_ids:
                    ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,'designation',%s::uuid)",
                               (e_tok, rid, did))
                timings[f"manifest_build_{target}"] = time.perf_counter() - t
                dec = str(rc.execute(
                    """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY[%s]::text[],
                        'benchmark decision','{}'::text[],NULL,NULL,%s)""",
                    (r_tok, org_id, key, f"bench-dec-{target}-{secrets.token_hex(3)}"),
                ).fetchone()[0])
                t = time.perf_counter()
                val = rc.execute(
                    "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
                    (r_tok, rid, dec),
                ).fetchone()[0]
                timings[f"validate_{target}"] = time.perf_counter() - t
                assert val["status"] == "passed", (target, val.get("errors", [])[:10])
                assert val["entry_count"] == target
                assert val["coverage_kind"] == "full"
                validations[str(target)] = {
                    "status": val["status"],
                    "entry_count": val["entry_count"],
                    "coverage_kind": val["coverage_kind"],
                }
                t = time.perf_counter()
                admin.execute("SELECT pub.compute_manifest_digest(%s::uuid)", (rid,)).fetchone()
                timings[f"digest_{target}"] = time.perf_counter() - t
                t = time.perf_counter()
                act = ec.execute(
                    "SELECT pub.activate_release(%s,%s::uuid,'benchmark activation',NULL)",
                    (e_tok, rid),
                ).fetchone()[0]
                timings[f"activate_{target}"] = time.perf_counter() - t
                assert act["release_id"] == rid
                t = time.perf_counter()
                payload = rd.execute(
                    "SELECT pub.read_release(%s,%s::uuid)", (rd_tok, rid)
                ).fetchone()[0]
                timings[f"read_{target}"] = time.perf_counter() - t
                assert len(payload["entries"]) == target
                t = time.perf_counter()
                active = rd.execute(
                    "SELECT pub.read_active_release(%s,%s::uuid,'academic')", (rd_tok, org_id)
                ).fetchone()[0]
                timings[f"read_active_{target}"] = time.perf_counter() - t
                assert active["id"] == rid
                t = time.perf_counter()
                ver = rd.execute(
                    "SELECT pub.verify_release(%s,%s::uuid)", (rd_tok, rid)
                ).fetchone()[0]
                timings[f"verify_{target}"] = time.perf_counter() - t
                assert ver["valid"] is True and ver["entries_checked"] == target, ver
            return rid

        build_and_run(1479, base_refs, [])
        for target, add_count in ((3479, 2000), (10479, 7000)):
            t = time.perf_counter()
            add_designations(db, roles, org_id, org_obs, report["decision_id"],
                             created_designations, add_count)
            timings[f"create_designations_{target}"] = time.perf_counter() - t
            created_designations += add_count
            with db.admin() as admin:
                dids = [str(r[0]) for r in admin.execute(
                    "SELECT id FROM core.entity_designation WHERE designation_value LIKE %s ORDER BY id",
                    (DESIGNATION_PREFIX + " %",),
                ).fetchall()]
            assert len(dids) == created_designations
            build_and_run(target, base_refs, dids)
        out = {
            "server_version": server_version,
            "base_entries": 1479,
            "target_entries": 10479,
            "timings_s": timings,
            "validations": validations,
        }
    finally:
        env.close()
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
