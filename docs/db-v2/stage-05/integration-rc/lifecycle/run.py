"""Paired cold and warm PostgreSQL measurements on disposable local databases."""

import argparse
import hashlib
import io
import json
import sys
import time
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
from pathlib import Path
from runpy import run_path
from uuid import NAMESPACE_DNS, uuid5

import psutil
from andromeda_db2 import __version__
from andromeda_db2.catalog_intake import AcademicBinder
from andromeda_db2.curriculum import CurriculumClient
from andromeda_db2.portal import Portal, PortalError
from andromeda_db2.sandbox import need

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scale")]
import bench
from seed import make_card, size

from load import digest, fixed, owner, prepare, read_excerpt
from timing import stats

RELEASE = run_path(str(ROOT / "release_contract.py"))["RELEASE"]
KEY = "nn-rpis-2025"
ORG = owner("nn")
ORG_SIM = str(uuid5(NAMESPACE_DNS, "u001.example.test"))
SCHEMA = RELEASE.head
MODES = ("cold", "warm")
ACTIONS = (
    "batch_stage",
    "deliver_excerpt",
    "edit_catalog",
    "build",
    "revision",
    "full",
    "targeted",
    "publish_revision",
    "stage",
    "review",
    "install",
    "search",
    "program",
    "edit",
    "revoke",
)
REASON = "Laboratory withdrawal"
LOCATOR = "Laboratory revision"


def projection(conn, release):
    return conn.execute(
        """SELECT edition_id,requirement_sequence,claim_sequences,recomputed
           FROM cur.projection_pair WHERE organization_id=%s AND release_id=%s
           ORDER BY edition_id,requirement_sequence""",
        (ORG, release),
    ).fetchall()


def check_projection(rows, edition, claim):
    need(rows == [(edition, 1, [claim], True)], "wrong career basis")


