"""Shared dataset and same public-interface workload for the three builds."""
from datetime import date
import gzip
import json
import math
from pathlib import Path
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from prototype import Prototype, canonical, digest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "stage-03/fixture.json"
DAY = date(2026, 7, 1)
VARIANTS = ("control", "incremental", "intake")
PROFILE = {"S15": (100, 20), "S16a": (1000, 20), "S16b": (100, 100)}
GRAPH = ([("E", ""), ("C1", ""), ("C2", "restricted"), ("V1", ""), ("V2", "")],
         [("E", "C1", "hierarchy"), ("E", "C2", "hierarchy"),
          ("C1", "V1", "hierarchy"), ("C2", "V2", "hierarchy")])
LIMITS = {"card": 300, "search": 500, "compare": 800}
DATA = json.loads(FIXTURE.read_text(encoding="utf-8-sig"))
OBS = {row["key"]: row for row in DATA["observations"]}
QUESTIONS = list(DATA["queries_by_target"].items())
PROGRAM_KEYS = ("U05", "U21", "U22")
VALID = ["2026-01-01", "2027-01-01"]


def namespace(i):
    return f"edu-{i:04d}"


def record(source, *, scope=""):
    return dict(key=source["key"], value=source["value"], title=search_text(source),
                valid=VALID, document=source["observation"], publisher=source["name"],
                document_no=source["source"], locator=source["locator"], scope=scope)


def search_text(source):
    return " ".join(source[k] for k in ("name", "locator", "observation"))


def package(size, start=0):
    rows = [record(entry) for entry in OBS.values()]
    return {namespace(i): rows for i in range(start, start + size)}


def submit(app, name, parent, changes):
    edition = app.submit(name, parent, DAY, DAY, changes, *GRAPH)
    if not app.apply(edition, DAY):
        raise AssertionError("edition was not applied")
    return edition


def expected_rows(namespace_id):
    return [
        dict(university=namespace_id, key=row["key"], value=row["value"], title=search_text(row),
             locator=row["locator"], sha=digest(row["observation"].encode()),
             publisher=row["name"], document_no=row["source"])
        for row in sorted(OBS.values(), key=lambda row: row["key"])
    ]


def lexical(rows, query):
    tokens = query.lower().split()
    scored = [(sum(term in row["title"].lower() for term in tokens), row["key"]) for row in rows]
    return [key for score, key in sorted(scored, key=lambda pair: (-pair[0], pair[1])) if score > 0][:3]


class Search:
    def __init__(self, model):
        self.model = model
        self.lock = threading.Lock()

    def semantic(self, rows, query, deadline=None):
        timeout = -1 if deadline is None else max(0, deadline - time.perf_counter())
        if not self.lock.acquire(timeout=timeout):
            raise TimeoutError
        try:
            vectors = self.model.embed(["query: " + query] + ["passage: " + row["title"] for row in rows])
            scores = (vectors[1:] @ vectors[0]).tolist()
        finally:
            self.lock.release()
        return [rows[i]["key"] for i in sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i]["key"]))[:3]]


def searches(app, engine, variant):
    rows = app.facts("visitor", DAY, university=namespace(0))["facts"]
    assert rows == expected_rows(namespace(0))
    probe = []
    for key, query in QUESTIONS:
        result = engine.semantic(rows, query) if variant == "intake" else lexical(rows, query)
        probe.append(dict(key=key, query=query, returned=result, paraphrase=key in DATA["paraphrase_targets"]))
    return probe


def operation(index, size, offset=0):
    block, lane = divmod(index, 10)
    space = namespace((block + offset) % size)
    if lane < 5:
        return "card", space, list(OBS)[(block * 5 + lane) % len(OBS)]
    if lane < 8:
        return "search", space, QUESTIONS[(block * 3 + lane - 5) % len(QUESTIONS)][1]
    return "compare", space, PROGRAM_KEYS


