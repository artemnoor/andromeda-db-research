"""Check the prior independent review inventory without copying private originals."""

import hashlib
import json
from pathlib import Path
from sys import argv

here = Path(__file__).resolve().parent
inventory = here.parent / "05-02-12-adm/evidence/review-inputs.json"
source = Path(argv[1]).resolve()
entries = json.loads(inventory.read_text(encoding="utf-8-sig"))
for entry in entries:
    path = source / entry["File"]
    assert hashlib.sha256(path.read_bytes()).hexdigest().upper() == entry["Hash"], (
        path.name
    )
print(
    f"Verified {len(entries)} original files against the unchanged Stage 05.2.12 inventory"
)
