"""Offline Tver direction-name review. Uses only a fresh SDK Sandbox."""

import argparse
import json
from contextlib import ExitStack
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

import psycopg
import pymupdf
from andromeda_db2 import resolution
from andromeda_db2.resolution import Review
from andromeda_db2.sandbox import Sandbox, need
from bs4 import BeautifulSoup
from psycopg.rows import dict_row

PIN = "9a52066e8420deee5fc8079e80d6beed95405c9b4a6cc0d5aaa4ea13af1aa4cb"
KIND = "direction"
PREDICATE = "direction.name"
DAY = date(2026, 9, 2)
END = DAY + timedelta(days=1)
SCOPE = (DAY - timedelta(days=1), END + timedelta(days=1))


def digest(value):
    return sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def extract(root):
    manifest = sorted(
        json.loads((root / "manifest.json").read_bytes()), key=lambda row: row["file"]
    )
    need(
        sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == PIN,
        "Tver manifest mismatch",
    )
    sources = {}
    for entry in manifest:
        name = entry["file"]
        if name not in ("bachelor.html", "plan2026.pdf"):
            continue
        data = (root / name).read_bytes()
        need(sha256(data).hexdigest() == entry["sha256"], "Source mismatch")
        sources[name] = {**entry, "data": data}
    html, pdf = sources["bachelor.html"], sources["plan2026.pdf"]
    soup = BeautifulSoup(html["data"], "html.parser")
    need(
        "Приемная кампания на 2026/2027 учебный год" in " ".join(soup.stripped_strings),
        "Campaign mismatch",
    )
    title = soup.title.get_text(strip=True)
    institution = title.split("«")[-1].removesuffix("»")
    need(institution == "Тверской государственный университет", "Institution mismatch")
    candidates = []
    for n, row in enumerate(soup.select("tr"), 1):
        cells = [" ".join(cell.stripped_strings) for cell in row.select("td")]
        if (
            len(cells) == 11
            and cells[1].startswith("01.03.02 ")
            and cells[3] == "очная"
            and cells[2].endswith("/Искусственный интеллект и анализ данных")
        ):
            candidates.append((n, row.sourceline, cells))
    ((index, line, cells),) = candidates
    code, name = cells[1].split(" ", 1)
    need(cells[2].startswith(cells[1] + "/"), "Direction and programme mismatch")
    profile = cells[2].split("/", 1)[1]
    html.update(
        media="text/html",
        title=title,
        locator_type="row",
        locator=f"HTML line {line}, tr {index}, td 2, after {code}",
        value=name,
    )
    with pymupdf.open(stream=pdf["data"], filetype="pdf") as doc:
        lines = [s.strip() for s in doc[0].get_text().splitlines()]
        year = lines[lines.index("Год начала подготовки (по учебному плану)") + 1]
        need(
            year == "2026"
            and "2026-2027" in lines
            and lines.count(code) == 1
            and lines.count(profile) == 1
            and "УЧЕБНЫЙ ПЛАН" in lines
            and any(institution in s for s in lines),
            "Plan applicability mismatch",
        )
        i = lines.index(profile) + 1
        alternative = lines[i]
        need(
            alternative != name and alternative.casefold() == name.casefold(),
            "Unexpected alternative",
        )
        boxes = doc[0].search_for(alternative)
        need(len(boxes) == 1, "Ambiguous PDF coordinate")
        rect = [round(x, 2) for x in boxes[0]]
    pdf.update(
        media="application/pdf",
        title="УЧЕБНЫЙ ПЛАН",
        locator_type="page",
        locator=f"PDF page 1, line {i + 1}, bbox pt {rect}",
        value=alternative,
    )
    return institution, code, profile, [html, pdf]


def call(client, sql, *params):
    return client.connection.execute(
        sql, (client.token, client.organization, *params)
    ).fetchone()[0]


