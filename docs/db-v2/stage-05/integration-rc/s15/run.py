"""Stage 04 SQL control. No external DSN, API or Product database."""

import argparse
import csv
import gzip
import hashlib
import json
import multiprocessing
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import psutil
import psycopg
from andromeda_db2 import sandbox

HERE = Path(__file__).resolve()
ROOT = HERE.parents[5]
STAGE = ROOT / "db-v2/stage-04"
sys.path.insert(0, str(STAGE / "benchmarks"))
sys.path.insert(0, str(STAGE / "validation"))
import cluster
import lab
import pilot

OPS = ["card"] * 3 + ["compare"] * 2 + ["fts"] * 2 + ["substring", "aggregate", "transaction"]
LIMITS = {"card": 300, "compare": 800, "fts": 500, "substring": 500}
CLIENTS = 32
RECOVERY_KEYS = ("timeout", "disconnect", "fast_restart")


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    tmp = path.with_suffix("." + uuid4().hex)
    tmp.write_text(
        json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def read(path):
    return json.loads(path.read_bytes())


def inputs(full):
    files = [
        HERE,
        Path(pilot.__file__),
        Path(lab.__file__),
        Path(cluster.__file__),
        lab.UPSTREAM,
        STAGE / "experimental-schema/lab.sql",
        STAGE / "experimental-protocol.md",
        STAGE.parent / "stage-03/stage04-test-plan.md",
    ]
    pg = Path(os.environ["ANDROMEDA_DB2_PG_BIN"])
    return {
        "mode": "full" if full else "diagnostic",
        "workers": CLIENTS,
        "warmup": 600 if full else 1,
        "seconds": 300 if full else 3,
        "repeats": 3 if full else 1,
        "budgets_ms": LIMITS,
        "minimum_fraction": 0.99,
        "maximum_errors": 0,
        "maximum_ratio": 2,
        "research_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "files": {str(f.relative_to(ROOT).as_posix()): sha(f) for f in files},
        "postgres_sha256": sha(pg / ("postgres.exe" if os.name == "nt" else "postgres")),
        "sdk": version("andromeda-db2"),
        "sandbox_sha256": sha(Path(sandbox.__file__)),
        "python": platform.python_version(),
        "psycopg": psycopg.__version__,
        "psutil": psutil.__version__,
        "os": platform.system(),
        "logical_cpu": psutil.cpu_count(),
        "ram": psutil.virtual_memory().total,
    }


class Local(sandbox.Sandbox):
    @property
    def data(self):
        return self.pg


def snapshot(conn):
    lsn, size, timed, requested = conn.execute("""
        SELECT pg_current_wal_insert_lsn(),pg_database_size(current_database()),
               checkpoints_timed, checkpoints_req FROM pg_stat_bgwriter""").fetchone()
    indexes = dict(
        conn.execute("""SELECT indexrelname,pg_relation_size(indexrelid)
        FROM pg_stat_user_indexes WHERE schemaname='lab' AND
        (relname LIKE 'bench_%' OR relname IN ('organization','program'))""").fetchall()
    )
    return {
        "utc": now(),
        "lsn": lsn,
        "db_bytes": size,
        "timed": timed,
        "requested": requested,
        "index_bytes": indexes,
    }


def _sample_process(callback, home, api_pid, client_pid, stop, send):
    # Read the private connection settings in this process only. Neither DSN nor
    # credentials are pickled in the process arguments or written to the report.
    with send:
        db = Local(Path(home))
        db.api_pid = api_pid
        db.client_pid = client_pid
        samples = []
        send.send("ready")
        callback(db, stop, samples)
        send.send(samples)


@contextmanager
def sampler(db, callback):
    """Keep psutil enumeration out of the measured client's interpreter."""
    context = multiprocessing.get_context("spawn")
    stop = context.Event()
    receive, send = context.Pipe(duplex=False)
    worker = context.Process(
        target=_sample_process,
        args=(callback, db.home, getattr(db, "api_pid", None), os.getpid(), stop, send),
    )
    samples = []
    worker.start()
    send.close()
    with receive:
        try:
            if not receive.poll(60) or receive.recv() != "ready":
                raise RuntimeError("Resource sampler did not start")
            yield samples
        finally:
            stop.set()
            try:
                # The result can exceed the OS pipe buffer. Read before joining.
                if not receive.poll(60):
                    raise RuntimeError("Resource sampler did not finish")
                samples.extend(receive.recv())
            finally:
                worker.join(10)
                if worker.is_alive():
                    worker.terminate()
                    worker.join()
            if worker.exitcode:
                raise RuntimeError("Resource sampler failed")


def observe(db, stop, samples):
    # Only the PID is ASCII. Other lines can use the native Windows code page.
    with (db.pg / "postmaster.pid").open("rb") as file:
        pg = psutil.Process(int(file.readline()))
    client = psutil.Process(db.client_pid)
    api_processes = [psutil.Process(pid) for pid in db.api_pid or ()]
    processes = list({
        item.pid: item
        for parent in api_processes
        for item in [parent, *parent.children(recursive=True)]
    }.values())
    for process in processes:
        process.cpu_percent()
    client.cpu_percent()
    psutil.cpu_percent()
    with db.connect(autocommit=True) as conn:
        while not stop.wait(1):
            io = psutil.disk_io_counters()
            waits = conn.execute("""SELECT coalesce(wait_event_type,'CPU'),count(*)
                FROM pg_stat_activity WHERE backend_type='client backend'
                AND pid<>pg_backend_pid() AND state='active' GROUP BY 1""").fetchall()
            rss = pg.memory_info().rss
            count = 1
            for child in pg.children():
                try:
                    rss += child.memory_info().rss
                    count += 1
                except psutil.NoSuchProcess:
                    continue
            sample = {
                "utc": now(),
                "host_cpu_percent": psutil.cpu_percent(),
                "postgres_sum_rss_bytes": rss,
                "active_waits": dict(waits),
                "client_rss_bytes": client.memory_info().rss,
                "client_cpu_percent": client.cpu_percent(),
            }
            if api_processes:
                sample.update(
                    host_available_bytes=psutil.virtual_memory().available,
                    host_read_bytes=io.read_bytes if io else None,
                    host_write_bytes=io.write_bytes if io else None,
                    api_rss_bytes=sum(p.memory_info().rss for p in processes if p.is_running()),
                    api_cpu_percent=sum(p.cpu_percent() for p in processes if p.is_running()),
                )
            else:
                sample.update(
                    postgres_process_count=count,
                    host_available_memory=psutil.virtual_memory().available,
                    host_io_read_bytes=io.read_bytes if io else None,
                    host_io_write_bytes=io.write_bytes if io else None,
                )
            samples.append(sample)


def phase(pool, clients, size, rate, seconds, number):
    cancelled = threading.Event()
    start = time.perf_counter() + 0.05

    def worker(offset):
        conn = clients[offset]
        batch = []
        for i in range(offset, rate * seconds, CLIENTS):
            if cancelled.is_set():
                break
            due = start + i / rate
            delay = due - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            began = time.perf_counter()
            op = OPS[i % 10]
            error = ""
            try:
                kind, ok = pilot.perform(conn, i, size, number)
                ok = ok and kind == op
            except psycopg.Error as exc:
                ok, error = False, exc.sqlstate or type(exc).__name__
            end = time.perf_counter()
            batch.append(
                (
                    i,
                    op,
                    (began - due) * 1000,
                    (end - due) * 1000,
                    (end - began) * 1000,
                    ok,
                    error,
                    end <= start + seconds,
                )
            )
        return batch

    try:
        batches = list(pool.map(worker, range(CLIENTS)))
    finally:
        cancelled.set()
    elapsed = max(seconds, time.perf_counter() - start)
    time.sleep(max(0, start + seconds - time.perf_counter()))
    return sorted(row for batch in batches for row in batch), elapsed


def summarize(rows, elapsed, rate):
    stats = pilot.metrics([r[:7] for r in rows], elapsed)
    # The original pilot counts attempts. Count only successful completions here.
    stats["ops_per_second"] = sum(bool(r[5]) for r in rows) / elapsed
    failures = []
    for op, metrics in stats["by_operation"].items():
        group = [r for r in rows if r[1] == op]
        metrics.update(
            errors=sum(bool(r[6]) for r in group),
            timeouts=sum(r[6] == "57014" for r in group),
            mismatches=sum(not r[5] and not r[6] for r in group),
            served=sum(r[5] and r[7] for r in group) / len(group),
        )
        if metrics["served"] < 0.99 or metrics["errors"] or metrics["mismatches"]:
            failures.append(op + ":flow_or_error")
        if op in LIMITS:
            for p in ("p95_ms", "p99_ms"):
                if metrics[p] > LIMITS[op]:
                    failures.append(op + ":" + p)
    if stats["ops_per_second"] < 0.99 * rate:
        failures.append("throughput")
    return dict(
        **stats,
        served_fraction=sum(r[5] and r[7] for r in rows) / len(rows),
        elapsed=elapsed,
        rate=rate,
        failures=failures,
    )


def integrity(conn, phases):
    # Check every committed key on both sides, including rolled-back probes.
    expected = {
        k * 10000000 + r[0]
        for k, (rows, _) in enumerate(phases)
        for r in rows
        if r[1] == "transaction" and r[5]
    }
    actual = conn.execute("""SELECT id, label, c.revision, p.revision, v.revision
        FROM lab.bench_change c FULL JOIN lab.bench_publication p USING(id)
        FULL JOIN lab.bench_projection v USING(id)""").fetchall()
    return len(actual) == len(expected) and all(
        key in expected and fields == ["edited", 2, 2, 2] for key, *fields in actual
    )


def recovery(db, size, phases):
    # Abort complete but uncommitted changes by timeout, lost client and server shutdown.
    outcomes = []
    for k in range(3):
        conn = db.connect(autocommit=True)
        try:
            conn.execute("BEGIN")
            _, ok = pilot.perform(conn, 9, size, 10 + k)
            if k == 0:
                conn.execute("SET LOCAL statement_timeout='100ms'")
                try:
                    conn.execute("SELECT pg_sleep(1)")
                    ok = False
                except psycopg.errors.QueryCanceled:
                    conn.execute("ROLLBACK")
            elif k == 2:
                db.stop()
                db.start()
        finally:
            conn.close()
        with db.connect(autocommit=True) as check:
            results = [pilot.perform(check, i, size, 20) for i in range(9)]
            outcomes.append(ok and integrity(check, phases) and all(v for _, v in results))
    return dict(zip(RECOVERY_KEYS, outcomes, strict=True))


def measure(db, profile, size, rate, folder):
    step = rate == 100 and size != 1
    seconds = profile["seconds"]
    with ExitStack() as stack:
        ctl = stack.enter_context(db.connect(autocommit=True))
        pilot.deploy(ctl)
        pilot.setup(ctl, size)
        clients = [stack.enter_context(db.connect(autocommit=True)) for _ in range(CLIENTS)]
        for conn in clients:
            conn.execute("SET statement_timeout='10s'")
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=CLIENTS + 1))
        phases = [phase(pool, clients, size, rate, profile["warmup"], 0)]
        ctl.execute("CHECKPOINT")
        before = snapshot(ctl)
        with sampler(db, observe) as samples:
            phases.append(phase(pool, clients, size, rate, seconds, 1))
            middle = snapshot(ctl)
            if step:
                phases.append(phase(pool, clients, size, 500, seconds, 2))
            after = snapshot(ctl) if step else middle
        if not samples:
            raise RuntimeError("Resource sampling unavailable")
        result = {
            "before": before,
            "middle": middle,
            "after": after,
            "samples": len(samples),
            "max_rss": max(s["postgres_sum_rss_bytes"] for s in samples),
            "mean_cpu": statistics.mean(s["host_cpu_percent"] for s in samples),
            "integrity": integrity(ctl, phases),
        }
        with gzip.open(folder / "resources.json.gz", "wt", encoding="utf-8") as f:
            json.dump(samples, f)
        with gzip.open(
            folder / "requests.csv.gz", "wt", newline="", encoding="utf-8", compresslevel=2
        ) as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "phase",
                    "i",
                    "operation",
                    "queue_ms",
                    "from_due_ms",
                    "service_ms",
                    "correct",
                    "error",
                    "within_window",
                ]
            )
            for index, (rows, elapsed) in enumerate(phases):
                key = ("warmup", "window", "step")[index]
                result[key] = summarize(rows, elapsed, rate if index < 2 else 500)
                if index:
                    result[key]["wal_bytes"] = ctl.execute(
                        "SELECT pg_wal_lsn_diff(%s,%s)::bigint",
                        (
                            (middle if index == 1 else after)["lsn"],
                            (before if index == 1 else middle)["lsn"],
                        ),
                    ).fetchone()[0]
                writer.writerows((key, *row) for row in rows)
    if step:
        result["recovery"] = recovery(db, size, phases)
    return result


