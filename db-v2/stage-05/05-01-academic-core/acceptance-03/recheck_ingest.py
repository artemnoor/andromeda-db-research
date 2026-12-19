"""AC09, synthetic cases on PostgreSQL 16.12 using product fixtures."""

import psycopg
import pytest
from andromeda_db2.intake import RunWriter, claim_run
from auth_helpers import seed_provenance
from test_0513_identity import _program, _write
from test_0513_ingest import Intake
from test_0513_intake import campus


def test_cross_run_quarantine(db):
    job = Intake(db)
    with db.connect("importer", autocommit=True) as i:
        a, b = [job.begin_bound(i, k) for k in ("a", "b")]
        writer = RunWriter(i, job.it, job.oid, a, "ingest")
        with pytest.raises(psycopg.IntegrityError):
            job.put(writer, b, 1)
        job.put(writer, a, 1)


def test_wrong_run_artifact_on_split_replay(db):
    args, _, org = _program(db)
    outside = seed_provenance(db, args["oid"], org["roles"], label="outside")
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
    ):
        first = _write(e, args)
        with (
            claim_run(
                i,
                org["roles"]["importer"]["token"],
                args["oid"],
                "typed",
                "r1",
                "e" * 64,
                [outside["artifact_id"]],
            ) as run,
            pytest.raises(psycopg.errors.CheckViolation, match="artifact"),
            run.writer(e, args["token"], "edit").transaction() as bound,
        ):
            assert _write(bound, args) == first


def test_reused_split_on_second_run(db):
    args, _, org = _program(db)
    with db.admin() as c:
        artifact_id = c.execute(
            "SELECT artifact_id FROM prv.observation WHERE id=%s", (args["obs"],)
        ).fetchone()[0]
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
    ):
        first = _write(e, args)
        with claim_run(
            i,
            org["roles"]["importer"]["token"],
            args["oid"],
            "typed",
            "r1",
            "e" * 64,
            [artifact_id],
        ) as run:
            with run.writer(e, args["token"], "edit").transaction() as bound:
                assert _write(bound, args) == first
            proof = run.finish(e, args["token"], "succeeded", {})["receipt"]["effects"]
            assert proof["distinct_inputs"]["canonical_total"] == 1


def test_counter_contract(db):
    job = Intake(db)
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
    ):
        rid = job.begin_bound(i)
        campus(RunWriter(e, job.et, job.oid, rid, "edit"), job)
        with pytest.raises(psycopg.errors.CheckViolation):
            job.finish(
                e,
                rid,
                {
                    "canonical_total": 1,
                    "external_identifiers": 999,
                    "implementation_units": 999,
                    "relations": 999,
                },
            )
