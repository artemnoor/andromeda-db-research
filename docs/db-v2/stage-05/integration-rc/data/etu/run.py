"""Two local ETU catalogue releases and three typed observation channels on a new SDK Sandbox."""

import argparse
import json
import os
import sys
import tempfile
from contextlib import ExitStack
from datetime import date, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from runpy import run_path
from time import perf_counter
from uuid import NAMESPACE_DNS, UUID, uuid5

from andromeda_db2 import operations_publication as pub
from andromeda_db2.catalog_intake import AcademicBinder, canonical
from andromeda_db2.extensions import Contract, Item, Writer, value_at
from andromeda_db2.portal import Portal
from andromeda_db2.sandbox import Sandbox
from andromeda_db2.sandbox.integrity import snapshot
from readings import DOC_DATE, HERE, SOURCES, check, extract

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extension"))
from registration import approve_first, verify_bindings

RELEASE = run_path(str(Path(__file__).resolve().parents[2] / "release_contract.py"))[
    "RELEASE"
]
OWNER = str(uuid5(NAMESPACE_DNS, "rc.etu.andromeda.test"))
DAY = date.fromisoformat(DOC_DATE[:10])
CONTRACTS = {k: Contract.load(HERE / (k + ".toml")) for k in ("plan", "places", "fees")}
DIRECTION = "etu-direction-2026"


def digest(data):
    return sha256(canonical(data).encode()).hexdigest()


def source(filename, locator):
    return dict(
        SOURCES[filename],
        id="etu-" + Path(filename).stem,
        observed_at=DOC_DATE,
        locator=locator,
    )


def deliveries(program, plans, exams, seats, fees):
    def card(scope, key, title, cohort, doc, admission):
        route = {
            "scope": scope,
            "program": key,
            "name": title,
            "code": program["cipher"],
            "study_form": "очная",
            "duration_months": 48 if scope == "program" else None,
            "delivery_mode": None,
        }
        return {
            "id": f"{key}-{cohort}",
            "organization": "etu",
            "university": "СПбГЭТУ «ЛЭТИ»",
            "program": key,
            "name": title,
            "code": program["cipher"],
            "campus": None,
            "level": "bachelor",
            "direction": program["specialty"],
            "cohort": cohort,
            "coverage": "catalog",
            "source": doc,
            "admission": admission,
            "route": route,
        }

    batch = []
    details = {}
    for year, loc, fields in plans:
        doc = source(
            "primary.json",
            loc
            + f", id={fields['external_plan_id']}, /studyForm, /studyPeriod, /profile",
        )
        row = card("program", "etu-" + program["id"], program["profile"], year, doc, [])
        batch.append(row)
        details[row["id"]] = {"plan": (doc, fields)}
    yield batch, details

    rules = source(
        "rules.pdf", "С. 35, 38, 43–44, строка 01.03.02. Пп. 3.7, 3.13–3.14."
    )
    places = source("seats.pdf", "С. 1, очная форма, 01.03.02, y=177–200.")
    prices = source(
        "tuition.pdf", "Прил. 1–2, с. 3–4, 01.03.02, ФКТИ, y=280–297 и 319–336."
    )
    conditions = [
        {
            "year": 2026,
            "source": rules,
            "exams": exams,
            "statement": (
                "Конкурс по направлению в целом. После СОО приоритеты такие — математика, физика или информатика, русский язык. "
                "По выбору можно представить оба результата. Засчитывается один лучший из достигших своего минимума. "
                "Минимум по предмету не означает проходной балл."
            ),
        },
        {
            "year": 2026,
            "source": places,
            "exams": [],
            "statement": (
                f"На всё направление {seats['budget']} бюджетных мест, из них особая квота {seats['special']}, "
                f"отдельная {seats['separate']}, целевая {seats['target']}. Платных мест {seats['paid']}."
            ),
        },
        {
            "year": 2026,
            "source": prices,
            "exams": [],
            "statement": (
                "По направлению за семестр первого курса 2026/27, очно. Для граждан РФ и приравненных к ним "
                f"{fees['full']} руб. Для иностранных граждан и лиц без гражданства без дополнительного русского "
                f"{fees['no_extra']} руб., с дополнительным русским {fees['extra']} руб. Категории по заголовкам приложений."
            ),
        },
    ]
    row = card(
        "direction", "etu-direction", program["specialty"], 2026, rules, conditions
    )
    yield (
        [row],
        {
            DIRECTION: {
                "places": (places, dict(seats, scope="direction")),
                "fees": (
                    prices,
                    {
                        "scope": "direction",
                        "unit": "rub_per_semester_first_course",
                        "domestic_or_equivalent": fees["full"],
                        "foreign_without_extra_russian": fees["no_extra"],
                        "foreign_with_extra_russian": fees["extra"],
                    },
                ),
            }
        },
    )


