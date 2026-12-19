"""Synthetic upgrade probe using the product's disposable legacy fixture."""

from uuid import uuid4

import psycopg
import pytest
from remediation_helpers import add_full_dataset
from test_0512_isolation import _decision
from test_0513_identity import _program, _write
from test_remediation_migration_upgrade import _upgrade

pytest_plugins = ["test_0512_legacy"]


def test_ac10_upgrade(legacy):
    db = legacy
    _upgrade(db.migrator_dsn, db.database, "0011_hardening")
    args, sibling, org = _program(db)
    ds = add_full_dataset(db, org, label="earlier")
    targets = [uuid4(), uuid4()]
    campus = ds["campus"]["entity_id"]
    query = """SELECT idn.split_identity(%s,%s,'campus',%s,%s,%s,'2026-12-10 00:00:00+00','campus-key')"""
    params = (args["token"], args["oid"], campus, targets, _decision(db, org, "split"))
    with db.connect("editor", autocommit=True) as c:
        initial = _write(c, args)
        c.execute("SET TIME ZONE 'Asia/Tokyo'")
        reserved = c.execute(query, params).fetchone()[0]
    _upgrade(db.migrator_dsn, db.database, "head")
    with db.connect("editor", autocommit=True) as c:
        assert _write(c, args) == initial
        assert (
            _write(c, args | {"target": sibling, "name": "Sibling"})["entity_id"]
            == sibling
        )
        with pytest.raises(psycopg.errors.CheckViolation, match="idempotency_conflict"):
            _write(c, args | {"name": "Changed"})
        c.execute("SET TIME ZONE 'Asia/Tokyo'")
        assert c.execute(query, params).fetchone()[0] == reserved
        payload = (
            args["token"],
            args["oid"],
            campus,
            reserved["change_id"],
            targets[0],
            args["obs"],
            args["decision"],
        )
        create = """SELECT core.materialize_split_campus(%s,%s,%s,%s,%s,'East','known',
            NULL,NULL,NULL,NULL,'active',p_observation_id=>%s,p_decision_id=>%s)"""
        result = c.execute(create, payload).fetchone()[0]
        c.execute("SET TIME ZONE 'UTC'")
        assert c.execute(create, payload).fetchone()[0] == result
        assert result["entity_id"] == str(targets[0])
    with db.admin() as c:
        assert (
            c.execute(
                "SELECT count(*) FROM prg.program_version WHERE entity_id=%s",
                (args["target"],),
            ).fetchone()[0]
            == 1
        )
        assert not c.execute(
            "SELECT FROM core.campus WHERE id=%s", (targets[1],)
        ).fetchone()
