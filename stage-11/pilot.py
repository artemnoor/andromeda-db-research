"""Verify the selected PostgreSQL + evidence + prepared search architecture."""
import argparse
from collections import Counter
from datetime import datetime, date
from decimal import Decimal
import gzip
import json
from pathlib import Path
import math
import shutil
import sys
import tempfile
import time
import unicodedata

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stage-09"))

from ingest import SemanticSearch
from prototype import Prototype, Rejected, canonical, digest
from run import Cluster
from sources import CATALOG, catalog, live, monitoring, rows

SCHOOL = "bmstu-catalog"
DEC13 = date(2026, 12, 13)
DEC14 = date(2026, 12, 14)
NETWORK_SAMPLE = "https://monitoring.miccedu.ru/iam/2025/_vpo/material.php?type=2&id=10501"
NODES = [("catalog", ""), ("monitor", ""), ("bmstu", "")]
EDGES = [("catalog", "bmstu", "hierarchy")]


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def prepare(archive, raw_output, offline):
    first, pages24, skipped24 = monitoring(archive, 2024)
    second, pages25, skipped25 = monitoring(archive, 2025)
    archived_html = (archive / "bmstu.html").read_bytes()
    if offline:
        fresh_html = gzip.decompress((raw_output / "bmstu-live.html.gz").read_bytes())
        regional = gzip.decompress((raw_output / "monitor-live.html.gz").read_bytes())
    else:
        fresh_html, regional = live(CATALOG), live(NETWORK_SAMPLE)
        raw_output.mkdir(parents=True, exist_ok=True)
        for name, body in [("bmstu-live", fresh_html), ("monitor-live", regional)]:
            (raw_output / (name + ".html.gz")).write_bytes(gzip.compress(body, mtime=0))
    archived, excluded_old = catalog(archived_html, 2026)
    latest, excluded = catalog(fresh_html, 2026)
    raw_regional = next(row for row in pages25 if row["url"] == NETWORK_SAMPLE)
    shared = first.keys() & second.keys()
    flagged = [eid for eid in sorted(shared) if (
        normalized(first[eid]["title"]), first[eid]["value"]["region_id"]) != (
        normalized(second[eid]["title"]), second[eid]["value"]["region_id"])]
    def independent(source):
        value = source["value"]
        return value["name"], value["region_id"], value["values"]
    for year, dataset in ((2024, first), (2025, second)):
        audited = rows(HERE.parent / f"stage-05/monitor{year}_titles.jsonl")
        assert {r["external_id"]: (r["name"], r["region_code"], r["values"]) for r in audited} == {
            k: independent(v) for k, v in dataset.items()}
    for record in [*first.values(), *second.values()]:
        for value in record["value"]["values"]:
            if value is not None:
                assert Decimal(value.replace(",", ".")) >= 0
    statistics = dict(
        monitor={"2024": len(first), "2025": len(second)}, shared_source_ids=len(shared),
        only_2024=len(first.keys() - second.keys()), only_2025=len(second.keys() - first.keys()),
        ambiguous_ids=flagged, files={"2024": pages24, "2025": pages25}, skipped={"2024": skipped24, "2025": skipped25},
        metric_cells={str(year): dict(Counter("missing" if cell is None else "present"
                             for row in ds.values() for cell in row["value"]["values"]))
                      for year, ds in [(2024, first), (2025, second)]},
        bmstu={"archive": len(archived), "live": len(latest), "archive_sha256": digest(archived_html),
               "live_sha256": digest(fresh_html), "archive_quarantine": excluded_old, "live_quarantine": excluded},
        fresh_region=dict(url=NETWORK_SAMPLE, sha256=digest(regional), archive_sha256=raw_regional["sha256"],
                          same_bytes=digest(regional) == raw_regional["sha256"]),
    )
    return first, second, archived, latest, statistics


def release(app, tag, parent, day, changes, *, review=()):
    result = app.submit(tag, parent, day, day, changes, NODES, EDGES, review)
    assert app.submit(tag, parent, day, day, changes, NODES, EDGES, review) == result
    assert app.apply(result, day)
    assert not app.apply(result, day)
    return result


