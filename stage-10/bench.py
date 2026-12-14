"""Run a repeatable, isolated comparison of the implemented stage 9 prototypes."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time

import psutil

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stage-09"))
from ingest import SemanticSearch
from prototype import Prototype, digest, canonical
from run import Cluster, exercise
from scenarios import entry
from workload import (DAY, GRAPH, PROFILE, VARIANTS, Search, assay, namespace, package,
                      searches, submit)

OUTPUT = HERE / "results.json"


def store(file, data):
    temporary = file.with_suffix(file.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(file)


def setup(conn, schema, variant):
    return Prototype(conn, schema, incremental=variant == "incremental", initialize=True)


def wal(conn):
    return conn.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]


def relation_bytes(conn, schema):
    return int(conn.execute("""SELECT coalesce(sum(pg_total_relation_size(c.oid)),0)
        FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
        WHERE n.nspname=%s AND c.relkind='r'""", (schema,)).fetchone()[0])


def measure(conn, schema, func, *, storage=True):
    backend = psutil.Process(conn.info.backend_pid)
    client = psutil.Process()
    state = lambda: sum(getattr(p.cpu_times(), field) for p in (client, backend) for field in ("user", "system"))
    initial_bytes = relation_bytes(conn, schema) if storage else 0
    initial_wal = wal(conn)
    cpu = state()
    wall = time.perf_counter()
    value = func()
    elapsed = (time.perf_counter() - wall) * 1000
    cpu_used = 1000 * (state() - cpu)
    written = conn.execute("SELECT pg_wal_lsn_diff(%s,%s)", (wal(conn), initial_wal)).fetchone()[0]
    return value, dict(wall_ms=round(elapsed, 5), cpu_ms=round(max(0, cpu_used), 5), wal_bytes=int(written),
                       storage_growth=relation_bytes(conn, schema) - initial_bytes if storage else None)


def cost_suite(conn):
    results = []
    for repeat in range(3):
        for size in (1, 10):
            for variant in VARIANTS[repeat:] + VARIANTS[:repeat]:
                name = f"cost_{variant}_{size}_{repeat}"
                app = setup(conn, name, variant)
                initial = package(size)
                edition, first = measure(conn, name, lambda: submit(app, "load", None, initial))
                def duplicate():
                    assert app.submit("load", None, DAY, DAY, initial, *GRAPH) == edition
                    assert not app.apply(edition, DAY)
                _, repeated = measure(conn, name, duplicate)
                updated = {key: [row | {"locator": row["locator"] + " · уточнено"} if row["key"] == "U16" else row
                                 for row in rows] for key, rows in initial.items()}
                next_edition, update = measure(conn, name, lambda: submit(app, "change", edition, updated))
                for i in range(size):
                    rows = app.facts("visitor", DAY, university=namespace(i))["facts"]
                    item = next(row for row in rows if row["key"] == "U16")
                    assert item["value"]["count"] == 2 and item["locator"].endswith(" · уточнено")
                assert next_edition == 2
                results.append(dict(variant=variant, repeat=repeat + 1, packages=size, initial=first, repeat_load=repeated,
                                    update=update, first_accepted=size * 23, update_accepted=size,
                                    storage=relation_bytes(conn, name)))
    return results


def changes(conn, variant, size=100):
    schema = "edits_" + variant
    app = setup(conn, schema, variant)
    original = {namespace(n): [entry("seats", 40 + n)] for n in range(size)}
    parent = submit(app, "initial", None, original)
    app.allow("editor", "restricted", True)
    actor = "editor"
    runs, graph = [], []
    for n in range(30):
        current = namespace(n % size)
        patch = {current: [entry("seats", 80 + n)]}
        older = parent
        def apply_change():
            advance = app.submit(f"fix-{n}", older, DAY, DAY, patch, *GRAPH)
            assert app.submit(f"fix-{n}", older, DAY, DAY, patch, *GRAPH) == advance
            if n in (4, 14, 24):
                try:
                    app.apply(advance, DAY, fail=True)
                except RuntimeError as err:
                    assert str(err) == "interrupted before pointer switch"
                else:
                    raise AssertionError("fault injection did not execute")
                assert app.facts(actor, DAY, university=current)["edition"] == older
            assert app.apply(advance, DAY) and not app.apply(older, DAY)
            return advance
        parent, metrics = measure(conn, schema, apply_change, storage=False)
        original.update(patch)
        view = app.facts(actor, DAY, university=current)
        assert view["edition"] == parent and view["facts"][0]["value"] == 80 + n
        assert app.total(actor) == sum(row[0]["value"] for row in original.values())
        assert app.paths(actor, "E", prepare=True)["V2"] == ["E", "C2", "V2"]
        runs.append(dict(index=n + 1, pause=n in (4, 14, 24), **metrics))
    for _ in range(100):
        start = time.perf_counter()
        paths = app.paths(actor, "E")
        graph.append(round((time.perf_counter() - start) * 1000, 5))
        assert paths["V2"][-2] == "C2"
    app.allow(actor, "restricted", False)
    for _ in range(100):
        assert app.paths(actor, "E") == {"C1": ["E", "C1"], "V1": ["E", "C1", "V1"]}
    return dict(edits=runs, graph_ms=graph, clean_revocations=100, manifest=app.verify_current())


def exercise_suite(cluster, engine, warmup, duration, directory, file):
    primary = cluster.home / "db"
    cluster.init(primary)
    cluster.start(primary)
    try:
        with cluster.connect() as conn:
            conn.execute("CREATE ROLE stage9_reader NOLOGIN")
            postgres = conn.execute("SHOW server_version").fetchone()[0]
            data = dict(stamp=datetime.now().astimezone().isoformat(),
                        postgres=postgres, python=platform.python_version(), system=platform.system(),
                        machine=platform.machine(), logical_cpus=psutil.cpu_count(),
                        memory_bytes=psutil.virtual_memory().total,
                        warmup=warmup, duration=duration, repeats=3,
                        scope="full" if (warmup, duration) == (60, 300) else "pilot",
                        fixture_sha=hashlib.sha256((HERE.parent / "stage-03/fixture.json").read_bytes()).hexdigest(),
                        input_sha=digest(canonical(package(1000))), profiles=PROFILE, search={}, loads=[], edits={})
            for size in (100, 1000):
                changeset = package(size)
                for variant in VARIANTS:
                    schema = f"{variant}_{size}"
                    app = setup(conn, schema, variant)
                    print("Loading", schema, flush=True)
                    submit(app, "initial", None, changeset)
                    if size == 100:
                        data["search"][variant] = searches(app, engine, variant)
            for repeat in (1, 2, 3):
                for profile, (size, rate) in PROFILE.items():
                    for variant in VARIANTS[repeat - 1:] + VARIANTS[:repeat - 1]:
                        schema = f"{variant}_{size}"
                        metrics = assay(cluster.connect, schema, variant, engine, data["search"][variant],
                                        size, rate, repeat, warmup, duration, directory)
                        print(profile, repeat, variant, "p95", [m["p95"] for m in metrics.values() if isinstance(m, dict)], flush=True)
                        data["loads"].append(dict(variant=variant, schema=schema, profile=profile, size=size, rate=rate,
                                                  repeat=repeat, data_bytes=relation_bytes(conn, schema), **metrics))
                        store(file, data)
            for variant in VARIANTS:
                data["edits"][variant] = changes(conn, variant)
            data["cost"] = cost_suite(conn)
            store(file, data)
    finally:
        cluster.stop(primary)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--duration", type=int, default=10)
    parser.add_argument("--full", action="store_true", help="60 s warmup, 300 s measurement per trial")
    args = parser.parse_args()
    if not __debug__ or args.warmup < 1 or args.duration < 1:
        parser.error("assertions and positive durations required")
    if args.full:
        args.warmup, args.duration = 60, 300
    directory = args.output.parent / "samples"
    directory.mkdir(exist_ok=True, parents=True)
    engine = Search(SemanticSearch(args.model))
    with tempfile.TemporaryDirectory(prefix="andromeda-stage10-", dir=args.scratch) as root:
        base = Path(root) / "load"
        base.mkdir()
        data = exercise_suite(Cluster(base), engine, args.warmup, args.duration, directory, args.output)
        data["recovery"] = []
        for i in range(3):
            use = Path(root) / f"recover_{i}"
            use.mkdir()
            evidence = exercise(Cluster(use), engine.model, 100)
            data["recovery"].append(dict(
                ms=evidence["physical_recovery_ms"], variants={variant: evidence[variant]["restore"] for variant in VARIANTS}))
            store(args.output, data)
    print("Completed", len(data["loads"]), "trials", flush=True)


if __name__ == "__main__":
    main()
