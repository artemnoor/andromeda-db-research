"""Run from research with product backend/db_v2 and tests on PYTHONPATH."""

# pytest discovers the product fixtures re-exported by this external test.
# ruff: noqa: F401, F811
import json

from conftest import db, pg_cluster, template_cluster
from test_0513_ingest import Intake


def test_unverified_counts(db):
    job = Intake(db)
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.admin() as c,
    ):

        def population():
            return c.execute(
                """select (select count(*) from core.campus_version),
                          (select count(*) from prv.claim)"""
            ).fetchone()

        before = population()
        rid = job.begin_bound(i)
        result = job.finish(
            e, rid, {"canonical_total": 999, "provenance": {"claims": 123}}, "succeeded"
        )
        assert job.begin(i) == dict(result, replayed=True)
        after = population()
        assert before == after
        other = job.begin_bound(i, "second")
        e.execute(
            """select core.create_campus(%s,%s,'A','known','A','A',
               NULL,NULL,'active',NULL,NULL,false,false,%s,%s,'test')""",
            (
                job.et,
                job.oid,
                job.org["prov"]["observation_id"],
                job.org["prov"]["decision_id"],
            ),
        )
        second = job.finish(e, other, {"canonical_total": 0}, "succeeded")
        print(
            json.dumps(
                {
                    "version": c.execute("show server_version_num").fetchone()[0],
                    "reported_first": result["counts"],
                    "first_campus_version_delta": after[0] - before[0],
                    "first_claim_delta": after[1] - before[1],
                    "reported_second": second["counts"],
                    "actual_campus_versions": c.execute(
                        "select count(*) from core.campus_version"
                    ).fetchone()[0],
                    "identical_queue_receipts": result["receipt"] == second["receipt"],
                },
                sort_keys=True,
            )
        )
