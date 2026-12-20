"""Synthetic reviewers for the CSV and Campus labs. No test fixture owns user data."""

from contextlib import contextmanager

from andromeda_db2.intake import claim_run


@contextmanager
def file_attempt(
    db, file, org, key, *, importer, importer_token, reviewer, reviewer_token
):
    """Attach the observation and explicit lab decision to the same attempt."""
    stored = file.store(importer, importer_token, org)
    args = (
        importer,
        importer_token,
        org,
        key,
        file.edition,
        file.digest,
        [stored.artifact_id],
    )
    with claim_run(*args) as run:
        assert run.result is None
        observation = stored.observe(run.writer(importer, importer_token, "ingest"))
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
                    [stored.artifact_id],
                    "review-" + key,
                ),
            )
            .fetchone()[0]
        )
        audit_capture(db, stored, observation, str(decision))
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
    with claim_run(*args) as replay:
        assert replay.result == sealed


def audit_capture(db, stored, observation, decision):
    """Independently verify database bytes and bindings against the input file."""
    file = stored.file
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
            (observation, stored.artifact_id, decision),
        ).fetchall()
    assert record == [
        (
            stored.source_id,
            file.supplier,
            str(stored.organization_id),
            file.payload,
            file.content_type,
            file.digest,
            "source",
            stored.source_id,
            file.dataset,
            file.name,
            file.edition,
            file.digest,
            "file",
            file.name,
            file.digest,
            file.payload,
            file.dataset,
            file.observed_at,
            file.digest,
            file.payload,
            [observation],
            [stored.artifact_id],
        )
    ]
