"""Cross-check published items and subtotals against two independent readings."""

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pymupdf
from andromeda_db2.sandbox import need
from plan import CONTROLS, Adapter, grid

HERE = Path(__file__).resolve().parent
READINGS = HERE.parents[1] / "independent/h9-input"


def indexed(name):
    with (READINGS / name / "reading.csv").open(
        "r", encoding="utf-8-sig", newline=""
    ) as src:
        items = list(csv.DictReader(src))
    out = {(int(row["year"]), row["index"]): row for row in items}
    need(len(out) == len(items) == 138, "Incomplete or repeated reading")
    return out


def controls(value):
    out = []
    for part in filter(None, value.split("|")):
        field, sequence = part.split("=")
        need(field in CONTROLS, "Unknown assessment")
        out.extend((field, int(term)) for term in sequence.split(","))
    return sorted(out)


def codes(value):
    return [s.strip() for s in value.split(";") if s.strip()]


def inspect(payload, year, first, second):
    adapter = Adapter(year, "local")
    (edition,) = adapter.parse(SimpleNamespace(payload=payload))
    with pymupdf.open(stream=payload, filetype="pdf") as source:
        rows = {row["code"]: row for row in grid(source[1]) if row.get("code")}
    expected = {code for y, code in first if y == year}
    need(expected == set(rows) == set(adapter.competences), "Incomplete plan")
    leaves = {e["code"]: e for e in edition["elements"]}
    need(len(leaves) == 60, "Changed item list")
    summary = Counter()
    unique = set()
    mapping = {}
    evidence = []
    for code in sorted(expected):
        left = first[year, code]
        right = second[year, code]
        for field in ("page", "title", "controls", "competencies"):
            need(left[field] == right[field], f"{year} {code} disputed {field}")
        actual = rows[code]
        need(
            left["page"] == "2" and actual["title"].split() == left["title"].split(),
            f"{year} {code} title mismatch",
        )
        parsed = codes(actual["competences"])
        need(parsed == left["competencies"].split("|"), f"{year} {code} competencies")
        unique.update(parsed)
        mapping[code] = parsed
        pairs = controls(left["controls"])
        raw = sorted(
            (name, int(digit))
            for name in CONTROLS
            for digit in actual.get(name, "")
            if digit.strip()
        )
        need(raw == pairs, f"{year} {code} assessment column mismatch")
        summary.update(rows=1, codes=len(parsed), controls=len(pairs))
        if code in leaves:
            item = leaves[code]
            seen = sorted(
                (ctl["kind"], term["semester"])
                for term in item["terms"]
                for ctl in term["controls"]
            )
            need(
                seen == pairs and codes(item["observation"]["competences"]) == parsed,
                f"{year} {code} SDK input mismatch",
            )
            summary.update(leaves=1, item_codes=len(parsed), item_controls=len(seen))
        evidence.append((code, pairs, parsed))
    need(
        summary["rows"] == 69
        and summary["controls"] == 192
        and summary["item_controls"] == 102,
        "Unexpected subtotals or missing assessments",
    )
    need(
        len(unique) == 84 and summary["item_codes"] == {2025: 428, 2026: 431}[year],
        "Unexpected competency inventory",
    )
    encoded = json.dumps(evidence, ensure_ascii=False, separators=(",", ":")).encode()
    return dict(
        year=year,
        source_sha256=hashlib.sha256(payload).hexdigest(),
        associations_sha256=hashlib.sha256(encoded).hexdigest(),
        distinct_codes=len(unique),
        **dict(summary),
    ), mapping


def synthetic():
    def example(spans):
        page = SimpleNamespace(
            get_drawings=lambda: [
                {"rect": pymupdf.Rect(25.2, y, 35, y + 0.1)} for y in (40, 50, 60)
            ],
            get_text=lambda mode: {
                "blocks": [
                    {
                        "lines": [
                            {
                                "spans": [
                                    {"text": value, "bbox": (x, 43.1, right, 45.3)}
                                    for x, right, value in spans
                                ]
                            }
                        ]
                    }
                ]
            },
        )
        return grid(page)[0]

    fields = example(
        [
            (84.26, 89.60, "12347"),
            (89.60, 90.35, " "),
            (90.35, 95.69, "11234"),
            (117.2, 118.38, "4"),
            (124.1, 125.2, "7"),
            (164.5, 166.34, "3"),
            (170.9, 172.13, "8"),
        ]
    )
    need(
        fields
        == {
            "Экзамен": "12347",
            "Зачет": "11234",
            "credits": "4",
            "expert": "7",
            (1, "credits"): "3",
            (1, "total"): "8",
        },
        "Cross-column concatenation",
    )
    for span in [
        (84.26, 101.78, "12347 11234"),
        (89.1, 90.5, "1"),
        (164.5, 166.34, "1 2"),
    ]:
        try:
            example([span])
        except RuntimeError as err:
            need(
                "span" in str(err) or "Unaligned" in str(err), "Unexpected grid failure"
            )
        else:
            raise ValueError("Ambiguous numeric cell was accepted")
    return {"adjacent_fields": 6, "rejected": 3}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    need(
        not any((path / ".git").exists() for path in out.parents),
        "Output must be outside Git",
    )
    first = indexed("plan")
    second = indexed("grid")
    need(set(first) == set(second), "Independent indices differ")
    pins = json.loads((HERE / "sample.json").read_bytes())["sources"]
    totals = []
    items = {}
    for year in (2025, 2026):
        name = f"plan{year}.pdf"
        payload = (args.corpus / name).read_bytes()
        need(
            hashlib.sha256(payload).hexdigest() == pins[name]["sha256"],
            "Unexpected PDF",
        )
        stats, items[year] = inspect(payload, year, first, second)
        totals.append(stats)
    need(items[2025].keys() == items[2026].keys(), "Plan structure changed")
    changed = {}
    for index, latest in items[2026].items():
        old = items[2025][index]
        if latest != old:
            need(not Counter(old) - Counter(latest), "Missing competencies")
            changed[index] = sorted((Counter(latest) - Counter(old)).elements())
    need(
        changed
        == {
            key: ["ОПК-5.1", "ОПК-5.2", "ОПК-5.3"] for key in ["Б1.О.03", "Б1.О.03.08"]
        },
        "Changed competency attribution",
    )
    report = {
        "status": "PASS",
        "adapter": Adapter.version,
        "observed": totals,
        "additions": changed,
        "synthetic": synthetic(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as dest:
        json.dump(report, dest, indent=2, ensure_ascii=False)
        dest.write("\n")
    print("PASS", Adapter.version, "two blind readings, 138 indexed lines")


if __name__ == "__main__":
    main()
