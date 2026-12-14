"""Shared acceptance scenarios, with two extra checks for specialized variants."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
from pathlib import Path
import json
import threading
import time

import psycopg

from ingest import import_documents
from prototype import Prototype, Rejected, TOTAL_DATE, digest, canonical

FIXTURE = Path(__file__).with_name("fixtures") / "sources.json"
START = date(2026, 6, 1)
SEEN = date(2026, 6, 5)
PUBLISHED = date(2026, 6, 7)
NEXT = date(2026, 6, 8)
EVENT = date(2026, 6, 4)
NODES = [("E", ""), ("C1", ""), ("C2", "restricted"), ("V1", ""), ("V2", "")]
EDGES = [("E", "C1", "hierarchy"), ("E", "C2", "hierarchy"), ("C1", "V1", "hierarchy"),
         ("C2", "V2", "hierarchy"), ("C1", "C2", "cooperation"), ("C2", "C1", "cooperation")]


def entry(key, value, *, scope="", start="2026-01-01", end="2027-01-01"):
    return dict(key=key, value=value, title={"fee": "Стоимость обучения", "seats": "Бюджетные места"}.get(key, key),
                valid=[start, end], scope=scope, document=f"Стенд Андромеды. {key}: {value}",
                publisher="Учебный источник", document_no=key, locator="строка 1")


def package(size):
    schools = {f"Вуз {n:03}": [entry("seats", 40 + n)] for n in range(size)}
    schools["Вуз 000"] += [entry("fee", 450000, scope="restricted")]
    schools["Вуз 001"] = [entry("seats", 25, scope="restricted")]
    return schools


def denied(call, exception=Rejected):
    try:
        call()
    except exception:
        return
    raise AssertionError("an invalid operation was accepted")


def command(app, parent, label, changes, registered=START, available=START):
    return app.submit(label, parent, registered, available, changes, NODES, EDGES)


def current_fee(app, day, **kwargs):
    rows = app.facts("editor", day, university="Вуз 000", **kwargs)["facts"]
    return next(row["value"] for row in rows if row["key"] == "fee")


def first_release(app, size):
    base = package(size)
    edition = command(app, None, "initial", base)
    app.apply(edition, START)
    assert edition == 1
    app.allow("editor", "restricted", True)
    return edition, base


def common(app, size):
    edition, base = first_release(app, size)
    timings = {}
    start = time.perf_counter()
    before = app.verify_current()
    roles = ["visitor", "editor", "other"]
    expected_public = sum(40 + n for n in range(size) if n != 1)
    assert [app.total(actor) for actor in roles] == [expected_public, expected_public + 25, expected_public]
    assert set(app.paths("editor", "E", prepare=True)) == {"C1", "C2", "V1", "V2"}
    assert app.paths("visitor", "E", prepare=True) == {"C1": ["E", "C1"], "V1": ["E", "C1", "V1"]}
    denied(lambda: app.submit("missing-edge", edition, START, START, {}, NODES, EDGES + [("V1", None, "hierarchy")]))
    denied(lambda: app.submit("cycle", edition, START, START, {}, NODES, EDGES + [("V1", "E", "hierarchy")]))
    denied(lambda: command(app, edition, "overlap", {"Вуз 000": [entry("fee", 1), entry("fee", 2)]}))
    with app.transaction():
        def null_edge():
            with app.db.transaction():
                app.execute("INSERT INTO edges VALUES (%s,'V1',NULL,'hierarchy')", (edition,))
        denied(null_edge, psycopg.errors.NotNullViolation)
    patch = {"Вуз 000": [entry("seats", 40),
          entry("fee", 450000, scope="restricted", end="2026-06-03"),
          entry("fee", 460000, scope="restricted", start="2026-06-03", end="2026-06-10"),
          entry("fee", 450000, scope="restricted", start="2026-06-10")]}
    new = command(app, edition, "retroactive", patch, SEEN, PUBLISHED)
    assert command(app, edition, "retroactive", patch, SEEN, PUBLISHED) == new
    denied(lambda: command(app, edition, "retroactive", base, SEEN, PUBLISHED))
    denied(lambda: command(app, edition, "stale", patch, SEEN, PUBLISHED))
    assert current_fee(app, EVENT, mode="registered", knowledge_day=SEEN) == 460000
    assert current_fee(app, EVENT, knowledge_day=SEEN) == 450000
    if app.incremental:
        assert not app.apply(new, SEEN)
        denied(lambda: app.apply(new, PUBLISHED, fail=True), RuntimeError)
        assert app.verify_current() == before
    applied_day = date(2026, 6, 8)
    app.apply(new, applied_day)
    assert not app.apply(new, applied_day)
    assert current_fee(app, EVENT, knowledge_day=PUBLISHED) == 450000
    history = [current_fee(app, date(2026, 6, day), knowledge_day=applied_day) for day in (2, 3, 9, 10)]
    assert history == [450000, 460000, 460000, 450000]
    denied(lambda: app.facts("visitor", EVENT, mode="registered", knowledge_day=SEEN))
    app.paths("editor", "E", prepare=True)
    app.allow("editor", "restricted", False)
    samples = Counter()
    for _ in range(100):
        facts = app.facts("editor", EVENT)["facts"]
        assert not any(row["key"] == "fee" or row["university"] == "Вуз 001" for row in facts)
        assert set(app.paths("editor", "E")) == {"C1", "V1"}
        assert app.total("editor") == expected_public
        samples.update(("facts", "graph", "aggregate"))
    def damage():
        with app.transaction():
            app.execute("UPDATE facts SET title='tampered' WHERE revision=1 AND university='Вуз 003'")
            app._verify(new)
    denied(damage)
    timings["common_checks_ms"] = round((time.perf_counter() - start) * 1000, 3)
    return new, dict(history=history, after_revocation=dict(samples), manifest=app.verify_current(),
                     measurements=timings, fixture_sha=digest(canonical(base)), public_total=expected_public)


def incremental(app, connect, edition):
    versions = []
    with app.transaction():
        measures = app.execute("SELECT count(*) FROM summaries WHERE edition=%s", (edition,)).fetchone()[0]
    assert measures >= 2
    for i in range(1, 31):
        patch = {"Вуз 002": [entry("seats", 42 + i)]}
        queued = command(app, edition, f"revision-{i}", patch, NEXT, NEXT)
        assert all(command(app, edition, f"revision-{i}", patch, NEXT, NEXT) == queued for _ in range(3))
        if i in (5, 15, 25):
            denied(lambda: app.apply(queued, NEXT, fail=True), RuntimeError)
            assert app.facts("visitor", TOTAL_DATE)["edition"] == edition
            assert not app.apply(edition, NEXT)
        assert app.apply(queued, NEXT)
        assert not app.apply(queued, NEXT)
        visible = app.facts("visitor", TOTAL_DATE)["facts"]
        assert app.total("visitor") == sum(row["value"] for row in visible if row["key"] == "seats")
        with app.transaction():
            changed, total = app.execute("""SELECT count(*) FILTER (WHERE revision=edition),count(*)
                FROM editions_universities WHERE edition=%s""", (queued,)).fetchone()
        assert changed == 1 and total == measures
        versions.append(dict(edition=queued, changed=changed, universities=total, pause=i in (5, 15, 25)))
        edition = queued

    barrier = threading.Barrier(2)
    def competing(n):
        with connect() as connection:
            worker = Prototype(connection, app.schema, incremental=True)
            barrier.wait(timeout=10)
            try:
                return command(worker, edition, f"concurrent-{n}", {"Вуз 002": [entry("seats", 90 + n)]},
                               NEXT, NEXT)
            except Rejected as error:
                assert str(error) == "stale parent"
                return None
    with ThreadPoolExecutor(max_workers=2) as workers:
        accepted = [candidate for candidate in workers.map(competing, (1, 2)) if candidate is not None]
    assert len(accepted) == 1 and app.apply(accepted[0], NEXT)
    return dict(releases=versions, concurrent_accepted=len(accepted), manifest=app.verify_current())


def intake(app, edition, model):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    receipts = []
    for key, sources in fixture.items():
        accepted, disputes, quarantine = import_documents(sources)
        assert len(accepted) == 1 and accepted[0]["key"] == "seats"
        if key == "first":
            assert {row["publisher"] for row in disputes["extra"]} == {"Учебный университет Б", "Учебный университет В"}
        else:
            assert len(quarantine) == 1 and not disputes
        review = [dict(record, reason="conflicting evidence", offer=offer)
                  for offer, records in disputes.items() for record in records] + quarantine
        edition = app.submit(f"import-{key}", edition, NEXT, NEXT,
                             {"Вуз Б": accepted}, NODES, EDGES, review)
        assert len(app.review(edition)) == len(review)
        app.apply(edition, NEXT)
        facts = app.facts("visitor", TOTAL_DATE, university="Вуз Б")["facts"]
        assert [row["value"] for row in facts] == [60 if key == "first" else 62]
        receipts.append(dict(edition=edition, published=facts, disputes=disputes, quarantine=quarantine))

    all_facts = app.facts("visitor", TOTAL_DATE)["facts"]
    search = model.query(all_facts, "сколько бюджетных мест", campaign=2026, intent="seats")
    assert len(search["candidates"]) == 3 and all(row["key"] == "seats" for row in search["candidates"])
    targeted = model.query(facts, "сколько бюджетных мест в вузе Б", campaign=2026, intent="seats")
    assert targeted["candidates"][0]["value"] == 62
    assert model.query(all_facts, "какие места в 2027", campaign=2027, intent="seats")["candidates"] == []
    assert model.query(all_facts, "кто ректор", campaign=2026)["status"] == "needs_context"
    assert model.query(all_facts, "стоимость обучения", campaign=2026, intent="fee")["status"] == "insufficient_evidence"
    return dict(receipts=receipts, search=search, targeted=targeted, manifest=app.verify_current())
