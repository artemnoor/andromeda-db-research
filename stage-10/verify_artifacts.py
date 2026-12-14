"""Verify the frozen public entry points and stage 10 artifact hashes."""
import argparse
import hashlib
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
MANIFEST = HERE / "SHA256SUMS.txt"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--build", action="store_true")
args = parser.parse_args()
stage_files = [path for path in HERE.rglob("*") if path.is_file() and path != MANIFEST
               and "__pycache__" not in path.parts]
inputs = [REPO / name for name in (
    "stage-03/fixture.json", "stage-07/checks7.csv", "stage-07/input/multilingual-e5-small.json",
    "stage-09/ingest.py", "stage-09/prototype.py", "stage-09/run.py",
    "stage-09/scenarios.py", "stage-09/schema.sql", "stage-09/fixtures/sources.json")]
files = sorted([*stage_files, *inputs])
lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(REPO).as_posix()}" for path in files]
content = ("\n".join(lines) + "\n").encode()
if args.build:
    MANIFEST.write_bytes(content)
else:
    assert MANIFEST.read_bytes() == content
links = 0
for path in HERE.glob("*.md"):
    for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
        target = target.split("#", 1)[0]
        if target and not target.startswith(("http://", "https://")):
            assert (path.parent / target).exists(), (path, target)
            links += 1
print(f"PASS: {len(files)} SHA-256 hashes and {links} links")
