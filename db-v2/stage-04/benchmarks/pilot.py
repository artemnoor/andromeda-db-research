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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-window", action="store_true", help="One 10-university diagnostic repeat")
    opts = parser.parse_args()
    sizes, rate, warmup, window, workers = ((10,), 20, 600, 300, 32) if opts.full_window else (
        (1, 10, 30, 100), 100, 1, 3, 4)
    profile = "one-long-window" if opts.full_window else "pilot"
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
            rows, elapsed = phase(cluster, size=size, rate=rate, secs=window, workers=workers, phase_id=1)
            wal, size_after = success(control, """SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint,
                                                   pg_database_size(current_database())""", (before,))
            written = success(control, """SELECT count(*) FROM lab.bench_projection WHERE id>=10000000""")[0]
            assert written == sum(r[1] == "transaction" and r[-2] for r in rows)
            path = STAGE / "raw-results" / f"benchmark-{profile}-{size}.csv.gz"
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
        (STAGE / "raw-results" / f"benchmark-{profile}.json").write_text(
            json.dumps(results, indent=2)+"\n", encoding="utf-8")
        print(profile, size, results[-1]["ops_per_second"], results[-1]["errors"],
              results[-1]["semantic_mismatches"], flush=True)


if __name__ == "__main__":
    main()