class Series:
    def __init__(self, box, sample):
        self.box = box
        self.sample = sample
        self.tokens = box.local["tokens"]

    def measure(self, name, role, action, *, diagnostic=False):
        self.sample["active"] = name
        box = self.box
        box.stop()
        box.start()
        box.verify()
        with box.connect(role, autocommit=True) as conn:
            if self.sample["mode"] == "warm":
                with conn.transaction(force_rollback=True):
                    action(conn)
            wal = bench.wal(box)
            cpu = time.process_time_ns()
            start = time.perf_counter_ns()
            with conn.transaction(force_rollback=diagnostic):
                value = action(conn)
            elapsed = time.perf_counter_ns() - start
            client = time.process_time_ns() - cpu
            self.sample["events"][name] = {
                "ms": elapsed / 1e6,
                "client_cpu_ms": client / 1e6,
                "client_rss_bytes": psutil.Process().memory_info().rss,
                "wal_bytes": bench.wal(box) - wal,
            }
            return value

    def portal(self, name, label, action):
        role = {"curator": "editor", "public": "reader"}.get(label, label)
        return self.measure(name, role, lambda c: action(Portal(c, self.tokens[label])))

    def curriculum(self, name, role, action):
        return self.measure(
            name, role, lambda c: action(CurriculumClient(c, self.tokens[role], ORG))
        )

    def simulate(self, name, first, revision):
        def calculate(conn):
            rid = conn.execute(
                """INSERT INTO cur.release(organization_id,revision,algorithm)
                   VALUES(%s,%s,'curriculum-career-v1') RETURNING id""",
                (ORG, revision),
            ).fetchone()[0]
            conn.execute(
                "SELECT cur.store_projection(%s,%s,%s,%s,%s)",
                (
                    ORG,
                    first["release"] if first else None,
                    rid,
                    first["revision"] if first else 0,
                    revision,
                ),
            )
            return projection(conn, rid)

        return self.measure(name, "admin", calculate, diagnostic=True)

    def bind(self, org, cards):
        with ExitStack() as stack:
            sessions = [
                stack.enter_context(self.box.connect(r, autocommit=True))
                for r in ("importer", "reviewer", "editor")
            ]
            return AcademicBinder(org, *sessions, self.tokens).bind(deepcopy(cards))

    def plans(self, cards):
        def excerpt(client):
            batch = deepcopy(cards)
            return read_excerpt(client, batch), batch

        events, cards = self.curriculum("deliver_excerpt", "importer", excerpt)
        with self.box.connect("reader") as conn:
            initial = CurriculumClient(conn, self.tokens["reader"], ORG).answer(
                plan="bootstrap"
            )["revision"]
        decision = self.curriculum(
            "edit_catalog", "reviewer", lambda c: c.edit_catalog(initial, events)
        )
        need(decision["status"] == "accepted" and not decision["replayed"], "decision")
        first = self.curriculum(
            "build", "editor", lambda c: c.publish(decision["revision"])
        )
        need(
            first["status"] == "published" and first["projection"]["recomputed"] == 1,
            "build",
        )
        edition = events[1]["edition"]
        revised = [*events, dict(events[1], sequence=3, review="Laboratory re-review")]
        next_decision = self.curriculum(
            "revision", "reviewer", lambda c: c.edit_catalog(first["revision"], revised)
        )
        rev = next_decision["revision"]
        need(
            next_decision["status"] == "accepted" and rev == first["revision"] + 1,
            "expected fresh revision",
        )
        calculations = {}
        for name in self.sample["projection_order"]:
            calculations[name] = self.simulate(
                name, first if name == "targeted" else None, rev
            )
        second = self.curriculum("publish_revision", "editor", lambda c: c.publish(rev))
        need(
            second["status"] == "published"
            and second["projection"]["changed_bases"] == 1,
            "basis not changed",
        )
        with self.box.connect() as conn:
            old = projection(conn, first["release"])
            new = projection(conn, second["release"])
            need(
                new == calculations["full"] == calculations["targeted"],
                "projection mismatch",
            )
            check_projection(old, old[0][0], 2)
            check_projection(new, old[0][0], 3)
            need(str(old[0][0]) == str(edition), "edition mismatch")
        next(c for c in cards if c["id"] == KEY)["curriculum_release"] = second[
            "release"
        ]
        return cards

    def run(self, nn, synthetic):
        box = self.box
        box.verify()
        need(box.schema() == SCHEMA, "migration")
        box.provision([ORG_SIM, ORG])
        bulk = self.bind(ORG_SIM, synthetic)
        need(len(bulk) == len(synthetic), "binding size")
        result = self.portal(
            "batch_stage",
            "importer",
            lambda p: p.stage(ORG_SIM, fixed(ORG_SIM, "batch"), bulk),
        )
        need(result["issue"] is None, "batch rejected")
        with box.connect() as control:
            counts = control.execute(
                """SELECT count(*), (SELECT count(*) FROM portal.exam WHERE delivery_id=%s)
                   FROM portal.card WHERE delivery_id=%s""",
                (fixed(ORG_SIM, "batch"), fixed(ORG_SIM, "batch")),
            ).fetchone()
            need(counts == (len(bulk), 3 * len(bulk)), "incomplete batch")
        cards = self.plans(self.bind(ORG, nn))
        batch = fixed(ORG, "demo")
        staged = self.portal("stage", "importer", lambda p: p.stage(ORG, batch, cards))
        need(staged["issue"] is None, "stage")
        self.portal(
            "review",
            "reviewer",
            lambda p: p.review(ORG, batch, staged["sha256"], "Laboratory review"),
        )
        release = self.portal(
            "install",
            "editor",
            lambda p: p.install(ORG, batch, None, fixed(ORG, "install")),
        )
        catalog = self.portal("search", "public", lambda p: p.catalog(year=2025))
        old = self.portal("program", "public", lambda p: p.program(KEY))
        expected = sorted(c["id"] for c in nn if c["cohort"] == 2025)
        need(
            sorted(c["id"] for c in catalog["items"]) == expected
            and catalog["release_id"] == old["release_id"] == release["release_id"]
            and not release["replayed"],
            "catalog",
        )
        source = next(c["source"] for c in nn if c["id"] == KEY)
        need(
            old["source"]["sha256"] == source["sha256"] and old["plan"]["elements"],
            "source",
        )
        change = {
            "locator": LOCATOR,
            "note": "Test correction",
            "source_sha256": source["sha256"],
        }
        edit = self.portal(
            "edit",
            "curator",
            lambda p: p.publish(KEY, old["release_id"], fixed(ORG, "edit"), change),
        )
        current = box.portal().program(KEY)
        need(
            not edit["replayed"]
            and current["release_id"] == edit["release_id"]
            and current["source"]["locator"] == LOCATOR != old["source"]["locator"]
            and current["plan"] == old["plan"],
            "edit",
        )
        end = self.portal(
            "revoke",
            "curator",
            lambda p: p.revoke(KEY, edit["release_id"], fixed(ORG, "revoke"), REASON),
        )
        audit = box.portal("auditor")
        for card in old, current:
            need(audit.history(KEY, card["release_id"]) == card, "lost history")
        event = audit.withdrawal(KEY, end["release_id"])
        need(
            not end["replayed"]
            and event["reason"] == REASON
            and event["previous_release_id"] == edit["release_id"]
            and event["source_sha256"] == source["sha256"],
            "withdrawal",
        )
        try:
            box.portal().program(KEY)
        except PortalError as exc:
            need(
                exc.status_code == 404 and exc.code == "program_not_found",
                "unexpected error",
            )
        else:
            raise RuntimeError("stale answer")
        visible = box.portal().catalog()
        need(
            visible["release_id"] == end["release_id"]
            and sorted(c["id"] for c in visible["items"])
            == sorted(c["id"] for c in nn if c["id"] != KEY),
            "catalog after revoke",
        )
        career = old["plan"]["career"]
        need(
            len(career) == 1
            and career[0]["state"] == "evidence_available"
            and [g["sequence"] for g in career[0]["grounds"]] == [3],
            "unexpected revised career",
        )
        self.sample.update(
            db_bytes=size(box),
            batch_rows=counts,
            history_versions=2,
            projection_claims=[2, 3],
            semantic_sha256=digest(
                [
                    old["name"],
                    old["cohort"],
                    old["plan"]["choice_groups"],
                    [(a["year"], a["statement"], a["exams"]) for a in old["admission"]],
                    [
                        (
                            g["plan_locator"],
                            g["extent"],
                            g["outcome"],
                            g["sha256"],
                            g["state"],
                        )
                        for g in career[0]["grounds"]
                    ],
                    expected,
                    old["source"]["sha256"],
                    old["source"]["locator"],
                    old["plan"]["elements"],
                    current["source"]["locator"],
                    event["reason"],
                ]
            ),
        )
        del self.sample["active"]


