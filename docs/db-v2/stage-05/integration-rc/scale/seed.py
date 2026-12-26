"""Synthetic multi-owner catalogue, only for a fresh Sandbox."""

import hashlib
import json
from contextlib import ExitStack
from datetime import datetime
from time import perf_counter
from uuid import NAMESPACE_DNS, UUID, uuid5

from andromeda_db2.catalog_intake import AcademicBinder, canonical
from andromeda_db2.curriculum import BinarySource, CurriculumClient
from andromeda_db2.portal import Portal
from andromeda_db2.sandbox import need

TRACKS = (
    ("01.03.02", "Прикладная математика и информатика", "Обработка данных"),
    ("09.03.01", "Информатика и вычислительная техника", "Вычислительные системы"),
    ("09.03.02", "Информационные системы и технологии", "Аналитика"),
    ("09.03.04", "Программная инженерия", "Системное программирование"),
    ("11.03.02", "Инфокоммуникационные технологии", "Сети и связь"),
    ("27.03.04", "Управление в технических системах", "Автоматизация"),
    ("15.03.06", "Мехатроника и робототехника", "Робототехника"),
)


def make_card(slug, i):
    key = f"{slug}-p{i:03}"
    code, direction, title = TRACKS[(i - 1) % len(TRACKS)]
    year = 2026 - (i - 1) % 4
    name = f"{title} {i:03}"
    exams = [
        {
            "basis": "СОО",
            "funding": None,
            "subject": subject,
            "slot": n,
            "minimum": minimum,
            "minimum_state": "known",
            "applicability": "documented",
        }
        for n, (subject, minimum) in enumerate(
            [("Математика", 45), ("Русский язык", 40), ("Информатика", 50)], 1
        )
    ]
    source = {
        "id": key,
        "url": f"https://{slug}.example.test/{key}",
        "sha256": hashlib.sha256(
            canonical([key, name, year, exams]).encode()
        ).hexdigest(),
        "observed_at": f"{year}-03-01T10:00:00Z",
        "locator": f"row {i}",
    }
    return {
        "id": key,
        "organization": slug,
        "university": "Синтетический вуз " + slug[1:],
        "program": key,
        "name": name,
        "code": code,
        "direction": direction,
        "campus": None,
        "level": "bachelor",
        "cohort": year,
        "coverage": "catalog",
        "source": source,
        "admission": [
            {
                "year": year,
                "source": source,
                "statement": "Синтетические условия приёма",
                "exams": exams,
            }
        ],
    }


def size(box):
    with box.connect() as control:
        return control.execute(
            "SELECT pg_database_size(current_database())"
        ).fetchone()[0]


def seed(box, universities=1, programs=100, detailed=False):
    box.verify()
    need(1 <= universities <= 100 and 1 <= programs <= 152, "invalid dimensions")
    need(not detailed or programs == 152, "detailed profile expects 152 programmes")
    start = perf_counter()
    slugs = [f"u{i:03}" for i in range(1, universities + 1)]
    owners = [str(uuid5(NAMESPACE_DNS, f"{slug}.example.test")) for slug in slugs]
    before = size(box)
    box.provision(owners)
    tokens = box.local["tokens"]
    cards, releases, metrics = [], [], []
    head = None
    with ExitStack() as stack:
        roles = ["importer", "reviewer", "editor"]
        conns = {r: stack.enter_context(box.connect(r, autocommit=True)) for r in roles}
        cli = {r: Portal(conns[r], tokens[r]) for r in roles}
        for slug, owner in zip(slugs, owners, strict=True):
            rows = [make_card(slug, i) for i in range(1, programs + 1)]
            if detailed:
                for i, card in enumerate(rows):
                    card["source"]["sha256"] = hashlib.sha256(
                        plan_bytes(card, i)
                    ).hexdigest()
                    card["coverage"] = "parsed"
            a = perf_counter()
            bound = AcademicBinder(owner, *conns.values(), tokens).bind(rows)
            b = perf_counter()
            projection = None
            if detailed:
                projection = attach_plans(owner, conns, tokens, bound)
            c = perf_counter()
            batch = str(uuid5(UUID(owner), "initial"))
            staged = cli["importer"].stage(owner, batch, bound)
            need(staged["issue"] is None, "quarantine: " + str(staged["issue"]))
            d = perf_counter()
            cli["reviewer"].review(
                owner,
                batch,
                staged["sha256"],
                "Synthetic source and cohort reconciliation",
            )
            e = perf_counter()
            release = cli["editor"].install(
                owner, batch, head, str(uuid5(UUID(owner), "installation"))
            )
            head = release["release_id"]
            releases.append(head)
            cards.extend(bound)
            metrics.append(
                {
                    "projection": projection,
                    "bind": b - a,
                    "plans": c - b,
                    "stage": d - c,
                    "review": e - d,
                    "install": perf_counter() - e,
                }
            )
    return {
        "cards": cards,
        "owners": owners,
        "releases": releases,
        "metrics": metrics,
        "seconds": perf_counter() - start,
        "before_bytes": before,
        "after_bytes": size(box),
    }


