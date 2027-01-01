"""Offline Tver curriculum evidence and a local rule on the observed B2 rows."""

import argparse
import json
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pymupdf
from andromeda_db2.catalog_intake import AcademicBinder, canonical
from andromeda_db2.curriculum.details import DetailsClient
from andromeda_db2.sandbox import Sandbox, need

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tver"))
from intake import Corpus
from plan import PROGRAM, TITLE, Adapter, grid
from run import OWNER


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


HEADINGS = {
    "Блок 1.Дисциплины": ("Б1", "other", "discipline"),
    "Блок 2.Практика": ("Б2", "practice", "practice"),
    "Блок 3.Государственная итоговая аттестация": (
        "Б3",
        "final_attestation",
        "final_attestation",
    ),
    "ФТД.Факультативные дисциплины": ("ФТД", "other", "discipline"),
}


def extract(source, edition):
    with pymupdf.open(stream=source.payload, filetype="pdf") as doc:
        cover = doc[0].get_text().splitlines()
        need("УЧЕБНЫЙ ПЛАН" in cover and TITLE in cover, "Unrecognized cover")
        rows = grid(doc[1])
    blocks = []
    headers = {g["key"]: g["locator"] for g in edition["groups"]}
    groups = []
    items = {x["code"]: x for x in edition["elements"]}
    counts = Counter(x["title"] for x in items.values())
    components = []
    block = None
    for ordinal, row in enumerate(rows, 1):
        heading = row.get("heading")
        if heading in HEADINGS:
            block, kind, component_kind = HEADINGS[heading]
            blocks.append(
                {
                    "block_key": block,
                    "name": heading,
                    "ordinal": len(blocks) + 1,
                    "block_kind": kind,
                    "source_locator": f"с. 2 / строка сетки {ordinal}",
                }
            )
        if row.get("code") in headers:
            key = row["code"]
            need(headers[key] == f"с. 2 / {key}", "Choice locator mismatch")
            if row.get("title"):
                groups.append(
                    {
                        "group_key": key,
                        "name": row["title"],
                        "source_locator": headers[key],
                    }
                )
        if row.get("code") not in items:
            continue
        item = items[row["code"]]
        need(item["block"] == block and item["title"] == row["title"], "Row mismatch")
        component = {
            "locator": item["locator"],
            "ordinal": ordinal,
            "component_kind": component_kind,
            "identity_status": "unverified",
        }
        if counts[item["title"]] > 1:
            component["identity_status"] = "ambiguous"
        elif component_kind == "discipline":
            # A local identity for this exact PDF row. No equivalence across years.
            component.update(
                identity_status="unique",
                discipline_id=str(uuid4()),
                canonical_name=item["title"],
                discipline_kind="discipline",
                identity_basis="review",
                basis_ref=f"{source.sha256} / {item['locator']} / строка {ordinal}",
            )
        components.append(component)
    need(
        len(components) == len(items) and [b["name"] for b in blocks] == list(HEADINGS),
        "Partial plan",
    )
    need(len(groups) == len(headers) == 3, "Missing heading in pinned plan")
    return {
        "choice_groups": groups,
        "kind": "snapshot",
        "review": "Проверка строк по индексу, заголовку блока и названию внутри одного PDF",
        "title": "УЧЕБНЫЙ ПЛАН — " + TITLE,
        "title_locator": "с. 1 / заголовок и профиль",
        "blocks": blocks,
        "components": components,
    }


def register_rule(binder, card, block):
    """Use a separate curated extract of the exact 2025 block heading."""
    definition = {
        "id": "tversu-practice-heading-2025",
        "source": dict(card["source"], locator=block["source_locator"]),
        "program": card["program"],
        "cohort": card["cohort"],
        "block": block,
    }
    witness, _ = binder.evidence(definition)
    version_digest = digest(definition)
    decision = binder.reviewer.execute(
        """SELECT gov.create_decision(%s,%s,'accept',%s,
        'Локальная рубрика по печатному заголовку блока 2 ТвГУ. Проверка метода.',%s,NULL,NULL,%s)""",
        (
            binder.tokens["reviewer"],
            binder.owner,
            [definition["id"]],
            [str(witness), version_digest],
            "detail:" + version_digest,
        ),
    ).fetchone()[0]
    base = (binder.tokens["editor"], binder.owner)
    proof = (witness, decision)
    taxonomy = binder.editor.execute(
        """SELECT cls.create_taxonomy(%s,%s,'tver-block-control','Рубрики ТвГУ','Проверка локального правила',
        p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'detail-taxonomy')""",
        (*base, *proof),
    ).fetchone()[0]
    with binder.editor.transaction():
        version = binder.editor.execute(
            """SELECT cls.create_taxonomy_version(%s,%s,%s,'2025',%s,p_status=>'published',
            p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'detail-version')""",
            (*base, taxonomy, version_digest, *proof),
        ).fetchone()[0]
        category = binder.editor.execute(
            """SELECT cls.create_taxonomy_category(%s,%s,%s,'B2',%s,'Строки внутри блока практики',1,
            p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'detail-category')""",
            (*base, version, block["name"], *proof),
        ).fetchone()[0]
    return str(version), str(category)


