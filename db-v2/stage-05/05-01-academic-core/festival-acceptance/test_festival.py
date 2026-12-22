"""Synthetic touring festival, private lab PostgreSQL 16.12 only."""

from contextlib import ExitStack, contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import (
    Bundle,
    ContractError,
    Ref,
    Role,
    compare_releases,
    init_project,
    preview_project,
    read_rules,
)
from andromeda_db2.sources import CapturedFile
from remediation_helpers import make_org
from test_remediation_publication import _grant_all

ROOT = Path(__file__).resolve().parent


def travel(items):
    """No company can switch theatres in less than 90 minutes."""
    by_key = {i.key: i for i in items}
    by_id = {UUID(str(i.entity_id)): i for i in items if i.entity_id}

    def resolve(value):
        return by_key[value.key] if isinstance(value, Ref) else by_id[UUID(str(value))]

    def instant(value):
        return (
            value if isinstance(value, datetime) else datetime.fromisoformat(value)
        ).astimezone(UTC)

    shows = [i.fields for i in items if i.contract.kind == "ext_performance"]
    last = {}
    for fields in sorted(shows, key=lambda f: instant(f["starts"])):
        stage = resolve(fields["stage"])
        if fields["allocation"] > stage.fields["seats"]:
            raise ContractError("venue capacity exceeded")
        venue = resolve(stage.fields["theatre"]).key
        if venue != resolve(fields["theatre"]).key:
            raise ContractError("stage belongs to another theatre")
        company = resolve(fields["ensemble"]).key
        if company in last:
            previous, end = last[company]
            if venue != previous and instant(fields["starts"]) - end < timedelta(
                minutes=90
            ):
                raise ContractError("transfer too short")
        last[company] = (venue, instant(fields["ends"]))


@pytest.fixture
def prepared(tmp_path):
    output = tmp_path / "festival"
    report = init_project(ROOT / "tables.toml", output, rules=ROOT / "rules.toml")
    assert (
        report["rows"] == 33 and report["rules"] == 9 and len(report["versions"]) == 10
    )
    assert not report["generated_fields"] and not report["copied_inputs"]
    assert preview_project(output, ROOT, extra_check=travel)["rows"] == 33
    return output


@pytest.mark.parametrize(
    ("table", "before", "after", "expected"),
    [
        ("shows", "11:00:00Z", "10:59:59Z", 1),
        ("shows", "12:30:00Z", "10:59:59Z", 2),
        ("shows", "W3,L2", "W3,L1", 3),
        ("shows", "W3,L2,002", "W3,L2,003", 4),
        ("shows", "S4,T2,R,01", "S4,T2,M,01", 5),
        ("quotas", "приглашения", "касса", 6),
        ("quotas", "касса,150", "касса,151", 7),
        ("costs", "400.000000000000000001", "400.000000000000000002", 8),
        ("cues", "S1,02,3600", "S1,02,3601", 9),
        ("shows", "12:30:00Z", "12:29:59Z", "transfer too short"),
        ("shows", "S1,T1,M,01", "S1,T1,M,02", "venue capacity exceeded"),
    ],
)
def test_constraints(prepared, tmp_path, table, before, after, expected):
    for source in ROOT.glob("*.csv"):
        data = source.read_text(encoding="utf-8")
        if source.stem == table:
            assert data.count(before) == 1
            data = data.replace(before, after)
        (tmp_path / source.name).write_text(data, encoding="utf-8")
    reason = rf"rules\[{expected}\]" if isinstance(expected, int) else expected
    with pytest.raises(ContractError, match=reason):
        preview_project(prepared, tmp_path, extra_check=travel)


def capture(paths, edition):
    return {
        path.name: CapturedFile.read(
            path,
            supplier="stage",
            dataset="festival",
            edition=edition,
            observed_at=datetime(2026, 4, 10, tzinfo=UTC),
        )
        for path in paths
    }


