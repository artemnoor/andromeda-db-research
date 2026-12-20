"""Growing number of independent types on one channel, with historical verification."""

import json
import os
from datetime import date
from pathlib import Path
from time import perf_counter

from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import Bundle, Contract, Writer
from remediation_helpers import make_org

from test_domains import seed_items


def declaration(index):
    field = f"label_{index}"
    return Contract(
        {
            "kind": f"ext_sample_{index:03d}",
            "channel": "samples",
            "version": 1,
            "fields": {
                field: {"type": "text", "max_length": 120},
                "order_no": {"type": "integer", "min": 1},
            },
        }
    )


def original_basis(db, rid):
    """Run the pre-filter proof from 0012 over the same live typed projection."""
    src = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2/andromeda_db2/sql"
    source = (src / "0012_publication.sql").read_text(encoding="utf-8")
    a = source.index("CREATE OR REPLACE VIEW pub.entry_basis")
    b = source.index("CREATE FUNCTION pub._basis_contract(")
    view = source[a:].split(";", 1)[0].replace("pub.entry_basis", "pg_temp.all_basis")
    fn = source[b:].split("$$;", 1)[0] + "$$;"
    fn = fn.replace("pub._basis_contract", "pg_temp.trial_proof")
    fn = fn.replace("pub.entry_basis", "pg_temp.all_basis")
    with db.admin() as c, c.transaction(force_rollback=True):
        c.execute("SET LOCAL track_functions='all'")
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute(view)
        c.execute(fn)
        start = perf_counter()
        assert c.execute(
            """SELECT pg_temp.trial_proof(release_id,NULL,true)=coverage_report->'evidence'
               FROM pub.release_validation WHERE release_id=%s""",
            (rid,),
        ).fetchone() == (True,)
        ms = round(1000 * (perf_counter() - start), 3)
        count = c.execute(
            """SELECT calls FROM pg_stat_xact_user_functions
               WHERE schemaname='ext' AND funcname='_fields_at'"""
        ).fetchone()[0]
        return {"reads": count, "ms": ms}


def check_reads(db, rid, size):
    """Count accesses inside one transaction, independent of global statistics."""
    with db.admin() as c:
        c.execute("SET LOCAL track_functions='all'")

        def reads():
            return c.execute(
                """SELECT coalesce(sum(calls),0)::bigint FROM pg_stat_xact_user_functions
                     WHERE schemaname='ext' AND funcname='_fields_at'"""
            ).fetchone()[0]

        initial = reads()
        start = perf_counter()
        assert c.execute(
            """SELECT pub._basis_proof(release_id)=coverage_report->'evidence'
               FROM pub.release_validation WHERE release_id=%s""",
            (rid,),
        ).fetchone() == (True,)
        ms = round(1000 * (perf_counter() - start), 3)
        proof = reads()
        assert c.execute(
            "SELECT pub._collect_provenance_errors(%s)", (rid,)
        ).fetchone() == ([],)
        result = [proof - initial, reads() - proof]
        assert result == [size, size]
        return result, ms


def test_catalog_growth(db):
    org = make_org(db, "samples")
    oid, roles = org["org_id"], org["roles"]
    et, it, rt, rd = (
        roles[k]["token"] for k in ("editor", "importer", "reviewer", "reader")
    )
    first = None
    samples = []
    step = 0
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("importer", autocommit=True) as i,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("reader", autocommit=True) as reader,
    ):
        for connection in (i, e, r, reader):
            connection.execute("SET statement_timeout = '120s'")
        writer = Writer(oid, e, et, i, it)
        for size in (1, 8, 32, 64, 128, 256):
            declarations = {j: declaration(j) for j in range(step + 1, size + 1)}
            package = Bundle(declarations.values())
            report = {"kinds": size, "added": len(declarations)}
            times = {}
            with db.admin() as c:
                c.execute("SET LOCAL ROLE andromeda_db2_owner")
                start = perf_counter()
                installed = package.install(c)
                assert len(installed) == len(declarations)
            times["install"] = perf_counter() - start
            rows = {
                f"s{j}": (contract, {f"label_{j}": f"S{j}", "order_no": j}, ())
                for j, contract in declarations.items()
            }
            items = seed_items(db, oid, roles, rows, f"samples-{size}").values()
            start = perf_counter()
            written = writer.write(items)
            times["write"] = perf_counter() - start
            assert len(written) == len(declarations)
            assert all(len(entry["receipts"]) == 2 for entry in written.values())
            start = perf_counter()
            current = pub.publish_release(
                e,
                et,
                r,
                rt,
                oid,
                "samples",
                f"samples-{size}",
                valid_on=date(2026, 1, 1),
                policy_key=declaration(1).kind,
                policy_version="1",
            )
            times["publish"] = perf_counter() - start
            assert current["validation"]["status"] == "passed"
            assert current["entry_counts"] == {
                declaration(j).kind: 1 for j in range(1, size + 1)
            }
            if first is None:
                first = current["activation"]["release_id"]
            start = perf_counter()
            past = pub.verify_release(reader, rd, first)
            assert past["valid"] and past["entries_checked"] == 1
            times["verify_first"] = perf_counter() - start
            active = pub.read_active_release(reader, rd, oid, "samples")
            assert (
                len(active["entries"]) == size
                and active["id"] == current["activation"]["release_id"]
            )
            report["unfiltered_proof"] = original_basis(db, active["id"])
            first_counts, _ = check_reads(db, first, 1)
            latest_counts, ms = check_reads(db, active["id"], size)
            report["filtered_proof_ms"] = ms
            report["fields_read"] = {"first": first_counts, "current": latest_counts}
            report["seconds"] = times
            report["first_still_valid"] = True
            samples.append(report)
            step = size
    print("GROWTH_JSON=" + json.dumps({"growth": samples}, sort_keys=True))
