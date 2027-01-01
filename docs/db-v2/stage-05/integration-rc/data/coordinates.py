"""Independent coordinate checks against source bytes. No plan, adapter or product imports."""

import argparse
import csv
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import fitz
import openpyxl

ROOT = Path(__file__).resolve().parents[2] / "05-03-01-curriculum-careers"
CHECKS = ROOT / "remediation"


def clean(text):
    return "".join(str(text).casefold().split())


def examine(raw, extra):
    misses = []
    counts = Counter()

    def compare(group, document, key, valid):
        counts[group] += 1
        if not valid:
            misses.append([group, document, key])

    @lru_cache(maxsize=24)
    def words(path, number):
        with fitz.open(path) as pdf:
            return pdf[number - 1].get_text("words")

    def strip(path, number, bbox):
        x1, y1, x2, y2 = bbox
        return clean(
            " ".join(
                w[4]
                for w in words(path, number)
                if x1 <= (w[0] + w[2]) / 2 <= x2 and y1 <= (w[1] + w[3]) / 2 <= y2
            )
        )

    @lru_cache(maxsize=6)
    def sheet(document, name):
        book = openpyxl.load_workbook(raw / (document + ".xlsx"), read_only=True, data_only=True)
        try:
            return list(book[name].values)
        finally:
            book.close()

    for row in json.loads((CHECKS / "blind-pdf.json").read_bytes())["rows"]:
        doc = row["file_id"]
        observed = strip(raw / (doc + ".pdf"), row["page"], row["row_locator"]["page_bbox_pt"])
        compare("pdf_anchor", doc, row["page"], clean(row["title"])[:12] in observed)
    for row in json.loads((CHECKS / "blind-xlsx.json").read_bytes())["records"]:
        doc = row["document_id"]
        locator = row["locator"]
        if isinstance(locator, str):
            name, cell = locator.split("!")
            top, col = openpyxl.utils.cell.coordinate_to_tuple(cell.split(":")[0])
            values = sheet(doc, name)[top - 1]
            found = (
                clean(row["name"]) in {clean(x) for x in values[col - 1 :]}
                if ":" in cell
                else (clean(row["name"]) == clean(values[col - 1]))
            )
            compare("sheet_anchor", doc, locator, found)
        else:
            x, top, _, bottom = locator["row_anchor_bbox"]
            observed = strip(raw / (doc + ".pdf"), locator["page"], (x - 1, top - 3, 400, bottom + 4))
            compare("tsu_anchor", doc, locator["layout_line"], clean(row["name"])[:10] in observed)

    leaves = 0
    for oracle in sorted(CHECKS.glob("tusur-*-oracle.json")):
        data = json.loads(oracle.read_bytes())
        doc = data["file_id"]
        for row in data["rows"]:
            a, b, c, d = row["code_bbox_pt"]
            key = clean(row["code"])
            observed = strip(extra / (doc + ".pdf"), row["page"], (a - 1, b - 1, c + 1, d + 1))
            compare("tusur_code", doc, key, key in observed)
            leaves += row["kind"] not in ("module", "choice_group", "facultative_unpopulated_module")
    # Legacy PDF coordinates refer to table indices rather than raw page positions.
    # This gate checks page existence and the declared measures on that page only.
    with (ROOT / "evidence/manual-checks.csv").open(encoding="utf-8-sig") as file:
        for item in csv.DictReader(file, delimiter=";"):
            doc = item["document"]
            loc = item["locator"]
            if "!" in loc:
                name, area = loc.split("!")
                top, col = openpyxl.utils.cell.coordinate_to_tuple(area.split(":")[0])
                values = sheet(doc, name)[top - 1]
                observed = {clean(x) for x in values if x is not None}
                match = bool(values[col - 1]) if ":" not in area else bool(observed)
                group = "legacy_sheet"
            else:
                number = int(re.fullmatch(r"p(\d+):table\d+:r\d+", loc)[1])
                observed = {w[4] for w in words(raw / (doc + ".pdf"), number)}
                match = bool(observed)
                group = "legacy_pdf_page"
            compare(
                group, doc, loc, match and all(item[m] in observed for m in ("credits", "hours") if item[m])
            )

    return {"checked": dict(counts), "tusur_components": leaves, "deviations": misses}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ["raw", "holdout", "out"]:
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    result = examine(args.raw, args.holdout)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(result["checked"], "deviations", len(result["deviations"]))
    if result["deviations"] or sum(result["checked"].values()) != 563 or result["tusur_components"] != 258:
        raise SystemExit(1)
