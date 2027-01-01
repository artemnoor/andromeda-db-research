"""Replay the preserved field review at its own revision and verify the RC15 delta."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from runpy import run_path
from zipfile import ZipFile

import andromeda_db2
from andromeda_db2.models import Base

RC = Path(__file__).resolve().parents[1]
RELEASE = run_path(str(RC / "release_contract.py"))["RELEASE"]
SNAPSHOT = "84d457e0e57bba93f033cf54c1feb36d53854f98"
BASE_RESEARCH = "ff6cafa3a028ca71f44575c83d2d13c2ae3b354e"
PACKAGE = Path("backend/db_v2/andromeda_db2")


def require(ok, cause):
    if not ok:
        raise RuntimeError(cause)


def source(path):
    return path.read_text(encoding="utf-8-sig")


def digest(path):
    return hashlib.sha256(source(path).encode()).hexdigest()


def verify(product):
    installed = Path(andromeda_db2.__file__).resolve().parent
    require(
        "site-packages" in installed.parts
        and version("andromeda-db2") == andromeda_db2.__version__ == RELEASE.sdk,
        "installed RC15 required",
    )
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "product"
        root.mkdir()
        # Recheck the historical audit without editing its version assertion.
        # Extract the pinned tree, never executing scripts from that tree.
        archive = root / "rc1.zip"
        subprocess.run(
            [
                "git",
                "-C",
                str(product),
                "archive",
                "--format=zip",
                "-o",
                str(archive),
                SNAPSHOT,
                "backend/db_v2",
                "backend/services",
                "frontend/src/features/prof-test",
            ],
            check=True,
        )
        with ZipFile(archive) as z:
            require(
                all(
                    (root / f).resolve().is_relative_to(root.resolve())
                    for f in z.namelist()
                ),
                "foreign path",
            )
            z.extractall(root)
        # Crosswalk rows include physical table names. Keep the 0027 audit
        # on its own 215-table inventory, separate from the current check.
        repo = RC.parents[3]
        rel_rc = RC.relative_to(repo)
        research = Path(work) / "research"
        reference = research / rel_rc
        archive = root / "base-research.zip"
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "archive",
                "--format=zip",
                "-o",
                str(archive),
                BASE_RESEARCH,
                "db-v2/stage-03",
                "db-v2/stage-04/readiness-obligations042.csv",
                (rel_rc / "parity").as_posix(),
                (rel_rc / "independent/scope5").as_posix(),
                (rel_rc / "independent/scope6").as_posix(),
            ],
            check=True,
        )
        with ZipFile(archive) as z:
            require(
                all(
                    (research / f).resolve().is_relative_to(research.resolve())
                    for f in z.namelist()
                ),
                "foreign research path",
            )
            z.extractall(research)
        for inspector in [
            "independent/scope5/validate.py",
            "independent/scope6/verify.py",
        ]:
            require(
                digest(reference / inspector) == digest(RC / inspector),
                "archived verifier drift",
            )
        result = subprocess.run(
            [
                sys.executable,
                "-BI",
                str(reference / "independent/scope6/verify.py"),
                str(root),
                "--installed",
                "--print",
            ],
            capture_output=True,
            check=True,
            timeout=100,
        )
        record = json.loads(result.stdout)
        require(
            record
            == {
                **json.loads(source(RC / "parity/installed-0027.json")),
                "installed_tables": RELEASE.tables,
            },
            "changed field review",
        )
        expected = json.loads(source(root / PACKAGE / "models/schema-contract.json"))
        require(expected["migration_chain"][-1] == "0027_review", "frozen head")
        expected["migration_chain"].extend(
            [
                "0028_offer_identity",
                "0029_catalog_coherence",
                "0030_registry_gate",
                "0031_catalog_interval",
                "0032_registry_order",
                "0033_vocabulary_order",
                "0034_integrity",
                "0035_taxonomy_order",
                "0036_receipt_contract",
                "0037_evidence_order",
                "0038_withdrawal_reason",
                "0039_taxonomy_guard",
                "0040_compat_decision",
                "0041_delivery_deadline",
                RELEASE.head,
            ]
        )
        actual = product / PACKAGE
        require(
            json.loads(source(actual / "models/schema-contract.json")) == expected,
            "non-additive schema",
        )
        require(
            len(Base.metadata.tables) == record["installed_tables"] == RELEASE.tables
            and list(Base.metadata.tables["cls.taxonomy_build"].columns.keys())
            == ["version_id"]
            and list(Base.metadata.tables["compat.decision_event"].columns.keys())
            == ["decision_id", "release_key", "action", "actor", "reason"]
            and set(Base.metadata.tables["ext.pre_registry_usage"].columns.keys())
            == {"kind", "schema_version", "version_id"},
            "ORM drift",
        )
        revised = {
            "models/portal.py": (
                "d94d577fe0a8aa5e26ba0233cce9122b4ed5bb01c0c35d9f509439c8b67ae06b",
                "d0bd7c996fb221025d32bdb446e2f36105a30c1f1e7007ef8d792a86113ae35d",
            ),
            "compat.py": (
                "2e6270c9c9e48a65c73f2cb05a79bbdc8142c79867cf1faeb317d2e1b2a913b5",
                "674366a04ae5081513c47e7e052746770989bf797417087b1877defee017f605",
            ),
            "models/identity.py": (
                "6d68634fc07a1cc3db90b8845e687e5d0ce9568c6d1b46a77dac97efb430f0c7",
                "bf53bdf4a64cf59037cb2e5acd077e347c6637fff76c90f1e2c46576b4897e0d",
            ),
            "adm/reference/place_aggregation.py": (
                "65fc5759dd51c733eb839b9cebbd2296528fec32bbe711c1b85c449a6affac58",
                "eaa6047e10a472e8530f238f9f4201d5578ceb38f84669c7c6a25564fb6e91d0",
            ),
            "adm/reference/proof.py": (
                "c40e170ac77f8a657431b23560237a25085d5ad001a9b6c16afec52ddf87047f",
                "c791d16f636839f20df6c3e8988595c71836be790c2febc40c5538241c5d2045",
            ),
            "adapters/bmstu.py": (
                "df7261912be801de2ad90425b0ab92285c2ed2d8c36247c74530af1ccc224b47",
                "eb3147bd866da2a165873fc3b46f5ed86fcb76b150c163c80a1a4beea72028b1",
            ),
            "adm/policy.py": (
                "dfe30a0ecb2c456ed77ef23b7da21c273ada94ed61fd209a0dcfd195c9e496e6",
                "90daa08f3b67ad5acd1b37ad2e38f55b9c4253c5cd072f9be4afd4decc9d1928",
            ),
            "adm/engine.py": (
                "a2b17643dda917075d9e247d544d90a6a5090faeddacc9fe02a4dce85712a58e",
                "3d3c967c5e5b59258d4aa873a23afcc9ed48c181d4be31e9b258dd30a2649e68",
            ),
            "models/constraints.py": (
                "bb683e36703e472d55d28c5f7bbc7b6d079853456cd424bdbf3c5fc9a1c5e535",
                "13e3af98da83763f92fa222138c837df78bc95b9766ce0426084db08d1beaca8",
            ),
            "models/academic.py": (
                "4f06c80a4ef31311ddba32d46fc7fc60ca39ff7ca71b9dd31f4e985ec8b98ce3",
                "59414cefe4b64232da9c9c6bc311b42879fc0bd9dbb9f6a3832119173f914585",
            ),
            "extensions/batch.py": (
                "97cd4d62f098e9690632dd6c2369b0cf96cc767d1e2108fc306b7468d5099ac3",
                "ca02c738613841df092ad10a5799b5a25b46bde24fe560cc59aa7989f0d4f8ab",
            ),
            "models/extension.py": (
                "b87f79476c90bc663e93fdde3f557a13264b42d4b0f73d20ff0120865d2caa25",
                "61047a25f3599f92c9de1562b422f89b941ab5daa9d43b211809b4bdcded925a",
            ),
            "extensions/registry.py": (
                "57860b03c7ecfeea5293d59fb2d22bafec7314d1ac444d4e45a523c5d2f0148d",
                "e633a6bec021a3531176910c2436fb35473e21bcb8106fc260c4643397dc6822",
            ),
            "__init__.py": (
                "977b52d71237f2ec1e8520c652eda812826ca348227bad932de0038ee52adfc7",
                "25f137310bc21cda3088ff5f36b5d989c2567cf3659a7e348dc44a835d38d4a2",
            ),
            "portal.py": (
                "1efa896dc27e85c6a6a7c1da3a1ae5338a8850d4144117a758800145ce10daea",
                "dc6251ffc823ee924aa7bec0a06ce4e13dcd974469fb01de1f6975808e05e9cc",
            ),
            "sandbox/runtime.py": (
                "ae31754b132c30d6ed11629c7ac37d6cf6aa9834249ad2aae4265d5b7344d808",
                "d452dd6f2191abd9f4cff7b87ac46b8a56059b5a20169652838baa4011801983",
            ),
            "sandbox/integrity.py": (
                "fe3917104fd694403f7a8a16cce17f8f2c9720e676fe53a56d78c89a082bd7d0",
                "39325defd328ee23efccf3cb54a81f869591eb9f4863f23eb035bbab22fa19b3",
            ),
            "sandbox/__init__.py": (
                "a033ddb79d8f896bafc0561b10d674cdb63d260e62005e38ae57f366d7c2565f",
                "a84eb8df3aa4870ac9f7f8eb011d45ce5838521f7cc9b18b59d7115df7f120c4",
            ),
        }
        for f, pins in revised.items():
            require(
                (digest(root / PACKAGE / f), digest(actual / f)) == pins,
                "changed release inputs " + f,
            )
        for path in (root / PACKAGE).rglob("*"):
            if (
                path.is_file()
                and path.name not in {"schema-contract.json"}
                and path.relative_to(root / PACKAGE).as_posix() not in revised
            ):
                rel = path.relative_to(root / PACKAGE)
                require(
                    digest(path) == digest(actual / rel),
                    "modified SDK input " + rel.as_posix(),
                )
        required_files = {
            p.relative_to(root / PACKAGE)
            for p in (root / PACKAGE).rglob("*")
            if p.is_file()
        }
        added = {
            Path("sql/0030_registry_gate.sql"),
            Path("sql/0031_catalog_interval.sql"),
            Path("sql/0032_registry_order.sql"),
            Path("sql/0033_vocabulary_order.sql"),
            Path("sql/0034_integrity.sql"),
            Path("sql/0035_taxonomy_order.sql"),
            Path("sql/0036_receipts.sql"),
            Path("sql/0036_validation.sql"),
            Path("sql/0037_evidence_order.sql"),
            Path("sql/0038_withdrawal_reason.sql"),
            Path("sql/0039_taxonomy_guard.sql"),
            Path("sql/0040_compat_decision.sql"),
            Path("sql/0041_delivery_deadline.sql"),
            Path("sql/0042_result_seal.sql"),
            Path("delivery.py"),
            Path("sql/0037_curriculum_inputs.sql"),
            Path("receipts.py"),
            Path("sql/0034_adm_catalog.sql"),
            Path("migrations/versions/0030_registry_gate.py"),
            Path("migrations/versions/0031_catalog_interval.py"),
            Path("migrations/versions/0032_registry_order.py"),
            Path("migrations/versions/0033_vocabulary_order.py"),
            Path("migrations/versions/0034_integrity.py"),
            Path("migrations/versions/0035_taxonomy_order.py"),
            Path("migrations/versions/0036_receipt_contract.py"),
            Path("migrations/versions/0037_evidence_order.py"),
            Path("migrations/versions/0038_withdrawal_reason.py"),
            Path("migrations/versions/0039_taxonomy_guard.py"),
            Path("migrations/versions/0040_compat_decision.py"),
            Path("migrations/versions/0041_delivery_deadline.py"),
            Path("migrations/versions/0042_result_seal.py"),
            Path("sql/0029_catalog_coherence.sql"),
            Path("migrations/versions/0029_catalog_coherence.py"),
            Path("sql/0028_offer_identity.sql"),
            Path("migrations/versions/0028_offer_identity.py"),
        }
        files = {
            f.relative_to(actual)
            for f in actual.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"
        }
        require(
            len(added) == RELEASE.added_inputs
            and len(files) == RELEASE.installed_inputs,
            "release contract and independent inventories disagree",
        )
        require(files == required_files | added, "unexpected package content")
        for rel in files:
            require(
                digest(actual / rel) == digest(installed / rel),
                "wheel " + rel.as_posix(),
            )
        for key, sha in record["sources"].items():
            if key.startswith("P/"):
                require(digest(product / key[2:]) == sha, key)
        anchors = list(record["references"].values()) + [
            s for targets in record["contracts"].values() for s in targets
        ]
        relocated = {
            "P/backend/db_v2/tests/test_registry_approval.py#L149": 151,
        }
        require(
            set(relocated) <= set(anchors), "missing original registration assertion"
        )
        for key in anchors:
            if key.startswith("P/"):
                f, n = key[2:].rsplit("#L", 1)
                require(
                    source(product / f).splitlines()[relocated.get(key, int(n)) - 1]
                    == source(root / f).splitlines()[int(n) - 1],
                    key,
                )
        for key, cases in record["tests_found"].items():
            if key.endswith("/test_registry_approval.py"):
                cases = [
                    *cases,
                    "test_new_contract_requires_the_first_decision_for_every_owner",
                    "test_archive_requires_an_active_version_and_cannot_reopen_it",
                    "test_pre_registry_use_is_limited_to_the_previous_owner_and_contract",
                ]
            require(
                re.findall(
                    r"^def (test_\w+)\(", source(product / key[2:]), re.MULTILINE
                )
                == cases,
                key,
            )
        # The field review found no consumers of these optional 0027 operations.
        functions = set()
        for f in (actual / "sql").glob("0027_*.sql"):
            functions.update(re.findall(r"CREATE FUNCTION ([\w.]+)", source(f)))
        require(len(functions) == record["new_functions"], "unexpected function delta")
        api = re.compile(
            r"andromeda_db2\.(?:resolution|extensions\.registry|adm\.details|curriculum\.details)\b|"
            r"\b(?:"
            + "|".join(re.escape(f) for f in functions)
            + r")\b|\b(?:DetailsClient|evaluate_requirements|aggregate_seats)\b"
        )
        hits = []
        for f in (product / "backend/services").rglob("*.py"):
            if not {
                "tests",
                "test",
                ".venv",
                "build",
                "dist",
                "node_modules",
            }.intersection(f.parts):
                values = sorted(set(api.findall(source(f))))
                if values:
                    hits.append(["P/" + f.relative_to(product).as_posix(), values])
        service_delta = [
            [
                "P/backend/services/api/src/andromeda_api/application/seat_aggregation.py",
                ["aggregate_seats", "andromeda_db2.adm.details"],
            ]
        ]
        require(
            sorted(hits) == sorted(record["service_references"] + service_delta),
            "new field consumers",
        )
        return {
            "audit": record,
            "service_delta": service_delta,
            "head": RELEASE.head,
            "registry_witness": "ext.pre_registry_usage",
            "taxonomy_witness": "cls.taxonomy_build",
            "decision_witness": "compat.decision_event",
            "base": SNAPSHOT,
            "research_base": BASE_RESEARCH,
            "same_anchors": len(anchors),
            "moved_lines": relocated,
            "installed_inputs": len(files),
            "added": {f.as_posix(): digest(actual / f) for f in added},
        }


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), sort_keys=True))