def view(app, actor, day, school, known=None):
    return app.facts(actor, day, knowledge_day=known, university=school)["facts"]


def check_rows(actual, expected):
    by_key = {row["key"]: row for row in actual}
    assert len(by_key) == len(actual) == len(expected)
    assert by_key.keys() == expected.keys()
    for key, row in by_key.items():
        source = expected[key]
        assert row["value"] == source["value"] and row["sha"] == digest(source["document"].encode())
        assert row["locator"] == source["locator"] and row["document_no"] == source["document_no"]


class CatalogSearch:
    def __init__(self, encoder, facts):
        self.encoder = encoder
        self.vectors = {}
        for start in range(0, len(facts), 16):
            batch = facts[start:start+16]
            vectors = encoder.embed(["passage: " + row["title"] for row in batch])
            for row, vector in zip(batch, vectors):
                self.vectors[self.key(row)] = vector

    @staticmethod
    def key(row):
        return row["key"], row["sha"], row["title"]

    def find(self, facts, query, code):
        if not code:
            return dict(status="needs_context", results=[])
        eligible = [row for row in facts if row["value"]["code"] == code]
        if not eligible:
            return dict(status="insufficient_evidence", results=[])
        # Reuse a vector only for the same key, source checksum and text.
        query_vector = self.encoder.embed(["query: " + query])[0]
        ranked = []
        for row in eligible:
            vector = self.vectors.get(self.key(row))
            if vector is None:
                vector = self.encoder.embed(["passage: " + row["title"]])[0]
            ranked.append((float(query_vector @ vector), row))
        ranked.sort(key=lambda result: (-result[0], result[1]["key"]))
        return dict(status="candidates", results=[row for _, row in ranked[:5]])


def evaluate(app, model, records):
    available = view(app, "visitor", DEC14, SCHOOL)
    check_rows(available, records)
    start = time.perf_counter()
    search = CatalogSearch(model, available)
    index_ms = (time.perf_counter() - start) * 1000
    suite = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    results = []
    for question in suite:
        code = question.get("code")
        start = time.perf_counter()
        response = search.find(view(app, "visitor", DEC14, SCHOOL), question["text"], code)
        latency = (time.perf_counter() - start) * 1000
        hits = [record["value"]["profile"] for record in response["results"]]
        assert all(record["value"]["code"] == code for record in response["results"])
        if "expected" in question:
            assert sorted(hits) == sorted(question["expected"]), (question, hits)
        elif "expected_count" in question:
            found = [record for record in response["results"] if record["value"]["profile"] == question["expected_profile"]]
            assert len(found) == question["expected_count"] and len({r["key"] for r in found}) == len(found)
        else:
            assert response["status"] == question["expected_status"]
        results.append(dict(query=question, matched=hits, status=response["status"], elapsed_ms=latency))

    matching = [r for r in records.values() if r["value"]["code"] == "01.03.02"]
    target = matching[0]
    # Test the policy in a separate schema over real catalog entries.
    isolated = Prototype(app.db, "scope_test", initialize=True)
    scoped = [row | {"scope": "test-editor"} if row["key"] == target["key"] else row for row in matching]
    release(isolated, "editorial-scope-test", None, DEC14, {SCHOOL: scoped})
    isolated.allow("editor", "test-editor", True)
    assert any(row["key"] == target["key"] for row in search.find(
        view(isolated, "editor", DEC14, SCHOOL), "Прикладная математика", "01.03.02")["results"])
    isolated.allow("editor", "test-editor", False)
    for _ in range(30):
        result = search.find(view(isolated, "editor", DEC14, SCHOOL), "Прикладная математика", "01.03.02")
        assert all(row["key"] != target["key"] for row in result["results"])
    assert len(view(isolated, "editor", DEC14, SCHOOL)) == len(matching)-1
    assert len(view(app, "visitor", DEC14, SCHOOL)) == len(records)
    return dict(cases=results, index_ms=index_ms, vectors=len(search.vectors), restricted_reads=30,
                corpus_digest=digest(canonical(available)))


