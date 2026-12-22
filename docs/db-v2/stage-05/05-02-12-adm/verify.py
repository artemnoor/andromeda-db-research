"""Verify the committed acceptance artifacts and the published product tree."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from sys import argv
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(product):
    report = json.loads((ROOT / "verification.json").read_text(encoding="utf-8"))
    for name, expected in report["evidence_sha256"].items():
        assert digest(ROOT / "evidence" / name) == expected, name

    archive = json.loads((ROOT / "evidence/history-links.json").read_text(encoding="utf-8"))
    historic = ROOT.parent / "05-02-01-admission"
    for name, expected in archive["restored_sha256"].items():
        assert digest(historic / name) == expected, name
    for name in archive["formerly_missing"]:
        assert (historic / name).is_file(), name
    earlier = json.loads((ROOT / "evidence/history-05.2-sha256.json").read_text(encoding="utf-8"))
    for name, expected in earlier.items():
        assert digest(ROOT.parent / name) == expected, name

    assert git(product, "rev-parse", "HEAD") == report["product_commit"]
    assert git(product, "rev-parse", "HEAD^{tree}") == report["product_tree"]
    wheel = ROOT / report["wheel"]["path"]
    assert digest(wheel) == report["wheel"]["sha256"]
    sdk = product / "backend/db_v2"
    with ZipFile(wheel) as package:
        assert package.testzip() is None
        for path in (sdk / "andromeda_db2").rglob("*"):
            if path.is_file() and path.suffix in {".py", ".sql", ".json", ".toml", ".mako"}:
                assert package.read(path.relative_to(sdk).as_posix()) == path.read_bytes(), path

    for page in ("README.md", "REPRODUCE.md"):
        path = ROOT / page
        for link in re.findall(r"\]\(([^):]+)\)", path.read_text(encoding="utf-8")):
            assert (ROOT / link.split("#", 1)[0]).exists(), (page, link)
    print("Evidence, historic inputs, report links and wheel match the published product commit")


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


if __name__ == "__main__":
    verify(Path(argv[1]).resolve())
