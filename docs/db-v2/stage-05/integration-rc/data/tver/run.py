"""T45. Offline two-cohort Tver delivery to one disposable SDK cluster."""

import argparse
import json
from contextlib import ExitStack
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import NAMESPACE_DNS, uuid5

from andromeda_db2.catalog_intake import AcademicBinder, QuarantinedExtract, canonical
from andromeda_db2.curriculum import CurriculumClient
from andromeda_db2.curriculum.details import DetailsClient
from andromeda_db2.portal import Portal, PortalError
from andromeda_db2.sandbox import Sandbox, need

from intake import ORG, Corpus
from plan import CODE, PROGRAM, Adapter

OWNER = uuid5(NAMESPACE_DNS, "rc." + ORG + ".andromeda.test")


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def deliver(sandbox, connections, inputs, previous, retained, replay=None):
    raw, source = inputs
    tokens = sandbox.local["tokens"]
    owner = str(OWNER)
    binder = AcademicBinder(
        owner,
        connections["importer"],
        connections["reviewer"],
        connections["editor"],
        tokens,
    )
    try:
        (card,) = binder.bind([raw])
    except QuarantinedExtract as exc:
        raise RuntimeError(
            "Academic preflight: " + str(exc.receipt.get("issue"))
        ) from None
    adapter = Adapter(raw["cohort"], card["implementation_version_id"])

    def client(role):
        return CurriculumClient(connections[role], tokens[role], owner)

    def portal(role):
        return Portal(connections[role], tokens[role])

    receipt = client("importer").deliver(source.source_key, source, adapter)
    need(
        receipt["status"] == "accepted"
        and receipt["sha256"] == source.sha256
        and receipt["replayed"] == (replay is not None),
        "Curriculum delivery mismatch",
    )
    (edition,) = receipt["editions"]
    if replay:
        release = replay["curriculum_release"]
    else:
        rev = client("reader").answer(plan=PROGRAM + ":plan")["revision"]
        need(len(adapter.group_titles) == 3, "Missing PDF group headings")
        labels = DetailsClient(connections["reviewer"], tokens["reviewer"], owner).observe(
            rev,
            observation_id=uuid5(OWNER, "tver-labels:" + source.sha256),
            edition=edition["id"],
            document=receipt["document"],
            sha256=source.sha256,
            evidence={
                "kind": "snapshot",
                "review": "Названия групп выбора сверены по коду и заголовку строки на второй странице",
                "blocks": [],
                "components": [],
                "choice_groups": adapter.group_titles,
            },
        )
        need(labels["status"] == "recorded", "Group observation refused")
        release = client("editor").publish(labels["revision"])["release"]
    card.update(edition_id=edition["id"], curriculum_release=release)
    cards = [dict(old, curriculum_release=release) for old in retained] + [card]
    batch = str(uuid5(OWNER, "delivery:" + digest(cards)))
    stage = portal("importer").stage(owner, batch, cards)
    need(stage["issue"] is None, "Portal preflight " + str(stage.get("issue")))
    portal("reviewer").review(
        owner,
        batch,
        stage["sha256"],
        "Проверены титульный лист, учебный план, набор и источники приёма",
    )
    published = portal("editor").install(
        owner, batch, previous, str(uuid5(OWNER, "install:" + batch))
    )
    need(published["replayed"] == (replay is not None), "Portal replay mismatch")
    result = {
        "batch": batch,
        "document": receipt["document"],
        "edition": edition["id"],
        "curriculum_release": release,
        "release": published["release_id"],
        "manifest_sha256": published["manifest_sha256"],
    }
    if replay:
        need(result == replay, "Replay changed identities")
    return result, adapter, card


def check_public(portal, raw, adapter, receipt):
    card = portal.program(raw["id"])
    (found,) = portal.catalog(q=CODE, organization=ORG, year=raw["cohort"])["items"]
    need(
        card == dict(found, plan=card["plan"])
        and card["release_id"] == receipt["release"],
        "Search mismatch",
    )
    need(
        all(card[k] == v for k, v in raw.items())
        and card["curriculum_release"] == receipt["curriculum_release"],
        "Public catalogue or attribution mismatch",
    )
    plan = card["plan"]
    need(
        plan["id"] == receipt["edition"] and plan["career"] == [],
        "Plan reference or career mismatch",
    )
    items = {e["locator"]: e for e in plan["elements"]}
    need(
        len(plan["elements"]) == len(items) == len(adapter.edition["elements"]),
        "Lost or duplicate rows",
    )
    for e in adapter.edition["elements"]:
        expected = [
            dict(t, controls=[c["kind"] for c in t["controls"]]) for t in e["terms"]
        ]
        need(
            items[e["locator"]]
            == {
                "locator": e["locator"],
                "title": e["title"],
                "scope": e["scope"],
                "kind": "item",
                "group_key": e["choice"],
                "parent_locator": None,
                "selectable": e["selectable"],
                "terms": expected,
            },
            "Public row mismatch " + e["code"],
        )
    need(
        {g["key"]: (g["name"], g["source_locator"]) for g in plan["choice_groups"]}
        == {g["group_key"]: (g["name"], g["source_locator"]) for g in adapter.group_titles},
        "Published choice headings differ from the observed PDF",
    )
    groups = {g["key"]: g["options"] for g in plan["choice_groups"]}
    need(
        groups
        == {
            g["key"]: sorted(
                e["locator"] for e in items.values() if e["group_key"] == g["key"]
            )
            for g in adapter.edition["groups"]
        }
        and all(g["minimum"] is g["maximum"] is None for g in plan["choice_groups"]),
        "Choice mismatch",
    )
    for offset in (0, -1):
        choice = {g: [v[offset]] for g, v in groups.items()}
        answer = portal.evaluate(raw["id"], choice, receipt["release"])
        need(
            answer["status"] == "unknown"
            and answer["global_compatibility"] == "unverified"
            and answer["career"] == [],
            "Unsupported conclusion",
        )
    need(
        portal.evaluate(raw["id"], {"not-a-group": []}, receipt["release"])["status"]
        == "invalid",
        "Invalid selection accepted",
    )
    return card


