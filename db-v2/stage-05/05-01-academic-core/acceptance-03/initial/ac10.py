"""Run from backend/db_v2 with tests and . on PYTHONPATH, pytest -p conftest."""

from uuid import uuid4

import psycopg
import pytest
from remediation_helpers import add_full_dataset, make_org
from test_0512_isolation import _decision
from test_0513_identity import _program, _write
from test_m1_foundation import insert_grant


@pytest.mark.parametrize("kind", ["taxonomy_version", "taxonomy_category"])
def test_split_reserved_uuid_cannot_be_taken_by_another_owner(db, kind):
    org, other = make_org(db, "source"), make_org(db, "other")
    a, b = [add_full_dataset(db, o)["taxonomy"] for o in (org, other)]
    field = kind.split("_")[1]
    oid = other["org_id"]
    with db.admin() as c:
        sha = c.execute(
            "SELECT sha256 FROM prv.source_artifact WHERE id=%s",
            (other["prov"]["artifact_id"],),
        ).fetchone()[0]
        target = c.execute(
            "SELECT prv.deterministic_uuid(%s,%s)",
            (f"cls.create_{kind}:{oid}", f"claim:{field}"),
        ).fetchone()[0]
    with db.connect("editor", autocommit=True) as c:
        c.execute(
            """SELECT idn.split_identity(%s,%s,%s,%s,%s::uuid[],%s,
                '2026-12-15 00:00:00+00','reserve')""",
            (
                org["roles"]["editor"]["token"],
                org["org_id"],
                kind,
                a[field + "_id"],
                [str(target), str(uuid4())],
                _decision(db, org, "split"),
            ),
        )
        args = (
            other["roles"]["editor"]["token"],
            oid,
            b["taxonomy_id" if field == "version" else "version_id"],
            *((sha,) if field == "version" else ()),
            other["prov"]["observation_id"],
            other["prov"]["decision_id"],
        )
        sql = (
            """SELECT cls.create_taxonomy_version(%s,%s,%s,'v2',%s,
                p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'claim')"""
            if field == "version"
            else """SELECT cls.create_taxonomy_category(%s,%s,%s,'C2','Other','Definition',2,
                p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'claim')"""
        )
        with pytest.raises(psycopg.IntegrityError):
            assert c.execute(sql, args).fetchone()[0] == target


def test_nested_split_history(db):
    args, sibling, org = _program(db)
    with db.connect("editor", autocommit=True) as c:
        _write(c, args)
        targets = [str(uuid4()), str(uuid4())]
        c.execute(
            """SELECT idn.split_identity(%s,%s,'program',%s,%s::uuid[],%s,
                '2026-12-16 00:00:00+00','nested')""",
            (
                args["token"],
                args["oid"],
                args["target"],
                targets,
                _decision(db, org, "split"),
            ),
        )
    with db.connect("reader") as c:
        actual = c.execute(
            """SELECT idn.resolve_identity_targets_at_checked(%s,'program',%s,
                '2026-12-16 00:00:00+00')""",
            (org["roles"]["reader"]["token"], args["source"]),
        ).fetchone()[0]
        assert set(map(str, actual)) == {sibling, *targets}


def test_split_stale_replay(db):
    args, _, org = _program(db)
    with db.connect("editor", autocommit=True) as c:
        _write(c, args)
        c.execute(
            """SELECT idn.split_identity(%s,%s,'program',%s,%s::uuid[],%s,
                '2026-12-16 00:00:00+00','nested')""",
            (
                args["token"],
                args["oid"],
                args["target"],
                [uuid4(), uuid4()],
                _decision(db, org, "split"),
            ),
        )
        with pytest.raises(
            psycopg.errors.CheckViolation, match="split_target_not_active"
        ):
            _write(c, args)


def test_split_time_zone_replay(db):
    org = make_org(db, "zones")
    source = org["org_id"]
    params = (
        org["roles"]["editor"]["token"],
        source,
        source,
        [uuid4(), uuid4()],
        _decision(db, org, "split"),
    )
    sql = """SELECT idn.split_identity(%s,%s,'organization',%s,%s,%s,'2026-12-15 00:00:00+00','same')"""
    with db.connect("editor", autocommit=True) as c:
        c.execute("SET TIME ZONE 'UTC'")
        one = c.execute(sql, params).fetchone()[0]
        c.execute("SET TIME ZONE 'Asia/Tokyo'")
        assert c.execute(sql, params).fetchone()[0] == one


def test_backdated_merge_cannot_create_historical_cycle(db):
    org = make_org(db, "historical-cycle")
    ds = add_full_dataset(db, org, with_extra_program=True)
    a, b = ds["program"]["entity_id"], ds["program2"]["program_entity_id"]
    token, oid = org["roles"]["editor"]["token"], org["org_id"]
    sql = """SELECT idn.merge_identity(%s,%s,'program',%s,'program',%s,%s,%s::timestamptz,%s)"""
    with db.connect("editor", autocommit=True) as c:
        joined = c.execute(
            sql,
            (
                token,
                oid,
                a,
                b,
                _decision(db, org, "merge"),
                "2026-12-10 00:00:00+00",
                "first",
            ),
        ).fetchone()[0]
        c.execute(
            """SELECT idn.unmerge_identity(%s,%s,%s,%s,'2026-12-12 00:00:00+00','undo')""",
            (token, oid, joined["change_id"], _decision(db, org, "unmerge")),
        )
        opposite = (token, oid, b, a, _decision(db, org, "merge"))
        with pytest.raises(psycopg.errors.CheckViolation, match="cycle_detected"):
            c.execute(sql, (*opposite, "2026-12-11 00:00:00+00", "opposite"))
        assert (
            c.execute(
                sql, (*opposite, "2026-12-12 00:00:00+00", "opposite")
            ).fetchone()[0]["target_id"]
            == a
        )


def test_source_only_grant_cannot_read_merge_target(db):
    org = make_org(db, "read-scope")
    ds = add_full_dataset(db, org, with_extra_program=True)
    a, b = ds["program"]["entity_id"], ds["program2"]["program_entity_id"]
    oid = org["org_id"]
    with db.admin() as c:
        actor = db.create_actor(c, "source-only")
        insert_grant(
            c,
            organization_id=oid,
            actor_id=actor,
            permission="read",
            object_scope=f"explicit:identity:program:{a}",
        )
    token = db.issue_token_for("reader", actor, ["reader"], oid)
    with db.connect("reader", autocommit=True) as c:
        sql = "SELECT idn.canonical_identity_checked(%s,'program',%s)"
        assert str(c.execute(sql, (token, a)).fetchone()[0]) == a
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql, (token, b))
        with db.connect("editor", autocommit=True) as edit:
            edit.execute(
                """SELECT idn.merge_identity(%s,%s,'program',%s,'program',%s,%s,
                         '2026-12-10 00:00:00+00','merge')""",
                (
                    org["roles"]["editor"]["token"],
                    oid,
                    a,
                    b,
                    _decision(db, org, "merge"),
                ),
            )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql, (token, a))
