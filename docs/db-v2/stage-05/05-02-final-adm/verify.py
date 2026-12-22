"""Verify acceptance evidence, release contents, and published product identity."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from sys import argv
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


def verify(product):
    report = json.loads((ROOT / "verification.json").read_text(encoding="utf-8"))
    for name, expected in report["evidence_sha256"].items():
        assert sha(ROOT / "evidence" / name) == expected, name

    assert git(product, "rev-parse", "HEAD") == report["product_commit"]
    assert git(product, "rev-parse", "HEAD^{tree}") == report["product_tree"]
    wheel = ROOT / report["wheel"]["path"]
    assert sha(wheel) == report["wheel"]["sha256"]
    sdk = product / "backend/db_v2"
    with ZipFile(wheel) as package:
        assert package.testzip() is None
        assert len(package.namelist()) == report["wheel"]["members"]
        for path in (sdk / "andromeda_db2").rglob("*"):
            if path.is_file() and path.suffix in {".py", ".sql", ".json", ".toml", ".mako"}:
                assert package.read(path.relative_to(sdk).as_posix()) == path.read_bytes(), path

    for page in [ROOT / "REPRODUCE.md", ROOT.parent / "STAGE-05-2-FINAL-ACCEPTANCE.md"]:
        for target in re.findall(r"\]\(([^):]+)\)", page.read_text(encoding="utf-8")):
            assert (page.parent / target.split("#", 1)[0]).exists(), (page, target)
    print("Release evidence, report links and wheel match the published product tree")


if __name__ == "__main__":
    verify(Path(argv[1]).resolve())
