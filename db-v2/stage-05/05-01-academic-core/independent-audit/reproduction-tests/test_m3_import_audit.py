"""Independent M3 real BMSTU import verification (synthetic/approved public bundle)."""
from __future__ import annotations

import hashlib
import json
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg

import auditlib as L


def test_real_bmstu_import_roundtrip_control_rows_and_fresh_clone_hash_issue(fresh_db, tmp_path):
    db = fresh_db
    root = L.product_root()
    sys.path.insert(0, str(root / "backend" / "db_v2"))
    from andromeda_db2.adapters.bmstu import (
        BMSTU_ORGANIZATION_ID,
        DATA_PATHS,
        PINNED_FILES,
        SOURCE_REVISION,
        import_academic_slice,
        load_bundle,
        roundtrip_check,
    )

    # 1) Independent source file verification against bytes stored in the pinned commit.
    pin = "70d780f3d0c59f3ca2b6b8428136d039af93cfd7"
    mismatched_blobs = []
    for rel, pinned in PINNED_FILES.items():
        blob = subprocess.check_output(["git", "show", f"{pin}:{rel}"], cwd=root)
        blob_hash = hashlib.sha256(blob).hexdigest()
        if blob_hash != pinned:
            mismatched_blobs.append((rel, pinned, blob_hash))
        # working tree hash
        wt_hash = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        assert wt_hash == pinned, f"working tree file does not match adapter pinned constant: {rel}"
    assert {rel for rel, _, _ in mismatched_blobs} == {
        "backend/services/api/src/andromeda_api/application/classification/taxonomy.py",
        "backend/domain/src/andromeda_ontology/ontology/discipline.py",
    }, mismatched_blobs
    # Simulate a clean checkout with core.autocrlf=false (LF blobs as stored in git).
    lf_root = tmp_path / "lf_clone"
    for rel in PINNED_FILES:
        blob = subprocess.check_output(["git", "show", f"{pin}:{rel}"], cwd=root)
        dest = lf_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(blob)
    try:
        load_bundle(lf_root, strict_git=False)
        raise AssertionError("LF checkout unexpectedly passed pinned hash verification")
    except Exception as exc:
        assert "source digest mismatch" in str(exc), exc

    # 2) Independent raw source row counts and quarantine classification.
    raw_rows = {}
    for family, rel in DATA_PATHS.items():
        lines = (root / rel).read_text(encoding="utf-8-sig").splitlines()
        raw_rows[family] = [
            (i + 1, json.loads(line), line)
            for i, line in enumerate(lines) if line.strip()
        ]
    assert {k: len(v) for k, v in raw_rows.items()} == {
        "universities": 1, "departments": 77, "directions": 53,
        "educational_programs": 152, "program_offerings": 127,
    }
    assert sum(len(v) for v in raw_rows.values()) == 410
    missing_prog = [
        (line, row) for line, row, _raw in raw_rows["program_offerings"]
        if not row.get("educational_program_key")
    ]
    assert len(missing_prog) == 21

    # 3) Actual import through application roles.
    roles = db.setup_org_roles(BMSTU_ORGANIZATION_ID, label="bmstu", permissions={
        "importer": ["ingest"], "editor": ["edit", "publish"], "reviewer": ["decide"], "reader": ["read"],
    })
    with db.connect("importer", autocommit=True) as imp, \
         db.connect("editor", autocommit=True) as ed, \
         db.connect("reviewer", autocommit=True) as rev:
        report = import_academic_slice(
            product_root=root,
            importer_conn=imp,
            importer_token=roles["importer"]["token"],
            editor_conn=ed,
            editor_token=roles["editor"]["token"],
            reviewer_conn=rev,
            reviewer_token=roles["reviewer"]["token"],
            org_id=BMSTU_ORGANIZATION_ID,
            activate_reader=False,
        )
    counts = report["counts"]
    assert counts["source_rows_total"] == 410
    assert counts["canonical_total"] == 389
    assert counts["quarantined_total"] == 21
    assert counts["quarantine_by_reason"] == {"missing_program_reference": 21}
    assert counts["external_identifiers"] == 390
    assert counts["observations_total"] == 410
    assert counts["families"]["program_offerings"]["quarantined"] == 21
    assert counts["families"]["program_offerings"]["canonical"] == 106
    assert len(report["components"]) == 1479 or len(report["components"]) > 1400
    # Actual database reconciliation.
    with db.admin() as admin:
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
        assert q("SELECT count(*) FROM prg.education_standard") == 0
        assert q("SELECT count(*) FROM core.joint_agreement") == 0
        assert q("SELECT count(*) FROM core.campus") == 1
        # Adapter bypasses claims/evidence/accepted_fact receipts: canonical rows link only
        # observation+decision; no claim or receipt exists for the imported facts.
        assert q("SELECT count(*) FROM prv.claim") == 0
        assert q("SELECT count(*) FROM prv.accepted_fact") == 0
        assert q("SELECT count(*) FROM prv.evidence_link") == 0

        # 4) Independent control-row traces through source -> observation -> canonical.
        bundle = load_bundle(root, strict_git=True)
        uni_line, uni_row, uni_raw = raw_rows["universities"][0]
        # organization
        org_row = admin.execute(
            """SELECT o.id, v.version_id, v.official_name, v.official_site, v.observation_id,
                      ob.raw_value, a.sha256, a.payload
               FROM core.organization o
               JOIN core.organization_version v ON v.entity_id=o.id
               JOIN prv.observation ob ON ob.id=v.observation_id
               JOIN prv.source_artifact a ON a.id=ob.artifact_id
               WHERE o.id=%s::uuid""",
            (BMSTU_ORGANIZATION_ID,),
        ).fetchone()
        assert org_row[2] == uni_row["name"] and org_row[3] == uni_row["official_site"]
        assert org_row[5] == uni_raw
        assert org_row[6] == hashlib.sha256((root / DATA_PATHS["universities"]).read_bytes()).hexdigest()
        assert org_row[7].decode("utf-8-sig").splitlines()[uni_line - 1] == uni_raw

        # department control row (middle of departments)
        dep_line, dep_row, dep_raw = raw_rows["departments"][38]
        dep = admin.execute(
            """SELECT u.id, v.name, v.official_code, v.official_code_status, v.status, ob.raw_value, a.payload
               FROM core.org_unit u
               JOIN core.org_unit_version v ON v.entity_id=u.id
               JOIN prv.observation ob ON ob.id=v.observation_id
               JOIN prv.source_artifact a ON a.id=ob.artifact_id
               WHERE v.name=%s AND v.official_code=%s""",
            (dep_row["name"], dep_row["code"]),
        ).fetchone()
        assert dep is not None
        assert dep[2] == dep_row["code"] and dep[3] == "known"
        assert dep[5] == dep_raw
        assert dep[6].decode("utf-8-sig").splitlines()[dep_line - 1] == dep[5]
        # relation chain: legal membership + explicit unknown administrative parent
        rel_kinds = admin.execute(
            """SELECT relation_kind, target_unknown, to_kind, to_id FROM core.org_relation
               WHERE from_kind='org_unit' AND from_id=%s::uuid ORDER BY relation_kind""",
            (dep[0],),
        ).fetchall()
        kinds = {r[0] for r in rel_kinds}
        assert "legal_membership" in kinds and "administrative_subordination" in kinds
        admin_rel = next(r for r in rel_kinds if r[0] == "administrative_subordination")
        assert admin_rel[1] is True and admin_rel[2] is None and admin_rel[3] is None

        # direction control row (middle)
        dir_line, dir_row, dir_raw = raw_rows["directions"][20]
        d = admin.execute(
            """SELECT d.id, v.official_code, v.name, v.level_code, v.qualification_label_observed,
                      v.status, ob.raw_value
               FROM prg.direction d JOIN prg.direction_version v ON v.entity_id=d.id
               JOIN prv.observation ob ON ob.id=v.observation_id
               WHERE v.official_code=%s AND v.name=%s""",
            (dir_row["code"], dir_row["name"]),
        ).fetchone()
        assert d is not None and d[2] == dir_row["name"] and d[3] == "not_stated" and d[5] == "unknown"
        assert d[6] == dir_raw

        # program control row (middle of educational_programs)
        prog_line, prog_row, prog_raw = raw_rows["educational_programs"][75]
        p = admin.execute(
            """SELECT p.id, pv.name, prv.name, prv.profile_code, prv.profile_code_status, u.id::text
               FROM prg.program p
               JOIN prg.program_version pv ON pv.entity_id=p.id AND pv.name=%s
               JOIN prg.profile pr ON pr.program_id=p.id
               JOIN prg.profile_version prv ON prv.entity_id=pr.id AND prv.name=%s
               JOIN prg.program_unit pu ON pu.program_id=p.id
               JOIN core.org_unit u ON u.id=pu.org_unit_id
               LIMIT 1""",
            (prog_row["name"], prog_row["name"]),
        ).fetchone()
        assert p is not None and p[2] == prog_row["name"]
        assert p[3] == (prog_row.get("code") or None)
        assert p[4] == ("known" if prog_row.get("code") else "not_stated")
        # designation + external id for exact program row
        pid = admin.execute(
            """SELECT e.subject_id FROM idn.external_identifier e
               WHERE e.scheme='bmstu-bundle-key' AND e.value=%s AND e.entity_type='program'""",
            (prog_row["external_key"],),
        ).fetchone()[0]
        pv = admin.execute(
            """SELECT pv.name, pv.version_id FROM prg.program_version pv
               WHERE pv.entity_id=%s::uuid AND pv.name=%s""",
            (pid, prog_row["name"]),
        ).fetchone()
        assert pv is not None
        obs_raw = admin.execute(
            """SELECT ob.raw_value FROM prv.observation ob JOIN prg.program_version pv ON pv.observation_id=ob.id
               WHERE pv.version_id=%s::uuid""",
            (pv[1],),
        ).fetchone()[0]
        assert obs_raw == prog_raw

        # offering control row: find an included offering with known study_form
        incl = [x for x in raw_rows["program_offerings"] if x[1].get("educational_program_key")]
        assert len(incl) == 106
        off_line, off_row, off_raw = incl[0]
        impl = admin.execute(
            """SELECT i.id, iv.admission_year, iv.study_form, iv.study_form_status,
                      iv.language_status, iv.standard_state, iv.campus_state, ob.raw_value
               FROM prg.implementation i
               JOIN prg.implementation_version iv ON iv.entity_id=i.id
               JOIN prv.observation ob ON ob.id=iv.observation_id
               WHERE ob.raw_value=%s""",
            (off_raw,),
        ).fetchone()
        assert impl is not None
        assert impl[1] == int(off_row["campaign_year"])
        assert impl[2] == off_row.get("study_form")
        assert impl[4] == "not_stated" and impl[5] == "unverified"
        assert impl[6] == ("known" if off_row.get("campus_scope") == "head_moscow" else "unverified")
        # campus link for head_moscow offering
        link_count = admin.execute(
            "SELECT count(*) FROM prg.implementation_campus WHERE implementation_id=%s::uuid", (impl[0],)
        ).fetchone()[0]
        assert link_count == (1 if off_row.get("campus_scope") == "head_moscow" else 0)

        # quarantine control row: exact source line and no canonical implementation for it
        q_line, q_row = missing_prog[0]
        quar = admin.execute(
            "SELECT family, source_line, reason, raw_payload, observation_id FROM ing.quarantine_item WHERE source_line=%s AND family='program_offerings'",
            (q_line,),
        ).fetchone()
        assert quar is not None and quar[2] == "missing_program_reference"
        assert quar[3] == q_row
        q_obs = admin.execute(
            "SELECT extraction_status, epistemic_status FROM prv.observation WHERE id=%s::uuid",
            (quar[4],),
        ).fetchone()
        assert q_obs == ("quarantined", "unverified")

        # 5) Round-trip independent invocation and replay/conflict behaviour.
        rt = roundtrip_check(admin, BMSTU_ORGANIZATION_ID, bundle, report)
        assert rt["ok"] is True and rt["errors"] == []
        assert rt["checked"] == 1096, rt["checked"]

    with db.connect("importer", autocommit=True) as imp, \
         db.connect("editor", autocommit=True) as ed, \
         db.connect("reviewer", autocommit=True) as rev:
        replay = import_academic_slice(
            product_root=root, importer_conn=imp, importer_token=roles["importer"]["token"],
            editor_conn=ed, editor_token=roles["editor"]["token"],
            reviewer_conn=rev, reviewer_token=roles["reviewer"]["token"],
            org_id=BMSTU_ORGANIZATION_ID,
        )
        assert replay["replayed"] is True and replay["counts"]["canonical_total"] == 389
    with db.connect("importer") as imp:
        err = L.error_of(lambda: imp.execute(
            "SELECT ing.begin_ingestion_run(%s,%s::uuid,'bmstu-academic-core-v1',%s,%s)",
            (roles["importer"]["token"], BMSTU_ORGANIZATION_ID, SOURCE_REVISION, "f" * 64),
        ))
        assert err is not None and "idempotency_conflict" in err.diag.message_primary
        imp.rollback()