def classify(snapshot, target, taxonomy, journal):
    version, category = taxonomy
    started = datetime.now(UTC)
    results = []
    for row in snapshot["components"]:
        locator = row["locator"]
        if not locator.startswith("с. 2 / Б2."):
            continue
        need(row["component_kind"] == "practice", "Index outside block")
        sequence = len(journal) + 1
        input_digest = digest([target["sha256"], locator])
        journal.append(
            {
                "sequence": sequence,
                "kind": "classification",
                "action": "accept",
                "key": f"{target['edition']}:{locator}:{version}:{category}",
                "edition": target["edition"],
                "plan_locator": locator,
                "taxonomy_version": version,
                "category": category,
                "document": target["document"],
                "locator": locator,
                "algorithm": "tver-block-2-v1",
                "input_sha256": input_digest,
                "review_status": "needs_review",
                "review": "Проверен только индекс строки и её положение под заголовком блока",
            }
        )
        results.append({"sequence": sequence, "input_sha256": input_digest})
    need(len(results) == 3, "Unexpected practice count")
    return {
        "kind": "run",
        "review": "Технический прогон локального правила на реальных строках",
        "algorithm": "tver-block-2-v1",
        "input_sha256": target["sha256"],
        "result_sha256": digest(journal[-len(results) :]),
        "method_kind": "rule",
        "taxonomy_version_id": version,
        "status": "completed",
        "started_at": started.isoformat(),
        "completed_at": datetime.now(UTC).isoformat(),
        "results": results,
    }


