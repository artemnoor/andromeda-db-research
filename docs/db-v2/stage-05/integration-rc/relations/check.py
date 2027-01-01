"""S18 and the automated portion of S19. No application DSN accepted."""

import hashlib
import json
import sys
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from andromeda_db2 import __version__
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import Contract, Item, Ref, Writer, install_order
from andromeda_db2.sandbox import Sandbox, need

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data/extension"))
from registration import approve_first, verify_bindings

RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]


def contract(kind, **fields):
    return Contract(
        {"kind": "ext_" + kind, "version": 1, "channel": kind, "fields": fields}
    )


def link(kind, many=False):
    return {"type": "references" if many else "reference", "target": "ext_" + kind}


campus = contract("institution", title={"type": "text"})
council = contract("council", title={"type": "text"}, university=link("institution"))
event = contract("occasion", title={"type": "text"})
visit = contract("attendance", occasion=link("occasion"), participant=link("council"))
pair = contract("cooperation", origin=link("council"), partner=link("council"))
graph = contract(
    "network",
    visits=link("attendance", True),
    pairs={**link("cooperation", True), "required": False},
)

SOURCE = {
    "url": "https://mgsu.ru/student/studencheskiy-sovet/",
    "retrieved": "2026-12-26",
    "sha256": "fd71555c66f524ad55577c1003da69577329964b8417bec2f73805df9382f6c5",
    "locator": "Breakpoint, открытие четвёртого форума",
}


def paths(reader, release):
    edges, titles, universities = [], {}, []
    for row in release["entries"]:
        uid, kind = row["entity_id"], row["component_kind"]
        fields = row["canonical"]["fields"]
        if "title" in fields:
            titles[uid] = fields["title"]
        if kind == campus.kind:
            universities.append(uid)
        elif kind == visit.kind:
            edges.append([fields["occasion"], fields["participant"]])
        elif kind == council.kind:
            edges.append([uid, fields["university"]])
        elif kind == pair.kind:
            edges.append([fields["origin"], fields["partner"]])
    # Traverse only the manifest authorized by read_active_release. Reject cycles
    # per path, then choose one minimum length result for each destination.
    (start,) = [
        r["entity_id"] for r in release["entries"] if r["component_kind"] == event.kind
    ]
    rows = reader.execute(
        """
        WITH RECURSIVE edge AS (
            SELECT v->>0 AS src, v->>1 AS dst FROM jsonb_array_elements(%s::jsonb) v
        ), walk(node, route) AS (
            SELECT %s::text, ARRAY[%s::text]
            UNION ALL
            SELECT e.dst, w.route || e.dst FROM walk w JOIN edge e ON w.node=e.src
            WHERE NOT e.dst=ANY(w.route)
        )
        SELECT DISTINCT ON (node) route, count(*) OVER (PARTITION BY node)
        FROM walk WHERE node=ANY(%s::text[]) ORDER BY node, cardinality(route), route
    """,
        (json.dumps(edges), start, start, universities),
    ).fetchall()
    return sorted([[titles[i] for i in route] for route, _ in rows]), sum(
        n for _, n in rows
    )


