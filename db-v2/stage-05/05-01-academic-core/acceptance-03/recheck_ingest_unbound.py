"""Use normal role connections to simulate a missing adapter attachment."""

import psycopg
import pytest
from andromeda_db2.adapters.bmstu import BMSTU_ORGANIZATION_ID, import_academic_slice
from andromeda_db2.intake import BoundRun
from auth_helpers import setup_org_roles


def test_unattached_bmstu_then_recovery(db, monkeypatch):
    org = BMSTU_ORGANIZATION_ID
    roles = setup_org_roles(db, org, ingest=True, edit=True, decide=True, read=True)
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.admin(autocommit=True) as c,
    ):

        def run():
            return import_academic_slice(
                product_root=None,
                importer_conn=i,
                importer_token=roles["importer"]["token"],
                editor_conn=e,
                editor_token=roles["editor"]["token"],
                reviewer_conn=r,
                reviewer_token=roles["reviewer"]["token"],
                org_id=org,
                run_key="ac09-unattached",
            )

        with monkeypatch.context() as m:
            m.setattr(BoundRun, "writer", lambda _, connection, *args: connection)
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
        assert (effect["transactions"], effect["reuses"]) == (5079, 11472)