def execute(cluster, model, prepared):
    first, second, archived, latest, stats = prepared
    primary, backup = cluster.home / "db", cluster.home / "backup"
    cluster.init(primary)
    cluster.start(primary)
    audits = []
    try:
        with cluster.connect() as conn:
            conn.execute("CREATE ROLE stage9_reader NOLOGIN")
            postgres = conn.execute("SHOW server_version").fetchone()[0]
            base = Prototype(conn, "chosen", initialize=True)
            older = {k: [r] for k, r in first.items()}
            older[SCHOOL] = list(archived.values())
            a = release(base, "archives-2024", None, DEC13, older)
            early = base.verify_current()
            july24, july25 = date(2024, 7, 1), date(2025, 7, 1)
            assert len(base.facts("visitor", july25)["facts"]) == 0
            check_rows(base.facts("visitor", july24)["facts"], {r["key"]: r for r in first.values()})
            cluster.run("pg_basebackup", "-D", backup, "-X", "stream", "--checkpoint=fast")
            cluster.run("pg_verifybackup", backup)
            # Keys identify records of this publisher. Keep each period and flag identity drift for review.
            updates = {k: ([first[k]] if k in first else []) + [r] for k, r in second.items()}
            updates[SCHOOL] = list(latest.values())
            review = [{"document": second[k]["document"], "source_id": k, "reason": "title or region changed",
                       "earlier": first[k]["title"], "current": second[k]["title"]} for k in stats["ambiguous_ids"]]
            b = release(base, "monitor-2025-live-catalog", a, DEC14, updates, review=review)
            assert len(base.review(b)) == len(review)
            check_rows(base.facts("visitor", july24)["facts"], {r["key"]: r for r in first.values()})
            check_rows(base.facts("visitor", july25)["facts"], {r["key"]: r for r in second.values()})
            assert not base.facts("visitor", july25, knowledge_day=DEC13)["facts"]
            check_rows(view(base, "visitor", DEC14, SCHOOL, DEC13), archived)
            info = evaluate(base, model, latest)
            with base.transaction():
                assert base._verify(a) == early
                counts = {name: base.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
                          for name in ("editions", "facts", "documents", "intake_review")}
                assert counts["editions"] == 2 and counts["intake_review"] == len(review)
                assert base.execute("SELECT count(*) FROM outbox WHERE completed").fetchone()[0] == 2
            active = base.verify_current()
            conn.execute("SELECT pg_switch_wal()")
            conn.execute("CHECKPOINT")
    finally:
        cluster.stop(primary)

    for path in (primary / "pg_wal").iterdir():
        if len(path.name) == 24 and all(c in "0123456789ABCDEF" for c in path.name):
            shutil.copyfile(path, backup / "pg_wal" / path.name)
    start = time.perf_counter()
    cluster.start(backup)
    try:
        with cluster.connect() as conn:
            recovered = Prototype(conn, "chosen")
            assert recovered.verify_current() == active
            check_rows(recovered.facts("visitor", july25)["facts"], {r["key"]: r for r in second.values()})
            check_rows(view(recovered, "visitor", DEC14, SCHOOL), latest)
            assert len(recovered.review(b)) == len(review)
            audits.append(dict(verified_all=True, restored_release=b, elapsed_ms=(time.perf_counter()-start)*1000))
    finally:
        cluster.stop(backup)
    return dict(postgres=postgres, captured_at=datetime.now().astimezone().isoformat(), data=stats,
                db_counts=counts, search=info, physical_recovery=audits,
                checks={"historical_2024": len(first), "historical_2025": len(second),
                        "published_before_import_2025": 0, "queued_reviews": len(review),
                        "repeated_commands": 2, "verified_manifest": active, "previous_manifest": early})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--raw-output", required=True, type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    if not __debug__:
        parser.error("run without -O")
    prepared = prepare(args.archive, args.raw_output, args.offline)
    print("Source rows:", [len(part) for part in prepared[:4]], flush=True)
    model = SemanticSearch(args.model)
    with tempfile.TemporaryDirectory(prefix="andromeda-stage11-", dir=args.scratch) as root:
        result = execute(Cluster(Path(root)), model, prepared)
    args.output.write_bytes(json.dumps(result, ensure_ascii=False, indent=2).encode() + b"\n")
    print("PASS: verified imports, history, scoped search and physical recovery", flush=True)


if __name__ == "__main__":
    main()
