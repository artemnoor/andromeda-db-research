"""One isolated PostgreSQL and HTTP V2 matrix. No external DSN or endpoint."""

import argparse
import csv
import gzip
import json
import math
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

import andromeda_api
import psutil
from andromeda_db2 import config
from andromeda_db2.sandbox import reserve_port, runtime
from traffic import BUDGET, Client, Oracle, Problem, check, head, run_phase

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from s15 import run as controls
from scale import seed

write, read, sha, now = controls.write, controls.read, controls.sha, controls.now


@contextmanager
def local():
    workspace = tempfile.TemporaryDirectory()
    db = controls.Local(Path(workspace.name) / "stand", creating=True)
    try:
        yield db
    finally:
        db.stop()
        # pg_ctl may exit just before Windows releases an inherited log handle.
        for attempt in range(10):
            try:
                workspace.cleanup()
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.5)


@contextmanager
def api(db, expected):
    db.verify()
    port = reserve_port()
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "andromeda_api.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--workers",
        str(db.workers),
        "--no-proxy-headers",
        "--no-access-log",
        "--log-level",
        "warning",
    ]
    with runtime.child(
        cmd,
        db.home,
        {
            **runtime.local_env(),
            **db.api_environment(),
            "ANDROMEDA_DB2_API_WORKERS": str(db.workers),
        },
        db.home / "api.log",
    ) as proc:
        try:
            runtime.ready(proc, runtime.origin(port), expected)
            db.api_pid = proc.pid
            yield port
        finally:
            # On Windows the virtual environment may have a separate launcher.
            # Only touch this owned child tree, including Uvicorn supervisors.
            if proc.poll() is None:
                children = psutil.Process(proc.pid).children(recursive=True)
                proc.terminate()
                proc.wait(timeout=10)
                for child in children:
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        continue
                _, alive = psutil.wait_procs(children, timeout=5)
                for child in alive:
                    child.kill()
                check(not psutil.wait_procs(alive, timeout=5)[1], "api_cleanup")


def template(path, size):
    with local() as db:
        db.init_cluster()
        db.prepare_roles()
        db.migrate()
        metadata = seed.seed(db, universities=size, programs=100, detailed=False)
        db.verify()
        metadata["archive"] = db.backup(path)
        metadata["schema"] = db.schema()
    return metadata


def restore(db, path, metadata):
    started = time.perf_counter()
    check(sha(path) == metadata["archive"]["sha256"], "template_digest")
    db.restore(path)
    db.provision(metadata["owners"])
    db.verify()
    check(db.schema() == metadata["schema"], "schema")
    with db.connect(autocommit=True) as conn:
        conn.execute("ANALYZE")
        oracle = Oracle(metadata, conn)
    return oracle, time.perf_counter() - started


def crash_probe(db, oracle, port):
    # A publish request refused while storage is down must be safe to repeat.
    key = "u001-p001"
    command = oracle.command(key, "after recovery")
    db.stop()
    with closing(Client(port)) as client:
        read_status, _ = client.call("/" + key)
        write_status, _ = client.call(
            "/" + key + "/publish", command, db.local["tokens"]["curator"]
        )
    return command, {"refuse_read": read_status == 503, "refuse_publish": write_status == 503}


def replay_after_restart(db, oracle, command):
    db.start()
    db.verify()
    key = "u001-p001"
    token = db.local["tokens"]["curator"]
    with (
        api(db, oracle.current) as port,
        closing(Client(port)) as client,
        db.connect(autocommit=True) as conn,
    ):
        check(head(conn)[0] == oracle.current, "changed_during_outage")
        check(oracle.last is not None, "no_prior_publication")
        oracle.replay(client, token)
        status, receipt = client.call("/" + key + "/publish", command, token)
        check(status == 200, "recovery_write")
        oracle.accept(conn, key, command, receipt)
        oracle.replay(client, token)
        oracle.get(client, key, history=oracle.start, token=db.local["tokens"]["auditor"])
        check(head(conn)[0] == oracle.current, "duplicate_commit")


def snapshot(conn):
    value = controls.snapshot(conn)
    value["index_bytes"] = (
        conn.execute("""SELECT coalesce(sum(pg_relation_size(indexrelid)),0)::bigint
             FROM pg_stat_user_indexes WHERE schemaname='portal'""").fetchone()[0]
    )
    return value


