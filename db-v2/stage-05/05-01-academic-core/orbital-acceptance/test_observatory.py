"""Independent test of the published SDK, using only disposable DB2 fixtures."""

from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Bundle,
    ContractError,
    Writer,
    load_bindings,
    previous_for,
    save_bindings,
    scaffold_bundle,
)
from andromeda_db2.sources import CapturedFile, claim_files
from remediation_helpers import make_org

from check_night import FILES, preview
from observatory import check_published_state, validate_schedule

ROOT = Path(__file__).parent


def package(tmp_path):
    out = tmp_path / "draft"
    summary = scaffold_bundle(ROOT / "tables.toml", out, strict=True)
    assert summary["rows"] == 16 and summary["generated_fields"] == {}
    return Bundle.load(out / "contracts"), out / "layout.json"


@pytest.mark.parametrize(
    "file,old,new,reason",
    [
        ("slots", "T20:00", "T19:59", "overlaps"),
        ("slots", "P1,002", "P1,003", "outside approved"),
        ("frames", "1600", "1801", "exceeds"),
        ("slots", "P1,002", "P1,009", "unresolved"),
        ("slots", "T21:00", "T20:00", "after"),
        ("targets", "-52.25", "-91", "declination"),
    ],
)
def test_bad_delivery(tmp_path, file, old, new, reason):
    bundle, layout = package(tmp_path)
    paths = []
    for stem in FILES:
        path = ROOT / (stem + ".csv")
        if file == stem:
            changed = tmp_path / path.name
            data = path.read_text(encoding="utf-8")
            assert old in data
            changed.write_text(data.replace(old, new), encoding="utf-8")
            path = changed
        paths.append(path)
        if stem != file:
            (tmp_path / path.name).write_bytes(path.read_bytes())
    with pytest.raises((ValueError, ContractError), match=reason):
        preview(tmp_path)
    with pytest.raises((ValueError, ContractError), match=reason):
        validate_schedule(
            bundle.read(
                *paths, layout=layout, observation_id=uuid4(), decision_id=uuid4()
            )
        )


def deliver(
    bundle,
    layout,
    org,
    editor_role,
    import_role,
    paths,
    edition,
    prior=None,
    previous=(),
    additions=(),
    release=None,
):
    editor, editor_token = editor_role
    importer, importer_token = import_role
    oid = org["org_id"]
    if prior is not None:
        check_published_state(previous, prior, release)
    files = {
        path.name: CapturedFile.read(
            path,
            supplier="sky",
            dataset="night",
            edition=edition,
            observed_at=datetime(2026, 3, 2, tzinfo=UTC),
        )
        for path in paths
    }
    args = (importer, importer_token, oid, edition, "sky-v1")
    with claim_files(*args, files) as (run, evidence):
        items = bundle.read_delivery(
            files,
            evidence=evidence,
            decisions={k: org["prov"]["decision_id"] for k in files},
            layout=layout,
            partial=bool(prior),
            prior=prior,
        )
        state = validate_schedule(items, previous=previous, bindings=prior)
        writer = Writer(
            oid,
            run.writer(editor, editor_token, "edit"),
            editor_token,
            run.writer(importer, importer_token, "ingest"),
            importer_token,
        )
        if prior:
            written = writer.revise(
                items,
                previous=previous_for(items, prior, additions=additions),
                edition=edition,
            )
        else:
            written = writer.write(reversed(items))
        done = run.finish(
            editor, editor_token, "succeeded", {"canonical_total": len(files)}
        )
        assert done["receipt"]["effects"]["by_table"]["ext.revision"]["INSERT"] == len(
            items
        )
    with claim_files(*args, dict(reversed(files.items()))) as (run, empty):
        assert not empty and run.result == done
    return written, state


def publish(db, oid, editor_role, review_role, read_role, label, expected):
    editor, editor_token = editor_role
    reviewer, reviewer_token = review_role
    reader, reader_token = read_role
    result = pub.publish_release(
        editor,
        editor_token,
        reviewer,
        reviewer_token,
        oid,
        "observatory",
        label,
        valid_on=date(2026, 3, 2),
        policy_key="ext_frame",
        policy_version="1",
    )
    rid = result["release_id"]
    active = pub.read_active_release(
        reader, reader_token, oid, "observatory", exact=True
    )
    assert active["id"] == rid
    rows = {x["row_version_ref"]: x["canonical"]["fields"] for x in active["entries"]}
    assert len(active["entries"]) == len(rows) == len(expected)
    assert set(rows) == {x["version_id"] for x in expected.values()}
    receipts = {v for x in expected.values() for v in x["receipts"].values()}
    with db.admin() as owner:
        actual = owner.execute(
            "SELECT receipt_ids FROM pub.release_validation WHERE release_id=%s AND validation_status='passed'",
            (rid,),
        ).fetchone()[0]
    assert len(actual) == len(receipts) and {str(v) for v in actual} == receipts
    print(label, len(rows), len(receipts))
    return rid, rows