def register(client, source):
    instant = datetime.now(UTC)
    sid = call(
        client,
        """SELECT prv.register_source(%s,%s,%s,%s,
               'official_site','official_primary','unknown',NULL)""",
        "tver:" + source["file"],
        source["title"],
    )
    artifact = call(
        client,
        """SELECT prv.ingest_artifact(%s,%s,%s,%s,%s,%s,%s,%s,'stored','tver-v1')""",
        sid,
        source["url"],
        source["url"],
        instant,
        source["media"],
        source["data"],
    )
    edition = call(
        client,
        """SELECT prv.register_document_edition(%s,%s,%s,'source',%s,%s,'source_copy',
        NULL,NULL,'ru',%s,NULL)""",
        artifact,
        sid,
        source["title"],
        source["sha256"],
    )

    def observe(kind, locator, text):
        return call(
            client,
            """SELECT prv.record_observation(%s,%s,%s,%s,%s,%s,%s,
            'tver-2026','import',%s,'ok','known','tver-direction-v1')""",
            artifact,
            edition,
            kind,
            locator,
            text,
            instant,
        )

    obs = observe(source["locator_type"], source["locator"], source["value"])
    source.update(source_id=str(sid), edition_id=str(edition), observation_id=str(obs))
    return observe


def seed(clients, institution, code, sources):
    editor, reviewer, importer = (
        clients[k] for k in ("editor", "reviewer", "importer")
    )
    html, pdf = sources
    org_obs = register(importer, html)("anchor", "HTML title", html["title"])
    register(importer, pdf)

    def decide(obs, key):
        return call(
            reviewer,
            """SELECT gov.create_decision(%s,%s,'accept',%s,
           'Лабораторная привязка к таблице приёма ТвГУ на выбранный день',%s,NULL,NULL,%s)""",
            [key],
            [str(obs)],
            "bind:" + key,
        )

    call(
        editor,
        """SELECT core.create_organization(%s,%s,%s,'university',NULL,NULL,'active',
            %s,%s,false,false,%s,%s,'tver-2026')""",
        institution,
        *SCOPE,
        org_obs,
        decide(org_obs, "title"),
    )
    anchor = html["observation_id"]
    subject = call(
        editor,
        """SELECT prg.create_direction(%s,%s,'bachelor',%s,%s,
         p_valid_from=>%s,p_valid_to=>%s,p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'tver-010302')""",
        code,
        html["value"],
        *SCOPE,
        anchor,
        decide(anchor, "direction"),
    )
    entity = UUID(subject["entity_id"])
    for src in sources:
        obs = src["observation_id"]
        claim = call(
            importer,
            """SELECT prv.record_claim(%s,%s,'direction',%s,'direction.name',%s,NULL,NULL,NULL,NULL,
                 'known',%s,%s,p_valid_from=>%s,p_valid_to=>%s)""",
            entity,
            src["value"],
            obs,
            src["sha256"],
            *SCOPE,
        )
        call(
            importer,
            "SELECT prv.link_evidence(%s,%s,%s,%s,NULL,'supports','primary',NULL,'available')",
            claim,
            obs,
        )
        src["claim_id"] = str(claim)
    return entity, UUID(subject["version_id"])


def denied(code, method, *args, **kwargs):
    try:
        method(*args, **kwargs)
    except psycopg.Error as error:
        need(
            error.diag.message_primary == code, "Unexpected refusal instead of " + code
        )
        return code
    raise RuntimeError("Missing refusal " + code)


