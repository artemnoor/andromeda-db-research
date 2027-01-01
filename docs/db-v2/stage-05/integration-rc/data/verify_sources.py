"""Verify original bytes without importing the application, the lab or its adapters."""

import argparse
import ast
import hashlib
import json
from pathlib import Path

from prepare import LAB, check_bytes, records


def require(value, message):
    if not value:
        raise ValueError(message)


def academic(product):
    source = product / "backend/db_v2/andromeda_db2/adapters/bmstu.py"
    tree = ast.parse(source.read_bytes())
    literals = {
        s.targets[0].id: ast.literal_eval(s.value)
        for s in tree.body
        if isinstance(s, ast.Assign)
        and isinstance(s.targets[0], ast.Name)
        and s.targets[0].id in {"SOURCE_REVISION", "PINNED_FILES"}
    }
    require(
        literals["SOURCE_REVISION"] == "70d780f3d0c59f3ca2b6b8428136d039af93cfd7", "BMSTU revision changed"
    )
    result = {}
    for key, digest in literals["PINNED_FILES"].items():
        path = (product / key).resolve()
        require(path.is_relative_to(product.resolve()), "unexpected bundle path")
        check_bytes(path, digest)
        count = None
        if key.endswith(".jsonl"):
            count = sum(1 for line in path.read_bytes().splitlines() if isinstance(json.loads(line), dict))
        result[key] = {"sha256": digest, "records": count}
    require(len(result) == 7, "unexpected BMSTU source count")
    return {"revision": literals["SOURCE_REVISION"], "files": result}


def check_registry(raw, holdout):
    sources = list(records("sources"))
    require(len({x["id"] for x in sources}) == len(sources) == 400, "incomplete source registry")
    verified = {"original": 0, "holdout": 0}
    omitted = []
    for doc in sources:
        if not doc.get("sha256"):
            omitted.append(doc["id"])
            continue
        extra = doc.get("corpus") == "holdout"
        root = holdout if extra else raw
        path = root / (doc["id"] + "." + doc["ext"])
        check_bytes(path, doc["sha256"])
        verified["holdout" if extra else "original"] += 1
    require(verified == {"original": 386, "holdout": 5} and len(omitted) == 9, "digest scope changed")
    check_bytes(raw / "dstu-pe-2024.pdf", "f0bde15c83ce65cc72074aa09812ad1cb8d5f541ca11cece989e146825ef6b9a")
    return {**verified, "without_digest": sorted(omitted), "dstu_separate": 1}


def campaigns(old, supplement):
    results = {}
    for version, registry in [
        ("05.2.7", json.loads((LAB.parent / "05-02-07-adm/sources.json").read_bytes())),
        ("05.2.10", json.loads((LAB.parent / "05-02-10-adm/sources.json").read_bytes())["documents"]),
    ]:
        for doc in registry.values():
            path = supplement / doc["file"]
            if version == "05.2.7" or not path.is_file():
                path = old / doc["file"]
            check_bytes(path, doc["sha256"])
        results[version] = len(registry)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ["product", "raw", "holdout", "out"]:
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--adm7", type=Path)
    parser.add_argument("--adm10", type=Path)
    args = parser.parse_args()
    result = {"academic": academic(args.product), "curriculum": check_registry(args.raw, args.holdout)}
    if args.adm7 or args.adm10:
        require(args.adm7 and args.adm10, "both admissions directories are required")
        result["admission_registry_records"] = campaigns(args.adm7, args.adm10)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(hashlib.sha256(args.out.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
