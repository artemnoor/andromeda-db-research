"""One isolated scale point. Emit anonymous JSON only after all invariants pass."""

import argparse
import hashlib
import json
import math
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from uuid import NAMESPACE_URL, uuid5

from andromeda_db2 import __version__
from andromeda_db2.portal import Portal
from andromeda_db2.sandbox import Sandbox, need

from seed import seed, size


@contextmanager
def laboratory():
    tmp = TemporaryDirectory()
    try:
        box = Sandbox(Path(tmp.name) / "lab", creating=True)
        try:
            box.init_cluster()
            box.prepare_roles()
            box.migrate()
            yield box
        finally:
            box.stop()
    finally:
        for i in range(24):
            try:
                tmp.cleanup()
                break
            except PermissionError:
                if i == 23:
                    raise
                time.sleep(0.25)


def summarize(milliseconds):
    samples = sorted(milliseconds)
    n = len(samples)
    data = {
        "n": n,
        "total_ms": round(sum(samples), 3),
        "max_ms": round(max(samples), 3),
    }
    for q in (50, 95, 99):
        if q == 50 or (q == 95 and n >= 20) or n >= 100:
            data[f"p{q}_ms"] = round(samples[math.ceil(q * n / 100) - 1], 3)
    return data


def wal(box):
    with box.connect() as control:
        return int(
            control.execute(
                "SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),'0/0')"
            ).fetchone()[0]
        )


def audit(box, n):
    counts = {}
    expected = {
        "portal.card": 152,
        "portal.exam": 456,
        "cur.document": 551,
        "cur.edition": 152,
        "cur.element": 14165,
        "cur.choice_group": 608,
        "cur.occurrence": 1216,
        "portal.plan_projection": 152,
    }
    with box.connect() as control:
        for table, total in expected.items():
            source = (
                table
                if table != "portal.exam"
                else "portal.exam JOIN portal.card USING(delivery_id,card_key)"
            )
            groups = control.execute(
                f"SELECT count(*) FROM {source} GROUP BY organization_id"
            ).fetchall()
            need(
                len(groups) == n and all(row[0] == total for row in groups),
                "count mismatch: " + table,
            )
            counts[table] = sum(r[0] for r in groups)
    return counts