def accept_academic(i, e, tokens, bound, initial):
    """Publishable extension dependencies also require predicate-level receipts."""

    def record(card, kind, key, **fields):
        ref = e.execute(
            "SELECT portal.academic_binding(%s,%s,%s,%s)",
            (tokens["editor"], OWNER, kind, "rc:" + key),
        ).fetchone()[0]
        if kind != "organization":
            check(card[kind + "_version_id"] == ref["version_id"], "receipt version")
        for field, value in dict(fields, status="active").items():
            predicate = kind + "." + field
            idem = "etu:" + ref["version_id"] + ":" + predicate
            claim = i.execute(
                """SELECT prv.ensure_primary_claim(%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,%s,'v1',%s)""",
                (
                    tokens["importer"],
                    OWNER,
                    kind,
                    ref["entity_id"],
                    predicate,
                    value if isinstance(value, str) else None,
                    value if type(value) is int else None,
                    card["observation_id"],
                    idem,
                ),
            ).fetchone()[0]
            e.execute(
                """SELECT prv.accept_fact(p_token=>%s,p_organization_id=>%s,
                p_canonical_target_kind=>%s,p_canonical_target_id=>%s,p_canonical_version_id=>%s,
                p_predicate=>%s,p_claim_ids=>ARRAY[%s::uuid],p_scope_kind=>'organization',
                p_scope_id=>%s,p_decision_id=>%s,p_policy_ref=>'etu-v1',p_idempotency_key=>%s)""",
                (
                    tokens["editor"],
                    OWNER,
                    kind,
                    ref["entity_id"],
                    ref["version_id"],
                    predicate,
                    claim,
                    OWNER,
                    card["academic_decision_id"],
                    idem,
                ),
            )

    first = bound[0]
    if initial:
        record(first, "organization", "org:" + OWNER, official_name=first["university"])
        direction = digest([first["level"], first["code"], first["direction"]])
        record(
            first,
            "direction",
            "direction:" + direction,
            name=first["direction"],
            official_code=first["code"],
        )
    record(
        first,
        "program",
        "program:" + first["program"],
        name=first["name"],
        program_kind="main" if initial else "other",
    )
    for row in bound:
        record(
            row,
            "implementation",
            "cohort:" + row["id"],
            study_form=row["route"]["study_form"],
            admission_year=row["cohort"],
        )


def validate_scope(rows, details):
    check(set(details) == {r["id"] for r in rows}, "unexpected binding")
    for row in rows:
        key = row["id"]
        if row["route"]["scope"] == "program":
            check(
                not row["admission"]
                and set(details[key]) == {"plan"}
                and row["route"]["duration_months"] == 48
                and key != DIRECTION,
                "profile scope",
            )
        else:
            check(
                key == DIRECTION
                and row["cohort"] == 2026
                and row["route"]["duration_months"] is None
                and set(details[key]) == {"places", "fees"}
                and len(row["admission"]) == 3,
                "competition scope",
            )
            check(
                {s["source"]["id"] for s in row["admission"]}
                == {"etu-rules", "etu-seats", "etu-tuition"},
                "sources",
            )


