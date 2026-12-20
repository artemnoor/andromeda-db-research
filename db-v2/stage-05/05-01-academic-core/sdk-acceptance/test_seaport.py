"""Black-box acceptance. All port data are synthetic."""

from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Bundle,
    Contract,
    ContractError,
    Role,
    Writer,
    compare_releases,
    compare_schemas,
    edit_channel,
    init_project,
    load_bindings,
    preview_patch,
    preview_project,
    read_rules,
    save_bindings,
)
from andromeda_db2.sources import CapturedFile, claim_files
from remediation_helpers import make_org

ROOT = Path(__file__).resolve().parent


def project(tmp_path):
    out = tmp_path / "порт"
    report = init_project(ROOT / "tables.toml", out, rules=ROOT / "rules.toml")
    assert report["rows"] == 23 and report["rules"] == 7
    assert not report["generated_fields"] and not report["copied_inputs"]
    return out


@pytest.mark.parametrize(
    ("table", "old", "new", "rule"),
    [
        ("calls", "Z,S,01,003", "Z,S,01,001", 1),
        ("calls", "Z,S,01,003", "Z,N,01,003", 2),
        ("calls", "003,P2", "003,P1", 3),
        ("loads", "L2,X,B,02", "L2,X,B,01", 4),
        ("loads", "L3,Y,B", "L3,Y,A", 5),
        ("loads", "5.000000000000000001", "5.000000000000000002", 6),
        ("work", "checks,1800", "checks,1801", 7),
    ],
)
def test_one_rule(tmp_path, table, old, new, rule):
    out = project(tmp_path)
    for path in ROOT.glob("*.csv"):
        data = path.read_text(encoding="utf-8")
        if path.stem == table:
            assert data.count(old) == 1
            data = data.replace(old, new)
        (tmp_path / path.name).write_text(data, encoding="utf-8")
    with pytest.raises(ContractError, match=rf"rules\[{rule}\]"):
        preview_project(out, tmp_path)


def test_schema_evolution(tmp_path):
    original = Bundle.load(project(tmp_path) / "contracts")
    load = next(c for c in original.contracts if c.kind == "ext_load")
    spec = load.spec()
    spec["fields"]["note"] = {"type": "text", "required": False}
    others = [c for c in original.contracts if c is not load]
    conflict = compare_schemas(original, Bundle(others + [Contract(spec)]))
    assert conflict["conflicts"][0]["code"] == "version_redefined"
    assert conflict["conflicts"][0]["action"]
    updated = Bundle([*original.contracts, Contract({**spec, "version": 2})])
    report = compare_schemas(original, updated)
    assert not report["conflicts"] and len(report["changed"]) == 1
    assert report["changed"][0]["fields"] == ["note"]
    assert report["changed"][0]["required"] == []