def confirm(db, reader, oid, record, partner):
    rid = record.release_id
    release = pub.read_active_release(
        reader.connection, reader.token, oid, "festival", exact=True
    )
    assert record.phase == "active" and rid == release["id"]
    assert pub.verify_release(reader.connection, reader.token, rid)[
        "receipt_snapshot_verified"
    ]
    rows = {r["row_version_ref"]: r["canonical"] for r in release["entries"]}
    assert len(rows) == len(release["entries"]) == len(record.bindings)
    assert set(rows) == {r["version_id"] for r in record.bindings.values()}
    for key in (
        "ext_tour:T1",
        "ext_tourexpense:E4",
        "ext_performance:S1",
        "ext_quota:Q1",
    ):
        assert set(rows[record.bindings[key]["version_id"]]["owners"]) == {oid, partner}
    for key in ("ext_tour:T2", "ext_tourexpense:E5", "ext_quota:Q5"):
        assert rows[record.bindings[key]["version_id"]]["owners"] == [oid]
    with db.admin() as owner:
        activations = owner.execute(
            "SELECT COUNT(*) FROM pub.release_activation WHERE release_id=%s", (rid,)
        ).fetchone()[0]
        assert activations == 1
        proofs = owner.execute(
            "SELECT receipt_ids FROM pub.release_validation WHERE release_id=%s AND validation_status='passed'",
            (rid,),
        ).fetchall()
        assert len(proofs) == 1
        accepted = owner.execute(
            "SELECT id FROM prv.accepted_fact WHERE canonical_version_id=ANY(%s::uuid[])",
            (list(rows),),
        ).fetchall()
    assert (
        len(accepted)
        == len(proofs[0][0])
        == sum(len(row["fields"]) for row in rows.values())
    )
    assert {r[0] for r in accepted} == set(proofs[0][0])
    print("versions", len(rows), "receipts", len(accepted), "activations", activations)
    return release