def expect_error(status, fn, *args):
    try:
        fn(*args)
    except PortalError as e:
        need(e.status_code == status, "Incorrect refusal " + e.code)
        return e.code
    raise RuntimeError("Unexpected access")


def rejected_draft(sandbox, connections, raw):
    # Synthetic negative control, before an Academic organization exists.
    draft = dict(
        raw, route=dict(raw["route"], scope="direction", name=raw["direction"])
    )
    binder = AcademicBinder(
        str(OWNER),
        connections["importer"],
        connections["reviewer"],
        connections["editor"],
        sandbox.local["tokens"],
    )
    ids = []
    for replay in (False, True):
        try:
            binder.bind([draft])
        except QuarantinedExtract as exc:
            need(
                exc.receipt["issue"] == "invalid_route"
                and exc.receipt["replayed"] == replay,
                "Quarantine failed",
            )
            ids.append(exc.receipt["id"])
    need(len(ids) == 2 and ids[0] == ids[1], "Rejected draft was not idempotent")
    return "invalid_route"


def exercise(sandbox, corpus):
    results = []
    observations = []
    previous = None
    retained = []
    with ExitStack() as stack:
        connections = {
            k: stack.enter_context(sandbox.connect(k, autocommit=True))
            for k in ("editor", "importer", "reviewer", "reader")
        }
        negative = rejected_draft(sandbox, connections, corpus.inputs(2025)[0])
        portal = sandbox.portal()
        for year in (2025, 2026):
            started = perf_counter()
            inputs = corpus.inputs(year)
            receipt, adapter, bound = deliver(
                sandbox, connections, inputs, previous, retained
            )
            current = check_public(portal, inputs[0], adapter, receipt)
            deliver(sandbox, connections, inputs, previous, retained, replay=receipt)
            retained.append(bound)
            need(
                current == portal.program(current["id"]), "Replay changed public answer"
            )
            if previous is None:
                first = current
            previous = receipt["release"]
            observations.append(adapter.competences)
            linked = corpus.cross_check(year, adapter.edition["elements"])
            results.append(
                {
                    "year": year,
                    "receipt": receipt,
                    "metrics": adapter.metrics,
                    "replayed": True,
                    "profile_alignment": linked,
                    "item_sha256": digest(
                        sorted(current["plan"]["elements"], key=lambda e: e["locator"])
                    ),
                    "installed_cards": len(retained),
                    "groups": {
                        g["key"]: len(g["options"])
                        for g in current["plan"]["choice_groups"]
                    },
                    "public_sha256": digest(current),
                    "passed_rows": len(current["plan"]["elements"]),
                    "seconds": round(perf_counter() - started, 3),
                }
            )
    old = first["release_id"]
    need(
        old != previous
        and len(portal.catalog(organization=ORG)["items"]) == 2
        and portal.program(first["id"])
        == dict(
            first,
            release_id=previous,
            review_decision_id=current["review_decision_id"],
            curriculum_release=current["curriculum_release"],
        ),
        "Prior cohort displaced",
    )
    sandbox.stop()
    sandbox.start()
    auditor = sandbox.portal("auditor")
    need(
        portal.program(current["id"]) == current
        and auditor.history(first["id"], old) == first,
        "History or restart mismatch",
    )
    years = sorted(c["cohort"] for c in portal.catalog(organization=ORG)["items"])
    need(years == [2025, 2026], "Missing cohort after restart")
    before, after = observations
    return {
        "final_cohorts": years,
        "synthetic_first_draft_replayed": negative,
        "deliveries": results,
        "restart": True,
        "history": True,
        "future_in_past": expect_error(404, auditor.history, current["id"], old),
        "public_history": expect_error(403, portal.history, first["id"], old),
        "stale": expect_error(409, portal.evaluate, first["id"], {}, old),
        "competence_changes": {
            c: [before.get(c), after.get(c)]
            for c in sorted(before.keys() | after.keys())
            if before.get(c) != after.get(c)
        },
        "selection_per_cohort": {"unknown": 2, "invalid": 1, "career_claims": 0},
        "exams": current["admission"][0]["exams"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    need(
        not args.out.resolve().is_relative_to(args.corpus.resolve())
        and not args.out.exists(),
        "Use a fresh output outside the source directory",
    )
    started = perf_counter()
    corpus = Corpus(args.corpus)
    with TemporaryDirectory() as work:
        sandbox = Sandbox(Path(work) / "sandbox", creating=True)
        try:
            sandbox.init_cluster()
            sandbox.prepare_roles()
            schema = sandbox.migrate()
            sandbox.provision([str(OWNER)])
            report = exercise(sandbox, corpus)
        finally:
            sandbox.stop()
    report.update(
        schema=schema,
        sources=corpus.sources,
        admission=corpus.facts,
        packages={
            name: version(name)
            for name in ("andromeda-db2", "pymupdf", "beautifulsoup4")
        },
        seconds=round(perf_counter() - started, 3),
    )
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2, allow_nan=False)
        file.write("\n")
    print("T45 TVERSU OK", report["seconds"])


if __name__ == "__main__":
    main()