def summarize(rows, elapsed, edits, rate):
    failures = []
    metrics = {}
    counters = Counter()
    for op, budget in BUDGET.items():
        subset = [r for r in rows if r[1] == op]
        errors = Counter(r[4] for r in subset if r[4])
        counters.update(errors)
        times = sorted(r[3] / 1000 for r in subset)
        served = sum(not r[4] and r[7] for r in subset) / len(subset)
        m = {f"p{q}_ms": times[math.ceil(q * len(times) / 100) - 1] for q in (50, 95, 99)}
        metrics[op] = dict(
            n=len(subset),
            served=served,
            error_codes=dict(errors),
            error_rate=sum(errors.values()) / len(subset),
            retried_pairs=sum(r[6] == 4 for r in subset),
            **m,
        )
        if errors or served < 0.99:
            failures.append(op + ":flow_or_error")
        for p in ("p95_ms", "p99_ms"):
            if m[p] > budget:
                failures.append(op + ":" + p)
    if sum(not r[4] for r in rows) / elapsed < rate * 0.99:
        failures.append("throughput")
    if not edits or any(e["error"] for e in edits):
        failures.append("publication")
    return {
        "by_operation": metrics,
        "rate": rate,
        "elapsed": elapsed,
        "ops_per_second": sum(not r[4] for r in rows) / elapsed,
        "scheduled": len(rows),
        "completed_in_window": sum(not r[4] and r[7] for r in rows),
        "errors": sum(counters.values()),
        "error_codes": dict(counters),
        "edits": edits,
        "failures": failures,
        "max_queue_ms": max(r[2] for r in rows) / 1000,
        "served_fraction": sum(not r[4] and r[7] for r in rows) / len(rows),
    }


def observe(db, stop, samples):
    # Only the PID is ASCII. The data directory on line two can use a native code page.
    with (db.pg / "postmaster.pid").open("rb") as file:
        pg = psutil.Process(int(file.readline()))
    api_process = psutil.Process(db.api_pid)
    client = psutil.Process()
    processes = [api_process, *api_process.children(recursive=True)]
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
            for child in pg.children():
                try:
                    rss += child.memory_info().rss
                except psutil.NoSuchProcess:
                    continue
            samples.append(
                {
                    "utc": now(),
                    "host_cpu_percent": psutil.cpu_percent(),
                    "postgres_sum_rss_bytes": rss,
                    "active_waits": dict(waits),
                    "host_available_bytes": psutil.virtual_memory().available,
                    "host_read_bytes": io.read_bytes if io else None,
                    "host_write_bytes": io.write_bytes if io else None,
                    "api_rss_bytes": sum(p.memory_info().rss for p in processes if p.is_running()),
                    "api_cpu_percent": sum(p.cpu_percent() for p in processes if p.is_running()),
                    "client_rss_bytes": client.memory_info().rss,
                    "client_cpu_percent": client.cpu_percent(),
                }
            )


def windows(db, port, oracle, profile, folder, rate, step):
    period = profile["edit_period"]
    phases = {}
    stop = threading.Event()
    samples = []
    with db.connect(autocommit=True) as conn, ThreadPoolExecutor(max_workers=1) as pool:
        phases["warmup"] = run_phase(port, oracle, db, rate, profile["warmup"], period)
        conn.execute("CHECKPOINT")
        before = snapshot(conn)
        observer = pool.submit(observe, db, stop, samples)
        try:
            phases["window"] = run_phase(port, oracle, db, rate, profile["seconds"], period)
            middle = snapshot(conn)
            if step:
                phases["step"] = run_phase(port, oracle, db, 500, profile["seconds"], period)
            after = snapshot(conn) if step else middle
        finally:
            stop.set()
            observer.result()
        check(samples, "no_samples")
        with gzip.open(folder / "resources.json.gz", "wt", encoding="utf-8") as file:
            json.dump(samples, file)
        result = {
            "before": before,
            "middle": middle,
            "after": after,
            "samples": len(samples),
            "max_rss": max(s["postgres_sum_rss_bytes"] for s in samples),
            "mean_host_cpu": statistics.mean(s["host_cpu_percent"] for s in samples),
        }
        with gzip.open(
            folder / "requests.csv.gz", "wt", encoding="utf-8", newline="", compresslevel=2
        ) as file:
            writer = csv.writer(file)
            writer.writerow(
                (
                    "phase",
                    "i",
                    "op",
                    "queue_us",
                    "total_us",
                    "error",
                    "revision",
                    "validated_requests",
                    "within_window",
                )
            )
            for key, (rows, elapsed, edits) in phases.items():
                target = rate if key != "step" else 500
                result[key] = summarize(rows, elapsed, edits, target)
                writer.writerows((key, *r) for r in rows)
                if key != "warmup":
                    result[key]["wal_bytes"] = conn.execute(
                        "SELECT pg_wal_lsn_diff(%s,%s)::bigint",
                        (
                            (middle if key == "window" else after)["lsn"],
                            (before if key == "window" else middle)["lsn"],
                        ),
                    ).fetchone()[0]
    return result