def deliver(sandbox, rows, details, previous, digests, definitions):
    validate_scope(rows, details)
    tokens = sandbox.local["tokens"]
    roles = ("importer", "reviewer", "editor")
    with ExitStack() as stack:
        connections = [
            stack.enter_context(sandbox.connect(role, autocommit=True))
            for role in roles
        ]
        i, r, e = connections
        binder = AcademicBinder(OWNER, i, r, e, tokens)
        bound = binder.bind(rows)
        # bind() has now created the organization. Register before issuing either release.
        if not definitions:
            meanings = {
                "plan": "Карточка учебного плана указанного набора и профиля",
                "places": "Сведения о местах направления без распределения между профилями",
                "fees": "Стоимость обучения для категории поступающих по направлению",
            }
            with sandbox.connect("reader", autocommit=True) as reader:
                for name, contract in CONTRACTS.items():
                    definitions[contract.kind] = approve_first(
                        contract,
                        digests[contract.kind],
                        OWNER,
                        (r, tokens["reviewer"]),
                        (reader, tokens["reader"]),
                        "entity_type",
                        meanings[name],
                    )
        accept_academic(i, e, tokens, bound, previous is None)
        importer, reviewer, editor = [
            Portal(c, tokens[k]) for c, k in zip(connections, roles, strict=True)
        ]
        batch = str(uuid5(UUID(OWNER), "delivery:" + digest(bound)))
        command = str(uuid5(UUID(OWNER), "install:" + batch))
        staged = importer.stage(OWNER, batch, bound)
        check(staged["issue"] is None, "stage")
        decision = reviewer.review(
            OWNER,
            batch,
            staged["sha256"],
            "ETU reviewed against two annotations and original coordinates",
        )
        receipt = editor.install(OWNER, batch, previous, command)
        with sandbox.connect() as control:
            typed = control.execute(
                """SELECT c.card_key,p.entity_id,v.entity_id,v.study_form_status,v.study_form,
                v.duration_months,v.delivery_mode FROM portal.card c
                JOIN prg.program_version p ON p.version_id=c.program_version_id
                JOIN prg.implementation_version v ON v.version_id=c.implementation_version_id
                WHERE c.delivery_id=%s ORDER BY c.card_key""",
                (batch,),
            ).fetchall()
        check(
            len({row[1] for row in typed}) == 1
            and len({row[2] for row in typed}) == len(rows),
            "typed identity",
        )
        items = []
        for key, _, intake, status, form, duration, mode in typed:
            check(
                (status, form, duration, mode)
                == ("known", "очная", None if key == DIRECTION else 48, None),
                key,
            )
            for name, (doc, fields) in details[key].items():
                label = key + "-" + name
                payload = dict(fields, intake=str(intake))
                anchor = binder.evidence(
                    {
                        "id": label,
                        "source": doc,
                        "fields": payload,
                        "card": key,
                        "observation_day": DAY.isoformat(),
                    }
                )
                items.append(
                    Item(
                        CONTRACTS[name],
                        label,
                        payload,
                        *anchor,
                        valid_from=DAY,
                        valid_to=date(2026, 12, 27),
                    )
                )
        writer = Writer(OWNER, e, tokens["editor"], i, tokens["importer"])
        receipts = writer.write(items)
        with sandbox.connect() as control:
            total = verify_bindings(
                control,
                ((receipts[x.key], [definitions[x.contract.kind]]) for x in items),
            )
            check(total == len(items) == len(receipts), "ETU binding count")
        return receipt, decision, batch, items, receipts, str(typed[0][1])


def publish(sandbox, items, receipts):
    result = {}
    t = sandbox.local["tokens"]
    with (
        sandbox.connect("editor", autocommit=True) as e,
        sandbox.connect("reviewer", autocommit=True) as r,
        sandbox.connect("reader", autocommit=True) as rd,
    ):
        for contract in CONTRACTS.values():
            selected = [x for x in items if x.contract.kind == contract.kind]
            if not selected:
                continue
            release = pub.publish_release(
                e,
                t["editor"],
                r,
                t["reviewer"],
                OWNER,
                contract.channel,
                contract.kind + "-snapshot",
                valid_on=DAY,
                policy_key=contract.kind,
            )
            rid = release["release_id"]
            check(
                release["validation"]["status"] == "passed",
                contract.kind + " dependency receipts",
            )
            check(
                release["entry_counts"][contract.kind] == len(selected)
                and pub.verify_release(rd, t["reader"], rid)["valid"],
                contract.kind,
            )
            result[contract.kind] = {"release": rid, "count": len(selected)}
            for item in selected:
                ref = receipts[item.key]
                read = value_at(
                    rd,
                    t["reader"],
                    contract.kind,
                    ref["entity_id"],
                    valid_on=DAY,
                    known_at=datetime.fromisoformat(ref["recorded_at"]),
                )
                check(
                    read["version_id"] == ref["version_id"]
                    and all(
                        read["canonical_json"]["fields"][k] == v
                        for k, v in item.fields.items()
                    ),
                    item.key,
                )
    return result


def same_source(actual, expected):
    check(
        datetime.fromisoformat(actual["observed_at"])
        == datetime.fromisoformat(expected["observed_at"]),
        "timestamp",
    )
    for k in ("id", "sha256", "url", "locator"):
        check(actual[k] == expected[k], "source " + k)


def verify(answer, row, rid):
    check(answer["release_id"] == rid and answer["plan"] is None, "unavailable plan")
    same_source(answer["source"], row["source"])
    for k, v in row.items():
        if k not in ("source", "admission"):
            check(answer[k] == v, k)
    for received, expected in zip(answer["admission"], row["admission"], strict=True):
        same_source(received["source"], expected["source"])
        for k in ("year", "statement", "exams"):
            check(received[k] == expected[k], k)


