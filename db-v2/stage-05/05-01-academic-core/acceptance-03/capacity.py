"""Additional independent measurements in new disposable PostgreSQL 16.12 databases.

Run with Python 3.11 and the same PG_BIN and TMP as run.py.
python -B capacity.py PRODUCT bounded|universities NEW_PRIVATE_JSON
The optional smoke mode uses two smaller cohorts and does not qualify as acceptance.
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from run import HERE, PREVIOUS, STAGE, private_directory, versions


def measure(fn):
    start = perf_counter()
    value = fn()
    return value, round(perf_counter() - start, 4)


def session(db, oid, roles):
    for role in ("editor", "reviewer", "reader"):
        current = roles[role]
        current["token"] = db.issue_token_for(role, current["actor_id"], [role], oid)
    return tuple(roles[k]["token"] for k in ("editor", "reviewer", "reader"))


def publish(db, org, refs, key, *, bounded=False):
    from andromeda_db2 import operations_publication as pub

    oid = org["org_id"]
    et, rt, rd = session(db, oid, org["roles"])
    times = {}
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("reader", autocommit=True) as reader,
    ):

        def draft():
            rid = pub.create_release(e, et, oid, "academic", key)
            if bounded:
                pub.declare_coverage(
                    e, et, rid, bounded=pub.exact_coverage([oid], refs)
                )
            return rid

        rid, times["draft"] = measure(draft)
        counts, times["upload"] = measure(
            lambda: pub.add_manifest_entries(e, et, rid, refs)
        )
        assert sum(counts.values()) == len(refs)
        decision = pub.create_decision(r, rt, oid, "publish", "Capacity study", [rid])
        val, times["validate"] = measure(
            lambda: pub.validate_release(r, rt, rid, decision)
        )
        assert val["status"] == "passed", val["errors"][:2]
        assert val["coverage_kind"] == ("bounded" if bounded else "full")
        assert val["entry_count"] == len(refs)
        act, times["activate"] = measure(
            lambda: pub.activate_release(e, et, rid, "Capacity study")
        )
        assert act["manifest_digest"] == val["manifest_digest"]
        payload, times["active"] = measure(
            lambda: pub.read_active_release(reader, rd, oid, "academic")
        )
        assert payload["id"] == rid and len(payload["entries"]) == len(refs)
        proof, times["verify"] = measure(lambda: pub.verify_release(reader, rd, rid))
        assert proof["entries_checked"] == len(refs) and proof["valid"]
    return rid, val["manifest_digest"], times


def bounded(db, product):
    from andromeda_db2.adapters.bmstu import (
        BMSTU_ORGANIZATION_ID,
        import_academic_slice,
    )

    oid = BMSTU_ORGANIZATION_ID
    roles = db.setup_org_roles(oid, label="bounded")
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("importer", autocommit=True) as i,
    ):
        report = import_academic_slice(
            product_root=product,
            importer_conn=i,
            importer_token=roles["importer"]["token"],
            editor_conn=e,
            editor_token=roles["editor"]["token"],
            reviewer_conn=r,
            reviewer_token=roles["reviewer"]["token"],
        )
    refs = [(c["kind"], c["ref"]) for c in report["components"]]
    expected = json.loads(
        (HERE / "initial/baseline/import.json").read_text(encoding="utf-8")
    )
    assert report["bundle_digest"] == expected["bundle_digest"]
    assert len(set(refs)) == len(refs) == 1479
    samples = []
    for j in range(3):
        rid, digest, times = publish(
            db, {"org_id": oid, "roles": roles}, refs, f"bounded-{j}", bounded=True
        )
        assert digest == expected["manifest_digest"]
        with db.admin() as c:
            actual = c.execute(
                "SELECT component_kind,row_version_ref::text FROM pub.release_manifest_entry WHERE release_id=%s",
                (rid,),
            ).fetchall()
            assert sorted(actual) == sorted(refs)
        samples.append(times)
        refs.reverse()
    return {
        "entries": len(refs),
        "digest": digest,
        "seconds": samples,
        "medians": {k: statistics.median(s[k] for s in samples) for k in samples[0]},
    }


def universities(db, smoke):
    from andromeda_db2 import operations_publication as pub
    from fleet import populate

    orgs, published, timings, states = [], [], [], []
    size = 4 if smoke else 209
    n = 2 if smoke else 30
    start = perf_counter()
    per_org = 15 + size * 7
    with db.admin(autocommit=True) as c:

        def snapshot(oid):
            return [
                (k, str(v))
                for k, v in c.execute(
                    "SELECT * FROM pub._required_full_snapshot(%s,now()) ORDER BY 1,2",
                    (oid,),
                )
            ]

        for j in range(1, n + 1):
            (org, total), fill = measure(lambda j=j: populate(db, j, size))
            assert total == per_org
            orgs.append(org)
            oid = org["org_id"]
            c.execute("ANALYZE")
            refs, select = measure(lambda oid=oid: snapshot(oid))
            assert len(refs) == len(set(refs)) == total
            rid, digest, steps = publish(db, org, refs, f"school-{j}")
            published.append((rid, digest))
            timings.append({"org": j, "fill": fill, "snapshot": select, **steps})
            print("published", j, round(perf_counter() - start, 1), flush=True)
            if j not in (1, 2, 5, 10, 20, 30):
                continue
            # Re-select every university. Match each full set against its
            # own sealed manifest in both directions, including entity keys.
            ids = [o["org_id"] for o in orgs]

            def check(ids=ids):
                return c.execute(
                    """
                  WITH cohort AS (
                    SELECT org,rid FROM unnest(%s::uuid[],%s::uuid[],%s::text[]) x(org,rid,digest)
                      JOIN pub.release_activation a
                        ON a.scope_org_id=x.org AND a.release_id=x.rid AND a.manifest_digest=x.digest
                       AND a.channel='academic' AND a.status='active'
                  ),
                  wanted AS MATERIALIZED (
                    SELECT rid,s.* FROM cohort CROSS JOIN LATERAL
                        pub._required_full_snapshot(org,now()) s
                  ), stored AS (
                    SELECT rid,component_kind,row_version_ref FROM cohort
                      JOIN pub.release_manifest_entry e ON e.release_id=rid
                  ), diff AS (
                    (SELECT * FROM wanted EXCEPT ALL SELECT * FROM stored)
                    UNION ALL
                    (SELECT * FROM stored EXCEPT ALL SELECT * FROM wanted)
                  ) SELECT (SELECT count(*) FROM wanted),(SELECT count(*) FROM diff)
                  """,
                    (ids, [p[0] for p in published], [p[1] for p in published]),
                ).fetchone()

            checked, elapsed = measure(check)
            assert checked == (j * per_org, 0)
            first = orgs[0]
            rd = session(db, first["org_id"], first["roles"])[2]
            with db.connect("reader", autocommit=True) as reader:
                original = pub.verify_release(reader, rd, published[0][0])
                assert original["valid"] and original["entries_checked"] == per_org
                active = pub.read_active_release(
                    reader, rd, first["org_id"], "academic"
                )
                assert active["id"] == published[0][0]
            programs, versions_count, sources, receipts, releases, volume = c.execute(
                """SELECT (SELECT count(*) FROM prg.program),(SELECT count(*) FROM prv.version_catalog),
                          (SELECT count(*) FROM prv.source),(SELECT count(*) FROM prv.accepted_fact),
                          (SELECT count(*) FROM pub.release),pg_database_size(current_database())"""
            ).fetchone()
            assert programs == j * (size + 1) and releases == j and sources == 2 * j
            assert versions_count == j * (9 + 3 * size)
            assert receipts == j * (24 + 10 * size)
            states.append(
                {
                    "universities": j,
                    "programs": programs,
                    "versions": versions_count,
                    "sources": sources,
                    "receipts": receipts,
                    "releases": releases,
                    "manifest_entries": checked[0],
                    "differences": checked[1],
                    "verify_first": True,
                    "active_digests_checked": j,
                    "bytes": volume,
                    "compare_all_seconds": elapsed,
                }
            )
    return {
        "synthetic": True,
        "cohorts": states,
        "seconds": timings,
        "elapsed_seconds": round(perf_counter() - start, 1),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    parser.add_argument("mode", choices=("bounded", "universities", "smoke"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    product = args.product.resolve()
    if not __debug__ or any(
        os.getenv(k)
        for k in (
            "AUDIT_ADMIN_DSN",
            "AUDIT_TEMPLATE_DB",
            "ANDROMEDA_DB2_URL",
            "DATABASE_URL",
        )
    ):
        raise RuntimeError("Only disposable local clusters with assertions enabled")
    meta = versions(product, args.mode == "smoke")
    output = args.output.resolve()
    private_directory(output.parent)
    if output.exists():
        raise FileExistsError(output)
    base = product / "backend/db_v2"
    sys.path[:0] = [
        str(base),
        str(STAGE / "re-audit/reproduction-tests"),
        str(PREVIOUS),
    ]
    os.environ["ANDROMEDA_PRODUCT_ROOT"] = str(product)
    os.chdir(base)
    import reauditlib as lab

    with tempfile.TemporaryDirectory(
        dir=private_directory(Path(os.environ["ANDROMEDA_DB2_TMP"]))
    ) as tmp:
        tempfile.tempdir = tmp
        env = lab.AuditEnv()
        try:
            db = env.new_db()
            with db.admin() as c:
                assert c.execute("SHOW server_version").fetchone() == ("16.12",)
                head = c.execute(
                    "SELECT version_num FROM db2_meta.alembic_version_db2"
                ).fetchone()[0]
            assert head in ("0011_hardening", "0012_extension")
            data = (
                bounded(db, product)
                if args.mode == "bounded"
                else universities(db, args.mode == "smoke")
            )
        finally:
            env.close()
    assert versions(product, meta["working"]) == meta
    with output.open("x", encoding="utf8", newline="\n") as dest:
        json.dump(
            {
                "trees": meta,
                "mode": args.mode,
                "head": head,
                "postgres": "16.12",
                "result": data,
            },
            dest,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        dest.write("\n")


if __name__ == "__main__":
    main()