def test_seaport(db, tmp_path):
    out = project(tmp_path)
    bundle = Bundle.load(out / "contracts")
    layout = out / "layout.json"
    rules = read_rules(out / "rules.json")
    org = make_org(db, "harbour")
    oid = org["org_id"]
    editor_token, importer_token, reviewer_token, reader_token = (
        org["roles"][role]["token"]
        for role in ("editor", "importer", "reviewer", "reader")
    )
    observed = []

    def port_rule(rows):
        if not any(
            x.contract.kind == "ext_dockwork" and x.fields.get("task") == "checks"
            for x in rows
        ):
            raise ContractError("at least one inspection required")
        observed.append(len(rows))

    scope = {
        "organization_id": oid,
        "channel": "seaport",
        "rules": rules,
        "extra_check": port_rule,
    }
    with db.admin() as owner:
        assert owner.info.server_version == 160012
        owner.execute("SET LOCAL ROLE andromeda_db2_owner")
        assert len(bundle.install(owner)) == 8
    with (
        db.connect("editor", autocommit=True) as editor,
        db.connect("importer", autocommit=True) as importer,
        db.connect("reviewer", autocommit=True) as reviewer,
        db.connect("reader", autocommit=True) as reader,
    ):

        def deliver(paths, edition, base=None, prior=None):
            files = {
                path.name: CapturedFile.read(
                    path,
                    supplier="port",
                    dataset="harbour",
                    edition=edition,
                    observed_at=datetime(2026, 3, 13, tzinfo=UTC),
                )
                for path in paths
            }
            args = (importer, importer_token, oid, edition, "port-v1")
            with edit_channel(
                bundle,
                **scope,
                editor=Role(editor, editor_token),
                reader=Role(reader, reader_token),
                bindings=prior or {},
                expected_release_id=base,
            ) as change:
                with claim_files(*args, files) as (run, evidence):
                    items = bundle.read_delivery(
                        files,
                        layout=layout,
                        evidence=evidence,
                        decisions={k: org["prov"]["decision_id"] for k in files},
                        partial=bool(prior),
                        prior=prior,
                    )
                    writer = Writer(
                        oid,
                        run.writer(editor, editor_token, "edit"),
                        editor_token,
                        run.writer(importer, importer_token, "ingest"),
                        importer_token,
                    )
                    adds = {"ext_load:L5"} if prior else {x.key for x in items}
                    written = change.write(
                        writer, items, edition=edition, additions=adds
                    )
                    path = tmp_path / f"{edition}.json"
                    save_bindings(path, written, prior=prior)
                    done = run.finish(
                        editor,
                        editor_token,
                        "succeeded",
                        {"canonical_total": len(files)},
                    )
                    assert done["receipt"]["effects"]["by_table"]["ext.revision"][
                        "INSERT"
                    ] == len(items)
                with claim_files(*args, dict(reversed(files.items()))) as (run, empty):
                    assert not empty and run.result == done
                rid = change.publish(
                    Role(reviewer, reviewer_token),
                    edition,
                    valid_on=date(2026, 3, 12),
                    policy_key="ext_load",
                    policy_version="1",
                )["release_id"]
            active = pub.read_active_release(
                reader, reader_token, oid, "seaport", exact=True
            )
            assert active["id"] == rid
            assert pub.verify_release(reader, reader_token, rid)[
                "receipt_snapshot_verified"
            ]
            return active, written, load_bindings(path)

        def verify(release, expected):
            versions = {x["row_version_ref"] for x in release["entries"]}
            assert versions == {x["version_id"] for x in expected.values()}
            assert len(versions) == len(expected) == len(release["entries"])
            receipts = {v for x in expected.values() for v in x["receipts"].values()}
            with db.admin() as owner:
                actual = owner.execute(
                    "SELECT receipt_ids FROM pub.release_validation WHERE release_id=%s AND validation_status='passed'",
                    (release["id"],),
                ).fetchone()[0]
            assert len(actual) == len(receipts) and {str(v) for v in actual} == receipts
            print("versions", len(versions), "receipts", len(receipts))

        first, original, prior = deliver(sorted(ROOT.glob("*.csv")), "port-one")
        verify(first, original)
        path = tmp_path / "loads.csv"
        header = (ROOT / path.name).read_text(encoding="utf8").splitlines()[0]
        path.write_text(
            header + "\nL1,X,A,01,4.000000000000000001\nL5,X,B,03,1\n", encoding="utf8"
        )
        items = list(
            bundle.read(
                path,
                layout=layout,
                observation_id=uuid4(),
                decision_id=uuid4(),
                prior=prior,
                partial=True,
            )
        )

        def overlay(rows):
            return preview_patch(
                bundle, first, prior, rows, **scope, additions={"ext_load:L5"}
            )

        assert len(overlay(items)) == 24
        bad = [
            replace(x, fields={**x.fields, "mass": "4.000000000000000002"})
            if x.key == "ext_load:L1"
            else x
            for x in items
        ]
        with pytest.raises(ContractError, match="budget"):
            overlay(bad)
        assert (
            pub.read_active_release(reader, reader_token, oid, "seaport", exact=True)[
                "id"
            ]
            == first["id"]
        )
        second, updates, current = deliver([path], "port-two", first["id"], prior)
        assert len(original) == 23 and len(updates) == 2 and len(current) == 24
        verify(second, original | updates)
        assert observed == [23, 23, 24, 24, 24]
        historical = pub.read_release(reader, reader_token, first["id"], exact=True)
        assert historical["entries"] == first["entries"]
        assert pub.verify_release(reader, reader_token, first["id"])[
            "receipt_snapshot_verified"
        ]
        delta = compare_releases(historical, second)
        assert not delta["removed"] and not delta["conflicts"]
        assert len(delta["added"]) == len(delta["changed"]) == 1
        assert delta["changed"][0]["fields"] == ["mass"]
