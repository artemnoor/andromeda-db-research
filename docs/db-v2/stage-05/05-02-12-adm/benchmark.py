"""Measure reconciliation for identical synthetic persisted streams."""

import json
import sqlite3
from contextlib import closing
from statistics import median
from time import perf_counter_ns

from andromeda_db2 import __version__
from andromeda_db2.adm.delivery import _canonical
from test_adm_delivery import CAMPAIGN, OWNER, STREAM, envelope, packet, receiver


def measure(size):
    with closing(sqlite3.connect(":memory:")) as seed:
        receiver(seed)
        for seq in range(1, size + 1):
            code = f"e{seq}"
            parent = "root" if seq == 1 else f"e{seq - 1}"
            batch, manifest, parts = packet(envelope(code, code, parent, seq))
            key = ("reader", batch, _canonical(manifest))
            seed.execute(
                "INSERT INTO received(recipient,batch,manifest) VALUES (?,?,?)", key
            )
            seed.execute(
                "INSERT INTO processed(recipient,batch,manifest) VALUES (?,?,?)", key
            )
            seed.execute(
                "INSERT INTO part(recipient,owner,code,batch,body) VALUES (?,?,?,?,?)",
                ("reader", OWNER, code, batch, _canonical(parts[0])),
            )
        seed.execute(
            "INSERT INTO current_head VALUES (?,?,?,?,?,?,?)",
            ("reader", OWNER, CAMPAIGN, STREAM, size, f"e{size}", 1),
        )
        seed.commit()
        value = packet(envelope("next", "next", f"e{size}", size + 1, 0))

        times = []
        for _ in range(9):
            with closing(sqlite3.connect(":memory:")) as db:
                seed.backup(db)
                inbox = receiver(db)
                start = perf_counter_ns()
                assert inbox.accept(*value) == "applied"
                times.append((perf_counter_ns() - start) / 1e6)
                assert inbox.head(OWNER, CAMPAIGN, STREAM)["head"]["seats"] == 0
        return {
            "history": size,
            "median_ms": round(median(times), 3),
            "samples_ms": [round(x, 3) for x in times],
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
