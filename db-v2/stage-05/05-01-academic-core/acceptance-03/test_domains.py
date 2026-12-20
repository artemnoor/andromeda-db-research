"""An external consumer. Only this test fixture knows the source and grants."""

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import psycopg
import pytest
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Contract,
    ContractError,
    Item,
    Ref,
    Writer,
    describe,
    install_order,
    prepare,
    value_at,
)
from auth_helpers import seed_provenance, setup_org_roles
from remediation_helpers import make_org
from test_m1_foundation import insert_grant

HERE = Path(__file__).resolve().parent
LAB = HERE / "domains"
COLLECTION, SPECIMEN, SHOW, NEXT = [
    Contract.load(LAB / f"{name}.toml")
    for name in ("collection", "specimen", "exhibition", "exhibition_v2")
]
DAY = date(2026, 12, 14)
START = datetime(2026, 12, 1, 10, tzinfo=timezone(timedelta(hours=3)))


def install(db, *contracts):
    with db.admin() as c:
        c.execute("SET LOCAL ROLE andromeda_db2_owner")
        for contract in install_order(contracts):
            digest = contract.install(c)
            assert c.execute(contract.sql()).fetchone()[0] == digest


def seed_items(db, org, roles, records, name):
    """The actual synthetic input is stored as one observed document per batch."""
    payload = json.dumps(
        {key: fields for key, (_, fields, _) in records.items()},
        ensure_ascii=False,
        default=lambda x: {"local_key": x.key} if isinstance(x, Ref) else str(x),
    ).encode()
    origin = seed_provenance(db, org, roles, label=name, payload=payload)
    return {
        key: Item(
            contract,
            key,
            fields,
            origin["observation_id"],
            origin["decision_id"],
            valid_from_open=True,
            valid_to_open=True,
            partners=partners,
        )
        for key, (contract, fields, partners) in records.items()
    }


def objects(org, partner):
    # The input starts with the leaves. The custodian points at a real
    # authority in the pinned academic slice, the loans themselves are invented.
    records = {}
    for j in range(6):
        records[f"show{j}"] = (
            SHOW,
            {
                "title": f"История ремёсел {j + 1}",
                "loans": [Ref(f"object{j}"), Ref(f"object{j + 10}")],
                "opens_at": START + timedelta(days=j),
                "closes_at": START + timedelta(days=j + 21),
                "accessible": j % 2 == 0,
            },
            (partner,),
        )
    for j in range(200):
        records[f"object{j}"] = (
            SPECIMEN,
            {
                "collection": Ref(f"collection{j % 10}"),
                "inventory_no": j + 1,
                "material": ("ceramic", "metal", "glass")[j % 3],
                "mass_g": Decimal("27.3234567890123456789") + j,
            },
            (),
        )
    for j in range(10):
        records[f"collection{j}"] = (
            COLLECTION,
            {
                "caption": f"Коллекция {j + 1}",
                "custodian": org,
            },
            (),
        )
    return records


def share(db, roles, partner):
    with db.admin() as c:
        for role in ("editor", "importer", "reviewer", "reader"):
            for permission in roles[role]["permissions"]:
                insert_grant(
                    c,
                    organization_id=partner,
                    actor_id=roles[role]["actor_id"],
                    permission=permission,
                    module_scope="unrestricted",
                    release_scope="unrestricted",
                )


def tokens(db, org, roles):
    return [
        db.issue_token_for(role, roles[role]["actor_id"], [role], org)
        for role in ("editor", "importer", "reviewer", "reader")
    ]


def campus(db, org, site, roles):
    """Only legacy Campus needs owner fixture SQL. Publication still uses the API."""
    source = seed_provenance(db, org, roles, label="legacy-campus")
    proof = (source["observation_id"], source["decision_id"])
    club, venue, vv, event, member, edition = [uuid4() for _ in range(6)]
    with db.admin() as c:
        c.execute(
            (HERE.parent / "evolution-03/campus/adapter.sql").read_text(encoding="utf8")
        )
        c.execute((HERE / "review_campus.sql").read_text(encoding="utf8"))
        c.execute("INSERT INTO campus_lab.club VALUES(%s,%s,'History')", (club, org))
        c.execute("INSERT INTO campus_lab.member VALUES(%s,%s)", (member, org))
        c.execute("INSERT INTO campus_lab.event VALUES(%s,%s)", (event, club))
        c.execute(
            "INSERT INTO campus_lab.venue(id,version_id,site_version,room,obs,decision) VALUES(%s,%s,%s,'120',%s,%s)",
            (venue, vv, site, *proof),
        )
        c.execute(
            """INSERT INTO campus_lab.edition
            (id,event,rev,title,venue,slot,organizer,speaker,obs,decision)
            VALUES(%s,%s,1,'Lecture',%s,tstzrange(%s,%s,'[)'),%s,%s,%s,%s)""",
            (
                edition,
                event,
                venue,
                START,
                START + timedelta(hours=1),
                member,
                member,
                *proof,
            ),
        )


