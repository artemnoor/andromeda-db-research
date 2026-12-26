"""Build a portable, digest-checked, private input directory. Never replace or normalize a source."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from campaigns import DOCUMENTS
from prepare import LAB, delivery_documents, records


def manifest(research=False, campaigns=False):
    for doc in records("sources") if research else delivery_documents():
        if doc.get("sha256"):
            yield (
                "holdout" if doc.get("corpus") == "holdout" else "raw",
                doc["id"] + "." + doc["ext"],
                doc["url"],
                doc["sha256"],
            )
    if campaigns:
        for key, doc in DOCUMENTS.items():
            name = key + (".html" if key == "adm-itmo-ai" else ".pdf")
            yield "campaigns", name, doc["url"], doc["sha256"]
    if research:
        doc = json.loads((LAB / "data/extra-check-source.json").read_bytes())
        yield "raw", doc["id"] + "." + doc["ext"], doc["url"], doc["sha256"]
        yield (
            "raw",
            "dstu-pe-2024.pdf",
            "https://back.dstu.ru/sveden/files/eio/UP_09.03.04_Programmnaya_ingheneriya%2C_RPIS_%28OFO%2C_2024%29.pdf",
            "f0bde15c83ce65cc72074aa09812ad1cb8d5f541ca11cece989e146825ef6b9a",
        )


def obtain(item, root, inputs, fetch):
    folder, name, url, expected = item
    if Path(name).name != name or ":" in name or "\\" in name:
        raise ValueError("Source identifier must be a filename")
    target = root / folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    source = (inputs[folder] / name) if inputs[folder] else None
    if target.is_file():
        payload = target.read_bytes()
    elif source and source.is_file():
        payload = source.read_bytes()
    elif fetch and url.startswith("https://"):
        with urlopen(url, timeout=40) as stream:
            payload = stream.read(64 * 1024 * 1024 + 1)
    else:
        return "absent"
    if hashlib.sha256(payload).hexdigest() != expected:
        return "digest_mismatch"
    if not target.is_file():
        with target.open("xb") as file:
            file.write(payload)
    return "verified"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    for folder in ("raw", "holdout", "campaigns"):
        parser.add_argument("--from-" + folder, type=Path)
    parser.add_argument("--fetch", action="store_true", help="Request missing public originals")
    parser.add_argument("--research", action="store_true", help="Also include non-serving research documents")
    parser.add_argument("--campaigns", action="store_true", help="Also verify campaign originals")
    args = parser.parse_args()
    root = args.out.resolve()
    inputs = {key: getattr(args, "from_" + key) for key in ("raw", "holdout", "campaigns")}
    if any((p / ".git").exists() for p in (root, *root.parents)):
        raise ValueError("Keep the private corpus outside all Git checkouts")
    if any(root.is_relative_to(path.resolve()) for path in inputs.values() if path):
        raise ValueError("Destination must be separate from input snapshots")
    problems = {}
    count = 0
    for item in manifest(args.research, args.campaigns):
        try:
            status = obtain(item, root, inputs, args.fetch)
        except OSError as exc:
            status = exc.__class__.__name__
        if status != "verified":
            problems[item[1]] = status
        else:
            count += 1
    print(json.dumps({"verified": count, "missing_or_changed": problems}, ensure_ascii=False))
    if problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
