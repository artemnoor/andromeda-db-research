"""Growing number of independent types on one channel, with historical verification."""

import json
from datetime import date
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
        for size in (1, 8, 32, 64):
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
            report["seconds"] = times
            report["first_still_valid"] = True
            samples.append(report)
            step = size
    print("GROWTH_JSON=" + json.dumps({"growth": samples}, sort_keys=True))
