"""Measure mixed read/write behavior, maintenance work and local model cost."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time

from bench import HERE, VARIANTS, Search, SemanticSearch, Cluster, Prototype, setup, store, submit
from prototype import canonical, digest
from scenarios import entry
from workload import DAY, GRAPH, QUESTIONS, assay, expected_rows, lexical, namespace, package, searches


def mixed(conn, cluster, name, rep):
    schema = f"mixed_{name}_{rep}"
    app = setup(conn, schema, name)
    initial = {namespace(n): [entry("seats", 40), entry("fee", 500000, scope="restricted")] for n in range(100)}
    parent = submit(app, "mix-base", None, initial)
    app.allow("editor", "restricted", True)
    ready = threading.Barrier(5)
    done = threading.Event()
    revoked = threading.Event()
    observer = []

    def consumer(worker):
        samples = []
        with cluster.connect() as connection:
            client = Prototype(connection, schema, incremental=name == "incremental")
            ready.wait(timeout=20)
            while not done.is_set() or len(samples) < 15:
                start = time.perf_counter()
                after_revoke = revoked.is_set()
                facts = client.facts("editor", DAY, university=namespace(0))
                visible = {fact["key"]: fact for fact in facts["facts"]}
                # A rolled back insert may consume an identity value. The payload records the publication number.
                seats = visible["seats"]["value"]
                doc_no = visible["seats"]["document_no"]
                logical = int(doc_no.removeprefix("revision-")) if doc_no.startswith("revision-") else 0
                assert seats == 40 + logical
                if "fee" in visible:
                    assert visible["fee"]["value"] == 500000 + logical
                if after_revoke:
                    assert "fee" not in visible
                samples.append(dict(worker=worker, edition=facts["edition"], epoch=facts["epoch"],
                                    visible="fee" in visible, after_revoke=after_revoke, logical=logical,
                                    elapsed_ms=round((time.perf_counter() - start) * 1000, 5)))
                time.sleep(.002)
        assert all(a["edition"] <= b["edition"] and a["epoch"] <= b["epoch"] for a, b in zip(samples, samples[1:]))
        return samples

    with ThreadPoolExecutor(max_workers=4) as pool:
        readers = [pool.submit(consumer, i) for i in range(4)]
        ready.wait(timeout=20)
        try:
            for i in range(1, 21):
                patch = {namespace(0): [entry("seats", 40 + i) | {"document_no": f"revision-{i}"},
                                        entry("fee", 500000 + i, scope="restricted")]}
                queued = app.submit(f"mix-{i}", parent, DAY, DAY, patch, *GRAPH)
                if i == 10:
                    try:
                        app.apply(queued, DAY, fail=True)
                    except RuntimeError as err:
                        assert str(err) == "interrupted before pointer switch"
                    else:
                        raise AssertionError("fault injection was not triggered")
                assert app.apply(queued, DAY)
                parent = queued
                observer.append(queued)
                if i == 11:
                    app.allow("editor", "restricted", False)
                    revoked.set()
                time.sleep(.01)
        finally:
            done.set()
        output = [row for future in readers for row in future.result()]
    assert any(row["after_revoke"] for row in output)
    return dict(variant=name, repeat=rep, reads=output, editions=observer,
                after_revoke=sum(row["after_revoke"] for row in output),
                manifest=app.verify_current())


def maintenance(conn, variant):
    app = setup(conn, "maintenance_" + variant, variant)
    actions = []
    def step(name, work):
        start = time.perf_counter()
        work()
        actions.append(dict(name=name, ms=round((time.perf_counter() - start) * 1000, 5)))
    step("Create baseline", lambda: submit(app, "ops-1", None, {namespace(0): [entry("seats", 40)]}))
    queued = app.submit("ops-2", 1, DAY, DAY, {namespace(0): [entry("seats", 41)]}, *GRAPH)
    def rollback():
        try:
            app.apply(queued, DAY, fail=True)
        except RuntimeError as error:
            assert str(error) == "interrupted before pointer switch"
        else:
            raise AssertionError("fault injection was not triggered")
    step("Reproduce stopped publication", rollback)
    def inspect():
        with app.transaction():
            assert app.execute("SELECT completed FROM outbox WHERE edition=%s", (queued,)).fetchone() == (False,)
        assert app.facts("visitor", DAY)["edition"] == 1
    step("Check pending event and visible edition", inspect)
    def recover():
        assert app.apply(queued, DAY)
        assert app.facts("visitor", DAY, university=namespace(0))["facts"][0]["value"] == 41
    step("Retry publication and validate output", recover)
    step("Check release manifest and documents", app.verify_current)
    if variant == "incremental":
        step("Prepare paths for visitor", lambda: app.paths("visitor", "E", prepare=True))
    return dict(variant=variant, actions=actions)


def model_cost(local_model, engine):
    rows = expected_rows(namespace(0))
    texts = ["passage: " + row["title"] for row in rows]
    # Both branches use the same normalized vectors and deterministic tie-breaker.
    warm_query = QUESTIONS[0][1]
    engine.semantic(rows, warm_query)
    model = engine.model
    start = time.perf_counter()
    vectors = model.embed(texts)
    build_ms = (time.perf_counter() - start) * 1000
    results = []
    for rep in range(1, 4):
        for key, query in QUESTIONS:
            record = {"repeat": rep, "key": key}
            order = ["substring", "inline", "prepared"] if rep % 2 else ["prepared", "inline", "substring"]
            outputs = {}
            for method in order:
                cpu = time.process_time_ns()
                start = time.perf_counter()
                if method == "substring":
                    ranked = lexical(rows, query)
                elif method == "inline":
                    ranked = engine.semantic(rows, query)
                else:
                    vector = model.embed(["query: " + query])[0]
                    scores = (vectors @ vector).tolist()
                    ranked = [rows[i]["key"] for i in sorted(range(len(rows)), key=lambda i: (-scores[i], rows[i]["key"]))[:3]]
                elapsed = (time.perf_counter() - start) * 1000
                cpu_ms = (time.process_time_ns() - cpu) / 1e6
                record[method] = dict(ms=round(elapsed, 5), cpu_ms=round(cpu_ms, 5), ranked=ranked)
                outputs[method] = ranked
            record["rank_parity"] = outputs["inline"] == outputs["prepared"]
            results.append(record)
    return dict(build_ms=build_ms, vector_bytes=vectors.numel() * vectors.element_size(),
                model_bytes=sum(path.stat().st_size for path in local_model.iterdir() if path.is_file()),
                corpus_sha=digest(canonical(rows)), queries=results)


class PreparedSearch(Search):
    def __init__(self, model):
        super().__init__(model)
        source = expected_rows(namespace(0))
        self.expected = self.key(source)
        self.vectors = model.embed(["passage: " + row["title"] for row in source])

    @staticmethod
    def key(rows):
        return tuple((row["key"], row["title"], row["sha"]) for row in rows)

    def semantic(self, rows, query, deadline=None):
        if self.key(rows) != self.expected:
            return super().semantic(rows, query, deadline)
        timeout = -1 if deadline is None else max(0, deadline - time.perf_counter())
        if not self.lock.acquire(timeout=timeout):
            raise TimeoutError
        try:
            vector = self.model.embed(["query: " + query])[0]
            scores = (self.vectors @ vector).tolist()
        finally:
            self.lock.release()
        order = sorted(range(len(rows)), key=lambda index: (-scores[index], rows[index]["key"]))
        return [rows[index]["key"] for index in order[:3]]


def test_prepared(conn, cluster, search, output, warmup, duration):
    schema = "prepared_100"
    app = setup(conn, schema, "intake")
    submit(app, "prepared-base", None, package(100))
    oracle = searches(app, search, "intake")
    samples = output.parent / "prepared-samples"
    samples.mkdir(exist_ok=True, parents=True)
    tested = []
    for repeat in (1, 2, 3):
        for rate in (20, 100):
            result = assay(cluster.connect, schema, "intake", search, oracle, 100, rate, repeat, warmup, duration, samples)
            tested.append(dict(rate=rate, repeat=repeat, **result))
            print("Prepared E5", repeat, rate, result["search"]["p95"], flush=True)
    return dict(oracle=oracle, repeats=tested, duration=duration, warmup=warmup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "supplement.json")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--duration", type=int, default=10)
    args = parser.parse_args()
    if not __debug__:
        parser.error("run without -O")
    model = SemanticSearch(args.model)
    data = {}
    with tempfile.TemporaryDirectory(prefix="andromeda-mixed-", dir=args.scratch) as root:
        cluster = Cluster(Path(root))
        folder = cluster.home / "db"
        cluster.init(folder)
        cluster.start(folder)
        try:
            with cluster.connect() as conn:
                conn.execute("CREATE ROLE stage9_reader NOLOGIN")
                data["mixed"] = [mixed(conn, cluster, variant, rep) for rep in range(1, 4)
                                 for variant in VARIANTS[rep - 1:] + VARIANTS[:rep - 1]]
                data["maintenance"] = [maintenance(conn, variant) for variant in VARIANTS]
                data["prepared_load"] = test_prepared(conn, cluster, PreparedSearch(model),
                                                       args.output, args.warmup, args.duration)
        finally:
            cluster.stop(folder)
    data["model"] = model_cost(args.model, Search(model))
    store(args.output, data)
    print("Completed 9 mixed trials, 3 maintenance drills, 48 model input pairs", flush=True)


if __name__ == "__main__":
    main()