def compare(rows):
    indexed = {row["key"]: row for row in rows}
    result = []
    for key in PROGRAM_KEYS:
        row = indexed[key]
        payload = row["value"]
        duration = {field: payload[field] for field in ("min", "max", "unit") if field in payload}
        result.append(dict(key=key, code=payload.get("code"), duration=duration or None,
                           languages=payload.get("languages"), sha=row["sha"], locator=row["locator"]))
    return result


def assay(connect, schema, variant, engine, oracle, size, rate, repeat, warmup, duration, directory):
    candidates = {row["query"]: row["returned"] for row in oracle}
    size_cache = {namespace(n): expected_rows(namespace(n)) for n in range(size)}
    row_maps = {key: {row["key"]: row for row in value} for key, value in size_cache.items()}
    compare_cache = {key: compare(value) for key, value in size_cache.items()}
    local = threading.local()
    connections = []
    guard = threading.Lock()
    workers = 8

    def initialize():
        conn = connect()
        with guard:
            connections.append(conn)
        local.app = Prototype(conn, schema, incremental=variant == "incremental")

    def get(index, scheduled, offset):
        name, space, arg = operation(index, size, offset)
        deadline = scheduled + 5.0
        if time.perf_counter() >= deadline:
            return [index, name, 5000.0, "timeout"]
        try:
            actual = local.app.facts("visitor", DAY, university=space)["facts"]
            if name == "card":
                valid = next((row for row in actual if row["key"] == arg), None) == row_maps[space][arg]
            elif name == "search":
                visible = actual == size_cache[space]
                ranked = engine.semantic(actual, arg, deadline) if variant == "intake" else lexical(actual, arg)
                valid = visible and ranked == candidates[arg]
            else:
                valid = compare(actual) == compare_cache[space]
            elapsed = (time.perf_counter() - scheduled) * 1000
            return [index, name, round(min(elapsed, 5000.0), 5),
                    "timeout" if elapsed >= 5000 else "ok" if valid else "mismatch"]
        except TimeoutError:
            return [index, name, 5000.0, "timeout"]

    def window(executor, seconds, offset):
        rows = []
        pending = set()
        start = time.perf_counter() + 0.1
        for index in range(rate * seconds):
            scheduled = start + index / rate
            delay = scheduled - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            done, pending = wait(pending, timeout=0, return_when=FIRST_COMPLETED)
            rows.extend(future.result() for future in done)
            # Preserve planned requests when the pool saturates. They eventually time out.
            pending.add(executor.submit(get, index, scheduled, offset))
        rows.extend(future.result() for future in pending)
        rows.sort()
        assert len(rows) == rate * seconds
        return rows

    offset = repeat * 13
    try:
        with ThreadPoolExecutor(max_workers=workers, initializer=initialize) as executor:
            barrier = threading.Barrier(workers)
            start_workers = [executor.submit(barrier.wait, 15) for _ in range(workers)]
            for task in start_workers:
                task.result()
            first = executor.submit(get, 0, time.perf_counter(), offset).result()
            warm = window(executor, warmup, offset)
            timed = window(executor, duration, offset)
    finally:
        for connection in connections:
            connection.close()
    with gzip.open(directory / f"{schema}-{rate}-{repeat}.jsonl.gz", "wt", encoding="utf-8") as file:
        for row in timed:
            file.write(json.dumps(row, separators=(",", ":")) + "\n")
    return dict(first=first, warm_errors=sum(row[3] != "ok" for row in warm), **summarize(timed))


def summarize(rows):
    result = {}
    for kind in LIMITS:
        selected = [row for row in rows if row[1] == kind]
        latencies = sorted(row[2] for row in selected)
        successful = sum(row[3] == "ok" for row in selected)
        result[kind] = dict(n=len(selected), ok=successful,
                            errors=len(selected) - successful, timeouts=sum(row[3] == "timeout" for row in selected),
                            mismatches=sum(row[3] == "mismatch" for row in selected),
                            p95=latencies[math.ceil(0.95 * len(latencies)) - 1])
    return result