def verify(db, oracle):
    with db.connect(autocommit=True) as conn:
        actual = conn.execute("""SELECT card_key,note,locator,decision_id::text
            FROM portal.current_card JOIN portal.delta USING(card_key,revision)
            WHERE note IS NOT NULL""").fetchall()
        notes = {
            key: {"note": text, "locator": loc, "decision_id": decision}
            for key, text, loc, decision in actual
        }
        count = conn.execute("SELECT count(*) FROM portal.release").fetchone()[0]
        return (
            head(conn)[0] == oracle.current
            and notes == oracle.versions[oracle.current][2]
            and count == oracle.size + len(oracle.versions) - 1
        )


def measure(profile, folder, path, metadata, size, rate):
    step = rate == 100 and (size > 1 or profile["mode"] == "diagnostic")
    with local() as db:
        db.workers = profile["api_workers"]
        oracle, restored = restore(db, path, metadata)
        with api(db, oracle.current) as port:
            result = windows(db, port, oracle, profile, folder, rate, step)
            if step:
                try:
                    command, result["recovery"] = crash_probe(db, oracle, port)
                except Problem as exc:
                    result["recovery"] = {str(exc): False}
                    command = None
        if step:
            try:
                db.start()
                if command:
                    replay_after_restart(db, oracle, command)
                    result["recovery"]["retry_replay_history"] = True
            except Problem as exc:
                result["recovery"][str(exc)] = False
        result["integrity"] = verify(db, oracle)
        result["initial_release"] = oracle.start
        result["schema"] = metadata["schema"]
        result["template"] = metadata["archive"]
        result["seed_seconds"] = metadata["seconds"]
        result["restore_seconds"] = restored
        result["ledger"] = [
            {"release": release, "manifest": entry[1]} for release, entry in oracle.versions.items()
        ]
    return result


def fingerprint(package):
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(package.rglob("*")):
        if path.suffix in (".py", ".sql") and path.is_file():
            digest.update(path.relative_to(package).as_posix().encode())
            digest.update(sha(path).encode())
    return digest.hexdigest()


def settings(full, workers=1, paired=False):
    profile = controls.inputs(full)
    profile.update(
        mode="full" if full else "diagnostic",
        scope="synthetic HTTP V2",
        api_workers=workers,
        warmup=600 if full else 3,
        seconds=300 if full else 6,
        sizes=[1, 10, 30, 100] if full else [1, 10] if paired else [1],
        rates=[20, 100, 500] if full else [100],
        budgets_ms=BUDGET,
        edit_period=30 if full else 4,
        queue_timeout_ms=1000,
        http_timeout_seconds=5,
        programs_per_owner=100,
        uvicorn=version("uvicorn"),
        fastapi=version("fastapi"),
        api=fingerprint(Path(andromeda_api.__file__).parent),
        sdk_files=fingerprint(config.PACKAGE_ROOT),
    )
    for file in (Path(__file__), HERE / "traffic.py", Path(seed.__file__)):
        profile["files"][file.resolve().relative_to(controls.ROOT).as_posix()] = sha(file)
    return profile


FILES = ("plan.json", "result.json", "resources.json.gz", "requests.csv.gz")