def run(clients, institution, code, sources):
    editor, reviewer, reader = (clients[k] for k in ("editor", "reviewer", "reader"))
    subject, base = seed(clients, institution, code, sources)
    task = uuid4()
    history = {}
    timeline = []
    refusals = []
    policy_version = 0
    event = 0

    def fact(day, known=None):
        return reader.connection.execute(
            "SELECT prv.accepted_fact_at_checked(%s,%s,%s,%s,%s,coalesce(%s,clock_timestamp()))",
            (reader.token, PREDICATE, KIND, subject, day, known),
        ).fetchone()[0]

    def order(ranks):
        nonlocal policy_version
        positions = {
            UUID(s["source_id"]): n
            for s, n in zip(sources, ranks, strict=True)
            if n is not None
        }
        args = (
            KIND,
            PREDICATE,
            policy_version,
            DAY,
            END,
            positions,
            "Лабораторный порядок источников для сравнения регистра, без позиции вуза",
            uuid4(),
        )
        policy = reviewer.approve_policy(*args)
        need(policy == reviewer.approve_policy(*args), "Policy replay changed")
        policy_version += 1
        need(policy["version"] == policy_version, "Policy version mismatch")
        return policy["policy_id"]

    def propose_args(key, day=DAY, cmd=None):
        return (
            key,
            KIND,
            subject,
            PREDICATE,
            day,
            base,
            event,
            "Сопоставление регистра в наименовании направления",
            cmd or uuid4(),
        )

    def propose(ranks, expected):
        nonlocal event
        policy = order(ranks)
        args = propose_args(task)
        result = editor.propose(*args)
        need(
            editor.propose(*args) == result
            and result["outcome"] == expected
            and result["contradiction"] is True,
            "Unexpected outcome for " + str(ranks),
        )
        event += 1
        need(
            result["event"] == event and result["policy_id"] == policy,
            "Event or policy mismatch",
        )
        state = reviewer.history(task, operation="decide")
        revision = state["revisions"][-1]
        need(
            revision["base_version"] == str(base) and len(revision["candidates"]) == 2,
            "Dropped alternative",
        )
        for src, priority in zip(sources, ranks, strict=True):
            (item,) = [
                i for i in revision["candidates"] if i["source_id"] == src["source_id"]
            ]
            need(
                all(
                    item[k] == src[k]
                    for k in (
                        "claim_id",
                        "observation_id",
                        "locator",
                        "locator_type",
                        "edition_id",
                    )
                )
                and item["artifact_sha256"] == src["sha256"]
                and item["priority"] == priority
                and item["value_digest"] == digest(src["value"]),
                "Candidate mismatch",
            )
        winner = digest(sources[0]["value"]) if expected == "ready" else None
        need(revision["winning_digest"] == winner, "Unexpected winning value")
        history[event] = state
        timeline.append(
            {
                "event": event,
                "policy_version": policy_version,
                "ranks_html_pdf": list(ranks),
                "outcome": expected,
                "alternatives": 2,
                "winning_digest": winner,
            }
        )
        if expected != "ready":
            refusals.append(
                denied(
                    "unresolved_evidence",
                    reviewer.review,
                    task,
                    event,
                    True,
                    "Проверка удержания",
                    uuid4(),
                )
            )
            need(fact(DAY)["status"] == "unknown", "Premature fact")

    need(fact(DAY)["status"] == "unknown", "Existing fact in disposable cluster")
    refusals.append(
        denied("missing_priority_policy", editor.propose, *propose_args(uuid4()))
    )
    propose((1, None), "unranked")
    propose((1, 1), "indeterminate")
    returned = reviewer.review(
        task, event, False, "Одинаковый приоритет не определяет написание", uuid4()
    )
    event += 1
    need(
        returned["event"] == event and returned["action"] == "returned",
        "Missing return",
    )
    history[event] = editor.history(task, operation="edit")
    propose((2, 1), "not_canonical")
    propose((1, 2), "ready")
    refusals.append(denied("stale_proposal", editor.apply, task, event, uuid4()))
    approval = reviewer.review(
        task,
        event,
        True,
        "Форма из строки приёма совпадает с версией направления",
        uuid4(),
    )
    event += 1
    need(
        approval["event"] == event and approval["action"] == "approved",
        "Missing approval",
    )
    history[event] = editor.history(task, operation="edit")
    order((2, 1))
    refusals.append(denied("stale_evidence", editor.apply, task, event, uuid4()))
    need(fact(DAY)["status"] == "unknown", "Old approval applied")
    propose((1, 2), "ready")
    decision = reviewer.review(
        task, event, True, "Подтверждён регистр текущей версии на один день", uuid4()
    )
    event += 1
    history[event] = editor.history(task, operation="edit")
    cmd = uuid4()
    before = reader.connection.execute("SELECT clock_timestamp()").fetchone()[0]
    editor.connection.row_factory = dict_row
    try:
        try:
            mapping_receipt = editor.apply(task, event, cmd)
        except KeyError as error:
            need(error.args == (0,), "Unexpected mapping error")
            mapping_receipt = None
    finally:
        editor.connection.row_factory = psycopg.rows.tuple_row
    committed = fact(DAY)
    receipt = editor.apply(task, event, cmd)
    need(committed["receipt_id"] == receipt["receipt_id"], "Receipt changed on replay")
    if mapping_receipt is not None:
        need(mapping_receipt == receipt, "Unequal mapping and tuple receipts")
    need(
        receipt == editor.apply(task, event, cmd)
        and receipt["decision_id"] == decision["decision_id"]
        and receipt["receipt_id"]
        and receipt["event"] == event + 1,
        "Receipt mismatch",
    )
    event += 1
    state = editor.history(task, operation="edit")
    need(
        state["events"][-1]["receipt_id"] == receipt["receipt_id"],
        "Receipt missing in history",
    )
    for n, prior in history.items():
        need(
            prior == reviewer.history(task, operation="decide", through_event=n),
            "Changed historical event",
        )
    refusals.append(
        denied(
            "unknown_proposal_event",
            editor.history,
            task,
            operation="edit",
            through_event=event + 1,
        )
    )
    today = fact(DAY)
    need(
        today["status"] == "known"
        and today["value"] == sources[0]["value"]
        and today["canonical_version_id"] == str(base)
        and today["receipt_id"] == receipt["receipt_id"]
        and today["digest"] == digest(sources[0]["value"])
        and fact(DAY, before)["status"] == "unknown"
        and fact(END)["status"] == "unknown"
        and fact(DAY - timedelta(days=1))["status"] == "unknown",
        "Incorrect receipt scope",
    )
    editor.connection.row_factory = dict_row
    try:
        try:
            mapping_result = editor.history(task, operation="edit")
        except KeyError:
            row_factory = False
        else:
            row_factory = mapping_result == state
    finally:
        editor.connection.row_factory = psycopg.rows.tuple_row
    return {
        "subject": str(subject),
        "base_version": str(base),
        "task": str(task),
        "lab_day": str(DAY),
        "next_day": "unknown",
        "previous_day": "unknown",
        "policy_scope": "laboratory_only",
        "timeline": timeline,
        "refusals": refusals,
        "prefixes_verified": len(history),
        "events": [v["action"] for v in state["events"]],
        "decision_id": receipt["decision_id"],
        "receipt_id": receipt["receipt_id"],
        "value": today["value"],
        "mapping_factory_supported": row_factory and mapping_receipt is not None,
        "mapping_history": row_factory,
        "mapping_apply": mapping_receipt is not None,
        "committed_before_retry": True,
        "known_before_apply": "unknown",
        "claim_interval": [str(v) for v in SCOPE],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    need(
        not args.out.exists()
        and not args.out.resolve().is_relative_to(args.corpus.resolve()),
        "Use fresh output outside source",
    )
    package = Path(resolution.__file__).resolve().parent
    need("site-packages" in package.parts, "Install the SDK wheel")
    institution, code, profile, sources = extract(args.corpus)
    owner = uuid4()
    with TemporaryDirectory() as work:
        sandbox = Sandbox(Path(work) / "sandbox", creating=True)
        try:
            sandbox.init_cluster()
            sandbox.prepare_roles()
            schema = sandbox.migrate()
            sandbox.provision([str(owner)])
            with ExitStack() as stack:
                clients = {
                    k: Review(
                        stack.enter_context(sandbox.connect(k, autocommit=True)),
                        sandbox.local["tokens"][k],
                        owner,
                    )
                    for k in ("editor", "reviewer", "importer", "reader")
                }
                result = run(clients, institution, code, sources)
        finally:
            sandbox.stop()
    report = {
        "sdk": version("andromeda-db2"),
        "schema": schema,
        "institution": institution,
        "package_sha256": {
            file: sha256((package / file).read_bytes()).hexdigest()
            for file in ("resolution.py", "sql/0027_resolution.sql")
        },
        "code": code,
        "programme": profile,
        "comparison": "distinct_text_same_casefold",
        "sources": [
            {k: v for k, v in s.items() if k not in ("data", "title", "url")}
            for s in sources
        ],
        "review": result,
    }
    with args.out.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False, allow_nan=False)
        file.write("\n")
    print(
        "TVERSU RESOLUTION",
        schema,
        "mapping_factory_supported",
        result["mapping_factory_supported"],
    )
    need(
        result["mapping_factory_supported"],
        "Review failed with psycopg dict_row. See the saved report.",
    )


if __name__ == "__main__":
    main()
