"""Pinned historical inventory with discovery of every application schema."""

import hashlib
import os
from pathlib import Path

from accept import STAGE, UPSTREAM, replace_once

BASE = "8000cceb80313efd7324dd07d828f34fe60b23e0"
SCHEMAS = {"gov", "ing", "idn", "prv", "core", "cls", "prg", "pub", "ext"}
REVISION = "0017_temporal_basis"
PUBLISHED_17 = "723adedfc439d3f744a1d5190eb281f2e8233ab8"
PUBLISHED_16 = "a12c29dd16d9fcaf4d8752bbc764c8f62cff4aed"
PUBLISHED_15 = "ac5f417d057c88634491b15ff8811ac955bca56d"
PUBLISHED_14 = "ca2276fd8689e73a39c0e8e537486e6e1f28ffbe"
PUBLISHED_13 = "08ca682b0aa921f7231a44415d4ac391b0566833"
PUBLISHED_12 = "5423b7a610698c7a331e4a76e46748278a3358f5"
PIN = "b5e0432364f1dd605ef3e7a04b70b2c5a75b0e3a9ea9cae3365da50dd83e689d"
INPUT_PIN = "fac13f3ebd2a06442275e42d856aa067bbbe5dd7abda7b04596520034096b330"


def schemas_for(conn):
    schemas = [
        row[0]
        for row in conn.execute(
            """SELECT nspname FROM pg_namespace
            WHERE left(nspname,3)<>'pg_' AND nspname NOT IN ('information_schema','public','db2_meta')
            ORDER BY nspname"""
        )
    ]
    assert SCHEMAS.issubset(schemas), schemas
    assert conn.execute("SHOW server_version").fetchone()[0] == "16.12"
    assert conn.execute(
        "SELECT version_num FROM db2_meta.alembic_version_db2"
    ).fetchall() == [(REVISION,)]
    return schemas


def pinned(path: Path, checksum: str) -> str:
    source = path.read_text(encoding="utf8")
    if hashlib.sha256(source.encode()).hexdigest() != checksum:
        raise RuntimeError("Review updated source before adapting version pins")
    return source


def inventory():
    if not __debug__ or any(
        os.getenv(k)
        for k in (
            "AUDIT_ADMIN_DSN",
            "AUDIT_TEMPLATE_DB",
            "DATABASE_URL",
            "ANDROMEDA_DB2_URL",
        )
    ):
        raise RuntimeError("Only a new disposable PostgreSQL cluster is permitted")
    script = UPSTREAM / "scripts/inventory.py"
    fingerprint = STAGE / "re-audit/scripts/input_control.py"
    helpers = replace_once(
        pinned(fingerprint, INPUT_PIN),
        'schemas = ["gov", "ing", "idn", "prv", "core", "cls", "prg", "pub", "db2_meta"]',
        'schemas = schemas_for(c) + ["db2_meta"]',
    )
    context = {
        "__name__": "audit_input",
        "__file__": str(fingerprint),
        "schemas_for": schemas_for,
    }
    exec(compile(helpers, fingerprint, "exec"), context)  # noqa: S102 - pinned local harness
    source = pinned(script, PIN)
    for before, after in (
        ("from input_control import git, run_alembic, schema_fingerprint", ""),
        ("91ea1b6bb0a4df5ab4060fc0755f631302c85037", BASE),
        ("range(1,7)", "range(1,12)"),
        ("len(blobs) == 12", "len(blobs) == 36"),
        ("immutable_0001_0006", "immutable_0001_0011"),
        (
            '    out["immutable_0001_0011"] = blobs',
            """    out["immutable_0001_0011"] = blobs
    git(product, "merge-base", "--is-ancestor", PUBLISHED_12, "HEAD")
    added = {k:v for k,v in tree_hashes(PUBLISHED_12).items() if "/0012_" in k}
    assert len(added) == 14 and all(after[k] == v for k,v in added.items())
    out["immutable_0012"] = added
    git(product, "merge-base", "--is-ancestor", PUBLISHED_13, "HEAD")
    added = {k:v for k,v in tree_hashes(PUBLISHED_13).items() if "/0013_" in k}
    assert len(added) == 5 and all(after[k] == v for k,v in added.items())
    out["immutable_0013"] = added
    git(product, "merge-base", "--is-ancestor", PUBLISHED_14, "HEAD")
    added = {k:v for k,v in tree_hashes(PUBLISHED_14).items() if "/0014_" in k}
    assert len(added) == 2 and all(after[k] == v for k,v in added.items())
    out["immutable_0014"] = added
    git(product, "merge-base", "--is-ancestor", PUBLISHED_15, "HEAD")
    added = {k:v for k,v in tree_hashes(PUBLISHED_15).items() if "/0015_" in k}
    assert len(added) == 4 and all(after[k] == v for k,v in added.items())
    out["immutable_0015"] = added
    git(product, "merge-base", "--is-ancestor", PUBLISHED_16, "HEAD")
    added = {k:v for k,v in tree_hashes(PUBLISHED_16).items() if "/0016_" in k}
    assert len(added) == 2 and all(after[k] == v for k,v in added.items())
    out["immutable_0016"] = added
    git(product, "merge-base", "--is-ancestor", PUBLISHED_17, "HEAD")
    added = {k:v for k,v in tree_hashes(PUBLISHED_17).items() if "/0017_" in k}
    assert len(added) == 5 and all(after[k] == v for k,v in added.items())
    out["immutable_0017"] = added""",
        ),
        ('== "0008_quarantine"', "== REVISION"),
        ('"status", "--porcelain", "--untracked-files=no"', '"status", "--porcelain"'),
        (
            'schemas = ["gov", "ing", "idn", "prv", "core", "cls", "prg", "pub"]',
            'schemas = out["schemas"] = schemas_for(c)',
        ),
        (
            "    print(json.dumps(out,",
            """    assert not any(inv["revoked_unchecked_helpers"].values())
    assert inv["prv_immutability_triggers_enabled"] == inv["provenance_org_columns_present"] == 8
    assert inv["release_coverage_columns_present"] == 3 and inv["remediation_report_table"] == 1
    assert inv["checked_api_grants"] == {
        "prv.canonical_version_at_checked_reader":True,
        "prv.accepted_fact_at_checked_reader":True,
        "idn.canonical_identity_checked_reader":True,
        "pub.set_release_coverage_editor":True,
        "pub.set_release_coverage_reader":False,
    }
    print(json.dumps(out,""",
        ),
    ):
        source = replace_once(source, before, after)
    context.update(
        __name__="__main__",
        __file__=str(script),
        REVISION=REVISION,
        PUBLISHED_12=PUBLISHED_12,
        PUBLISHED_13=PUBLISHED_13,
        PUBLISHED_14=PUBLISHED_14,
        PUBLISHED_15=PUBLISHED_15,
        PUBLISHED_16=PUBLISHED_16,
        PUBLISHED_17=PUBLISHED_17,
    )
    exec(compile(source, script, "exec"), context)  # noqa: S102 - pinned local harness


if __name__ == "__main__":
    inventory()
