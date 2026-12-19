"""Use normal role connections to simulate a missing adapter attachment."""

from contextlib import contextmanager

import psycopg
import pytest
from andromeda_db2.adapters.bmstu import BMSTU_ORGANIZATION_ID
from andromeda_db2.intake import BoundRun
from auth_helpers import setup_org_roles

from import_session import bmstu_attempt


def test_unattached_bmstu_then_recovery(db, monkeypatch):
    org = BMSTU_ORGANIZATION_ID
    roles = setup_org_roles(db, org, ingest=True, edit=True, decide=True, read=True)
    with bmstu_attempt(db, roles, org, "ac09-unattached") as (run, c):
        with monkeypatch.context() as m:

            class Detached:
                def __init__(self, connection):
                    self.connection = connection
                    self.execute = connection.execute

                @contextmanager
                def transaction(self):
                    with self.connection.transaction():
                        yield self.connection

            m.setattr(
                BoundRun, "writer", lambda _, connection, *args: Detached(connection)
            )
            with pytest.raises(
                psycopg.errors.CheckViolation, match="ingestion_effect_mismatch"
            ):
                run()
        assert c.execute(
            """SELECT status, (SELECT count(*) FROM ing.run_command),
                       (SELECT count(*) FROM ing.run_effect),
                       (SELECT count(*) FROM prv.accepted_fact),
                       (SELECT count(*) FROM ing.quarantine_item)
                  FROM ing.ingestion_run WHERE run_key='ac09-unattached'"""
        ).fetchall() == [("running", 0, 0, 1459, 21)]
        result = run()
        assert result["resumed"]
        effect = result["finish_result"]["receipt"]["effects"]
        assert effect["mutations"] == 0
        assert effect["distinct_inputs"]["canonical_total"] == 389
        assert effect["distinct_inputs"]["provenance"]["accepted_facts"] == 1459
        assert run()["finish_result"] == result["finish_result"]
        assert (effect["transactions"], effect["reuses"]) == (113, 11472)
