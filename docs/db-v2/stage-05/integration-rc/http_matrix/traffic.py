"""HTTP V2 workload and independent checks against seed data and publication receipts."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException
from urllib.parse import urlencode
from uuid import uuid4

BASE = "/api/v2/programs"
OPS = (
    "card",
    "search",
    "compare",
    "catalog",
    "card",
    "search",
    "compare",
    "card",
    "search",
    "catalog",
)
BUDGET = {"card": 300, "search": 500, "catalog": 500, "compare": 800}


class Problem(Exception):
    """Only these constant labels, never an exception message from the server, enter the archive."""


def check(ok, label):
    if not ok:
        raise Problem(label)


class Client(HTTPConnection):
    def __init__(self, port):
        super().__init__("127.0.0.1", port, timeout=5)

    def call(self, path, body=None, token=None):
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            self.request(
                "GET" if body is None else "POST",
                BASE + path,
                None if body is None else json.dumps(body).encode(),
                headers,
            )
            reply = self.getresponse()
            raw = reply.read()
            if reply.status not in (200, 409, 503):
                raise Problem(f"http_{reply.status}")
            data = json.loads(raw)
            check(
                reply.headers.get("x-db-mode") == "db2"
                and reply.headers.get("x-request-id")
                and "no-store" in reply.headers.get("cache-control", ""),
                "trace",
            )
            if reply.status == 200 and body is None:
                source = data["manifest_sha256"] if "items" in data else data["source"]["sha256"]
                check(
                    reply.headers.get("x-release-id") == data["release_id"]
                    and reply.headers.get("x-source-id") == source,
                    "provenance",
                )
            return reply.status, data
        except (OSError, HTTPException) as exc:
            self.close()
            raise Problem(type(exc).__name__) from None
        except (ValueError, KeyError, TypeError):
            raise Problem("response_shape") from None


def head(conn):
    return conn.execute("""SELECT r.id::text, r.manifest_sha256, r.decision_id::text
      FROM portal.head h JOIN portal.release r USING(revision) WHERE h.singleton""").fetchone()


class Oracle:
    def __init__(self, seed, conn):
        self.size = len(seed["owners"])
        self.expected = {}
        reviews = dict(
            conn.execute("""SELECT c.card_key,r.decision_id::text
            FROM portal.card c JOIN portal.review r USING(delivery_id)""").fetchall()
        )
        for row in seed["cards"]:
            fields = (
                "id",
                "organization",
                "program",
                "university",
                "name",
                "code",
                "direction",
                "campus",
                "level",
                "cohort",
                "coverage",
                "source",
                "admission",
                "program_version_id",
                "implementation_version_id",
                "direction_version_id",
            )
            card = {field: row[field] for field in fields}
            card.update(review_decision_id=reviews[card["id"]], curriculum_release=None, route=None)
            for src in [card["source"], *(a["source"] for a in card["admission"])]:
                src["observed_at"] = src["observed_at"].replace("Z", "+00:00")
            self.expected[card["id"]] = card
        check(len(reviews) == len(self.expected) == self.size * 100, "population")
        self.orgs = sorted({c["organization"] for c in self.expected.values()})
        self.facets = {
            "organizations": [
                {"organization": org, "university": self.expected[org + "-p001"]["university"]}
                for org in self.orgs
            ],
            "years": sorted({c["cohort"] for c in self.expected.values()}),
        }
        release, manifest, _ = head(conn)
        check(release == seed["releases"][-1], "seed_head")
        self.versions = {release: (0, manifest, {})}
        self.current = release
        self.condition = threading.Condition()
        self.start = release
        self.events = []
        self.last = None

    def version(self, release, initial):
        if release not in self.versions:
            with self.condition:
                check(
                    self.condition.wait_for(lambda: release in self.versions, timeout=5),
                    "unknown_release",
                )
        value = self.versions[release]
        check(value[0] >= self.versions[initial][0], "stale_release")
        return value

    def validate(self, row, key, release, notes, *, single=False):
        expected = self.expected[key]
        if single:
            check(row.pop("plan") is None, "unexpected_plan")
        check(row.pop("release_id") == release, "mixed_release")
        check(row.pop("editorial") == notes.get(key), "editorial")
        check(row == expected, "fields")

    def get(self, client, key, *, history=None, token=None):
        initial = self.current
        status, data = client.call(
            "/" + key + ("/history/" + history if history else ""), token=token
        )
        check(status == 200, f"http_{status}")
        release = data["release_id"]
        if history:
            check(release == history, "history_release")
        revision, _, notes = self.version(release, history or initial)
        self.validate(data, key, release, notes, single=True)
        return revision

    def read(self, client, i):
        op = OPS[i % 10]
        # Rotate all ten slots over all programs, not just one residue class per operation.
        cycle = i // 10
        org = self.orgs[cycle % self.size]
        number = (cycle // self.size + i % 10 * 11) % 100 + 1
        key = f"{org}-p{number:03}"
        if op == "card":
            return self.get(client, key), 1
        if op == "compare":
            for attempt in (1, 2):
                first = self.get(client, key)
                second = self.get(client, f"{org}-p{number % 100 + 1:03}")
                if first == second:
                    return first, 2 * attempt
            raise Problem("mixed_pair")
        params = {"organization": org, "limit": 5}
        if op == "search":
            card = self.expected[key]
            params.update(year=card["cohort"], q=card["name"])
            keys, cursor = [key], None
        else:
            keys = [f"{org}-p{n:03}" for n in range(1, 6)]
            cursor = keys[-1]
        initial = self.current
        status, data = client.call("?" + urlencode(params))
        check(status == 200, f"http_{status}")
        release = data["release_id"]
        revision, manifest, notes = self.version(release, initial)
        check(data["manifest_sha256"] == manifest, "manifest")
        check(data["facets"] == self.facets and data["next_after"] == cursor, "facets_or_cursor")
        check(len(data["items"]) == len(keys), "match_count")
        for item, item_key in zip(data["items"], keys, strict=True):
            self.validate(item, item_key, release, notes)
        return revision, 1

    def command(self, key, text):
        source = self.expected[key]["source"]
        return {
            "expected_release_id": self.current,
            "command_id": str(uuid4()),
            "correction": {
                "source_sha256": source["sha256"],
                "locator": source["locator"],
                "note": text,
            },
        }

    def accept(self, conn, key, command, receipt):
        release, manifest, decision = head(conn)
        check(
            receipt == {"id": key, "release_id": release, "replayed": False, "action": "publish"}
            and release not in self.versions,
            "receipt",
        )
        notes = self.versions[self.current][2].copy()
        notes[key] = {
            "decision_id": decision,
            "locator": command["correction"]["locator"],
            "note": command["correction"]["note"],
        }
        with self.condition:
            self.versions[release] = (len(self.versions), manifest, notes)
            self.current = release
            self.condition.notify_all()
        self.last = (key, command, receipt)

    def replay(self, client, token):
        key, command, receipt = self.last
        status, result = client.call(f"/{key}/publish", command, token)
        check(status == 200 and result == dict(receipt, replayed=True), "replay")
        self.get(client, key)

    def edit(self, conn, clients, token, pool, sequence):
        org = self.orgs[sequence % self.size]
        key = f"{org}-p{sequence // self.size % 5 + 1:03}"
        commands = [self.command(key, f"revision {sequence} branch {n}") for n in (0, 1)]
        gate = threading.Barrier(2, timeout=5)

        def submit(n):
            gate.wait()
            return clients[n].call(f"/{key}/publish", commands[n], token)

        responses = list(pool.map(submit, (0, 1)))
        check(sorted(s for s, _ in responses) == [200, 409], "cas_status")
        winner = int(responses[1][0] == 200)
        check(responses[1 - winner][1]["error"]["code"] == "stale_release", "cas_reason")
        self.accept(conn, key, commands[winner], responses[winner][1])
        self.replay(clients[winner], token)


def run_phase(port, oracle, db, rate, seconds, period):
    import contextlib
    from time import perf_counter as clock

    cancel = threading.Event()
    entered = len(oracle.events)

    def reader(offset):
        batch = []
        with contextlib.closing(Client(port)) as client:
            for i in range(offset, rate * seconds, 32):
                if cancel.is_set():
                    break
                due = start + i / rate
                delay = due - clock()
                if delay > 0:
                    time.sleep(delay)
                begin = clock()
                error, revision, count = "", -1, 0
                try:
                    check(begin - due <= 1, "queue_timeout")
                    revision, count = oracle.read(client, i)
                except Problem as exc:
                    error = str(exc)
                except (KeyError, ValueError, TypeError, AttributeError):
                    error = "response_shape"
                end = clock()
                batch.append(
                    (
                        i,
                        OPS[i % 10],
                        round((begin - due) * 1e6),
                        round((end - due) * 1e6),
                        error,
                        revision,
                        count,
                        end <= start + seconds,
                    )
                )
        return batch

    def editor():
        with (
            db.connect(autocommit=True) as conn,
            ThreadPoolExecutor(max_workers=2) as pool,
            contextlib.closing(Client(port)) as a,
            contextlib.closing(Client(port)) as b,
        ):
            for tick in range(period // 2, seconds, period):
                if cancel.wait(max(0, start + tick - clock())):
                    return
                # Uvicorn closes idle keep-alive connections between 30 s ticks.
                a.close()
                b.close()
                began = clock()
                error = ""
                try:
                    oracle.edit(
                        conn, (a, b), db.local["tokens"]["curator"], pool, len(oracle.events)
                    )
                except Problem as exc:
                    error = str(exc)
                except (KeyError, ValueError, TypeError, AttributeError):
                    error = "response_shape"
                oracle.events.append(
                    {
                        "tick": tick,
                        "error": error,
                        "ms": (clock() - began) * 1000,
                        "release": oracle.current,
                    }
                )

    with ThreadPoolExecutor(max_workers=33) as pool:
        start = clock() + 0.15
        try:
            task = pool.submit(editor)
            batches = list(pool.map(reader, range(32)))
            task.result()
            time.sleep(max(0, start + seconds - clock()))
            elapsed = clock() - start
        finally:
            cancel.set()
    return sorted(r for batch in batches for r in batch), elapsed, oracle.events[entered:]