def plan_bytes(card, index):
    count, remainder = divmod(14165, 152)
    elements = []
    for num in range(count + (index < remainder)):
        row = {
            "locator": f"A{num + 2}",
            "code": f"B1.{num:03}",
            "title": f"{card['direction']} · раздел {num + 1}",
            "block": "B1",
            "kind": "item",
            "scope": "mandatory",
            "terms": [],
        }
        if num < 8:
            row.update(scope="choice", choice=f"G{num // 2}", selectable=True)
            row["terms"] = [
                {
                    "semester": 5 + num // 2,
                    "control_state": "observed",
                    "controls": [{"kind": "credit", "locator": f"E{num + 2}"}],
                    "quantities": [
                        {
                            "measure": "practice",
                            "unit": "academic_hour",
                            "state": "known",
                            "value": 18 * (1 + num % 3),
                        }
                    ],
                }
            ]
        elements.append(row)
    data = {
        "plan": card["program"] + ":plan",
        "cohort": card["cohort"],
        "coverage": "parsed",
        "groups": [
            {"key": f"G{g}", "minimum": 1, "maximum": 1, "locator": f"Group{g}"}
            for g in range(4)
        ],
        "elements": elements,
    }
    return canonical(data).encode()


class Adapter:
    version = "synthetic-1"

    def __init__(self, card):
        self.version_id = card["implementation_version_id"]

    def parse(self, blob):
        return [dict(json.loads(blob.payload), implementation_version=self.version_id)]


def attach_plans(owner, conns, tokens, bound):
    importer = CurriculumClient(conns["importer"], tokens["importer"], owner)
    editor = CurriculumClient(conns["editor"], tokens["editor"], owner)

    def send(card, key, payload, plan=False):
        meta = card["source"]
        source = BinarySource(
            source_key=key,
            edition="1",
            publisher=card["university"],
            origin=meta["url"] if plan else meta["url"] + "/" + key,
            observed_at=datetime.fromisoformat(meta["observed_at"]),
            media_type="application/json",
            expected_sha256=meta["sha256"]
            if plan
            else hashlib.sha256(payload).hexdigest(),
            payload=payload,
            scope_plan=None if plan else card["program"] + ":plan",
            scope_cohort=None if plan else card["cohort"],
        )
        receipt = importer.deliver(key, source, Adapter(card) if plan else None)
        need(
            receipt["status"] == "accepted",
            "rejected document: " + str(receipt.get("issue")),
        )
        return receipt

    for idx, card in enumerate(bound):
        receipt = send(card, card["id"], plan_bytes(card, idx), True)
        card["edition_id"] = receipt["editions"][0]["id"]
    for i in range(551 - len(bound)):
        card = bound[i % len(bound)]
        key = f"{card['id']}-course-{i // len(bound)}"
        payload = canonical(
            {
                "key": key,
                "course": f"B1.{i // len(bound):03}",
                "plan": card["program"],
                "cohort": card["cohort"],
                "topic": card["direction"],
            }
        ).encode()
        receipt = send(card, key, payload)
        if i == 0:
            evidence = receipt["document"]
    reviewer = CurriculumClient(conns["reviewer"], tokens["reviewer"], owner)
    revision = reviewer.edit_catalog(
        551,
        [
            {
                "sequence": 1,
                "key": "requirement",
                "kind": "requirement",
                "action": "accept",
                "review": "Synthetic requirement",
                "role": "analyst",
                "function": "B/01",
                "statement": "Synthetic topic",
                "document": evidence,
                "locator": "topic",
            },
            {
                "sequence": 2,
                "key": "claim",
                "kind": "claim",
                "action": "accept",
                "review": "Synthetic correspondence",
                "requirement_sequence": 1,
                "edition": bound[0]["edition_id"],
                "plan_locator": "A2",
                "document": evidence,
                "locator": "topic",
                "extent": "partial",
                "outcome": bound[0]["direction"],
            },
        ],
    )
    need(revision["status"] == "accepted", "catalog rejected")
    release = editor.publish(revision["revision"])
    need(release["status"] == "published", "stale curriculum")
    for card in bound:
        card["curriculum_release"] = release["release"]
    return release["projection"]