def workspace(box, owner, real, editor, importer, reviewer, reader, *, versions=None):
    tokens = box.local["tokens"]
    et, it, rt, rd = (tokens[k] for k in ("editor", "importer", "reviewer", "reader"))
    writer = Writer(owner, editor, et, importer, it)
    bindings = {}
    definitions = {}
    if versions is None:
        versions = set()
    with box.connect() as control:
        digests = dict(
            control.execute(
                "SELECT kind, schema_digest FROM ext.contract WHERE schema_version=1"
            ).fetchall()
        )
    source = importer.execute(
        """SELECT prv.register_source(%s,%s,%s,'Council extracts',
        'document_repository','unknown','unknown',NULL)""",
        (it, owner, "network:" + owner),
    ).fetchone()[0]

    def change(label, rows):
        payload = json.dumps(
            {"rows": rows, "source": SOURCE if real else "fixture"},
            default=lambda ref: ref.key,
            ensure_ascii=False,
        ).encode()
        digest = hashlib.sha256(payload).hexdigest()
        artifact = importer.execute(
            """SELECT prv.ingest_artifact(%s,%s,%s,%s,NULL,
            '2026-12-26T00:00:00Z','application/json',%s,'stored','network-v1')""",
            (it, owner, source, SOURCE["url"] if real else None, payload),
        ).fetchone()[0]
        edition = importer.execute(
            """SELECT prv.register_document_edition(%s,%s,%s,
            'source',%s,%s,'data_export',%s,NULL,'ru',%s,NULL)""",
            (it, owner, artifact, source, label, label, digest),
        ).fetchone()[0]
        obs = importer.execute(
            """SELECT prv.record_observation(%s,%s,%s,%s,'file',
            'network.json',%s,'network','import','2026-12-26T00:00:00Z','ok','known','network-v1')""",
            (it, owner, artifact, edition, payload.decode()),
        ).fetchone()[0]
        decision = pub.create_decision(
            reviewer,
            rt,
            owner,
            "accept",
            label,
            rows.keys(),
            evidence_refs=[str(obs), digest],
            idempotency_key=label,
        )
        if not bindings:
            editor.execute(
                """SELECT core.create_organization(%s,%s,%s,'university',NULL,
                    %s,'active',NULL,NULL,false,false,%s,%s,%s)""",
                (
                    et,
                    owner,
                    rows["a"]["title"],
                    "https://mgsu.ru" if real else "https://a.example",
                    obs,
                    decision,
                    "owner",
                ),
            )
            for contract_type, shape, meaning in (
                (
                    campus,
                    "entity_type",
                    "Университет, в котором действует студенческий совет",
                ),
                (event, "entity_type", "Событие, для которого указаны участники"),
                (council, "entity_type", "Студенческий совет указанного университета"),
                (visit, "relation_type", "Участие студенческого совета в событии"),
                (pair, "relation_type", "Направленная связь двух студенческих советов"),
                (
                    graph,
                    "entity_type",
                    "Подборка связей участия и сотрудничества советов",
                ),
            ):
                kind = contract_type.kind
                definitions[kind] = approve_first(
                    contract_type,
                    digests[kind],
                    owner,
                    (reviewer, rt),
                    (reader, rd),
                    shape,
                    meaning,
                )
        items = [
            Item(
                kinds[key],
                key,
                fields,
                obs,
                decision,
                valid_from_open=True,
                valid_to_open=True,
            )
            for key, fields in rows.items()
        ]
        prior = {key: bindings.get(key) for key in rows}
        changes = writer.revise(items, previous=prior, edition=label)
        need(
            changes == writer.revise(items, previous=prior, edition=label),
            "retry changed receipts",
        )
        with box.connect() as control:
            total = verify_bindings(
                control,
                ((changes[x.key], [definitions[x.contract.kind]]) for x in items),
            )
        need(total == len(items) == len(changes), "missing registration evidence")
        versions.update(row["version_id"] for row in changes.values())
        bindings.update(changes)

    def uid(key):
        return bindings[key]["entity_id"]

    def current():
        return pub.read_active_release(reader, rd, owner, graph.channel)

    def publish(label, previous=None):
        result = pub.publish_release(
            editor,
            et,
            reviewer,
            rt,
            owner,
            graph.channel,
            label,
            valid_on=date(2026, 12, 26),
            policy_key=graph.kind,
            policy_version="1",
            supersedes_release_id=previous,
        )
        release = current()
        need(
            release["id"] == result["release_id"]
            and pub.verify_release(reader, rd, release["id"])["valid"],
            "invalid publication",
        )
        return release

    kinds = {
        "a": campus,
        "b": campus,
        "ca": council,
        "cb": council,
        "day": event,
        "other": event,
        "va": visit,
        "vb": visit,
        "ab": pair,
        "ba": pair,
        "root": graph,
    }
    return change, uid, publish, current, bindings


