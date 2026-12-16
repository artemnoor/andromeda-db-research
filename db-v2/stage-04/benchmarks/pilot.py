"""Fixed rate PostgreSQL diagnostic, with one result/oracle per request."""
from concurrent.futures import ThreadPoolExecutor
import argparse
from datetime import datetime, timezone
import csv
import gzip
import json
import math
from pathlib import Path
import sys
import threading
import time

import psycopg
import psutil

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "validation"))
from cluster import isolated
from lab import deploy, success


def setup(conn, size):
    conn.execute("""CREATE TABLE lab.bench_change
       (id bigint PRIMARY KEY, label text NOT NULL, revision bigint NOT NULL);
       CREATE TABLE lab.bench_projection(id bigint PRIMARY KEY, revision bigint NOT NULL);
       CREATE TABLE lab.bench_publication(id bigint PRIMARY KEY, revision bigint NOT NULL);
       CREATE INDEX bench_search ON lab.program USING gin(to_tsvector('simple',name));""")
    conn.execute("""INSERT INTO lab.organization SELECT 'u'||u,'University '||u
                   FROM generate_series(1,%s) u""", (size,))
    conn.execute("""INSERT INTO lab.program
        SELECT organization.id||'-'||n,organization.id,NULL,'synthetic',
               'Subject '||n||' label'||(n%5)
        FROM lab.organization CROSS JOIN generate_series(1,100) n""")
    conn.execute("ANALYZE lab.program")
    conn.execute("ANALYZE lab.organization")
    conn.commit()


def perform(conn, i, size, phase):
    org = f"u{(i // 10) % size + 1}"
    op = i % 10
    key = i + phase * 10000000
    if op < 3:
        actual = success(conn, "SELECT name FROM lab.program WHERE id=%s", (org+"-13",))
        return "card", actual == ("Subject 13 label3",)
    if op < 5:
        actual = conn.execute("SELECT id FROM lab.program WHERE id=ANY(%s) ORDER BY 1",
                              ([org+"-13", org+"-14"],)).fetchall()
        return "compare", actual == [(org+"-13",), (org+"-14",)]
    if op < 7:
        actual = success(conn, """SELECT count(*) FROM lab.program WHERE organization=%s
                        AND to_tsvector('simple',name) @@ plainto_tsquery('simple','label2')""", (org,))
        return "fts", actual == (20,)
    if op == 7:
        actual = success(conn, "SELECT count(*) FROM lab.program WHERE organization=%s AND name LIKE '%% label2'", (org,))
        return "substring", actual == (20,)
    if op == 8:
        actual = success(conn, "SELECT count(*) FROM lab.program WHERE organization=%s GROUP BY organization", (org,))
        return "aggregate", actual == (100,)
    with conn.transaction():
        conn.execute("INSERT INTO lab.bench_change VALUES (%s,'new',1)", (key,))
        conn.execute("UPDATE lab.bench_change SET label='edited', revision=2 WHERE id=%s AND revision=1", (key,))
        conn.execute("INSERT INTO lab.bench_publication SELECT id,revision FROM lab.bench_change WHERE id=%s", (key,))
        conn.execute("INSERT INTO lab.bench_projection SELECT id,revision FROM lab.bench_publication WHERE id=%s", (key,))
        actual = success(conn, "SELECT revision FROM lab.bench_projection WHERE id=%s", (key,))
    return "transaction", actual == (2,)


def phase(cluster, *, size, rate, secs, workers, phase_id):
    start = time.perf_counter() + 0.4

    def worker(offset):
        with cluster.connect(autocommit=True) as conn:
            samples = []
            for i in range(offset, rate*secs, workers):
                due = start + i/rate
                time.sleep(max(0, due-time.perf_counter()))
                begin = time.perf_counter()
                try:
                    op, correct = perform(conn, i, size, phase_id)
                    error = ""
                except psycopg.Error as exc:
                    op, correct, error = "error", False, exc.sqlstate or type(exc).__name__
                end = time.perf_counter()
                samples.append((i, op, (begin-due)*1000, (end-due)*1000, (end-begin)*1000, correct, error))
            return samples

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = sorted(row for batch in pool.map(worker, range(workers)) for row in batch)
    time.sleep(max(0,start+secs-time.perf_counter()))
    return rows, time.perf_counter()-start


def metrics(rows, duration):
    by_op = {}
    for kind in sorted({row[1] for row in rows}):
        times = sorted(row[3] for row in rows if row[1] == kind)
        by_op[kind] = {"n": len(times), **{f"p{q}_ms": times[math.ceil(q*len(times)/100)-1]
                                          for q in (50,95,99)}}
    return {"ops_per_second": len(rows)/duration, "errors": sum(bool(r[-1]) for r in rows),
            "semantic_mismatches": sum(not r[-2] and not r[-1] for r in rows),
            "max_queue_delay_ms": max(r[2] for r in rows), "by_operation": by_op}


def runtime(cluster):
    pid = int((cluster.data / "postmaster.pid").read_text(encoding="ascii").splitlines()[0])
    root = psutil.Process(pid)
    rss_values = [p.memory_info().rss for p in (root, *root.children()) if p.is_running()]
    return {"postgres_process_count": len(rss_values), "postgres_sum_rss_bytes": sum(rss_values),
            "client_rss_bytes": psutil.Process().memory_info().rss}