def run(profile, folder, size, rate, repeat):
    folder.mkdir()
    write(
        folder / "plan.json",
        {"start": now(), "profile": profile, "size": size, "rate": rate, "repeat": repeat},
    )
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        db = Local(Path(tmp) / "lab", creating=True)
        try:
            db.init_cluster()
            with db.connect(control=True, autocommit=True) as conn:
                conn.execute(
                    psycopg.sql.SQL("CREATE DATABASE {}").format(psycopg.sql.Identifier(db.name))
                )
            result = measure(db, profile, size, rate, folder)
        finally:
            db.stop()
    write(folder / "result.json", result)
    write(folder / "checksums.json", {p.name: sha(p) for p in folder.iterdir()})


def cell(out, profile, size, rate, repeat):
    name = f"r{repeat}-u{size}-q{rate}"
    folder = out / name
    if not folder.exists():
        print(now(), name, flush=True)
        stage = out / ("pending-" + uuid4().hex)
        run(profile, stage, size, rate, repeat)
        stage.rename(folder)
        if profile["mode"] == "full":
            time.sleep(10)
    sums = read(folder / "checksums.json")
    plan = read(folder / "plan.json")
    if sums != {
        n: sha(folder / n)
        for n in ("plan.json", "result.json", "resources.json.gz", "requests.csv.gz")
    } or (plan["profile"], plan["size"], plan["rate"], plan["repeat"]) != (
        profile,
        size,
        rate,
        repeat,
    ):
        raise ValueError(f"Unverified checkpoint {name}")
    return dict(name=name, started=plan["start"], sha256=sums, **read(folder / "result.json"))


