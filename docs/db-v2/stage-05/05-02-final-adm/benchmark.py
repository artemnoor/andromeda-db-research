"""Compare identical synthetic histories and time the writer transaction."""

import json
import sqlite3
from contextlib import closing
from statistics import median
from time import perf_counter_ns

from andromeda_db2 import __version__
from andromeda_db2.adm.delivery import _canonical
from test_adm_delivery import CAMPAIGN, OWNER, STREAM, envelope, packet, receiver


def seed(db, size):
    receiver(db)
    for seq in range(1, size + 1):
        code = f"e{seq}"
        parent = "root" if seq == 1 else f"e{seq - 1}"
        batch, manifest, parts = packet(envelope(code, code, parent, seq))
        key = ("reader", batch, _canonical(manifest))
        db.execute("INSERT INTO received(recipient,batch,manifest) VALUES (?,?,?)", key)
        db.execute(
            "INSERT INTO processed(recipient,batch,manifest) VALUES (?,?,?)", key
        )
        db.execute(
            "INSERT INTO part(recipient,owner,code,batch,body) VALUES (?,?,?,?,?)",
            ("reader", OWNER, code, batch, _canonical(parts[0])),
        )
    db.execute(
        "INSERT INTO current_head VALUES (?,?,?,?,?,?,?)",
        ("reader", OWNER, CAMPAIGN, STREAM, size, f"e{size}", 1),
    )
    db.commit()


def measure(size):
    samples = {"accept_ms": [], "transaction_ms": [], "duplicate_ms": []}
    batch, manifest, parts = packet(envelope("next", "next", f"e{size}", size + 1, 0))

    def trace(sql):
        if sql == "BEGIN IMMEDIATE":
            begins.append(perf_counter_ns())

    with closing(sqlite3.connect(":memory:")) as original:
        seed(original, size)
        for _ in range(9):
            with closing(sqlite3.connect(":memory:")) as db:
                original.backup(db)
                inbox = receiver(db)
                begins = []
                db.set_trace_callback(trace)
                start = perf_counter_ns()
                assert inbox.accept(batch, manifest, parts) == "applied"
                end = perf_counter_ns()
                assert len(begins) == 1
                samples["accept_ms"].append((end - start) / 1e6)
                samples["transaction_ms"].append((end - begins[0]) / 1e6)
                assert inbox.accept(batch, manifest, ()) == "duplicate"
                samples["duplicate_ms"].append((perf_counter_ns() - end) / 1e6)
                assert inbox.head(OWNER, CAMPAIGN, STREAM)["head"]["seats"] == 0
    return {
        "history": size,
        "medians": {key: round(median(values), 3) for key, values in samples.items()},
        "samples": {
            key: [round(x, 3) for x in values] for key, values in samples.items()
        },
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "sdk": __version__,
                "sqlite": sqlite3.sqlite_version,
                "results": [measure(size) for size in (100, 1000, 5000)],
            },
            indent=2,
        )
    )
