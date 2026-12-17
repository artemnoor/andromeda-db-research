"""Independent re-audit tests: pinned source, reproducibility, provenance and ORM contract.

Covers original findings F-10, F-11, F-12, F-13, F-19 using the pinned public
BMSTU slice (commit 70d780f) and a disposable PostgreSQL 16.12 cluster.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg.types.json import Jsonb

import reauditlib as L
import reaudit_helpers as H


def _err(fn):
    exc = H.error_of(fn)
    assert exc is not None, "expected database error"
    return exc


def _txt(exc):
    return ((exc.diag.message_primary or "") + " " + (exc.diag.message_detail or ""))


def test_f10_f19_pinned_source_lf_crlf_tamper_and_portability(tmp_path):
    root = L.product_root()
    backend = root / "backend" / "db_v2"
    sys.path.insert(0, str(backend))
    from andromeda_db2.adapters.bmstu import (
        PINNED_FILES, SOURCE_REVISION, SourceIntegrityError, load_bundle,
    )
    # Pinned constants equal SHA-256 of canonical LF git blobs at pinned commit.
    blobs = {}
    for rel, pinned in PINNED_FILES.items():
        blob = subprocess.check_output(
            ["git", "show", f"{SOURCE_REVISION}:{rel}"], cwd=str(root)
        )
        blobs[rel] = blob
        assert b"\r" not in blob, rel
        assert hashlib.sha256(blob).hexdigest() == pinned, rel
        wt = (root / rel).read_bytes()
        # Fresh clone is canonical LF; any CRLF working copy must normalize identically.
        normalized = wt.replace(b"\r\n", b"\n") if b"\r" in wt else wt
        assert hashlib.sha256(normalized).hexdigest() == pinned, rel
    lf_root = tmp_path / "lf"
    crlf_root = tmp_path / "crlf"
    lone_root = tmp_path / "lone"
    tamper_root = tmp_path / "tamper"
    for rel, blob in blobs.items():
        for base, data in (
            (lf_root, blob),
            (crlf_root, blob.replace(b"\n", b"\r\n")),
            (lone_root, blob),
            (tamper_root, blob),
        ):
            dest = base / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    # Lone CR must be rejected even if hash would otherwise be normalized.
    lone_target = lone_root / "backend/data/bmstu-2026/data/universities.jsonl"
    lone_target.write_bytes(lone_target.read_bytes() + b"\r")
    with pytest.raises(SourceIntegrityError) as exc:
        load_bundle(lone_root, strict_git=False)
    assert "lone CR" in str(exc.value)
    # Any content change is rejected.
    tamper_target = tamper_root / "backend/data/bmstu-2026/data/universities.jsonl"
    tamper_target.write_bytes(tamper_target.read_bytes() + b"\n")
    with pytest.raises(SourceIntegrityError) as exc:
        load_bundle(tamper_root, strict_git=False)
    assert "source digest mismatch" in str(exc.value)
    original = load_bundle(root, strict_git=False)
    lf_bundle = load_bundle(lf_root, strict_git=False)
    crlf_bundle = load_bundle(crlf_root, strict_git=False)
    assert original.bundle_digest == lf_bundle.bundle_digest == crlf_bundle.bundle_digest
    assert original.file_hashes == lf_bundle.file_hashes == crlf_bundle.file_hashes
    assert original.rows == lf_bundle.rows == crlf_bundle.rows
    assert original.taxonomies == lf_bundle.taxonomies == crlf_bundle.taxonomies
    # Git attributes pin LF for the two Python taxonomy sources.
    gitattributes = (root / ".gitattributes").read_text(encoding="utf-8")
    assert "classification/taxonomy.py text eol=lf" in gitattributes
    assert "ontology/discipline.py text eol=lf" in gitattributes
    # F-19: no local workstation path dependency in db_v2 tests/helpers.
    test_src = (backend / "tests/test_m5_import.py").read_text(encoding="utf-8")
    helpers_src = (backend / "tests/helpers.py").read_text(encoding="utf-8")
    assert "D:\\andromeda-product-stage05" not in test_src
    assert "D:\\andromeda-stage04-lab" not in helpers_src
    assert "default_product_root" in test_src or "product_root" in test_src
    # Scan db_v2 application/tests for runtime absolute local paths; only explicit
    # negative assertion literals in the portability test are allowed.
    bad = []
    for p in backend.rglob("*"):
        if p.suffix not in {".py", ".sql", ".md", ".toml", ".ini"} or not p.is_file():
            continue
        if "__pycache__" in p.parts or ".pytest_cache" in p.parts:
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            if any(tok in line for tok in ("D:\\andromeda", "C:\\Users\\", "/Users/", "/home/")):
                if "not in" in line or "assert" in line and "D:\\andromeda" in line:
                    continue
                bad.append((str(p.relative_to(root)), i, line.strip()[:160]))
    assert bad == [], bad


def _import_bmstu_and_publish(db, product_root, release_key):
    sys.path.insert(0, str(product_root / "backend" / "db_v2"))
    from andromeda_db2.adapters.bmstu import (
        BMSTU_ORGANIZATION_ID, SOURCE_REVISION, import_academic_slice, load_bundle,
    )
    org_id = BMSTU_ORGANIZATION_ID
    roles = db.setup_org_roles(
        org_id, label="reaudit-repro", permissions={
            "importer": ["ingest"], "editor": ["edit", "publish"],
            "reviewer": ["decide"], "reader": ["read"],
        },
    )
    org = {"org_id": org_id, "roles": roles}
    with db.connect("importer", autocommit=True) as imp, \
         db.connect("editor", autocommit=True) as ed, \
         db.connect("reviewer", autocommit=True) as rev:
        report = import_academic_slice(
            product_root=product_root,
            importer_conn=imp, importer_token=roles["importer"]["token"],
            editor_conn=ed, editor_token=roles["editor"]["token"],
            reviewer_conn=rev, reviewer_token=roles["reviewer"]["token"],
            org_id=org_id, activate_reader=False,
        )
    refs = [(c["kind"], c["ref"]) for c in report["components"]]
    published = H.publish_release(
        db, org, refs, key=release_key, activate=False,
        editor_token=roles["editor"]["token"],
        reviewer_token=roles["reviewer"]["token"],
        decision_org_id=org_id,
    )
    bundle = load_bundle(product_root, strict_git=False)
    return {
        "db": db, "org_id": org_id, "roles": roles, "report": report,
        "refs": refs, "published": published, "bundle": bundle,
        "source_revision": SOURCE_REVISION,
    }


def test_f11_f12_reproducible_import_receipts_and_provenance_trace(audit_env):
    product_root = L.product_root()
    d1 = _import_bmstu_and_publish(audit_env.new_db(), product_root, "reaudit-repro-1")
    d2 = _import_bmstu_and_publish(audit_env.new_db(), product_root, "reaudit-repro-2")
    for d in (d1, d2):
        report = d["report"]
        counts = report["counts"]
        assert counts["source_rows_total"] == 410
        assert counts["canonical_total"] == 389
        assert counts["quarantined_total"] == 21
        assert counts["quarantine_by_reason"] == {"missing_program_reference": 21}
        assert counts["external_identifiers"] == 390
        assert counts["relations"] == 226
        assert counts["observations_total"] == 410
        assert counts["taxonomies"]["bmstu-subject-domain-16"]["category_count"] == 16
        assert counts["taxonomies"]["taxonomy-22"]["category_count"] == 22
        assert counts["provenance"] == {"claims": 1459, "evidence_links": 1459, "accepted_facts": 1459}
        assert len(d["refs"]) == 1479
        val = d["published"]["validation"]
        assert val["status"] == "passed", val
        assert val["entry_count"] == 1479
        assert val["coverage_kind"] == "full"
        with d["db"].admin() as admin:
            q = lambda sql, *p: admin.execute(sql, p).fetchone()[0]
            assert q("SELECT count(*) FROM core.organization") == 1
            assert q("SELECT count(*) FROM core.org_unit") == 77
            assert q("SELECT count(*) FROM prg.direction") == 53
            assert q("SELECT count(*) FROM prg.program") == 152
            assert q("SELECT count(*) FROM prg.profile") == 152
            assert q("SELECT count(*) FROM prg.implementation") == 106
            assert q("SELECT count(*) FROM core.org_relation") == 226
            assert q("SELECT count(*) FROM ing.quarantine_item") == 21
            assert q("SELECT count(*) FROM prv.observation") == 412
            assert q("SELECT count(*) FROM cls.taxonomy") == 2
            assert q("SELECT count(*) FROM cls.taxonomy_category") == 38
            assert q("SELECT count(*) FROM idn.external_identifier") == 390
            assert q("SELECT count(*) FROM prv.claim") == 1459
            assert q("SELECT count(*) FROM prv.evidence_link") == 1459
            assert q("SELECT count(*) FROM prv.accepted_fact") == 1459
            for table in ("prv.source", "prv.source_artifact", "prv.document",
                          "prv.document_edition", "prv.document_fragment",
                          "prv.observation", "prv.claim", "prv.evidence_link"):
                assert q(f"SELECT count(*) FROM {table} WHERE organization_id IS NULL") == 0, table
            # Every accepted receipt has a complete claim/evidence/observation chain.
            chain_ok = q(
                """SELECT count(*) FROM prv.accepted_fact af
                   WHERE af.status='accepted'
                     AND EXISTS (SELECT 1 FROM prv.accepted_fact_claim ac WHERE ac.accepted_fact_id=af.id)
                     AND NOT EXISTS (
                       SELECT 1 FROM prv.accepted_fact_claim ac
                       JOIN prv.claim c ON c.id=ac.claim_id
                       LEFT JOIN prv.observation o ON o.id=c.observation_id
                       WHERE ac.accepted_fact_id=af.id AND (
                         c.subject_kind <> af.canonical_target_kind
                         OR c.subject_id <> af.canonical_target_id
                         OR c.predicate <> af.predicate
                         OR c.organization_id IS DISTINCT FROM af.organization_id
                         OR c.claim_status NOT IN ('candidate','accepted')
                         OR o.id IS NULL OR o.extraction_status <> 'ok'
                         OR o.organization_id IS DISTINCT FROM af.organization_id
                         OR NOT EXISTS (
                           SELECT 1 FROM prv.evidence_link el
                            WHERE el.claim_id=c.id AND el.observation_id=c.observation_id
                              AND el.organization_id=af.organization_id
                              AND el.availability_status='available')
                         OR prv.claim_value_json(c.id) IS DISTINCT FROM
                            prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate)
                       )
                     )
                     AND af.value_digest = prv.json_digest(
                         prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate))
                """
            )
            assert chain_ok == 1459, chain_ok
            # Round-trip check on real DB contents.
            from andromeda_db2.adapters.bmstu import roundtrip_check
            rt = roundtrip_check(admin, d["org_id"], d["bundle"], report)
            assert rt["ok"] is True and rt["errors"] == [] and rt["checked"] == 1096, rt
            # Trace representative receipts from source line to canonical value.
            raw_rows = {}
            for family, rel in __import__(
                "andromeda_db2.adapters.bmstu", fromlist=["DATA_PATHS"]
            ).DATA_PATHS.items():
                text = (product_root / rel).read_text(encoding="utf-8-sig")
                raw_rows[family] = text.splitlines()
            trace = admin.execute(
                """SELECT af.canonical_target_kind, af.canonical_version_id, af.canonical_target_id,
                          af.predicate, af.organization_id, af.decision_id, af.value_digest,
                          c.id, c.observation_id, o.raw_value, f.locator_value,
                          o.dataset_name, o.extraction_status,
                          a.payload, a.sha256, s.organization_id, s.id,
                          d.status, d.decision_kind, d.organization_id,
                          prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate),
                          prv.claim_value_json(c.id), c.subject_id, c.subject_kind,
                          prv.json_digest(prv.canonical_value(af.canonical_target_kind, af.canonical_version_id, af.predicate))
                     FROM prv.accepted_fact af
                     JOIN prv.accepted_fact_claim ac ON ac.accepted_fact_id=af.id
                     JOIN prv.claim c ON c.id=ac.claim_id
                     JOIN prv.observation o ON o.id=c.observation_id
                     JOIN prv.document_fragment f ON f.id=o.fragment_id
                     JOIN prv.source_artifact a ON a.id=o.artifact_id
                     JOIN prv.source s ON s.id=a.source_id
                     JOIN gov.editorial_decision d ON d.id=af.decision_id
                    WHERE af.canonical_target_kind='program' AND af.predicate='program.name'
                    ORDER BY af.id LIMIT 1""",
            ).fetchone()
            assert trace is not None
            (kind, version_id, target_id, predicate, af_org, dec_id, digest, claim_id, obs_id,
             raw_value, locator, dataset, ext_status, payload, sha, src_org, src_id,
             dec_status, dec_kind, dec_org, canonical_value, claim_value, subj_id, subj_kind,
             expected_digest) = trace
            assert str(af_org) == d["org_id"] and str(dec_org) == d["org_id"]
            assert dec_status == "effective" and dec_kind == "accept"
            assert ext_status == "ok" and str(src_org) == d["org_id"]
            assert subj_kind == kind and str(subj_id) == str(target_id)
            assert claim_value == canonical_value
            assert digest == expected_digest
            assert hashlib.sha256(payload).hexdigest() == sha
            assert dataset.startswith("bmstu-2026:")
            family = dataset.split(":", 1)[1]
            assert raw_rows[family][int(locator) - 1] == raw_value
            # Quarantine rows remain explicit with source line and no canonical implementation.
            qrow = admin.execute(
                """SELECT count(*) FROM ing.quarantine_item WHERE reason='missing_program_reference'"""
            ).fetchone()[0]
            assert qrow == 21
            # Unknowns preserved explicitly.
            assert q("SELECT count(*) FROM prg.implementation_version WHERE study_form IS NULL AND study_form_status='not_stated'") == 53
            assert q("SELECT count(*) FROM prg.implementation_version WHERE language IS NULL AND language_status='not_stated'") == 106
            assert q("SELECT count(*) FROM prg.implementation_version WHERE standard_state='unverified' AND standard_id IS NULL") == 106
            assert q("SELECT count(*) FROM core.org_relation WHERE relation_kind='administrative_subordination' AND target_unknown=true AND to_id IS NULL") == 77
            # Canonical snapshot digest excluding recorded_at/provenance.
            d["snapshot_digest"] = admin.execute(
                """SELECT prv.json_digest(jsonb_agg(pub.manifest_content(e.component_kind,e.row_version_ref)
                       ORDER BY e.component_kind,e.row_version_ref))
                   FROM pub.release_manifest_entry e WHERE e.release_id=%s::uuid""",
                (d["published"]["release_id"],),
            ).fetchone()[0]
            d["quarantine_digest"] = admin.execute(
                """SELECT prv.json_digest(jsonb_agg(jsonb_build_object(
                       'family',family,'line',source_line,'key',external_key,'reason',reason,
                       'payload',raw_payload) ORDER BY family,source_line,external_key))
                   FROM ing.quarantine_item"""
            ).fetchone()[0]
            d["extid_digest"] = admin.execute(
                """SELECT prv.json_digest(jsonb_agg(jsonb_build_object(
                       'scheme',scheme,'issuer',issuer,'type',entity_type,'value',value,
                       'subject_kind',subject_kind,'subject_id',subject_id,'scope',organization_scope_id,
                       'resolution',resolution_kind) ORDER BY value,subject_kind,subject_id))
                   FROM idn.external_identifier"""
            ).fetchone()[0]
            d["recorded_at_min"] = admin.execute("SELECT min(recorded_at) FROM prv.observation").fetchone()[0]
    # Compare two independent imports.
    assert d1["report"]["bundle_digest"] == d2["report"]["bundle_digest"]
    assert d1["refs"] == d2["refs"]
    assert d1["published"]["validation"]["manifest_digest"] == d2["published"]["validation"]["manifest_digest"]
    assert d1["report"]["counts"] == d2["report"]["counts"]
    assert d1["snapshot_digest"] == d2["snapshot_digest"]
    assert d1["quarantine_digest"] == d2["quarantine_digest"]
    assert d1["extid_digest"] == d2["extid_digest"]
    # Recorded timestamps differ while content digest is identical.
    assert d1["recorded_at_min"] != d2["recorded_at_min"]
    # Published digest is reproduced from the pinned source under the new deterministic contract.
    assert d1["published"]["validation"]["manifest_digest"] == (
        "64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0"
    )
    assert d1["report"]["bundle_digest"] == (
        "2f69c714eb3374bb15dcb489f5162878348a8dd8d52b9fb62ef975a58d73d3bf"
    )
    # Digest composition: manifest_content excludes recorded_at but keeps substantive fields.
    with d1["db"].admin() as admin:
        entry = admin.execute(
            """SELECT e.component_kind, e.row_version_ref, pub.manifest_content(e.component_kind,e.row_version_ref),
                      pub.canonical_entry(e.component_kind,e.row_version_ref)
                 FROM pub.release_manifest_entry e WHERE e.release_id=%s::uuid
                  AND e.component_kind='program' LIMIT 1""",
            (d1["published"]["release_id"],),
        ).fetchone()
        kind, ref, content, canonical = entry
        assert "recorded_at" in canonical
        assert "recorded_at" not in content
        assert content.get("fields") == canonical.get("fields")
        assert "observation_id" not in content and "decision_id" not in content


def test_f13_orm_schema_contract_and_alembic_guard(fresh_db):
    db = fresh_db
    root = L.product_root()
    backend = root / "backend" / "db_v2"
    sys.path.insert(0, str(backend))
    from alembic.autogenerate import compare_metadata
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import create_engine
    from sqlalchemy.dialects import postgresql
    from andromeda_db2.migrations.autogen import include_object
    from andromeda_db2.models import Base
    contract_path = backend / "andromeda_db2/models/schema-contract.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    assert contract["schema_authority"] == "sql_migrations"
    assert contract["create_all_policy"] == "forbidden_for_deployment"
    assert contract["migration_chain"] == [
        "0001_foundation", "0002_org_core", "0003_academic",
        "0004_identity_provenance", "0005_publication", "0006_remediation",
    ]
    assert contract["alembic_autogenerate"]["include_object"].endswith("autogen.include_object")
    for key in ("check_constraints", "unique_constraints", "indexes",
                "foreign_keys", "triggers_functions", "rls"):
        assert key in contract["sql_managed_exceptions"], key
    # Application code must not create deployment schema through metadata.create_all.
    for source in (backend / "andromeda_db2").rglob("*.py"):
        assert "create_all(" not in source.read_text(encoding="utf-8"), source
    app_schemas = ["gov", "ing", "idn", "prv", "core", "cls", "prg", "pub"]
    model_tables = {(t.schema, t.name): t for t in Base.metadata.tables.values()}
    dialect = postgresql.dialect()
    def norm(v: str) -> str:
        v = v.lower().strip().replace("character varying", "varchar")
        v = v.replace("character(", "char(").replace(" with time zone", "tz")
        v = v.replace("timestamp without time zone", "timestamp").replace(" ", "")
        return "varchar(63)" if v == "name" else v
    with db.admin() as conn:
        db_cols = {}
        for schema, table, col, typ, notnull in conn.execute(
            """SELECT n.nspname,c.relname,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull
                 FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid
                 JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
                  AND n.nspname = ANY(%s::text[]) ORDER BY 1,2,3""",
            (app_schemas,),
        ).fetchall():
            db_cols.setdefault((schema, table), {})[col] = (norm(typ), bool(notnull))
        db_constraints = set()
        for schema, table, contype, cols, ref_schema, ref_table in conn.execute(
            """SELECT n.nspname,c.relname,pc.contype::text,
                      array_agg(a.attname ORDER BY k.ord), rn.nspname, rc.relname
                 FROM pg_constraint pc JOIN pg_class c ON c.oid=pc.conrelid
                 JOIN pg_namespace n ON n.oid=c.relnamespace
                 LEFT JOIN pg_class rc ON rc.oid=pc.confrelid
                 LEFT JOIN pg_namespace rn ON rn.oid=rc.relnamespace
                 LEFT JOIN LATERAL unnest(pc.conkey) WITH ORDINALITY AS k(attnum,ord) ON true
                 LEFT JOIN pg_attribute a ON a.attrelid=pc.conrelid AND a.attnum=k.attnum
                WHERE n.nspname = ANY(%s::text[]) AND pc.contype IN ('p','u','f')
                GROUP BY n.nspname,c.relname,pc.contype,pc.oid,rn.nspname,rc.relname""",
            (app_schemas,),
        ).fetchall():
            db_constraints.add((schema, table, contype, tuple(cols), ref_schema, ref_table))
    assert set(db_cols) == set(model_tables)
    from sqlalchemy import CheckConstraint, ForeignKeyConstraint, PrimaryKeyConstraint, UniqueConstraint
    for key, table in model_tables.items():
        model_cols = {
            c.name: (norm(c.type.compile(dialect=dialect)), not c.nullable)
            for c in table.columns
        }
        assert set(model_cols) == set(db_cols[key]), (key, set(model_cols) ^ set(db_cols[key]))
        for name, spec in model_cols.items():
            assert spec == db_cols[key][name], (key, name, spec, db_cols[key][name])
        for con in table.constraints:
            if isinstance(con, CheckConstraint):
                raise AssertionError(f"ORM CheckConstraint violates SQL-authority contract: {key} {con.name}")
            if isinstance(con, ForeignKeyConstraint):
                cols = tuple(c.name for c in con.columns)
                ref_table = con.elements[0].column.table
                assert any(
                    k[0] == key[0] and k[1] == key[1] and k[2] == "f" and k[3] == cols
                    and k[4] == ref_table.schema and k[5] == ref_table.name
                    for k in db_constraints
                ), (key, "FK", cols)
            elif isinstance(con, UniqueConstraint):
                cols = tuple(c.name for c in con.columns)
                assert any(k[0] == key[0] and k[1] == key[1] and k[2] == "u" and k[3] == cols
                           for k in db_constraints), (key, "UNIQUE", cols)
            elif isinstance(con, PrimaryKeyConstraint):
                cols = tuple(c.name for c in con.columns)
                assert any(k[0] == key[0] and k[1] == key[1] and k[2] == "p" and k[3] == cols
                           for k in db_constraints), (key, "PK", cols)
    engine = create_engine(
        "postgresql+psycopg://",
        creator=lambda: psycopg.connect(db.admin_dsn),
        future=True,
    )
    try:
        with engine.connect() as conn:
            mc = MigrationContext.configure(
                conn, opts={"include_schemas": True, "include_object": include_object, "compare_type": True}
            )
            diff = compare_metadata(mc, Base.metadata)
            assert diff == [], diff
    finally:
        engine.dispose()
