"""Rate-controlled SDK load on a disposable PostgreSQL 16.12 cluster."""

import json
import os
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from math import ceil
from pathlib import Path
from threading import Barrier, Event
from time import perf_counter, sleep

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from remediation_helpers import make_org
from test_adm import Lab, u
from test_adm_0021 import catalog_for, offer, ready_packets
from test_m1_foundation import insert_grant


def summary(values):
    ordered = sorted(values)
    return {
        f"p{p}_ms": round(1000 * ordered[ceil(len(ordered) * p / 100) - 1], 3)
        for p in (50, 95, 99, 100)
    }


def reader_request(client, position, revision, used):
    task = ("balance", "deadline", "tuition", "public", "statistics")[position % 5]
    if task == "balance":
        answer = client.read(task)
        assert answer["revision"] in (revision, revision + 1)
        assert sum(row["used"] for row in answer["funds"]) == (
            used if answer["revision"] == revision + 1 else 0
        )
    elif task == "deadline":
        answer = client.query(task, u(2))
        assert answer["status"] == "ready" and answer["value"]["inclusive"]
    elif task == "tuition":
        answer = client.query(task, u(6))
        assert answer["status"] == "ready" and answer["value"][0]["state"] == "unknown"
    elif task == "public":
        assert client.read(task) == {"status": "withheld"}
    else:
        rows = client.read(task)
        assert len(rows) == 1 and rows[0]["admitted"] == 0 and rows[0]["score"] is None
    return task


def window(db, lab, workers, rate, seconds, revision, used, writers=None, proposal=None):
    started = Event()
    done = Event()

    def signal():
        nonlocal t0
        t0 = perf_counter()
        started.set()

    t0 = None
    gate = Barrier(workers, action=signal, timeout=60)
    race = Barrier(len(writers), timeout=60) if writers else None

    def read(index):
        samples = []
        with db.connect("reader", autocommit=True) as conn:
            conn.execute("SET statement_timeout='55s'")
            client = replace(lab.reader, connection=conn)
            gate.wait()
            for position in range(index, rate * seconds, workers):
                scheduled = t0 + position / rate
                sleep(max(0, scheduled - perf_counter()))
                begin = perf_counter()
                task = reader_request(client, position, revision, used)
                end = perf_counter()
                samples.append((task, end - begin, end - scheduled, end - t0))
        return samples

    def write(index):
        with db.connect("editor", autocommit=True) as conn:
            conn.execute("SET statement_timeout='55s'")
            client = replace(lab.editor, connection=conn, token=writers[index])
            assert started.wait(timeout=60)
            sleep(max(0, t0 + 5 - perf_counter()))
            race.wait()
            start = perf_counter()
            result = client.command("commit", f"contest-{index}", revision, **proposal)
            return index, result, round(1000 * (perf_counter() - start), 3)

    def monitor():
        samples = Counter()
        assert started.wait(timeout=60)
        with db.admin(autocommit=True) as conn:
            while not done.is_set():
                for kind, wait, count in conn.execute(
                    """SELECT wait_event_type,wait_event,count(*) FROM pg_stat_activity
                       WHERE datname=current_database() AND pid<>pg_backend_pid()
                         AND state='active' AND wait_event_type IS NOT NULL GROUP BY 1,2"""
                ):
                    samples[f"{kind}/{wait}"] += count
                done.wait(0.1)
        return dict(samples)

    with ThreadPoolExecutor(workers + (len(writers) if writers else 0) + 1) as executor:
        observers = executor.submit(monitor)
        reader_jobs = [executor.submit(read, index) for index in range(workers)]
        writer_jobs = [executor.submit(write, index) for index in range(len(writers or ()))]
        try:
            samples = [sample for future in reader_jobs for sample in future.result()]
            writes = [future.result() for future in writer_jobs]
        finally:
            done.set()
        waits = observers.result()
    elapsed = max(s[3] for s in samples)
    on_time = sum(s[3] <= seconds for s in samples)
    tasks = {
        task: summary([s[1] for s in samples if s[0] == task])
        for task in sorted({s[0] for s in samples})
    }
    return {
        "connections": workers, "offered_rps": rate, "window_seconds": seconds,
        "completed": len(samples), "completed_in_window": on_time,
        "in_window_rps": round(on_time / seconds, 3), "elapsed_seconds": round(elapsed, 3),
        "errors": 0, "oracle_mismatches": 0,
        "sql_latency": summary([s[1] for s in samples]),
        "latency_from_scheduled": summary([s[2] for s in samples]),
        "sql_latency_by_task": tasks, "wait_samples": waits,
        "writes": [{"status": r["status"], "ms": ms} for _, r, ms in writes],
    }, writes


