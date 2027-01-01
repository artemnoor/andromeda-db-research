"""Exercise both preserved catalogue probes using the installed RC15 schema."""

import hashlib
import importlib.metadata
import runpy
import sys
import tempfile
from pathlib import Path

import andromeda_db2

RELEASE = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "release_contract.py")
)["RELEASE"]


def checked_withdraw(withdraw, db, publication):
    from andromeda_db2.compat import publication_history

    release = publication["release_key"]
    reason = "Verify reinstallation cannot restore a withdrawn catalogue"
    receipt = withdraw(db.role_dsns["editor"], release, reason)
    _, event = publication_history(db.role_dsns["reviewer"], release)
    assert event["action"] == "withdraw" and event["status"] == "recorded"
    assert event["actor"] and event["reason"] == reason
    assert event["release_key"] == receipt["release_key"] == release
    assert event["source_bundle_sha256"] == publication["source_bundle_sha256"]
    assert event["decision_id"] == receipt["decision_id"]
    assert event["occurred_at"] == receipt["withdrawn_at"]
    assert receipt["replayed"] is False


def load_probe(audit):
    if audit.stem == "finalcheck":
        return runpy.run_path(str(audit))
    source = audit.read_text(encoding="utf-8")
    expected = "4bfb5aa0e593f8dfec4e42b8bf173fef831d84c504753ad181b01200655923c8"
    if hashlib.sha256(source.encode()).hexdigest() != expected:
        raise RuntimeError("Archived catalogue probe changed")
    for old, new in (
        (
            'withdraw(db.role_dsns["editor"], receipt["release_key"])',
            "checked_withdraw(withdraw, db, receipt)",
        ),
        (
            "late.editor.revoke(late.id, updated, uuid4())",
            'late.editor.revoke(late.id, updated, uuid4(), "Reconcile late update")',
        ),
        (
            'late.editor.revoke(late.id, winner["release_id"], uuid4())',
            'late.editor.revoke(late.id, winner["release_id"], uuid4(), "Reconcile late update")',
        ),
    ):
        if source.count(old) != 1:
            raise RuntimeError("Archived catalogue withdrawal call changed")
        source = source.replace(old, new)
    namespace = {
        "__name__": "<run_path>",
        "__file__": str(audit),
        "checked_withdraw": checked_withdraw,
    }
    # Only the pinned probe and the fixed replacements above are executed.
    exec(compile(source, str(audit), "exec"), namespace)  # noqa: S102
    return namespace


def main(name):
    if name not in ("recheck", "finalcheck") or not __debug__:
        raise ValueError("Expected unoptimized archived probe")
    pkg = Path(andromeda_db2.__file__).resolve().parent
    assert "site-packages" in pkg.parts
    assert (
        importlib.metadata.version("andromeda-db2")
        == andromeda_db2.__version__
        == RELEASE.sdk
    )
    for filename in (
        "sql/0025_portal.sql",
        "sql/0026_compat.sql",
        "catalog_intake.py",
        "portal.py",
        "compat.py",
        "migrations/versions/0028_offer_identity.py",
        "sql/0028_offer_identity.sql",
        "migrations/versions/0029_catalog_coherence.py",
        "sql/0029_catalog_coherence.sql",
        "migrations/versions/0030_registry_gate.py",
        "migrations/versions/0031_catalog_interval.py",
        "migrations/versions/0032_registry_order.py",
        "migrations/versions/0033_vocabulary_order.py",
        "migrations/versions/0034_integrity.py",
        "migrations/versions/0035_taxonomy_order.py",
        "migrations/versions/0036_receipt_contract.py",
        "migrations/versions/0037_evidence_order.py",
        "migrations/versions/0038_withdrawal_reason.py",
        "migrations/versions/0039_taxonomy_guard.py",
        "migrations/versions/0040_compat_decision.py",
        "migrations/versions/0041_delivery_deadline.py",
        "migrations/versions/0042_result_seal.py",
        "sql/0030_registry_gate.sql",
        "sql/0031_catalog_interval.sql",
        "sql/0032_registry_order.sql",
        "sql/0033_vocabulary_order.sql",
        "sql/0034_integrity.sql",
        "sql/0035_taxonomy_order.sql",
        "sql/0036_receipts.sql",
        "sql/0036_validation.sql",
        "sql/0037_evidence_order.sql",
        "sql/0038_withdrawal_reason.sql",
        "sql/0039_taxonomy_guard.sql",
        "sql/0040_compat_decision.sql",
        "sql/0041_delivery_deadline.sql",
        "sql/0042_result_seal.sql",
        "delivery.py",
        "sql/0037_curriculum_inputs.sql",
        "receipts.py",
        "sql/0034_adm_catalog.sql",
    ):
        source = Path("backend/db_v2/andromeda_db2", filename).read_text("utf8")
        assert source == (pkg / filename).read_text("utf8")
        print(filename, hashlib.sha256(source.encode()).hexdigest())
    audit = Path(__file__).resolve().parents[1] / "independent/review4" / (name + ".py")
    original = load_probe(audit)
    conftest = original["conftest"]
    with tempfile.TemporaryDirectory() as tmp:
        cluster = conftest.DisposableCluster(Path(tmp))
        try:
            cluster.start()
            config = conftest.template_cluster.__wrapped__(cluster)
            db = conftest._make_test_database(config, config["template_db"])
            with db.admin() as root:
                assert root.execute(
                    "SELECT version_num FROM db2_meta.alembic_version_db2"
                ).fetchone() == (RELEASE.head,)
            original["probe"](db)
        finally:
            cluster.stop()


if __name__ == "__main__":
    main(sys.argv[1])