def observe_window(cluster, stop, observations):
    psutil.cpu_percent()
    with cluster.connect(autocommit=True) as conn:
        while not stop.wait(1):
            io=psutil.disk_io_counters()
            waits=conn.execute("""SELECT coalesce(wait_event_type,'CPU'),count(*) FROM pg_stat_activity
                WHERE backend_type='client backend' AND pid<>pg_backend_pid() AND state='active'
                GROUP BY 1 ORDER BY 1""").fetchall()
            observations.append({"utc":datetime.now(timezone.utc).isoformat(),
                "host_cpu_percent":psutil.cpu_percent(),"host_available_memory":psutil.virtual_memory().available,
                "host_io_read_bytes":io.read_bytes if io else None,
                "host_io_write_bytes":io.write_bytes if io else None,
                "active_waits":dict(waits), **runtime(cluster)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-window", action="store_true", help="One 10-university diagnostic repeat")
    parser.add_argument("--stage041-size", type=int, choices=(30,100))
    parser.add_argument("--stage041-repeats", type=int, choices=(1,2,3), default=1)
    parser.add_argument("--stage041-pilot", action="store_true")
    parser.add_argument("--stage041-paired", action="store_true", help="Alternating short diagnostic, not S15 acceptance")
    parser.add_argument("--stage042-high-rate", action="store_true", help="One 100-university full-window run at 500 ops/s")
    opts = parser.parse_args()
    if opts.stage042_high_rate and (opts.stage041_size or opts.stage041_paired or opts.full_window):
        parser.error("--stage042-high-rate selects its own profile")
    sizes, rate, warmup, window, workers = ((10,), 20, 600, 300, 32) if opts.full_window else (
        (1, 10, 30, 100), 100, 1, 3, 4)
    profile = "one-long-window" if opts.full_window else "pilot"
    if opts.stage041_size:
        sizes=(opts.stage041_size,)*opts.stage041_repeats
        rate,warmup,window,workers=(100,1,10,32) if opts.stage041_pilot else (100,600,300,32)
        profile=f"stage041-{'pilot' if opts.stage041_pilot else 'full'}-{opts.stage041_size}"
    if opts.stage041_paired:
        sizes=(30,100,100,30,30,100)
        rate,warmup,window,workers=(100,1,10,32)
        profile="stage041-paired"
    if opts.stage042_high_rate:
        sizes,rate,warmup,window,workers=(100,),500,600,300,32
        profile="stage042-high-rate"
    sampled=opts.stage041_size or opts.stage041_paired or opts.stage042_high_rate
    results = []
    for size in sizes:
        with isolated() as cluster, cluster.connect(autocommit=True) as control:
            deploy(control)
            setup(control, size)
            warm, _ = phase(cluster, size=size, rate=rate, secs=warmup, workers=workers, phase_id=0)
            control.execute("CHECKPOINT")
            before, size_before = success(control, "SELECT pg_current_wal_insert_lsn(),pg_database_size(current_database())")
            resources_before = runtime(cluster)
            started = datetime.now(timezone.utc).isoformat()
            samples=[]
            stop=threading.Event()
            observer=threading.Thread(target=observe_window,args=(cluster,stop,samples))
            if sampled:
                observer.start()
            try:
                rows, elapsed = phase(cluster, size=size, rate=rate, secs=window, workers=workers, phase_id=1)
            finally:
                stop.set()
                if sampled:
                    observer.join(timeout=20)
            if sampled and not samples:
                raise RuntimeError("no resource readings")
            wal, size_after = success(control, """SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint,
                                                   pg_database_size(current_database())""", (before,))
            written = success(control, """SELECT count(*) FROM lab.bench_projection WHERE id>=10000000""")[0]
            assert written == sum(r[1] == "transaction" and r[-2] for r in rows)
            suffix=f"{size}-r{len(results)+1}" if sampled else str(size)
            path = STAGE / "raw-results" / f"benchmark-{profile}-{suffix}.csv.gz"
            with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("phase", "i", "operation", "queue_ms", "from_due_ms", "service_ms", "correct", "error"))
                writer.writerows((phase_name, *row) for phase_name, batch in (("warmup", warm), ("window", rows))
                                 for row in batch)
            results.append({"universities": size, "started_utc": started, "rate": rate, "workers": workers,
                            "warmup_seconds": warmup, "window_seconds": window, "measured_elapsed_seconds": elapsed,
                            "wal_bytes": wal, "database_before": size_before, "database_after": size_after,
                            "resources_before": resources_before, "resources_after": runtime(cluster),
                            "raw": path.name, **metrics(rows, elapsed)})
            if samples:
                result=results[-1]
                result["resource_samples"]=samples
                result["index_sizes"]=dict(control.execute("""SELECT c.relname,pg_relation_size(c.oid)
                    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='lab' AND c.relname LIKE 'bench%' ORDER BY c.relname""").fetchall())
        (STAGE / "raw-results" / f"benchmark-{profile}.json").write_text(
            json.dumps(results, indent=2)+"\n", encoding="utf-8")
        print(profile, size, results[-1]["ops_per_second"], results[-1]["errors"],
              results[-1]["semantic_mismatches"], flush=True)


if __name__ == "__main__":
    main()
