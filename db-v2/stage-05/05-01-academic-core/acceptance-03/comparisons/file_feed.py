"""Synthetic reviewers for the CSV and Campus labs. No test fixture owns user data."""

import hashlib
from contextlib import contextmanager

from andromeda_db2.extensions import render_json
from andromeda_db2.sources import claim_files


def typed_receipts(c, rid, *batches):
    """Match the exact source adapter receipts to the sealed extension subset."""
    expected = {
        str(receipt)
        for group in batches
        for row in group.values()
        for receipt in row["receipts"].values()
    }
    recorded, total = c.execute(
        """SELECT ARRAY(
           SELECT f.id::text FROM prv.accepted_fact f
            WHERE f.id=ANY(v.receipt_ids) AND left(f.canonical_target_kind,4)='ext_'
            ORDER BY f.id
        ),cardinality(v.receipt_ids)
        FROM pub.release_validation v WHERE v.release_id=%s AND validation_status='passed'""",
        (rid,),
    ).fetchone()
    assert total is not None and total >= len(recorded)
    assert len(recorded) == len(expected) and set(recorded) == expected
    return len(expected)


def mapping_revision(file, bundle, layout, *, namespace=None, known=None, prior=None):
    """Fingerprint exactly the schema, layout and external bindings used for this file."""
    if layout is None:
        (contract,) = bundle.contracts
    else:
        sheet = layout[file.name]
        (contract,) = (
            c
            for c in bundle.contracts
            if (c.kind, c.version) == (sheet["kind"], sheet["version"])
        )

    def targets(bindings):
        if bindings is None:
            return None
        return {
            key: None
            if receipt is None
            else [receipt["kind"], receipt["entity_id"], receipt["version_id"]]
            for key, receipt in bindings.items()
        }

    inputs = {
        "parser": "table-mapping-v1",
        "contract": contract.spec(),
        "layout": layout,
        "namespace": namespace,
        "known": targets(known),
        "prior": targets(prior),
    }
    digest = hashlib.sha256(render_json(inputs).encode("utf-8")).hexdigest()
    return f"{contract.kind}@{contract.version}:{digest}"


@contextmanager
def file_attempt(
    db, file, org, key, *, revision, importer, importer_token, reviewer, reviewer_token
):
    """Attach the observation and explicit lab decision to the same attempt."""
    args = (importer, importer_token, org, key, revision, {"sheet": file})
    with claim_files(*args) as (run, observations):
        assert run.result is None
        with db.admin() as audit:
            assert audit.execute(
                "SELECT source_revision FROM ing.ingestion_run WHERE id=%s",
                (run.run_id,),
            ).fetchone() == (revision,)
        evidence = observations["sheet"]
        observation = evidence.observation_id
        # Explicit test-only approval. The production SDK never manufactures decisions.
        decision = (
            run.writer(reviewer, reviewer_token, "decide")
            .execute(
                """SELECT gov.create_decision(%s,%s::uuid,'accept',%s::text[],
                 'Reviewed synthetic file',%s::text[],NULL,NULL,%s)""",
                (
                    reviewer_token,
                    org,
                    [observation],
                    [evidence.artifact_id],
                    "review-" + key,
                ),
            )
            .fetchone()[0]
        )
        audit_capture(db, file, org, evidence, str(decision))
        yield run, observation, str(decision)
        sealed = run.result
        assert sealed is not None
        ledger = sealed["receipt"]["effects"]["by_table"]
        for table in (
            "prv.observation",
            "prv.document_fragment",
            "gov.editorial_decision",
        ):
            assert ledger[table] == {"INSERT": 1}
    with claim_files(*args) as (replay, observations):
        assert replay.result == sealed and not observations


def audit_capture(db, file, org, evidence, decision):
    """Independently verify database bytes and bindings against the input file."""
    observation = evidence.observation_id
    with db.admin() as conn:
        record = conn.execute(
            """SELECT s.id::text, s.name, s.organization_id::text, a.payload, a.content_type,
                      a.sha256, d.issuer_kind, d.issuer_id::text, d.series, d.document_number,
                      ed.edition_label, ed.content_digest, f.locator_type, f.locator_value,
                      f.fragment_digest, convert_to(f.quoted_text,'UTF8'), o.dataset_name,
                      o.observed_at, o.raw_value_digest, convert_to(o.raw_value,'UTF8'),
                      dec.target_refs, dec.evidence_refs
                 FROM prv.observation o
                 JOIN prv.source_artifact a ON a.id=o.artifact_id
                 JOIN prv.source s ON s.id=a.source_id
                 JOIN prv.document_fragment f ON f.id=o.fragment_id AND f.artifact_id=a.id
                 JOIN prv.document_edition ed ON ed.id=f.edition_id
                 JOIN prv.document d ON d.id=ed.document_id
                 JOIN prv.edition_artifact ea ON ea.edition_id=ed.id AND ea.artifact_id=a.id
                 JOIN gov.editorial_decision dec ON dec.organization_id=o.organization_id
                WHERE o.id=%s AND a.id=%s AND dec.id=%s AND dec.decision_kind='accept'
                  AND ea.role='source_copy'""",
            (observation, evidence.artifact_id, decision),
        ).fetchall()
    assert record == [
        (
            evidence.source_id,
            file.supplier,
            str(org),
            file.payload,
            file.content_type,
            file.content_digest,
            "source",
            evidence.source_id,
            file.dataset,
            file.name,
            file.edition,
            file.content_digest,
            "file",
            file.name,
            file.content_digest,
            file.payload,
            file.dataset,
            file.observed_at,
            file.content_digest,
            file.payload,
            [observation],
            [evidence.artifact_id],
        )
    ]