def exercise(box, report, n, repeats):
    baseline = report["releases"][-1]
    reference = report["cards"][0]
    key = reference["id"]
    source = reference["source"]
    first = box.portal().program(key)
    need(
        first["release_id"] == baseline
        and first["source"]["sha256"] == source["sha256"]
        and first["admission"][0]["exams"] == reference["admission"][0]["exams"]
        and len(first["plan"]["elements"]) == 94
        and len(first["plan"]["choice_groups"]) == 4,
        "unexpected initial card",
    )
    observed = []
    changed = {baseline: source["locator"]}
    stats = {"search": [], "card": [], "publish": []}
    overlap = 0
    gate = Barrier(2, timeout=90)
    windows = []

    def writer():
        nonlocal baseline
        with box.connect("editor", autocommit=True) as conn:
            publisher = Portal(conn, box.local["tokens"]["curator"])
            for index in range(repeats):
                loc = f"Sheet {index + 1}"
                correction = {
                    "locator": loc,
                    "note": "Synthetic locator update",
                    "source_sha256": source["sha256"],
                }
                command = str(
                    uuid5(
                        NAMESPACE_URL, "https://u001.example.test/change/" + str(index)
                    )
                )
                gate.wait()
                start = time.perf_counter()
                result = publisher.publish(key, baseline, command, correction)
                stop = time.perf_counter()
                windows.append((start, stop))
                stats["publish"].append(1000 * (stop - start))
                need(not result["replayed"], "unexpected receipt replay")
                baseline = result["release_id"]
                changed[baseline] = loc

    def reader():
        with box.connect("reader", autocommit=True) as conn:
            public = Portal(conn, box.local["tokens"]["public"])
            for index in range(repeats):
                gate.wait()
                for operation in (
                    ("card", "search") if index % 2 == 0 else ("search", "card")
                ):
                    start = time.perf_counter()
                    response = (
                        public.program(key)
                        if operation == "card"
                        else public.catalog(
                            q="Обработка данных 001", year=2026, limit=10
                        )
                    )
                    stop = time.perf_counter()
                    stats[operation].append(1000 * (stop - start))
                    if operation == "search":
                        rows = response["items"]
                        need(
                            [r["id"] for r in rows]
                            == [f"u{j:03}-p001" for j in range(1, min(n, 10) + 1)]
                            and all(
                                r["release_id"] == response["release_id"] for r in rows
                            ),
                            "search scope",
                        )
                        result = rows[0]
                    else:
                        result = response
                        need(result["plan"] == first["plan"], "plan changed")
                    need(
                        result["id"] == key
                        and result["source"]["sha256"] == source["sha256"],
                        "wrong proof",
                    )
                    observed.append(
                        (
                            result["release_id"],
                            result["source"]["locator"],
                            start,
                            stop,
                            index,
                        )
                    )

    def guarded(action):
        try:
            action()
        except BaseException:
            gate.abort()
            raise

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        workers = [pool.submit(guarded, action) for action in (writer, reader)]
        for task in workers:
            task.result()
    elapsed = time.perf_counter() - start
    for release, locator, a, b, index in observed:
        o, p = windows[index]
        overlap += int(a < p and b > o)
        need(changed[release] == locator, "incoherent snapshot")
    need(
        overlap > 0 and len(changed) == repeats + 1,
        "missing concurrent interval or duplicate release",
    )
    latest = box.portal().program(key)
    need(
        latest["release_id"] == baseline
        and latest["source"]["locator"] == changed[baseline],
        "wrong head",
    )
    need(
        box.portal("auditor").history(key, first["release_id"]) == first,
        "history mismatch",
    )
    return {
        "operations": {k: summarize(v) for k, v in stats.items()},
        "wall_seconds": round(elapsed, 3),
        "reads_overlapping_write": overlap,
        "errors": 0,
        "seen_releases": len({r[0] for r in observed}),
        "old_locator": first["source"]["locator"],
        "new_locator": changed[baseline],
        "history": "PASS",
    }


def run(n, repeats):
    with laboratory() as box:
        need(
            shutil.disk_usage(box.home).free > 1_000_000_000 + n * 30_000_000,
            "insufficient temporary space",
        )
        beginning = wal(box)
        report = seed(box, universities=n, programs=152, detailed=True)
        imported = wal(box)
        start = time.perf_counter()
        counts = audit(box, n)
        audit_seconds = time.perf_counter() - start
        mixed = exercise(box, report, n, repeats)
        metrics = report["metrics"]
        delta = report["after_bytes"] - report["before_bytes"]
        result = {
            "status": "PASS",
            "profile": "synthetic",
            "universities": n,
            "sdk": __version__,
            "migration": box.schema(),
            "postgres": "16.12",
            "counts": counts,
            "audit_seconds": round(audit_seconds, 3),
            "seed_sha256": hashlib.sha256(
                Path(__file__).with_name("seed.py").read_bytes()
            ).hexdigest(),
            "database_bytes": {
                "empty": report["before_bytes"],
                "loaded": report["after_bytes"],
                "final": size(box),
                "increment_per_program": round(delta / (152 * n)),
            },
            "wal_bytes": {
                "import": imported - beginning,
                "mixed_and_audit": wal(box) - imported,
            },
            "import_seconds": round(report["seconds"], 3),
            "import_ms_per_program": round(report["seconds"] * 1000 / (152 * n), 3),
            "import_stages": {
                stage: summarize([m[stage] * 1000 for m in metrics])
                for stage in ("bind", "plans", "stage", "review", "install")
            },
            "curriculum_projection": summarize(
                [m["projection"]["milliseconds"] for m in metrics]
            ),
            "recomputed_pairs": sum(m["projection"]["recomputed"] for m in metrics),
            "parallel": mixed,
        }
        need(result["recomputed_pairs"] == n, "missing career projections")
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--universities", type=int, choices=[1, 2, 5, 10, 20, 30], default=2
    )
    parser.add_argument("--repeats", type=int, default=100)
    args = parser.parse_args()
    need(args.repeats > 0, "invalid sample")
    print(json.dumps(run(args.universities, args.repeats), indent=2))