def exercise(sandbox, corpus):
    output = []
    journal = []
    old = None
    with ExitStack() as stack:
        connections = {
            k: stack.enter_context(sandbox.connect(k, autocommit=True))
            for k in ("importer", "reviewer", "reader", "editor")
        }
        tokens = sandbox.local["tokens"]
        clients = {
            k: DetailsClient(c, tokens[k], OWNER) for k, c in connections.items()
        }
        binder = AcademicBinder(
            str(OWNER),
            connections["importer"],
            connections["reviewer"],
            connections["editor"],
            tokens,
        )
        writer, reader, editor = (
            clients["reviewer"],
            clients["reader"],
            clients["editor"],
        )
        for year in (2025, 2026):
            raw, source = corpus.inputs(year)
            (card,) = binder.bind([raw])
            adapter = Adapter(year, card["implementation_version_id"])
            receipt = clients["importer"].deliver(source.source_key, source, adapter)
            need(
                receipt["status"] == "accepted" and receipt["sha256"] == source.sha256,
                "Delivery mismatch",
            )
            edition = receipt["editions"][0]["id"]
            target = {
                "edition": edition,
                "document": receipt["document"],
                "sha256": source.sha256,
            }
            rev = reader.answer(plan=PROGRAM + ":plan")["revision"]
            before = editor.publish(rev)["release"]
            baseline = reader.answer(plan=PROGRAM + ":plan")
            (untitled,) = [r for r in baseline["editions"] if r["id"] == edition]
            need(
                baseline["release"] == before
                and all("name" not in g for g in untitled["choice_groups"]),
                "Another edition supplied titles",
            )
            if old:
                (prior,) = [
                    r for r in baseline["editions"] if r["id"] == old["edition_id"]
                ]
                need(
                    prior["choice_groups"] == output[-1]["choice_groups"],
                    "Prior plan titles changed",
                )
            snapshot = extract(source, adapter.edition)
            if year == 2025:
                taxonomy = register_rule(binder, raw, snapshot["blocks"][1])
            run = classify(snapshot, target, taxonomy, journal)
            rev = writer.edit_catalog(rev, journal)["revision"]
            observations = []
            for evidence in (snapshot, run):
                obs = str(uuid4())
                args = dict(target, observation_id=obs, evidence=evidence)
                recorded = writer.observe(rev, **args)
                need(
                    recorded["revision"] == rev + 1
                    and writer.observe(rev, **args) == dict(recorded, replayed=True),
                    "Replay mismatch",
                )
                observations.append(obs)
                rev += 1
            need(
                reader.details(edition)["status"] == "stale"
                and reader.answer(plan=PROGRAM + ":plan")["status"] == "stale",
                "Unpublished details visible",
            )
            release = editor.publish(rev)["release"]
            historical = writer.details(edition, release=before)
            need(
                historical["snapshot"] is None and not historical["runs"],
                "Future evidence in past",
            )
            current = reader.details(edition)
            detail = current["snapshot"]
            need(
                current["release"] == release
                and detail["observation_id"] == observations[0]
                and current["sha256"] == source.sha256,
                "Source changed",
            )
            need(
                detail["title"] == snapshot["title"] and len(detail["blocks"]) == 4,
                "Wrong plan",
            )
            names = {g["group_key"]: g for g in snapshot["choice_groups"]}
            need(
                {g["group_key"]: g for g in detail["choice_groups"]} == names,
                "Snapshot titles mismatch",
            )
            # Exercise the route with a concrete option per group. Unknown limits stay unknown.
            request = {
                "cohort": year,
                "document": receipt["document"],
                "edition": edition,
                "selection": {
                    g["key"]: g["options"][:1] for g in untitled["choice_groups"]
                },
            }
            answer = reader.answer(plan=PROGRAM + ":plan", request=request)
            (routed,) = [r for r in answer["editions"] if r["id"] == edition]
            need(
                answer["release"] == release
                and routed["sha256"] == source.sha256
                and routed["global_compatibility"] == "unverified"
                and len(routed["choice_groups"]) == 3,
                "Wrong route version or invented compatibility",
            )
            for base, group in zip(
                untitled["choice_groups"], routed["choice_groups"], strict=True
            ):
                title = names[group["key"]]
                need(
                    group
                    == dict(
                        base, name=title["name"], source_locator=title["source_locator"]
                    )
                    and group["minimum"] is None
                    and group["maximum"] is None,
                    "Group change beyond source title",
                )
            for sent, got in zip(snapshot["blocks"], detail["blocks"], strict=True):
                need(sent.items() <= got.items(), "Wrong block order or evidence")
            for sent, got in zip(
                snapshot["components"], detail["components"], strict=True
            ):
                need(
                    sent.items() <= (got | (got["identity"] or {})).items(),
                    "Wrong component",
                )
                need(
                    (got["identity"] is None) == (sent["identity_status"] != "unique"),
                    "False resolution",
                )
            (actual,) = current["runs"]
            need(
                actual["run_ref"] == observations[1]
                and actual["input_sha256"] == source.sha256
                and actual["result_sha256"] == run["result_sha256"],
                "Wrong run",
            )
            for got, sent in zip(actual["results"], run["results"], strict=True):
                need(
                    sent.items() <= got.items()
                    and got["review_status"] == "needs_review"
                    and got["confidence"] is None,
                    "Unexpected promotion or digest",
                )
            if old:
                need(
                    writer.details(old["edition_id"], release=old["release"]) == old,
                    "Earlier release changed",
                )
            old = current
            output.append(
                {
                    "cohort": year,
                    "sha256": source.sha256,
                    "edition": edition,
                    "document": target["document"],
                    "before": before,
                    "release": release,
                    "snapshot": observations[0],
                    "run_ref": observations[1],
                    "blocks": detail["blocks"],
                    "choice_groups": routed["choice_groups"],
                    "components": len(detail["components"]),
                    "identity_status": dict(
                        Counter(c["identity_status"] for c in detail["components"])
                    ),
                    "local_rule_needs_review": actual["results"],
                    "result_sha256": run["result_sha256"],
                }
            )
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    need(
        not args.out.exists()
        and not args.out.resolve().is_relative_to(args.corpus.resolve()),
        "Choose fresh output outside source",
    )
    corpus = Corpus(args.corpus)
    with TemporaryDirectory() as work:
        sandbox = Sandbox(Path(work) / "sandbox", creating=True)
        try:
            sandbox.init_cluster()
            sandbox.prepare_roles()
            schema = sandbox.migrate()
            sandbox.provision([str(OWNER)])
            report = {"schema": schema, "cohorts": exercise(sandbox, corpus)}
        finally:
            sandbox.stop()
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False, allow_nan=False)
        file.write("\n")
    print("TVERSU DETAILS OK", schema)


if __name__ == "__main__":
    main()
