"""Independent reproducibility checks: fresh import release digest."""
from __future__ import annotations

import secrets
import sys

import auditlib as L


def _import_and_publish(db, root):
    sys.path.insert(0, str(root / "backend" / "db_v2"))
    from andromeda_db2.adapters.bmstu import BMSTU_ORGANIZATION_ID, import_academic_slice

    roles = db.setup_org_roles(BMSTU_ORGANIZATION_ID, label="repro", permissions={
        "importer": ["ingest"], "editor": ["edit", "publish"], "reviewer": ["decide"], "reader": ["read"],
    })
    with db.connect("importer", autocommit=True) as imp, \
         db.connect("editor", autocommit=True) as ed, \
         db.connect("reviewer", autocommit=True) as rev:
        report = import_academic_slice(
            product_root=root, importer_conn=imp, importer_token=roles["importer"]["token"],
            editor_conn=ed, editor_token=roles["editor"]["token"],
            reviewer_conn=rev, reviewer_token=roles["reviewer"]["token"],
            org_id=BMSTU_ORGANIZATION_ID, activate_reader=False,
        )
        refs = [(c["kind"], c["ref"]) for c in report["components"]]
        release_key = "repro-" + secrets.token_hex(4)
        release_id = str(ed.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic',%s,%s,NULL,NULL)",
            (roles["editor"]["token"], BMSTU_ORGANIZATION_ID, release_key, report["bundle_digest"]),
        ).fetchone()[0])
        for kind, ref in refs:
            ed.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (roles["editor"]["token"], release_id, kind, ref))
        dec = str(rev.execute(
            """SELECT gov.create_decision(%s,%s::uuid,'publish',ARRAY[%s]::text[],
                'repro decision','{}'::text[],NULL,NULL,%s)""",
            (roles["reviewer"]["token"], BMSTU_ORGANIZATION_ID, release_key,
             "repro-dec-" + secrets.token_hex(4)),
        ).fetchone()[0])
        val = rev.execute(
            "SELECT pub.validate_release(%s,%s::uuid,'academic-core-05.1','1',%s::uuid,NULL)",
            (roles["reviewer"]["token"], release_id, dec),
        ).fetchone()[0]
    counts = report["counts"]
    return {
        "digest": val.get("manifest_digest"),
        "status": val.get("status"),
        "entry_count": val.get("entry_count"),
        "counts": {k: counts[k] for k in (
            "source_rows_total", "canonical_total", "quarantined_total",
            "external_identifiers", "relations",
        )},
        "bundle_digest": report["bundle_digest"],
    }


def test_finding_audit_p1_fresh_import_release_digest_is_not_reproducible(audit_env):
    root = L.product_root()
    db1 = audit_env.new_db()
    db2 = audit_env.new_db()
    r1 = _import_and_publish(db1, root)
    r2 = _import_and_publish(db2, root)
    assert r1["status"] == "passed" and r2["status"] == "passed"
    assert r1["entry_count"] == r2["entry_count"] == 1479
    assert r1["counts"] == r2["counts"]
    assert r1["bundle_digest"] == r2["bundle_digest"]
    # Random canonical UUIDs change manifest entry ordering/references and therefore the digest
    # on every fresh import; the previously published digest cannot be reproduced from a clean clone.
    assert r1["digest"] != r2["digest"], (r1, r2)
    assert r1["digest"] != "98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e"
    assert r2["digest"] != "98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e"