def receipt_counts(c, releases):
    """These fixtures have a single unchanged basis per issued version.

    Match concrete fact IDs from the underlying tables. Manual Campus
    has no classified fields. It must carry a verifiable empty set.
    """
    counts = {}
    for label, release in releases.items():
        rid = release["release_id"]
        frozen, expected, report = c.execute(
            """
            SELECT v.receipt_ids,
              ARRAY(SELECT f.id FROM pub.release_manifest_entry e
                    JOIN prv.accepted_fact f
                      ON e.component_kind=f.canonical_target_kind
                     AND e.row_version_ref=f.canonical_version_id
                   WHERE e.release_id=v.release_id ORDER BY f.id),
              v.coverage_report->'receipt_snapshot'
              FROM pub.release_validation v
             WHERE v.release_id=%s AND v.validation_status='passed'""",
            (rid,),
        ).fetchone()
        assert report["contract"] == "receipt-set-v1"
        assert len(frozen) == len(set(frozen)) == report["count"]
        assert frozen == expected, label
        counts[label] = len(frozen)
    assert counts["academic_before"] == counts["academic_after"] == 1459
    assert counts["campus"] == 0
    assert counts["bounded"] < counts["exhibit_before"] < counts["exhibit_after"]
    assert counts["museum"] > counts["exhibit_after"]
    return counts


