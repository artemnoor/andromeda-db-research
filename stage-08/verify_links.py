"""Check local references in the stage 8 documentation."""
from pathlib import Path
import re
from urllib.parse import unquote

folder = Path(__file__).resolve().parent
checked = 0
for document in folder.glob("*.md"):
    for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
        path = unquote(target.split("#", 1)[0])
        if path and not path.startswith(("http://", "https://")):
            assert (document.parent / path).exists(), (document.name, target)
            checked += 1
print(f"OK: {checked} local links")