def summarize(samples, repeats):
    need(
        len(samples) == repeats * 2
        and len({s["semantic_sha256"] for s in samples}) == 1,
        "incomplete or divergent results",
    )
    need(all(set(s["events"]) == set(ACTIONS) for s in samples), "missing operation")
    result = {name: {} for name in ACTIONS}
    for mode in MODES:
        runs = [s for s in samples if s["mode"] == mode]
        need([s["repeat"] for s in runs] == list(range(1, repeats + 1)), "missing pair")
        for name in ACTIONS:
            result[name][mode] = stats([s["events"][name]["ms"] for s in runs])
    return result


def execute(report, smoke):
    repeats = 1 if smoke else 3
    nn = [c for c in prepare()["programs"] if c["organization"] == "nn"]
    need(len(nn) == 5, "unexpected demo scope")
    synthetic = [make_card("u001", i + 1) for i in range(3 if smoke else 152)]
    excerpt = hashlib.sha256((ROOT / "excerpt.json").read_bytes()).hexdigest()
    report.update(
        repeats=repeats,
        sdk=__version__,
        schema=SCHEMA,
        pg="16.12",
        corpus_sha256=digest([nn, excerpt, synthetic]),
        demo_cards=len(nn),
        synthetic_cards=len(synthetic),
        samples=[],
    )
    for index in range(repeats):
        for mode in MODES[::-1] if index % 2 else MODES:
            order = ["full", "targeted"]
            if (index + MODES.index(mode)) % 2:
                order.reverse()
            sample = {
                "repeat": index + 1,
                "mode": mode,
                "events": {},
                "projection_order": order,
            }
            report["samples"].append(sample)
            with bench.laboratory() as box:
                Series(box, sample).run(nn, synthetic)
    report.update(
        operations=summarize(report["samples"], repeats),
        status="SMOKE" if smoke else "PASS",
        errors=0,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    report = {}
    try:
        with redirect_stdout(io.StringIO()):
            execute(report, args.smoke)
    except Exception as error:  # noqa: BLE001 - prevent publishing private driver messages
        report.update(status="FAIL", errors=1, exception=type(error).__name__)
        print(json.dumps(report))
        raise SystemExit(1) from None
    print(json.dumps(report))
