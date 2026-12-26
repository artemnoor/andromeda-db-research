"""Replay the preserved field review at its own revision and verify the RC2 delta."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

import andromeda_db2
from andromeda_db2.models import Base

RC = Path(__file__).resolve().parents[1]
SNAPSHOT = "84d457e0e57bba93f033cf54c1feb36d53854f98"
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
        and version("andromeda-db2") == andromeda_db2.__version__ == "0.4.0rc2",
        "installed RC2 required",
    )
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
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
        result = subprocess.run(
            [
                sys.executable,
                "-BI",
                str(RC / "independent/scope6/verify.py"),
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
            record == json.loads(source(RC / "parity/installed-0027.json")),
            "changed field review",
        )
        expected = json.loads(source(root / PACKAGE / "models/schema-contract.json"))
        require(expected["migration_chain"][-1] == "0027_review", "frozen head")
        expected["migration_chain"].append("0028_offer_identity")
        actual = product / PACKAGE
        require(
            json.loads(source(actual / "models/schema-contract.json")) == expected,
            "non-additive schema",
        )
        require(
            len(Base.metadata.tables) == record["installed_tables"] == 215, "ORM drift"
        )
        revised = {
            "__init__.py": (
                "977b52d71237f2ec1e8520c652eda812826ca348227bad932de0038ee52adfc7",
                "d315cfe79926a24982ce582a8f59f008cdb318409088c9f77fd550c9662ba589",
            ),
            "sandbox/__init__.py": (
                "a033ddb79d8f896bafc0561b10d674cdb63d260e62005e38ae57f366d7c2565f",
                "0ddd1dd2d78e1f63893e3f47b9e4d735d76471a42e43c00776d37d2c21cd511e",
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
            Path("sql/0028_offer_identity.sql"),
            Path("migrations/versions/0028_offer_identity.py"),
        }
        files = {
            f.relative_to(actual)
            for f in actual.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"
        }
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
        for key in anchors:
            if key.startswith("P/"):
                f, n = key[2:].rsplit("#L", 1)
                require(
                    source(product / f).splitlines()[int(n) - 1]
                    == source(root / f).splitlines()[int(n) - 1],
                    key,
                )
        for key, cases in record["tests_found"].items():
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
        require(sorted(hits) == record["service_references"], "new field consumers")
        return {
            "audit": record,
            "head": "0028_offer_identity",
            "base": SNAPSHOT,
            "same_anchors": len(anchors),
            "installed_inputs": len(files),
            "added": {f.as_posix(): digest(actual / f) for f in added},
        }


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]).resolve()), sort_keys=True))