def recovery_ok(data, expected):
    probes = data.get("recovery")
    return (
        isinstance(probes, dict)
        and probes.keys() == set(expected)
        and all(value is True for value in probes.values())
    )


def report(profile, results, *, recovery_keys=RECOVERY_KEYS):
    if profile["mode"] == "full":
        expected = {
            (n, size, rate)
            for n in range(1, 4)
            for size in (1, 10, 30, 100)
            for rate in (20, 100, 500)
        }
        if results.keys() != expected:
            raise ValueError("Incomplete matrix")
        for (_, size, rate), data in results.items():
            step = size > 1 and rate == 100
            if ("step" in data) != step or (step and not data.get("recovery")):
                raise ValueError("Incomplete stress series")
    ratios, spread = {}, {}
    s15, s16 = [], []

    def compare(key, base, test):
        values = {
            op: round(metrics["p95_ms"] / base["by_operation"][op]["p95_ms"], 6)
            for op, metrics in test["by_operation"].items()
        }
        ratios[key] = values
        if any(
            m["p95_ms"] > 2 * base["by_operation"][op]["p95_ms"]
            for op, m in test["by_operation"].items()
        ):
            s16.append(key)

    for (n, size, rate), data in results.items():
        name = data["name"]
        window = data["window"]
        if (
            window["failures"]
            or not data["integrity"]
            or data["warmup"]["errors"]
            or data["warmup"]["semantic_mismatches"]
        ):
            s15.append(name)
            s16.append(name + "-baseline")
        if "step" in data:
            if data["step"]["failures"] or not recovery_ok(data, recovery_keys):
                s16.append(name)
            compare(name + "-step", window, data["step"])
        if size in (10, 100):
            compare(name + "-volume", results[n, size // 10, rate]["window"], window)
        if profile["mode"] == "full" and rate in (100, 500):
            compare(name + "-rate", results[n, size, rate // 5]["window"], window)
        for key in ("window", "step"):
            if key not in data:
                continue
            group = spread.setdefault(f"u{size}-q{rate}-{key}", {})
            group.setdefault("ops_per_second", []).append(data[key]["ops_per_second"])
            for op, m in data[key]["by_operation"].items():
                for p in ("p50_ms", "p95_ms", "p99_ms"):
                    group.setdefault(op + "_" + p, []).append(m[p])
    for group in spread.values():
        for key, values in group.items():
            group[key] = [min(values), statistics.median(values), max(values)]
    diagnostic = profile["mode"] != "full"
    return {
        "profile": profile,
        "source": "synthetic Stage 04 SQL only",
        "status": "DIAGNOSTIC" if diagnostic else "FAIL" if s15 or s16 else "PASS",
        "s15_failures": s15,
        "s16_failures": s16,
        "p95_ratios": ratios,
        "min_median_max": spread,
        "cells": list(results.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    if any((p / ".git").exists() for p in (out, *out.parents)):
        parser.error("Choose a private directory outside Git")
    profile = inputs(args.full)
    plan = out / "protocol.json"
    if not plan.exists():
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            parser.error("Expected empty directory or previous run")
        write(plan, {"started": now(), "profile": profile})
    if read(plan)["profile"] != profile:
        parser.error("Different executable inputs or mode. Choose a new directory")
    results = {}
    for n in range(1, profile["repeats"] + 1):
        for size in (1, 10, 30, 100) if args.full else (1, 10):
            for rate in (20, 100, 500) if args.full else (100,):
                if inputs(args.full) != profile:
                    raise RuntimeError("Inputs changed during execution")
                result = cell(out, profile, size, rate, n)
                results[n, size, rate] = result
                print(now(), result["name"], result["window"]["failures"], flush=True)
                write(out / "progress.json", {"status": "PARTIAL", "cells": list(results.values())})
    if inputs(args.full) != profile:
        raise RuntimeError("Inputs changed during execution")
    summary = report(profile, results)
    write(out / "summary.json", summary)
    print(summary["status"], summary["s15_failures"], summary["s16_failures"])
    return int(bool(summary["s15_failures"] or summary["s16_failures"]))


if __name__ == "__main__":
    sys.exit(main())
