"""Exercise both preserved catalogue probes using the installed RC12 schema."""

import hashlib
import importlib.metadata
import runpy
import sys
import tempfile
from pathlib import Path

import andromeda_db2


def main(name):
    if name not in ("recheck", "finalcheck") or not __debug__:
        raise ValueError("Expected unoptimized archived probe")
    pkg = Path(andromeda_db2.__file__).resolve().parent
    assert "site-packages" in pkg.parts
    assert (
        importlib.metadata.version("andromeda-db2")
        == andromeda_db2.__version__
        == "0.4.0rc12"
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
        "sql/0037_curriculum_inputs.sql",
        "receipts.py",
        "sql/0034_adm_catalog.sql",
    ):
        source = Path("backend/db_v2/andromeda_db2", filename).read_text("utf8")
        assert source == (pkg / filename).read_text("utf8")
        print(filename, hashlib.sha256(source.encode()).hexdigest())
    audit = Path(__file__).resolve().parents[1] / "independent/review4" / (name + ".py")
    original = runpy.run_path(str(audit))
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
                ).fetchone() == ("0039_taxonomy_guard",)
            original["probe"](db)
        finally:
            cluster.stop()


if __name__ == "__main__":
    main(sys.argv[1])