def test_observatory(db, tmp_path):
    bundle, layout = package(tmp_path)
    org = make_org(db, "sky")
    oid = org["org_id"]
    editor_token, importer_token, reviewer_token, reader_token = (
        org["roles"][role]["token"]
        for role in ("editor", "importer", "reviewer", "reader")
    )
    with db.admin() as owner:
        assert owner.info.server_version == 160012
        owner.execute("SET LOCAL ROLE andromeda_db2_owner")
        assert len(bundle.install(owner)) == 6

    with (
        db.connect("editor", autocommit=True) as editor,
        db.connect("importer", autocommit=True) as importer,
        db.connect("reviewer", autocommit=True) as reviewer,
        db.connect("reader", autocommit=True) as reader,
    ):
        editor_role = (editor, editor_token)
        importer_role = (importer, importer_token)
        release_args = (
            db,
            oid,
            editor_role,
            (reviewer, reviewer_token),
            (reader, reader_token),
        )
        first, state = deliver(
            bundle,
            layout,
            org,
            editor_role,
            importer_role,
            [ROOT / (s + ".csv") for s in FILES],
            "night1",
        )
        old, rows = publish(*release_args, "sky1", first)
        frozen = pub.read_release(reader, reader_token, old, exact=True)["entries"]
        assert rows[first["ext_target:001"]["version_id"]]["declination"] == Decimal(
            "12.000000000000000001"
        )
        for slot, station in (("X", "A"), ("Y", "A"), ("Z", "B")):
            assert (
                rows[first["ext_slot:" + slot]["version_id"]]["scope"]
                == first[f'ext_scope#["{station}","01"]']["entity_id"]
            )
        assert set(rows[first["ext_request:P1"]["version_id"]]["targets"]) == {
            first["ext_target:" + code]["entity_id"] for code in ("001", "002")
        }
        path = tmp_path / "bindings.json"
        save_bindings(path, first)
        prior = load_bindings(path)
        patch = tmp_path / "frames.csv"
        patch.write_text(
            'Код,Сеанс,Секунды,Фильтры\nF1,X,1700,"[""R""]"\nF5,X,300,"[""V""]"\n',
            encoding="utf-8",
        )
        # A patch can look safe by itself and overflow when combined with retained rows.
        trial = bundle.read(
            patch,
            layout=layout,
            observation_id=uuid4(),
            decision_id=uuid4(),
            partial=True,
            prior=prior,
        )
        wrong = [
            replace(t, fields={**t.fields, "seconds": 301})
            if t.key == "ext_frame:F5"
            else t
            for t in trial
        ]
        with pytest.raises(ValueError, match="exceeds"):
            validate_schedule(wrong, previous=state, bindings=prior)
        with pytest.raises(ContractError, match="approve"):
            previous_for(trial, prior)
        held = pub.read_active_release(
            reader, reader_token, oid, "observatory", exact=True
        )
        wrong_owner = dict(prior)
        wrong_owner["ext_frame:F2"] = {
            **prior["ext_frame:F2"],
            "entity_id": str(uuid4()),
        }
        with pytest.raises(ValueError, match="identity"):
            check_published_state(state, wrong_owner, held)
        stale = [
            replace(t, fields={**t.fields, "seconds": 100})
            if t.key == "ext_frame:F2"
            else t
            for t in state
        ]
        with pytest.raises(ValueError, match="data differs.*ext_frame:F2"):
            check_published_state(stale, prior, held)
        with pytest.raises(ValueError, match="versions"):
            check_published_state(
                state, {k: v for k, v in prior.items() if k != "ext_frame:F2"}, held
            )
        changes, updated = deliver(
            bundle,
            layout,
            org,
            editor_role,
            importer_role,
            [patch],
            "night2",
            prior,
            state,
            {"ext_frame:F5"},
            held,
        )
        assert len(updated) == 17
        key = "ext_frame:F1"
        assert changes[key]["entity_id"] == first[key]["entity_id"]
        assert changes[key]["version_id"] != first[key]["version_id"]
        latest, now = publish(*release_args, "sky2", first | changes)
        assert rows[first[key]["version_id"]]["seconds"] == 1800
        assert now[changes[key]["version_id"]]["seconds"] == 1700
        assert (
            pub.read_release(reader, reader_token, old, exact=True)["entries"] == frozen
        )
        for rid in (old, latest):
            assert pub.verify_release(reader, reader_token, rid)[
                "receipt_snapshot_verified"
            ]


def test_preview_uses_one_copy_of_each_file(tmp_path, monkeypatch):
    import check_night

    for name in FILES:
        path = ROOT / (name + ".csv")
        (tmp_path / path.name).write_bytes(path.read_bytes())
    original = check_night.scaffold_bundle

    def changed(*args, **kwargs):
        report = original(*args, **kwargs)
        path = tmp_path / "frames.csv"
        path.write_text(
            path.read_text(encoding="utf-8").replace("1600", "1801"), encoding="utf-8"
        )
        return report

    monkeypatch.setattr(check_night, "scaffold_bundle", changed)
    assert preview(tmp_path)["rows"] == 16
    with pytest.raises(ValueError, match="exceeds"):
        preview(tmp_path)


def test_partial_state_must_cover_all_prior_keys(tmp_path):
    bundle, layout = package(tmp_path)
    items = bundle.read(
        *(ROOT / (name + ".csv") for name in FILES),
        layout=layout,
        observation_id=uuid4(),
        decision_id=uuid4(),
    )
    bindings = {
        item.key: {"entity_id": uuid4(), "kind": item.contract.kind} for item in items
    }
    previous = [item for item in items if item.key != "ext_frame:F2"]
    first = next(item for item in items if item.key == "ext_frame:F1")
    change = replace(first, fields={**first.fields, "seconds": 2001})
    with pytest.raises(ValueError, match="exceeds"):
        validate_schedule([change], previous=items, bindings=bindings)
    with pytest.raises(ValueError, match="previous"):
        validate_schedule([change], previous=previous, bindings=bindings)
    with pytest.raises(ValueError, match="duplicate"):
        validate_schedule([first, change], previous=items, bindings=bindings)
