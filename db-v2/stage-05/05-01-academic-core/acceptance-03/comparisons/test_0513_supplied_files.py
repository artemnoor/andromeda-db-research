"""Replay each revision's documented file workflow with a changed observation."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from andromeda_db2 import sources
from andromeda_db2.intake import claim_run
from remediation_helpers import make_org


@contextmanager
def deliver(conn, token, org, source):
    """The driver adapts API shapes only. The six assertions below are shared."""
    if hasattr(sources, "claim_files"):
        with sources.claim_files(
            conn, token, org, "sample", source.edition, {"table": source}
        ) as (run, items):
            yield run, items["table"].observation_id if items else None
        return

    # As in the original e5ec12c example. The key covers the artifact bytes only.
    stored = source.store(conn, token, org)
    with claim_run(
        conn, token, org, "sample", source.edition, source.digest, [stored.artifact_id]
    ) as run:
        observation = None
        if run.result is None:
            observation = stored.observe(run.writer(conn, token, "ingest"))
        yield run, observation


@pytest.mark.parametrize("sealed", [False, True], ids=["open", "closed"])
@pytest.mark.parametrize("change", ["instant", "name", "dataset"])
def test_delivery_identity(db, sealed, change):
    org = make_org(db, "delivery")
    oid = org["org_id"]
    token = org["roles"]["importer"]["token"]
    file = sources.CapturedFile(
        name="data.csv",
        payload=b"id,value\r\n001,1\r\n",
        supplier="north",
        dataset="sample",
        edition="v1",
        observed_at=datetime(2026, 12, 12, tzinfo=UTC),
    )
    different = {
        "instant": replace(
            file, observed_at=file.observed_at + timedelta(microseconds=1)
        ),
        "name": replace(file, name="new.csv"),
        "dataset": replace(file, dataset="another"),
    }[change]
    with (
        db.connect("importer", autocommit=True) as importer,
        db.connect("editor", autocommit=True) as editor,
    ):
        with deliver(importer, token, oid, file) as (run, first):
            assert first is not None
            if sealed:
                result = run.finish(
                    editor,
                    org["roles"]["editor"]["token"],
                    "succeeded",
                    {"canonical_total": 0},
                )
        expected = "idempotency_conflict" if sealed else "incompatible_recovery"
        with (
            pytest.raises(psycopg.errors.CheckViolation, match=expected),
            deliver(importer, token, oid, different) as (retry, second),
        ):
            # On the older SDK these checks pin the wrong behavior before
            # pytest reports the missing refusal.
            if sealed:
                assert retry.result == result and second is None
            else:
                assert retry.resumed and second and second != first
        with db.admin() as conn:
            assert conn.execute(
                "SELECT count(*) FROM prv.observation WHERE id<>%s AND dataset_name IN ('sample','another')",
                (first,),
            ).fetchone() == (0,)