def test_domains(imported_db, imported_base):
    db, org = imported_db, imported_base["organization_id"]
    with db.admin() as c:
        assert c.execute("SHOW server_version").fetchone()[0] == "16.12"
    control = json.loads(
        (HERE.parent / "hardening-03/results/import.json").read_text(encoding="utf8")
    )
    report = imported_base["report"]
    refs = [(c["kind"], c["ref"]) for c in report["components"]]
    assert len(refs) == 1479
    site = next(ref for k, ref in refs if k == "campus")
    root = next(ref for k, ref in refs if k == "organization")
    roles = imported_base["roles"]
    times = {}

    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("reader", autocommit=True) as rd,
        db.connect("importer", autocommit=True) as i,
    ):
        for connection in (e, i, r, rd):
            connection.execute("SET statement_timeout='120s'")
        et, it, rt, reader = tokens(db, org, roles)

        def publish(channel, key, components=None, **kwargs):
            started = perf_counter()
            result = pub.publish_release(
                e, et, r, rt, org, channel, key, components, **kwargs
            )
            times[key] = perf_counter() - started
            assert result["validation"]["status"] == "passed", result["validation"][
                "errors"
            ][:2]
            assert (
                result["activation"]["manifest_digest"]
                == result["validation"]["manifest_digest"]
            )
            return result

        def academic(key, entries):
            result = publish(
                "academic", key, entries, source_bundle_digest=report["bundle_digest"]
            )
            assert result["activation"]["manifest_digest"] == control["manifest_digest"]
            return result

        before = academic("museum-control", refs)
        partner = make_org(db, "museum-partner")["org_id"]
        limited = setup_org_roles(db, org, read=True)
        et, it, rt, reader = tokens(db, org, roles)
        roles = {
            k: dict(roles[k], token=v)
            for k, v in zip(
                ("editor", "importer", "reviewer", "reader"),
                (et, it, rt, reader),
                strict=True,
            )
        }
        rows = seed_items(db, org, roles, objects(org, partner), "museum-source")
        share(db, roles, partner)
        start = perf_counter()
        install(db, SHOW, SPECIMEN, COLLECTION)
        times["install"] = perf_counter() - start
        et, it, rt, reader = tokens(db, org, roles)
        writer = Writer(org, e, et, i, it)
        for contract in (COLLECTION, SPECIMEN, SHOW):
            stored = describe(e, et, org, contract.kind)
            stored.pop("schema_digest")
            assert stored == contract.spec()
        with pytest.raises(ContractError, match="unresolved local reference"):
            prepare([rows["show0"]])
        wrong = replace(
            rows["object0"], fields=dict(rows["object0"].fields, mass_g=Decimal(-1))
        )
        with pytest.raises(ContractError, match="mass_g"):
            writer.write([wrong, rows["collection0"]])
        start = perf_counter()
        result = writer.write(rows.values())
        times["write"] = perf_counter() - start
        start = perf_counter()
        assert writer.write(reversed(list(rows.values()))) == result
        times["replay"] = perf_counter() - start
        assert sum(len(v["receipts"]) for v in result.values()) == 850
        assert len({v["entity_id"] for v in result.values()}) == 216

        def issue(contract, key, components=None, **options):
            return publish(
                contract.channel,
                key,
                components,
                policy_key=contract.kind,
                policy_version=str(contract.version),
                valid_on=DAY,
                **options,
            )

        museum = issue(SPECIMEN, "collection-1")
        assert museum["entry_counts"] == {
            SPECIMEN.kind: 200,
            COLLECTION.kind: 10,
            "organization": 1,
        }
        first = issue(SHOW, "exhibit-1")
        counts = {
            SHOW.kind: 6,
            SPECIMEN.kind: 12,
            COLLECTION.kind: 6,
            "organization": 1,
        }
        assert first["entry_counts"] == counts
        received = pub.read_release(rd, reader, first["release_id"])
        assert received["coverage_report"]["evidence"]["unclassified"] == 0
        assert set(received["coverage_report"]["required_orgs"]) == {
            str(org),
            str(partner),
        }

        def exact_entries(payload, expected):
            entries = payload["entries"]
            assert len(entries) == len(expected)
            assert {
                (x["component_kind"], x["row_version_ref"]) for x in entries
            } == set(expected)

        def identity(key):
            return (rows[key].contract.kind, result[key]["version_id"])

        expected_show = [
            ("organization", root),
            *(identity(f"show{j}") for j in range(6)),
            *(identity(f"collection{j}") for j in range(6)),
            *(identity(f"object{j + shift}") for j in range(6) for shift in (0, 10)),
        ]
        exact_entries(received, expected_show)
        mass = rows["object0"].fields["mass_g"]

        def exact_mass(release):
            return next(
                x["canonical"]["fields"]["mass_g"]
                for x in release["entries"]
                if x["component_kind"] == SPECIMEN.kind
                and x["canonical"]["fields"]["inventory_no"] == 1
            )

        assert (
            exact_mass(pub.read_release(rd, reader, first["release_id"], exact=True))
            == mass
        )
        assert (
            exact_mass(
                pub.read_active_release(rd, reader, org, SHOW.channel, exact=True)
            )
            == mass
        )
        assert (
            exact_mass(
                pub.read_release_at(
                    rd,
                    reader,
                    org,
                    SHOW.channel,
                    first["activation"]["activated_at"],
                    exact=True,
                )
            )
            == mass
        )
        restricted = tokens(db, org, limited)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            pub.read_release(rd, restricted[3], first["release_id"])
        held = result["show0"]
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            value_at(
                rd,
                restricted[3],
                SHOW.kind,
                held["entity_id"],
                valid_on=DAY,
                known_at=datetime.fromisoformat(held["recorded_at"]),
            )
        subset = [("organization", root)] + [
            (rows[k].contract.kind, result[k]["version_id"])
            for k in ("show0", "object0", "object10", "collection0")
        ]
        selection = issue(
            SHOW, "tour", subset, bounded=pub.exact_coverage([org, partner], subset)
        )
        assert selection["entry_counts"] == {
            SHOW.kind: 1,
            SPECIMEN.kind: 2,
            COLLECTION.kind: 1,
            "organization": 1,
        }
        # Replaying the same release contents under another session zone must
        # leave the digest unchanged. The release identity itself is new.
        e.execute("SET TIME ZONE 'Asia/Kathmandu'")
        again = issue(
            SHOW,
            "tour-copy",
            list(reversed(subset)),
            bounded=pub.exact_coverage([partner, org], subset),
        )
        assert (
            selection["activation"]["manifest_digest"]
            == again["activation"]["manifest_digest"]
        )
        exact_entries(pub.read_release(rd, reader, again["release_id"]), subset)
        assert NEXT.successor_fields(SHOW) == ["audio_languages"]
        install(db, NEXT)
        et, it, rt, reader = tokens(db, org, roles)
        writer = Writer(org, e, et, i, it)
        assert describe(e, et, org, SHOW.kind)["version"] == 2
        assert describe(e, et, org, SHOW.kind, 1)["version"] == 1
        assert writer.write(rows.values()) == result
        old = rows["show0"]
        wrong_time = replace(
            old, fields=dict(old.fields, closes_at=START.astimezone(timezone.utc))
        )
        with pytest.raises(ContractError, match="must be after"):
            prepare(
                [wrong_time, *(rows[k] for k in ("object0", "object10", "collection0"))]
            )

        # V2 corrects one interval. The other five exhibitions remain on V1.
        changes = {
            "updated": (
                NEXT,
                dict(
                    old.fields,
                    audio_languages=["ru", "en"],
                    loans=[result[k]["entity_id"] for k in ("object0", "object10")],
                ),
                (partner,),
            )
        }
        fresh = {
            k: dict(roles[k], token=v)
            for k, v in zip(
                ("editor", "importer", "reviewer", "reader"),
                (et, it, rt, reader),
                strict=True,
            )
        }
        update = seed_items(db, org, fresh, changes, "audio")["updated"]
        correction = replace(
            update,
            entity_id=held["entity_id"],
            supersedes_version_id=held["version_id"],
            valid_from=date(2026, 12, 10),
            valid_to=date(2026, 12, 20),
            valid_from_open=False,
            valid_to_open=False,
        )
        latest = writer.write([correction])["updated"]
        assert writer.write([correction])["updated"] == latest
        assert len(latest["receipts"]) == 6
        knowledge = datetime.fromisoformat(latest["recorded_at"])
        for day, at, expected in [
            (DAY, knowledge - timedelta(microseconds=1), held),
            (DAY, knowledge, latest),
            (date(2026, 12, 20), knowledge, held),
        ]:
            observed = value_at(
                rd, reader, SHOW.kind, held["entity_id"], valid_on=day, known_at=at
            )
            assert observed["version_id"] == expected["version_id"]
        updated = issue(NEXT, "exhibit-2")
        assert updated["entry_counts"] == counts
        active = pub.read_active_release(rd, reader, org, SHOW.channel)
        assert active["id"] == updated["release_id"]
        expected_show.remove(identity("show0"))
        expected_show.append((NEXT.kind, latest["version_id"]))
        exact_entries(active, expected_show)
        versions = sorted(
            x["canonical"]["schema_version"]
            for x in active["entries"]
            if x["component_kind"] == SHOW.kind
        )
        assert versions == [1, 1, 1, 1, 1, 2]
        assert (
            first["activation"]["manifest_digest"]
            != updated["activation"]["manifest_digest"]
        )
        assert (
            pub.read_release(rd, reader, first["release_id"])["entries"]
            == received["entries"]
        )
        assert pub.verify_release(rd, reader, first["release_id"])["snapshot_verified"]
        assert pub.verify_release(rd, reader, updated["release_id"])["valid"]
        campus(db, org, site, fresh)
        legacy = publish("campus", "lecture", policy_key="campus-lab", valid_on=DAY)
        assert legacy["entry_counts"] == {"ext_venue": 1, "ext_event": 1}
        assert pub.verify_release(rd, reader, legacy["release_id"])["valid"]
        assert pub.verify_release(rd, reader, museum["release_id"])["valid"]
        assert pub.verify_release(rd, reader, before["release_id"])["valid"]
        after = academic("museum-control-after", None)
        assert after["entry_counts"] == before["entry_counts"]
        for name, release in (
            ("academic", after),
            ("campus", legacy),
            (SHOW.channel, updated),
            (SPECIMEN.channel, museum),
        ):
            payload = pub.read_active_release(rd, reader, org, name)
            assert payload["id"] == release["release_id"]
            if name == "academic":
                exact_entries(payload, refs)
            if name == SPECIMEN.channel:
                exact_entries(
                    payload,
                    [("organization", root)]
                    + [
                        identity(k)
                        for k, item in rows.items()
                        if item.contract.channel == name
                    ],
                )
        receipts = {
            receipt
            for version in [*result.values(), latest]
            for receipt in version["receipts"].values()
        }
        assert len(receipts) == 856
        with db.admin() as c:
            assert c.execute(
                "SELECT count(DISTINCT entity_id),count(*) FROM ext.revision"
            ).fetchone() == (216, 217)
            assert (
                c.execute(
                    "SELECT count(*) FROM prv.accepted_fact WHERE id=ANY(%s::uuid[])",
                    (list(receipts),),
                ).fetchone()[0]
                == 856
            )
            issues = {
                "academic_before": before,
                "academic_after": after,
                "campus": legacy,
                "museum": museum,
                "exhibit_before": first,
                "exhibit_after": updated,
                "bounded": selection,
            }
            membership = receipt_counts(c, issues)
        for release in issues.values():
            assert pub.verify_release(rd, reader, release["release_id"])[
                "receipt_snapshot_verified"
            ]
        print(
            "DOMAINS_JSON="
            + json.dumps(
                {
                    "channels": 2,
                    "contracts": 4,
                    "kinds": 3,
                    "owners": 2,
                    "objects": len(result),
                    "versions": len(result) + 1,
                    "receipts": len(receipts),
                    "academic": sum(after["entry_counts"].values()),
                    "campus": sum(legacy["entry_counts"].values()),
                    "museum": sum(museum["entry_counts"].values()),
                    "exhibitions": sum(updated["entry_counts"].values()),
                    "bounded": sum(selection["entry_counts"].values()),
                    "history": versions,
                    "academic_digest_unchanged": True,
                    "bounded_replay_equal": True,
                    "receipt_counts": membership,
                    "seconds": {k: round(v, 4) for k, v in times.items()},
                },
                sort_keys=True,
            )
        )
