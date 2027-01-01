"""Compile the DB2 application intake. Demo needs Python only. Full uses pinned plan metadata and byte checks."""

import argparse
import hashlib
import json
from pathlib import Path

from campaigns import admission, polytechnic
from exams import exams

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1] / "05-03-01-curriculum-careers"
DEMO = {
    "nn-rpis-2024",
    "nn-rpis-2025",
    "bm-pe-2026",
    "nn-chem-2026",
    "rudn-ai-2026",
    "spb-se-2026",
    "nn-pip-2025",
    "nn-pip-2026",
}
UNIVERSITIES = {
    "bm": "МГТУ им. Н. Э. Баумана",
    "nn": "ННГУ им. Н. И. Лобачевского",
    "it": "Университет ИТМО",
    "tsu": "Томский государственный университет",
    "rudn": "РУДН им. Патриса Лумумбы",
    "tusur": "ТУСУР",
    "spb": "СПбПУ Петра Великого",
}


def records(kind):
    for folder, prefix in [
        ("data", ""),
        ("data", "additional-"),
        ("data", "control-"),
        ("remediation", "holdout-"),
    ]:
        yield from json.loads((LAB / folder / f"{prefix}{kind}.json").read_bytes())


def check_bytes(path, expected):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"{path.name}: expected {expected}, got {actual}")


def card(meta, year, source, status, facts):
    key = meta["id"]
    org = meta["organization"]
    # Confirmed in the four TUSUR title pages. Do not copy to an unscoped admissions route.
    campus = meta.get("campus")
    if org == "tusur" and source["id"] in {
        "tusur-pe-2020",
        "tusur-pe-2021",
        "tusur-pe-2023",
        "tusur-econ-2023",
    }:
        campus = "Томск"
    return dict(
        meta,
        id=f"{key}-{year if year is not None else 'unknown'}",
        program=key,
        university=UNIVERSITIES[org],
        campus=campus,
        cohort=year,
        source=source,
        admission=[dict(fact, exams=exams(key, fact)) for fact in facts],
        coverage=status,
    )


def delivery_documents():
    """The application corpus includes plan bytes, work standards and all teaching evidence."""
    links = json.loads((LAB / "data/career.json").read_bytes())
    claims = (
        links["teaching"]
        + json.loads((LAB / "data/control-career.json").read_bytes())
        + json.loads((LAB / "remediation/holdout-career.json").read_bytes())
    )
    required = {req["document"] for req in links["requirements"]}
    for claim in claims:
        required.update((claim["plan"], claim["content"]))
        if claim.get("corroboration"):
            required.add(claim["corroboration"]["document"])
    docs = [doc for doc in records("sources") if doc.get("adapter") or doc["id"] in required]
    if required - {doc["id"] for doc in docs}:
        raise ValueError("Incomplete teaching evidence manifest")
    return docs


def plan_rows(catalog, raw, holdout):
    # The BMSTU filename is an edition label. Several cohorts share one PDF.
    bm_pages = {
        "bm-ai": [2026, 2025],
        "bm-pe": [2026, 2025, 2024, 2023],
        "bm-ivt": [2025, 2024, 2023],
        "bm-top": [2025],
    }
    for doc in delivery_documents():
        if raw is not None:
            base = holdout if doc.get("corpus") == "holdout" else raw
            check_bytes(base / (doc["id"] + "." + doc["ext"]), doc["sha256"])
        if not doc.get("adapter"):
            continue
        key = doc["program"]
        years = bm_pages.get(key, [int(doc["cohort"]) if doc.get("cohort") is not None else None])
        for index, year in enumerate(years):
            locator = f"с. {1 + 3 * index}, год начала обучения" if key in bm_pages else "с. 1"
            if doc["adapter"] == "plx":
                locator = "Титул, D27:D30"
            elif doc["adapter"] == "itmo_grid":
                locator = "Лист1!A2"
            source = {
                "id": doc["id"],
                "url": doc["url"],
                "sha256": doc["sha256"],
                "observed_at": doc["retrieved_at"],
                "locator": locator,
            }
            status = "outline" if year is None else "parsed" if raw is not None else "catalog"
            yield card(catalog[key], year, source, status, admission(key, year))


def catalog_rows(catalog):
    # Campaign-only observations do not declare a curriculum for this intake.
    for key, origin, name in [
        ("rudn-pi", "rudn-pi", "Прикладная информатика"),
        ("tsu-se-ru", "tsu-pe", "Программная инженерия, на русском языке"),
        ("tusur-se", "tusur-pe", "Программная инженерия"),
        ("it-ai360", "it-ai360", "AI360: ML Native"),
    ]:
        meta = dict(catalog[origin], id=key, name=name)
        if key == "tsu-se-ru":
            meta["level"] = "basic_higher"
        facts = admission(key, 2026)
        yield card(meta, 2026, facts[-1]["source"], "catalog", facts)
    yield from polytechnic_rows()


def polytechnic_rows():
    for key, name, year, info in polytechnic():
        meta = {
            "id": key,
            "name": name,
            "organization": "spb",
            "level": "bachelor",
            "campus": None,  # Publisher address is not proof of a teaching campus.
            "code": "09.03.04",
            "direction": "Программная инженерия",
        }
        from spb import route

        yield {**card(meta,year,info["source"],"catalog",[info]),"route":route(key)}


def prepare(raw=None, holdout=None):
    if (raw is None) != (holdout is None):
        raise ValueError("Both --raw and --holdout are required for full mode")
    catalog = {p["id"]: p for p in records("programs")}
    items = list(plan_rows(catalog, raw, holdout)) + list(catalog_rows(catalog))
    if len({p["id"] for p in items}) != len(items):
        raise ValueError("Duplicate program/cohort identity")
    if raw is None:
        items = [p for p in items if p["id"] in DEMO]
        next(p for p in items if p["id"] == "nn-rpis-2025")["coverage"] = "excerpt"
        if len(items) != len(DEMO):
            raise ValueError("Demo scope changed")
    return {
        "schema": 1,
        "mode": "demo" if raw is None else "full",
        "programs": sorted(items, key=lambda x: x["id"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, help="Validate the Product academic input files as well")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--holdout", type=Path)
    args = parser.parse_args()
    if args.product:
        from verify_sources import academic

        academic(args.product)
    result = prepare(args.raw, args.holdout)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        result["mode"],
        len(result["programs"]),
        hashlib.sha256(args.out.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    main()
