"""Synthetic Stage 05.2.4 load and correctness drill. Only disposable PG16."""

import json
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from math import ceil
from pathlib import Path
from threading import Barrier
from time import perf_counter, sleep

sdk = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(sdk), str(sdk / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from test_adm import Lab, application, manifest, u

from andromeda_db2.adm.network import network


def run(db, stack):
    lab = Lab(db, stack)
    j = manifest(lab.org)
    j["resources"][0]["capacity"] = j["allocations"][0]["quantity"] = 3
    for b in j["bases"]:
        b.update(cap=3, effect="standard")
    for p in j["pools"]:
        p["cap"] = 2
    j["quotas"][0].update(lo=2, hi=3)
    lab.setup(j)
    start = perf_counter()
    for i in range(50):
        row = application(300 + i, 6, 50 + i)
        row["preferences"].append(
            {**row["preferences"][0], "pool": u(7), "basis": u(27), "priority": 2 + i}
        )
        lab.packet(row, i + 1, i)
    lab.seal(40, 50, 50)
    lab.seal(41, 0, 51)
    report = {
        "persons": 50,
        "linked_options": 100,
        "load_seconds": round(perf_counter() - start, 3),
    }
    t = perf_counter()
    rev, plan = lab.editor.prepare()
    assert plan["plan"] == [
        [u(347), u(7), u(27)],
        [u(348), u(6), u(26)],
        [u(349), u(6), u(26)],
    ]
    report["prepare_seconds"] = round(perf_counter() - t, 3)
    t = perf_counter()
    check = lab.editor.certify(plan)
    assert check["status"] == "certified" and check["objective"] == plan["objective"]
    report["verification_seconds"] = round(perf_counter() - t, 3)
    report["states_checked"] = check["states_checked"]
    barrier = Barrier(5, timeout=60)
    proposal = {k: plan[k] for k in ("plan", "stamp", "projection")}

    def compete(i):
        with db.connect("editor", autocommit=True) as conn:
            barrier.wait()
            start = perf_counter()
            result = replace(lab.editor, connection=conn).command(
                "commit", f"writer-{i}", rev, **proposal
            )
            return result, round(1000 * (perf_counter() - start), 2)

    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(compete, range(5)))
    report["writers"] = sorted(r["status"] for r, _ in results)
    assert report["writers"] == ["published"] + ["stale"] * 4
    report["write_ms"] = sorted(elapsed for _, elapsed in results)
    issued = next(r for r, _ in results if r["status"] == "published")
    lab.reviewer.command(
        "withdraw",
        "back",
        rev + 1,
        person=u(347),
        certificate=issued["certificate"],
        decision=lab.decision,
    )
    for _ in range(100):
        assert lab.reader.read("balance")["funds"][0]["used"] == 2
    report["correct_reads_after_withdrawal"] = 100
    report["read_windows"] = []
    for workers, rate in [(1, 20), (8, 100), (32, 500)]:
        gate = Barrier(workers, timeout=60)

        def read(i, gate=gate, rate=rate, workers=workers):
            with db.connect("reader", autocommit=True) as conn:
                client = replace(lab.reader, connection=conn)
                gate.wait()
                t0 = perf_counter()
                times = []
                for pos in range(i, rate * 3, workers):
                    sleep(max(0, t0 + pos / rate - perf_counter()))
                    t1 = perf_counter()
                    response = client.read("balance")
                    times.append((perf_counter() - t1) * 1000)
                    assert (
                        response["revision"] == rev + 2
                        and response["funds"][0]["used"] == 2
                    )
                return times, perf_counter() - t0

        with ThreadPoolExecutor(workers) as pool:
            batches = list(pool.map(read, range(workers)))
        times = sorted(t for group, _ in batches for t in group)
        report["read_windows"].append(
            {
                "connections": workers,
                "target_rps": rate,
                "calls": len(times),
                "seconds": round(max(t for _, t in batches), 3),
                "p95_ms": round(times[ceil(0.95 * len(times)) - 1], 3),
            }
        )
    return report


def scale():
    # Separate solver-only run. Two pools share one physical seat.
    data = {
        "pools": [{"id": i, "cap": 1, "fund": "shared"} for i in (0, 1)],
        "resources": [{"kind": "seat", "id": "shared", "capacity": 1}],
        "limits": [{"pool": i, "basis": "standard", "cap": 1} for i in (0, 1)],
        "members": [],
        "quotas": [],
    }
    options = [
        [i, p, "standard", "shared", None, 100 if i == 0 else 90, 1 + p]
        for i in range(15000)
        for p in (0, 1)
    ]
    start = perf_counter()
    result = network(data, options)
    assert result["status"] == "candidate" and result["plan"] == [[0, 0, "standard"]]
    return {
        "options": len(options),
        "seconds": round(perf_counter() - start, 3),
        "status": result["status"],
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"]) as root:
        cluster = DisposableCluster(Path(root))
        try:
            cluster.start()
            template = template_cluster.__wrapped__(cluster)
            with ExitStack() as stack:
                result = run(
                    _make_test_database(template, template["template_db"]), stack
                )
        finally:
            cluster.stop()
    print(json.dumps({"postgresql": result, "solver_only": scale()}, indent=2))