def test_festival_restart(prepared, db, tmp_path, monkeypatch):
    from andromeda_db2.extensions import Delivery, Journal

    lead = make_org(db, "tour-west")
    other = make_org(db, "tour-east")
    oid, partner = lead["org_id"], other["org_id"]
    for role, permission in (
        ("editor", "edit"),
        ("editor", "publish"),
        ("reviewer", "decide"),
        ("reader", "read"),
        ("importer", "ingest"),
    ):
        _grant_all(db, partner, lead["roles"][role]["actor_id"], permission)
    bundle = Bundle.load(prepared / "contracts")
    with db.admin() as owner:
        assert owner.info.server_version == 160012
        owner.execute("SET LOCAL ROLE andromeda_db2_owner")
        assert len(bundle.install(owner)) == 10
    journal_path = tmp_path / "festival.sqlite"

    @contextmanager
    def connect():
        with ExitStack() as stack:
            roles = {
                role: Role(
                    stack.enter_context(db.connect(role, autocommit=True)),
                    lead["roles"][role]["token"],
                )
                for role in ("editor", "importer", "reviewer", "reader")
            }
            journal = Journal(journal_path, namespace="festival")
            sdk = Delivery(
                bundle,
                journal,
                organization_id=oid,
                channel="festival",
                **roles,
                rules=read_rules(prepared / "rules.json"),
                layout=prepared / "layout.json",
                policy_key="ext_quota",
                policy_version="1",
                partner_ids=(partner,),
                revision="festival-v1",
                extra_check=travel,
            )
            yield sdk, roles["reader"], journal

    def request(files, base=None, **options):
        return dict(
            files=files,
            decisions={k: lead["prov"]["decision_id"] for k in files},
            expected_release_id=base,
            valid_on=date(2026, 5, 1),
            **options,
        )

    start = request(
        capture(sorted(ROOT.glob("*.csv")), "festival-1"),
        partners={"ext_tour:T1": (partner,), "ext_tourexpense:E4": (partner,)},
    )
    with connect() as (sdk, reader, journal):
        assert sdk.preview(
            start["files"], expected_release_id=None, partners=start["partners"]
        ) == {"added": 33, "updated": 0, "retained": 0, "total": 33}
        assert sdk.pending() is None
        first = sdk.deliver("festival-1", **start)
        assert len(first.bindings) == 33 and sdk.pending() is None
        original = confirm(db, reader, oid, first, partner)

    patch = []
    for name, changes in [
        ("quotas.csv", "Q1,S1,касса,130\nQ6,S1,пресса,20\n"),
        ("costs.csv", "E4,T2,проезд,150\nE6,T2,прочее,50\n"),
    ]:
        path = tmp_path / name
        header = (ROOT / name).read_text(encoding="utf-8").splitlines()[0]
        path.write_text(header + "\n" + changes, encoding="utf-8")
        patch.append(path)

    def revise(sdk):
        return sdk.deliver(
            "festival-2",
            **request(
                capture(patch, "festival-2"),
                first.release_id,
                additions={"ext_quota:Q6", "ext_tourexpense:E6"},
            ),
        )

    original_activate = pub.activate_release

    def disconnected(*args, **kwargs):
        original_activate(*args, **kwargs)
        raise ConnectionError("lost confirmation after commit")

    with connect() as (sdk, reader, journal), monkeypatch.context() as stub:
        assert sdk.preview(
            capture(patch, "festival-2"),
            expected_release_id=first.release_id,
            additions={"ext_quota:Q6", "ext_tourexpense:E6"},
        ) == {"added": 2, "updated": 2, "retained": 31, "total": 35}
        stub.setattr(pub, "activate_release", disconnected)
        with pytest.raises(ConnectionError, match="lost confirmation"):
            revise(sdk)
    with connect() as (sdk, reader, journal):
        # The database may be ahead of the journal after the response is lost.
        pending = sdk.pending()
        live = pub.read_active_release(
            reader.connection, reader.token, oid, "festival", exact=True
        )
        assert (
            pending is not None and pending.release_id == live["id"] != first.release_id
        )
        # A retry cannot silently replace the submitted quotas with different values.
        quota = patch[0]
        saved = quota.read_bytes()
        quota.write_bytes(saved.replace(b"130", b"129"))
        with pytest.raises(ContractError):
            revise(sdk)
        quota.write_bytes(saved)
        for path in patch:
            path.rename(path.with_suffix(".offline"))
        second = sdk.resume()
        for path in patch:
            path.with_suffix(".offline").rename(path)
        assert len(second.bindings) == 35 and sdk.pending() is None
        assert journal.bindings(oid, "festival", first.release_id) == first.bindings
        assert journal.bindings(oid, "festival", second.release_id) == second.bindings
        backup = tmp_path / "recovered.sqlite"
        journal.backup(backup)
        recovered = Journal(backup, namespace="festival")
        assert recovered.bindings(oid, "festival", second.release_id) == second.bindings
        assert recovered.bindings(oid, "festival", first.release_id) == first.bindings
        assert second.release_id != first.release_id
        for key, binding in first.bindings.items():
            now = second.bindings[key]
            assert binding["entity_id"] == now["entity_id"]
            assert (binding["version_id"] != now["version_id"]) == (
                key in {"ext_quota:Q1", "ext_tourexpense:E4"}
            )
        patch.reverse()
        assert revise(sdk).release_id == second.release_id
        current = confirm(db, reader, oid, second, partner)
        delta = compare_releases(original, current)
        assert (
            len(delta["changed"]) == len(delta["added"]) == 2
            and not delta["removed"]
            and not delta["conflicts"]
        )
        assert {tuple(row["fields"]) for row in delta["changed"]} == {
            ("tickets",),
            ("amount",),
        }
        assert (
            pub.read_release(
                reader.connection, reader.token, first.release_id, exact=True
            )["entries"]
            == original["entries"]
        )
        assert pub.verify_release(reader.connection, reader.token, first.release_id)[
            "receipt_snapshot_verified"
        ]
        with db.admin() as owner:
            assert (
                owner.execute(
                    "SELECT COUNT(*) FROM ext.revision WHERE organization_id=%s", (oid,)
                ).fetchone()[0]
                == 37
            )
