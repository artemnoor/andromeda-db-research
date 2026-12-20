"""Only data preparation uses fixtures. Every revision and release uses application roles."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import Bundle, Contract, Writer
from andromeda_db2.sources import CapturedFile
from remediation_helpers import add_full_dataset, make_org

from comparisons.file_feed import file_attempt, mapping_revision, typed_receipts
from test_domains import DAY, campus, install, tokens

HERE = Path(__file__).resolve().parent


def test_campus_feed_on_academic_history(db, tmp_path):
    org = make_org(db, "desk")
    oid, roles = org["org_id"], org["roles"]
    academic = add_full_dataset(db, org, label="library")
    site = academic["campus"]
    campus(db, oid, site["version_id"], roles)
    et, it, rt, rd = tokens(db, oid, roles)
    effects = []
    formats = []
    maps = []
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("importer", autocommit=True) as i,
        db.connect("reviewer", autocommit=True) as reviewer,
        db.connect("reader", autocommit=True) as reader,
    ):

        def publish(label, channel="campus"):
            args = {"policy_key": "campus-lab"} if channel == "campus" else {}
            out = pub.publish_release(
                e, et, reviewer, rt, oid, channel, label, valid_on=DAY, **args
            )
            assert out["validation"]["status"] == "passed", out["validation"]["errors"][
                :2
            ]
            assert (
                out["activation"]["manifest_digest"]
                == out["validation"]["manifest_digest"]
            )
            payload = pub.read_release(reader, rd, out["release_id"], exact=True)
            assert (
                pub.read_active_release(reader, rd, oid, channel, exact=True)["id"]
                == out["release_id"]
            )
            assert payload["coverage_report"]["evidence"]["unclassified"] == 0
            return out, payload

        original, original_data = publish("campus-1")
        assert original["entry_counts"] == {"ext_event": 1, "ext_venue": 1}
        base, base_data = publish("academic-1", "academic")
        desk = Contract.load(HERE / "contracts/desk.toml")
        install(db, desk)
        source = tmp_path / "desk.jsonl"
        source.write_text(
            json.dumps(
                {
                    "kind": desk.kind,
                    "key": "ext_helpdesk:01",
                    "fields": {
                        "site": site["entity_id"],
                        "code": "01",
                        "accessible": True,
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )

        def upload(path, bundle, key, *, layout=None, known=None, prior=None):
            file = CapturedFile.read(
                path,
                supplier="Campus",
                dataset="campus-services",
                edition=key,
                observed_at=datetime(
                    2026, 12, 12 if key.endswith("v1") else 13, tzinfo=UTC
                ),
            )
            if layout is not None:
                layout = json.loads(layout.read_text(encoding="utf-8-sig"))
            revision = mapping_revision(file, bundle, layout, known=known, prior=prior)
            maps.append(revision.split(":")[0])
            with file_attempt(
                db,
                file,
                oid,
                key,
                revision=revision,
                importer=i,
                importer_token=it,
                reviewer=reviewer,
                reviewer_token=rt,
            ) as (run, observation, decision):
                rows = bundle.read(
                    file,
                    layout=layout,
                    known=known,
                    observation_id=observation,
                    decision_id=decision,
                )
                formats.append(file.content_type)
                writer = Writer(
                    oid, run.writer(e, et, "edit"), et, run.writer(i, it, "ingest"), it
                )

                def apply(items):
                    if prior is not None:
                        return writer.revise(items, previous=prior, edition=key)
                    return writer.write(items)

                response = apply(rows)
                assert response == apply(reversed(rows))
                # One observed document can support several assertions.
                closed = run.finish(e, et, "succeeded", {"canonical_total": 1})
                effect = closed["receipt"]["effects"]["by_table"]["ext.revision"]
                assert effect == {"INSERT": len(rows), "REUSE": len(rows)}
                effects.append(effect)
            return response

        desks = upload(source, Bundle([desk]), "desk-v1")
        services = Bundle.load(HERE / "contracts/service.toml")
        assert services.prerequisites() == [(desk.kind, 1)]
        install(db, *services.contracts)
        first = upload(
            HERE / "services.tsv",
            services,
            "services-v1",
            layout=HERE / "layout.json",
            known=desks,
        )
        middle, middle_data = publish("campus-2")
        expected = {
            **original["entry_counts"],
            "campus": 1,
            "organization": 1,
            desk.kind: 1,
            "ext_service": 1,
        }
        assert middle["entry_counts"] == expected
        successor = tmp_path / "next"
        revised = HERE / "revised/services.tsv"
        services.evolve(revised, layout=HERE / "layout.json", output=successor)
        bundle = Bundle.load(successor / "contracts")
        install(db, *bundle.contracts)
        second = upload(
            revised,
            bundle,
            "services-v2",
            layout=successor / "layout.json",
            known=desks,
            prior={**first, "ext_service:0002": None},
        )
        initial = first["ext_service:0001"]
        changed = second["ext_service:0001"]
        assert initial["entity_id"] == changed["entity_id"]
        assert (
            initial["version_id"] != changed["version_id"] and changed["ordinal"] == 2
        )
        last, last_data = publish("campus-3")
        assert last["entry_counts"] == dict(expected, ext_service=2)
        facts = {
            row["canonical"]["fields"]["code"]: row["canonical"]["fields"]
            for row in last_data["entries"]
            if row["component_kind"] == "ext_service"
        }
        assert facts["0002"]["cost"] == Decimal("5.00000000000000001")
        assert (
            facts["0001"]["minutes"] == 7 and facts["0001"]["column_1"] == "По записи"
        )
        assert {f["desk"] for f in facts.values()} == {
            desks["ext_helpdesk:01"]["entity_id"]
        }
        assert (
            pub.read_active_release(reader, rd, oid, "academic")["id"]
            == base["release_id"]
        )
        repeat, _ = publish("academic-2", "academic")
        assert (
            repeat["activation"]["manifest_digest"]
            == base["activation"]["manifest_digest"]
        )
        assert repeat["entry_counts"] == base["entry_counts"]
        for release, payload in (
            (original, original_data),
            (base, base_data),
            (middle, middle_data),
            (last, last_data),
        ):
            rid = release["release_id"]
            check = pub.verify_release(reader, rd, rid)
            assert check["valid"] and check["receipt_snapshot_verified"], check[
                "errors"
            ]
            assert pub.read_release(reader, rd, rid, exact=True) == payload
        check = pub.verify_release(reader, rd, repeat["release_id"])
        assert check["valid"] and check["receipt_snapshot_verified"]
    with db.admin() as c:
        assert c.execute("SHOW server_version").fetchone() == ("16.12",)
        history = dict(
            c.execute(
                "SELECT kind, count(*) FROM ext.revision GROUP BY kind"
            ).fetchall()
        )
        assert history == {desk.kind: 1, "ext_service": 3}
        sealed = [
            typed_receipts(c, original["release_id"]),
            typed_receipts(c, middle["release_id"], desks, first),
            typed_receipts(c, last["release_id"], desks, second),
        ]
    assert maps == ["ext_helpdesk@1", "ext_service@1", "ext_service@2"]
    assert formats == [
        "application/x-ndjson",
        "text/tab-separated-values",
        "text/tab-separated-values",
    ]
    summary = {
        "file_media_types": formats,
        "maps": maps,
        "verified_file_captures": len(formats),
        "synthetic": True,
        "postgres": "16.12",
        "academic_unchanged": True,
        "historical_reads": 4,
        "verified": 5,
        "typed_revisions": history,
        "receipt_counts": sealed,
        "effects": effects,
        "confirmed_replays": 3,
        "campus_entries": [
            sum(o["entry_counts"].values()) for o in (original, middle, last)
        ],
        "current": last["entry_counts"],
        "receipts": sum(
            len(r["receipts"])
            for r in [*desks.values(), *first.values(), *second.values()]
        ),
    }
    print("FEED_JSON=" + json.dumps(summary, sort_keys=True))