def scenario(box, owner, real, editor, importer, reviewer, reader):
    versions = set()
    change, uid, publish, current, bindings = workspace(
        box, owner, real, editor, importer, reviewer, reader, versions=versions
    )
    tokens = box.local["tokens"]
    rd = tokens["reader"]
    if real:
        change(
            "extract",
            {
                "a": {"title": "НИУ МГСУ"},
                "ca": {"title": "Студенческий совет", "university": Ref("a")},
                "day": {"title": "Открытие Breakpoint IV"},
                "va": {"occasion": Ref("day"), "participant": Ref("ca")},
                "root": {"visits": [Ref("va")]},
            },
        )
        observed, count = paths(reader, publish("extract"))
        need(
            observed == [["Открытие Breakpoint IV", "Студенческий совет", "НИУ МГСУ"]]
            and count == 1,
            "wrong real path",
        )
        need(len(versions) == 5, "unexpected public extract version count")
        return {
            "source": SOURCE,
            "paths": observed,
            "definition_bindings": len(versions),
        }

    change(
        "create",
        {
            "a": {"title": "A"},
            "b": {"title": "B"},
            "ca": {"title": "CA", "university": Ref("a")},
            "cb": {"title": "CB", "university": Ref("b")},
            "day": {"title": "E"},
            "other": {"title": "wrong"},
        },
    )
    change(
        "attach",
        {
            "va": {"occasion": uid("day"), "participant": uid("ca")},
            "vb": {"occasion": uid("other"), "participant": uid("cb")},
            "root": {"visits": [Ref("va"), Ref("vb")]},
        },
    )
    before = bindings["vb"]
    change("correct", {"vb": {"occasion": uid("day"), "participant": uid("cb")}})
    need(
        before["entity_id"] == uid("vb")
        and before["version_id"] != bindings["vb"]["version_id"],
        "lost revision",
    )
    initial = publish("corrected")
    (vb,) = [r for r in initial["entries"] if r["entity_id"] == uid("vb")]
    need(
        vb["row_version_ref"] == bindings["vb"]["version_id"]
        and vb["canonical"]["fields"]["occasion"] == uid("day"),
        "uncorrected link published",
    )
    expected = [["E", "CA", "A"], ["E", "CB", "B"]]
    need(
        paths(reader, initial) == (expected, 2)
        and uid("other") not in json.dumps(initial),
        "incorrect initial release",
    )
    change(
        "cycle",
        {
            "ab": {"origin": uid("ca"), "partner": uid("cb")},
            "ba": {"origin": uid("cb"), "partner": uid("ca")},
            "root": {"visits": [uid("va"), uid("vb")], "pairs": [Ref("ab"), Ref("ba")]},
        },
    )
    cyclic = publish("cyclic", initial["id"])
    routes, candidates = paths(reader, cyclic)
    need(routes == expected and candidates == 4, "cycle changed shortest paths")
    change("hide", {"root": {"visits": [uid("va")]}})
    need(current()["id"] == cyclic["id"], "draft leaked")
    hidden = publish("hidden", cyclic["id"])
    final, n = paths(reader, hidden)
    need(
        n == 1
        and final == expected[:1]
        and all(
            uid(k) not in json.dumps(hidden) for k in ("b", "cb", "vb", "ab", "ba")
        ),
        "hidden material still visible",
    )
    need(
        pub.read_release(reader, rd, cyclic["id"])["entries"] == cyclic["entries"],
        "historical manifest changed",
    )
    try:
        pub.read_active_release(reader, tokens["public"], owner, graph.channel)
    except psycopg.errors.InsufficientPrivilege:
        pass
    else:
        raise RuntimeError("portal-only session reached network")
    need(len(versions) == 14, "unexpected synthetic version count")
    return {
        "definition_bindings": len(versions),
        "S18": "PASS",
        "initial": expected,
        "cycle": routes,
        "cycle_candidates": candidates,
        "hidden": final,
        "portal_only": "denied",
        "historical": "unchanged",
        "S19": "PARTIAL",
        "automated": "PASS",
        "correction_published": True,
        "write_retry": "identical",
        "human_trial": "BLOCKED",
        "participants": 0,
    }


@contextmanager
def temporary_cluster():
    tmp = TemporaryDirectory()
    try:
        yield tmp.name
    finally:
        # Windows can retain a log handle briefly after pg_ctl returns.
        for attempt in range(20):
            try:
                tmp.cleanup()
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(0.25)


@contextmanager
def laboratory():
    with temporary_cluster() as tmp:
        box = Sandbox(Path(tmp) / "lab", creating=True)
        try:
            box.init_cluster()
            box.prepare_roles()
            head = box.migrate()
            need(head == RELEASE.head, "registration policy")
            owners = [str(uuid4()), str(uuid4())]
            box.provision(owners)
            with box.connect() as admin:
                admin.execute("SET ROLE andromeda_db2_owner")
                digests = {
                    spec.kind: spec.install(admin)
                    for spec in install_order(
                        [campus, council, event, visit, pair, graph]
                    )
                }
                need(len(digests) == 6, "incomplete network schema")
            with (
                box.connect("editor", autocommit=True) as e,
                box.connect("importer", autocommit=True) as i,
                box.connect("reviewer", autocommit=True) as r,
                box.connect("reader", autocommit=True) as reader,
            ):
                yield box, owners, head, e, i, r, reader
        finally:
            box.stop()


def main():
    with laboratory() as (box, owners, head, e, i, r, reader):
        result = {
            "postgres": "16.12",
            "sdk": __version__,
            "migration": head,
            "synthetic": scenario(box, owners[0], False, e, i, r, reader),
            "public_extract": scenario(box, owners[1], True, e, i, r, reader),
        }
        with box.connect() as control:
            counts = control.execute(
                """SELECT organization_id::text, count(DISTINCT kind), count(*)
                   FROM ext.extension_definition WHERE status='approved' GROUP BY organization_id"""
            ).fetchall()
        need(
            sorted(counts) == sorted((str(owner), 6, 6) for owner in owners),
            "Missing or duplicated registration",
        )
        result["owner_definitions"] = sum(row[1] for row in counts)

    print(json.dumps(result, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