def main(db, seconds, mixed_only):
    pools, entries, capacity = 20, 50, 30
    with ExitStack() as stack:
        org = make_org(db, "load")
        additional = []
        with db.admin() as admin:
            for i in range(4):
                actor = db.create_actor(admin, f"load-editor-{i}", "editor")
                insert_grant(
                    admin, organization_id=org["org_id"], actor_id=actor, permission="publish",
                    module_scope="explicit:admission", object_scope="unrestricted",
                    operation_scope="explicit:publish", release_scope="unrestricted",
                    data_status_scope="unrestricted",
                )
                additional.append(actor)
        for role, spec in org["roles"].items():
            if isinstance(spec, dict):
                spec["token"] = db.issue_token_for(role, spec["actor_id"], [role], org["org_id"])
        lab = Lab(db, stack, org)
        writers = [lab.editor.token] + [
            db.issue_token_for("editor", actor, ["editor"], lab.owner) for actor in additional
        ]
        lab.setup(catalog_for(lab, pools, capacity))
        with db.admin(autocommit=True) as conn:
            config = dict(conn.execute(
                """SELECT name,setting FROM pg_settings WHERE name IN
                    ('server_version','fsync','synchronous_commit','full_page_writes',
                     'max_connections','shared_buffers','block_size')"""
            ).fetchall())
            lsn = conn.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
        start = perf_counter()
        ready_packets(lab, [
            offer(2000 + i * entries + rank, [6 + i], 46 + rank)
            for i in range(pools) for rank in range(entries)
        ], governed=False)
        intake = perf_counter() - start
        start = perf_counter()
        revision, plan = lab.editor.prepare()
        prepare = perf_counter() - start
        assert plan["status"] == "candidate" and plan["components"] == pools
        start = perf_counter()
        assert lab.editor.certify(plan)["status"] == "certified"
        certify = perf_counter() - start
        proposal = {field: plan[field] for field in ("projection", "plan", "stamp")}
        expected = pools * capacity
        windows = [] if mixed_only else [window(db, lab, 1, 20, seconds, revision, expected)[0]]
        mixed, race = window(db, lab, 8, 100, seconds, revision, expected, writers, proposal)
        windows.append(mixed)
        assert Counter(result["status"] for _, result, _ in race) == {"published": 1, "stale": 4}
        winner, result, _ = next(item for item in race if item[1]["status"] == "published")
        with db.connect("editor", autocommit=True) as conn:
            client = replace(lab.editor, connection=conn, token=writers[winner])
            assert client.command("commit", f"contest-{winner}", revision, **proposal) == result
        if not mixed_only:
            windows.append(window(db, lab, 32, 500, seconds, revision, expected)[0])
        with db.admin(autocommit=True) as conn:
            counts = conn.execute(
                """SELECT (SELECT count(*) FROM adm.assignment),
                          (SELECT count(*) FROM adm.movement),
                          (SELECT count(*) FROM adm.resource WHERE used=%s AND epoch=%s),
                          (SELECT count(*) FROM adm.certificate),
                          (SELECT count(*) FROM adm.notice),
                          (SELECT pg_database_size(current_database())),
                          (SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint)""",
                (capacity, capacity, lsn),
            ).fetchone()
            assert counts[:5] == (expected, expected, pools, 1, pools)
            observed = set(conn.execute(
                "SELECT person::text,pool::text,basis::text FROM adm.assignment"
            ).fetchall())
            oracle = {
                (u(2000 + i * entries + rank), u(6 + i), u(26 + i))
                for i in range(pools) for rank in range(entries - capacity, entries)
            }
            assert observed == oracle
            assert not conn.execute(
                """SELECT EXISTS(SELECT FROM adm.movement GROUP BY resource
                     HAVING min(epoch)<>1 OR count(*)<>max(epoch) OR sum(delta)<>count(*))"""
            ).fetchone()[0]
        return {
            "input": "synthetic", "configuration": config,
            "applicants": pools * entries, "pools": pools, "editor_actors": len(writers),
            "intake_seconds": round(intake, 3), "prepare_seconds": round(prepare, 3),
            "certify_seconds": round(certify, 3), "windows": windows,
            "expected_assignments": expected, "verified_movements": counts[1],
            "certificates": counts[3], "notices": counts[4], "db_bytes": counts[5],
            "wal_bytes_from_intake": counts[6], "replay_equal": True,
            "oracle": "top 30 of 50 independent ranks per pool; movement epochs contiguous",
        }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    duration = int(os.environ.get("ANDROMEDA_ADM_LOAD_SECONDS", "40"))
    assert 20 <= duration <= 600
    profile = os.environ.get("ANDROMEDA_ADM_LOAD_PROFILE", "all")
    assert profile in ("all", "mixed")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm-load-") as directory:
        cluster = DisposableCluster(Path(directory))
        try:
            cluster.start()
            template = template_cluster.__wrapped__(cluster)
            report = main(_make_test_database(template, template["template_db"]), duration, profile == "mixed")
        finally:
            cluster.stop()
    print(json.dumps(report, indent=2))
