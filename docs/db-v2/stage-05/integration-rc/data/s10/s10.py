"""OB-22 / K12. Offline fixture client for the installed SDK. Never uses an existing server."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date, datetime
from itertools import product
from pathlib import Path
from runpy import run_path
from time import perf_counter
from uuid import UUID, uuid4

import andromeda_db2
import psycopg
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Contract,
    ContractError,
    Item,
    Ref,
    Writer,
    install_order,
    value_at,
)
from andromeda_db2.extensions.registry import Registry

RELEASE = run_path(str(Path(__file__).resolve().parents[2] / "release_contract.py"))[
    "RELEASE"
]
DAY = date(2026, 12, 26)
STAMP = "2026-12-26T00:00:00Z"
PIN = "27477e26541961f467cfa6bb3c5927cf2e3d3425159fd5e4772b9a524944e2e7"
CASES = [{"slots": 0, "paid": False}, {"slots": None, "paid": None}, {"slots": 1, "paid": True}]
INVALID = [{"slots": -1, "paid": True}, {"slots": False, "paid": None}, {"slots": 2, "paid": 0}, {}]
TYPES = ["council", "exchange", "division"]
LABELS = {
    "council": "Совет",
    "exchange": "Пункт обмена",
    "division": "Подразделение",
    "supervises": "Курирует",
}
# Ordered by the pinned U01–U23 fixture. Codes restrict inference, never entitlements.
LIMITS = [
    "no_cutoff",
    "no_admission_or_dual_award",
    "optional_not_required",
    "no_split_or_price_rollover",
    "no_competition_count",
    "no_mean_duration",
    "no_subdivision_or_generalization",
    "no_administrative_parent",
    "no_second_degree",
    "branch_only",
    "alternatives_in_year",
    "no_hierarchy_sum",
    "no_department_or_capacity",
    "consultation_not_appeal",
    "no_permanent_program_key",
    "no_title_split",
    "no_tuition_addition",
    "no_discount_or_admission_benefit",
    "require_exam_parts",
    "no_institution_calendar",
    "variant_only",
    "edition_only",
    "require_language_audience_and_rules",
]
SHAPES = {
    "exam": "subject format",
    "development": "code partner role",
    "choice": "options",
    "scope": "scope site status",
    "languages": "code languages",
    "range": "min max unit",
    "network": "partner role period",
    "research": "partner role",
    "credential": "award",
    "branch": "site code year",
    "subject_choice": "code options year",
    "hierarchy": "parent child site parent_slots child_slots",
    "customer_scope": "scope period",
    "event": "events year",
    "schedule": "group term basis",
    "profile": "code count label",
    "service": "service unit",
    "benefit": "kind basis",
    "performance": "subject format parts",
    "practice": "group term basis site",
    "conditional_exam": "code position ru en fr",
}


def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def field(t="text", **rules):
    return dict(type=t, **rules)


def typed(name):
    if name in ["min", "max", "year", "count", "position", "parent_slots", "child_slots"]:
        return field("integer", min=0)
    if name in ["options", "languages", "events", "parts", "ru", "en", "fr"]:
        return field("texts")
    return field()


def declarations():
    state = field("enum", values=["known", "unknown"])
    shapes = {
        "council": {"label": field(), "parent": field("reference", target="ext_sx_division")},
        "division": {"label": field(), "category": field("enum", values=["faculty", "institute"])},
        "exchange": {
            "slots": field("integer", min=0, required=False),
            "paid": field("boolean", required=False),
            "slots_state": state,
            "paid_state": state,
        },
        "supervises": {
            "supervisor": field("reference", target="ext_sx_council"),
            "point": field("reference", target="ext_sx_exchange"),
        },
    }
    for name, keys in SHAPES.items():
        shapes[name] = dict(
            local_key=field(),
            name=field(),
            source=field(),
            locator=field(),
            observation=field(),
            boundary=field(),
            restriction=field("enum", values=LIMITS),
            snapshot_sha256=field(required=False),
            anchor=field(required=False),
            text_offset=field("integer", min=0, required=False),
            **{"v_" + k: typed(k) for k in keys.split()},
        )
    return {
        k: Contract({"kind": "ext_sx_" + k, "version": 1, "channel": "sx_archive", "fields": f})
        for k, f in shapes.items()
    }


def flatten(row):
    d = row.copy()
    d["local_key"] = d.pop("key")
    d["restriction"] = LIMITS[int(d["local_key"][1:]) - 1]
    kind = d.pop("kind")
    v = d.pop("value").copy()
    if kind == "hierarchy":
        v["parent_slots"], v["child_slots"] = v.pop("values")
    if kind == "conditional_exam":
        v.update(v.pop("by_language"))
    assert set(v) == set(SHAPES[kind].split())
    return dict(d, **{"v_" + k: x for k, x in v.items()})


def restore(kind, fields):
    d = fields.copy()
    k = d.pop("local_key")
    assert d.pop("restriction") == LIMITS[int(k[1:]) - 1]
    v = {key: d.pop("v_" + key) for key in SHAPES[kind].split()}
    if kind == "hierarchy":
        v["values"] = [v.pop("parent_slots"), v.pop("child_slots")]
    if kind == "conditional_exam":
        v["by_language"] = {lang: v.pop(lang) for lang in ("ru", "en", "fr")}
    return dict(d, key=k, kind=kind, value=v)


def point(raw):
    # Missing properties remain missing so the SDK rejects {}. Explicit null means unknown.
    d = {}
    for key, value in raw.items():
        d[key + "_state"] = "unknown" if value is None else "known"
        if value is not None:
            d[key] = value
    return d


def unpack(d):
    raw = {k: d.get(k) for k in ("slots", "paid")}
    assert encode(point(raw)) == encode(d)
    return raw


def sources(i, r, oid, it, rt, raw):
    def one(sql, *args):
        return i.execute(sql, args).fetchone()[0]

    src = one(
        "select prv.register_source(%s,%s,%s,%s,'document_repository','unknown','unknown',NULL)",
        it,
        oid,
        "s10-" + str(oid),
        "Local fixture only",
    )
    uri = "urn:andromeda:fixture:s10"
    artifact = one(
        "select prv.ingest_artifact(%s,%s,%s,%s,%s,%s,'application/json',%s,'stored','s10')",
        it,
        oid,
        src,
        uri,
        uri,
        STAMP,
        raw,
    )
    edition = one(
        "select prv.register_document_edition(%s,%s,%s,'source',%s,'Fixture','s10','v1',NULL,NULL,%s,NULL)",
        it,
        oid,
        artifact,
        src,
        hashlib.sha256(raw).hexdigest(),
    )
    result = {}
    for group, rows in json.loads(raw).items():
        for j, row in enumerate(rows):
            key = row["key"]
            ptr = f"/{group}/{j}"
            obs = one(
                """select prv.record_observation(%s,%s,%s,%s,'json_pointer',%s,%s,%s,
                       'import',%s,'ok','known','s10-v1')""",
                it,
                oid,
                artifact,
                edition,
                ptr,
                encode(row).decode(),
                key,
                STAMP,
            )
            dec = r.execute(
                """select gov.create_decision(%s,%s,'accept',ARRAY['s10']::text[],
                            %s,'{}'::text[],NULL,NULL,%s)""",
                (rt, oid, "Automated fixture only " + ptr, "s10-" + key),
            ).fetchone()[0]
            assert key not in result
            result[key] = (obs, dec, ptr, row)
    return result


def audit(db, bindings, receipts, raw):
    with db.admin() as admin:
        rows = admin.execute("""
            select v.version_id::text,v.entity_id::text,v.observation_id,v.decision_id,
                   o.dataset_name,f.locator_value,o.raw_value,a.payload
            from ext.revision v join prv.observation o on v.observation_id=o.id
            join prv.document_fragment f on o.fragment_id=f.id and f.artifact_id=o.artifact_id
            join prv.source_artifact a on a.id=o.artifact_id where f.locator_type='json_pointer'
        """).fetchall()
        assert admin.execute("select count(*) from ext.revision").fetchone()[0] == len(rows)
        facts = admin.execute("""
            select v.version_id::text,c.predicate,c.id::text,a.id::text,p.field_key
              from ext.revision v
              join prv.claim c on c.observation_id=v.observation_id and c.subject_id=v.entity_id
                   and c.subject_kind=v.kind and c.organization_id=v.organization_id
              join prv.predicate p on p.code=c.predicate
              join prv.accepted_fact_claim f on f.claim_id=c.id
              join prv.accepted_fact a on a.id=f.accepted_fact_id and a.predicate=c.predicate
                   and a.canonical_version_id=v.version_id and a.decision_id=v.decision_id
                   and a.status='accepted'
        """).fetchall()
    expected = [
        (row["version_id"], code, claim, row["receipts"][code])
        for row in receipts.values()
        for code, claim in row["claims"].items()
    ]
    assert sorted(expected) == sorted(fact[:4] for fact in facts)
    assert len(rows) == len(bindings) == len({x[2] for x in rows}) == len({x[1] for x in rows})
    for version, entity, obs, dec, key, ptr, content, payload in rows:
        assert (version, entity) == (receipts[key]["version_id"], receipts[key]["entity_id"])
        assert (obs, dec, ptr) == bindings[key][:3]
        assert payload == raw and encode(json.loads(content)) == encode(bindings[key][3])

    return {
        key: {f[4] for f in facts if f[0] == row["version_id"]} for key, row in receipts.items()
    }


def exercise(db, raw):
    from remediation_helpers import make_org

    contracts = declarations()
    org = make_org(db, "sx")
    oid = org["org_id"]
    other = make_org(db, "outside")
    foreign = db.issue_token_for(
        "reader", other["roles"]["reader"]["actor_id"], ["reader"], other["org_id"]
    )
    with db.admin() as admin:
        admin.execute("SET ROLE andromeda_db2_owner")
        for contract in install_order(list(contracts.values())):
            assert contract.install(admin) == contract.install(admin)
    et, it, rt, read = (
        db.issue_token_for(role, org["roles"][role]["actor_id"], [role], oid)
        for role in ("editor", "importer", "reviewer", "reader")
    )
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("importer", autocommit=True) as i,
        db.connect("reader", autocommit=True) as rd,
    ):
        reg = Registry(r, rt, UUID(str(oid)))
        dictionary = Registry(rd, read, UUID(str(oid)))
        for kind, c in contracts.items():
            shape = "relation_type" if kind == "supervises" else "entity_type"
            label = LABELS.get(kind, "Historical fixture " + kind)
            command = (c.kind, 1, 0, shape, label, "approved", {}, "Fixture test only", uuid4())
            decision = reg.review(*command)
            assert decision == reg.review(*command) and decision["status"] == "approved"
            (event,) = dictionary.history(c.kind)
            assert event["definition"] == label and event["extension_kind"] == shape
        bindings = sources(i, r, oid, it, rt, raw)
        writer = Writer(oid, e, et, i, it)

        def item(key, fields):
            obs, dec, _, row = bindings[key]
            return Item(
                contracts[row["kind"]], key, fields, obs, dec, valid_from=DAY, valid_to_open=True
            )

        data = json.loads(raw)
        items = [item(row["key"], flatten(row)) for row in data["observations"]]
        for row in data["nodes"]:
            value = row["value"]
            if row["kind"] == "exchange":
                value = point(value)
            if row["kind"] == "council":
                value = dict(value, parent=Ref(value["parent"]))
            items.append(item(row["key"], value))
        for bad, reason in zip(INVALID, ("integer", "integer", "boolean", "nonempty"), strict=True):
            try:
                writer.write([item("point0", point(bad))])
            except ContractError as error:
                assert reason in str(error)
                continue
            raise AssertionError(bad)
        receipts = writer.write(items)
        assert writer.write(reversed(items)) == receipts
        ids = {k: v["entity_id"] for k, v in receipts.items()}
        (edge,) = data["edges"]
        candidates = {"council": "council", "exchange": "point0", "division": "faculty"}
        outcomes = []
        for a, b in sorted(
            product(TYPES, repeat=2), key=lambda pair: pair == ("council", "exchange")
        ):
            left, right = candidates[a], candidates[b]
            local = item(edge["key"], {"supervisor": Ref(left), "point": Ref(right)})
            link = item(edge["key"], {"supervisor": ids[left], "point": ids[right]})
            if (left, right) == (edge["supervisor"], edge["point"]):
                result = writer.write([link])
                assert result == writer.write([link])
                assert writer.write([*items, local]) == {**receipts, **result}
                receipts.update(result)
                outcomes.append([a, b, "accepted"])
                continue
            try:
                writer.write([*items, local])
            except ContractError as error:
                assert "reference" in str(error)
            else:
                raise AssertionError((a, b))
            try:
                writer.write([link])
            except psycopg.Error as error:
                assert (error.sqlstate, error.diag.message_primary, error.diag.message_detail) in (
                    ("42501", "permission_denied", "missing_organization_scope"),
                    ("23514", "invalid_reference_target", None),
                )
                outcomes.append([a, b, error.sqlstate])
                continue
            raise AssertionError((a, b))
        proved = audit(db, bindings, receipts, raw)

        policy = contracts["supervises"]
        result = pub.publish_release(
            e,
            et,
            r,
            rt,
            oid,
            policy.channel,
            "offline-s10",
            valid_on=DAY,
            policy_key=policy.kind,
            policy_version="1",
        )
        assert result["validation"]["status"] == "passed"
        assert result["validation"]["manifest_digest"] == result["activation"]["manifest_digest"]
        rid = result["release_id"]
        frozen = pub.read_release(rd, read, rid)
        active = pub.read_active_release(rd, read, oid, policy.channel)
        assert active["id"] == rid and active["entries"] == frozen["entries"]
        assert pub.verify_release(rd, read, rid)["valid"]
        try:
            pub.read_release(rd, foreign, rid)
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("foreign reader")
        entries = {
            x["row_version_ref"]: x
            for x in active["entries"]
            if x["component_kind"].startswith("ext_")
        }
        assert set(entries) == {row["version_id"] for row in receipts.values()}

        def get(key):
            row = receipts[key]
            contract = contracts[bindings[key][3]["kind"]]
            args = {"valid_on": DAY, "known_at": datetime.fromisoformat(row["recorded_at"])}

            def query():
                return value_at(rd, read, contract.kind, row["entity_id"], **args)

            answer = query()
            assert answer == query() and answer["version_id"] == row["version_id"]
            fields = {k: v for k, v in answer["canonical_json"]["fields"].items() if v is not None}
            entry = entries[row["version_id"]]
            assert (
                entry["component_kind"] == contract.kind and entry["entity_id"] == row["entity_id"]
            )
            assert encode(entry["canonical"]["fields"]) == encode(
                answer["canonical_json"]["fields"]
            )
            assert proved[key] == fields.keys()
            return fields

        observed = [restore(row["kind"], get(row["key"])) for row in data["observations"]]
        reverse = {v: k for k, v in ids.items()}
        nodes = []
        for row in data["nodes"]:
            fields = get(row["key"])
            value = unpack(fields) if row["kind"] == "exchange" else fields
            if row["kind"] == "council":
                value["parent"] = reverse[value["parent"]]
            nodes.append({"key": row["key"], "kind": row["kind"], "value": value})
        points = {row["key"]: row["value"] for row in nodes if row["kind"] == "exchange"}
        filters = {
            "zero": [k for k, v in points.items() if type(v["slots"]) is int and v["slots"] == 0],
            "free": [k for k, v in points.items() if v["paid"] is False],
            "unknown_slots": [k for k, v in points.items() if v["slots"] is None],
            "unknown_paid": [k for k, v in points.items() if v["paid"] is None],
        }
        assert filters == {
            "zero": ["point0"],
            "free": ["point0"],
            "unknown_slots": ["point1"],
            "unknown_paid": ["point1"],
        }
        ends = {k: reverse[v] for k, v in get(edge["key"]).items()}
        export = encode(
            {
                "observations": observed,
                "nodes": nodes,
                "edges": [dict(key=edge["key"], kind="supervises", **ends)],
            }
        )
        assert export == raw
        return (
            export,
            {row["entity_id"] for row in receipts.values()},
            len(contracts),
            sorted(outcomes),
            filters,
            sum(map(len, proved.values())),
        )


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions for the test")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--tmp", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.tmp = args.tmp.resolve()
    args.out = args.out.resolve()
    if args.out.exists() or any(
        (part / ".git").exists()
        for where in (args.tmp, args.out.parent)
        for part in (where, *where.parents)
    ):
        parser.error("Choose a new report and private working space outside Git")
    if not os.environ.get("ANDROMEDA_DB2_PG_BIN"):
        raise ValueError("set ANDROMEDA_DB2_PG_BIN explicitly")
    sys.path.insert(0, str(args.product.resolve() / "backend/db_v2/tests"))
    from conftest import db as fixture
    from conftest import template_cluster
    from helpers import DisposableCluster

    assert andromeda_db2.__version__ == RELEASE.sdk
    assert "site-packages" in Path(andromeda_db2.__file__).parts
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    fixture_bytes = args.fixture.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(fixture_bytes).hexdigest() == PIN
    obs = json.loads(fixture_bytes)["observations"]
    assert [r["key"] for r in obs] == [f"U{n:02}" for n in range(1, 24)]
    nodes = [
        {"key": "faculty", "kind": "division", "value": {"label": "М", "category": "faculty"}},
        {"key": "institute", "kind": "division", "value": {"label": "М", "category": "institute"}},
        {"key": "council", "kind": "council", "value": {"label": "Совет", "parent": "faculty"}},
        {"key": "council2", "kind": "council", "value": {"label": "Совет", "parent": "institute"}},
    ]
    nodes.extend({"key": f"point{n}", "kind": "exchange", "value": v} for n, v in enumerate(CASES))
    edges = [{"key": "link", "kind": "supervises", "supervisor": "council", "point": "point0"}]
    raw = encode({"observations": obs, "nodes": nodes, "edges": edges})
    args.tmp.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    with tempfile.TemporaryDirectory(dir=args.tmp.resolve(), prefix="s10-") as home:
        cluster = DisposableCluster(Path(home))
        try:
            cluster.start()
            with psycopg.connect(cluster.admin_dsn()) as connection:
                host, port, dbroot = connection.execute(
                    "select inet_server_addr()::text,inet_server_port(),textsend(current_setting('data_directory'))"
                ).fetchone()
                try:
                    dbroot = dbroot.decode("utf-8")
                except UnicodeDecodeError:
                    if os.name != "nt":
                        raise
                    dbroot = dbroot.decode("mbcs")
                if (
                    host != "127.0.0.1/32"
                    or port != cluster.port
                    or Path(dbroot).resolve() != cluster.data.resolve()
                ):
                    raise RuntimeError("unexpected PostgreSQL target")
            assert cluster.server_version_num == "160012"
            template = template_cluster.__wrapped__(cluster)

            def run(payload):
                clone = fixture.__wrapped__(template)
                try:
                    return exercise(next(clone), payload)
                finally:
                    clone.close()

            export, old, size, outcomes, filters, proved = run(raw)
            file = Path(home) / "export.json"
            file.write_bytes(export)
            again, new, size2, outcomes2, filters2, proved2 = run(file.read_bytes())
            assert proved2 == proved and outcomes2 == outcomes and filters2 == filters
            assert export == again == raw and not old.intersection(new) and size == size2
        finally:
            cluster.stop()

    result = {
        "status": "PASS",
        "sdk": andromeda_db2.__version__,
        "postgres": 160012,
        "databases": 2,
        "fixture_sha256": PIN,
        "export_sha256": hashlib.sha256(export).hexdigest(),
        "contracts_per_database": size,
        "verified_fields_per_database": proved,
        "rows_per_database": len(old),
        "public_release": "verified",
        "foreign_reader": "denied",
        "S10a": {
            "cases": CASES,
            "rejected": INVALID,
            "endpoints": outcomes,
            "filters": filters,
            "accepted": edges,
            "rejected_edges": 8,
        },
        "S10b": {
            "scope": "historical fixture only",
            "evidence": "artifact/fragment/observation/revision",
            "rows": [
                {"key": r["key"], "kind": r["kind"], "restriction": code, "snapshot": "anchor" in r}
                for r, code in zip(obs, LIMITS, strict=True)
            ],
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(json.dumps(result, indent=2, ensure_ascii=False).encode() + b"\n")
    print("PASS", round(perf_counter() - start, 3), "seconds")


if __name__ == "__main__":
    main()