def exercise(sandbox, batches):
    start = perf_counter()
    sandbox.init_cluster()
    sandbox.prepare_roles()
    check(sandbox.migrate() == RELEASE.head, "registration policy")
    sandbox.verify()
    sandbox.provision({OWNER})
    with sandbox.connect() as admin:
        admin.execute("SET ROLE andromeda_db2_owner")
        digests = {c.kind: c.install(admin) for c in CONTRACTS.values()}
    definitions = {}
    public = sandbox.portal()
    auditor = sandbox.portal("auditor")
    result = {
        "postgresql": "16.12",
        "sdk": version("andromeda-db2"),
        "schema": sandbox.schema(),
        "setup_seconds": perf_counter() - start,
        "releases": [],
        "extensions": {},
        "definitions": len(digests),
    }
    previous = None
    history = {}
    programs = set()
    for rows, details in batches:
        start = perf_counter()
        receipt, decision, batch, items, refs, parent = deliver(
            sandbox, rows, details, previous, digests, definitions
        )
        check(not receipt["replayed"] and parent not in programs, "separate parent")
        programs.add(parent)
        release = receipt["release_id"]
        check(previous != release, "new release")
        result["extensions"].update(publish(sandbox, items, refs))
        installed = perf_counter()
        before = snapshot(sandbox)
        retry = perf_counter()
        replay, reviewed, duplicate, _, repeated, _ = deliver(
            sandbox, rows, details, previous, digests, definitions
        )
        replay_time = perf_counter() - retry
        check(
            replay["replayed"]
            and replay["release_id"] == release
            and reviewed == decision
            and duplicate == batch
            and repeated == refs,
            "replay",
        )
        after = snapshot(sandbox)
        check(before["tables"] == after["tables"], "changed tables")
        core = json.loads((HERE.parents[1] / "tables.json").read_bytes())
        typed = {f"ext.{item.kind}_v{item.version}" for item in CONTRACTS.values()}
        check(
            len(core) == len(set(core)) == RELEASE.tables
            and len(typed) == 3
            and set(after["tables"]) == set(core) | typed,
            "unexpected core or extension table set",
        )
        for row in rows:
            key = row["id"]
            answer = public.program(key)
            verify(answer, row, release)
            history[key] = answer
        current = public.catalog(organization="etu")
        check(
            current["release_id"] == release
            and {x["id"] for x in current["items"]} == history.keys(),
            "catalog",
        )
        for key, answer in history.items():
            check(auditor.history(key, answer["release_id"]) == answer, "history")
            check(public.program(key) == dict(answer, release_id=release), "current")
        result["releases"].append(
            {
                "release": release,
                "input_sha256": digest([rows, details]),
                "manifest": receipt["manifest_sha256"],
                "added": len(rows),
                "definition_bindings": len(refs),
                "visible": len(history),
                "answer_sha256": digest({key: public.program(key) for key in history}),
                "history_equal": len(history),
                "unchanged_tables": after["count"],
                "extension_tables": sorted(typed),
                "tables_sha256": after["sha256"],
                "replayed": True,
                "delivery_seconds": installed - start,
                "replay_seconds": replay_time,
            }
        )
        previous = release
    check(
        len(public.catalog(organization="etu", year=2026)["items"]) == 2, "year filter"
    )
    with sandbox.connect("reader", autocommit=True) as reader:
        for record in result["extensions"].values():
            check(
                pub.verify_release(
                    reader, sandbox.local["tokens"]["reader"], record["release"]
                )["valid"],
                "snapshot",
            )
    check(len(definitions) == len(CONTRACTS) == 3, "missing ETU definition")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    check(
        os.environ.get("ANDROMEDA_DB2_PG_BIN")
        and version("andromeda-db2") == RELEASE.sdk,
        "runtime",
    )
    check(
        not args.out.resolve().is_relative_to(args.corpus.resolve()),
        "report inside source directory",
    )
    start = perf_counter()
    program, plans, exams, seats, fees, checks = extract(args.corpus)
    batches = list(deliveries(program, plans, exams, seats, fees))
    profile = batches[0][0][0]
    misplaced = dict(profile, admission=batches[1][0][0]["admission"])
    try:
        validate_scope([misplaced], {profile["id"]: batches[0][1][profile["id"]]})
    except ValueError as exc:
        check("profile scope" in str(exc), "wrong negative control")
        checks["synthetic_rejections"].append("profile_inherits_competition")
    else:
        raise AssertionError("direction facts reached profile")
    parsed = perf_counter()
    with tempfile.TemporaryDirectory(prefix="etu-") as home:
        sandbox = Sandbox(Path(home) / "isolated", creating=True)
        try:
            result = exercise(sandbox, batches)
        finally:
            sandbox.stop()
    result.update(
        control=checks,
        verification_seconds=parsed - start,
        seconds=perf_counter() - start,
        plans=[dict(cohort=y, **p) for y, _, p in plans],
        direction_2026={"exams": exams, "places": seats, "fees": fees},
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        "PASS",
        result["sdk"],
        result["schema"],
        checks["matched_total"],
        "matches",
        len(result["releases"]),
        "catalogue releases",
    )


if __name__ == "__main__":
    main()