def checkpoint(folder, params):
    sums = read(folder / "checksums.json")
    plan = read(folder / "plan.json")
    check(
        plan["params"] == params and sums == {name: sha(folder / name) for name in FILES},
        "invalid_checkpoint",
    )
    return dict(
        name=folder.name, started=plan["start"], sha256=sums, **read(folder / "result.json")
    )


def failures(cells):
    issues = {}
    for data in cells:
        cell = {}
        for phase in ("warmup", "window", "step"):
            if phase in data and data[phase]["failures"]:
                p = data[phase]
                cell[phase] = {
                    "failures": p["failures"],
                    "codes": p["error_codes"],
                    "publication": [e for e in p["edits"] if e["error"]],
                }
        if not data["integrity"]:
            cell["integrity"] = False
        if not all(data.get("recovery", {}).values()):
            cell["recovery"] = data["recovery"]
        if cell:
            issues[data["name"]] = cell
    return issues


def report(profile, results):
    for (n, size, rate), data in results.items():
        check(
            ("step" in data) == (rate == 100 and (size > 1 or profile["mode"] == "diagnostic")),
            "incomplete_steps",
        )
    # Same size and frequency pairs and repeat statistics as the Stage 04 control.
    prepared = {}
    for key, data in results.items():
        warm = dict(data["warmup"], semantic_mismatches=int(bool(data["warmup"]["failures"])))
        prepared[key] = dict(data, warmup=warm)
    result = controls.report(profile, prepared)
    result["source"] = "Synthetic seed, real HTTP v2 application and PostgreSQL"
    result["cells"] = list(results.values())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument(
        "--paired", action="store_true", help="Short 1/10 university 100 to 500 ops/s diagnostic"
    )
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), default=1)
    options = parser.parse_args()
    out = options.out.resolve()
    if any((p / ".git").exists() for p in (out, *out.parents)):
        parser.error("Choose an empty private folder outside Git")
    profile = settings(options.full, options.workers, options.paired)
    plan = out / "protocol.json"
    if not plan.exists():
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            parser.error("Expected empty folder or matching checkpoints")
        write(plan, {"started": now(), "profile": profile})
    if read(plan)["profile"] != profile:
        parser.error("Different mode or inputs. Choose another directory.")
    results = {}
    for size in profile["sizes"]:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "seed.dump"
            metadata = None
            for n in range(1, profile["repeats"] + 1):
                for rate in profile["rates"]:
                    name = f"r{n}-u{size}-q{rate}"
                    folder = out / name
                    params = {"profile": profile, "repeat": n, "rate": rate, "size": size}
                    if not folder.exists():
                        check(
                            settings(options.full, options.workers, options.paired) == profile,
                            "inputs_changed",
                        )
                        print(now(), name, "start", flush=True)
                        if metadata is None:
                            metadata = template(archive, size)
                            print(now(), size, "seeded", metadata["after_bytes"], flush=True)
                        stage = out / ("pending-" + uuid4().hex)
                        stage.mkdir()
                        write(stage / "plan.json", {"start": now(), "params": params})
                        data = measure(profile, stage, archive, metadata, size, rate)
                        write(stage / "result.json", data)
                        check(
                            settings(options.full, options.workers, options.paired) == profile,
                            "inputs_changed",
                        )
                        write(stage / "checksums.json", {k: sha(stage / k) for k in FILES})
                        stage.rename(folder)
                        if options.full:
                            time.sleep(10)
                    result = checkpoint(folder, params)
                    results[n, size, rate] = result
                    print(now(), name, result["window"]["failures"], flush=True)
                    write(
                        out / "progress.json",
                        {"status": "PARTIAL", "completed": list(results.values())},
                    )
                    write(out / "failures.json", failures(results.values()))
    summary = report(profile, results)
    write(out / "summary.json", summary)
    write(
        out / "failures.json",
        {
            "details": failures(results.values()),
            "s15": summary["s15_failures"],
            "s16": summary["s16_failures"],
        },
    )
    print(summary["status"], summary["s15_failures"], summary["s16_failures"])
    return int(bool(summary["s15_failures"] or summary["s16_failures"]))


if __name__ == "__main__":
    sys.exit(main())
