"""Exercise a frozen adapter set and compare an adapted TUSUR plan to blind observations."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from time import perf_counter

from openpyxl.utils.exceptions import InvalidFileException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters import clean, extract
from lab import read_json, verify, write_json
from model import baseline_totals, digest


def measure(path, doc, names):
    return {name: classify(path, dict(doc, adapter=name)) for name in names}


def classify(path, doc):
    start = perf_counter()
    try:
        rows = extract(path, doc)
    except (InvalidFileException, ValueError, KeyError) as error:
        return {"error": type(error).__name__, "detail": str(error), "machine_ms": round((perf_counter()-start)*1000,3)}
    return {"rows": dict(Counter(r["category"] for r in rows)), "digest": digest(rows),
            "machine_ms": round((perf_counter()-start)*1000,3)}


def verify_tusur(path, doc, oracle):
    start = perf_counter()
    rows = extract(verify(path, doc), doc)
    machine = round((perf_counter()-start)*1000,3)
    counts, deviations, absent = Counter(), [], []
    for expected in oracle["rows"]:
        top, bottom = expected["code_bbox_pt"][1::2]
        pool = [r for r in rows if r["locator"].startswith(f"p{expected['page']}:")
                and r.get("source_box") and r["source_box"][1] <= (top+bottom)/2 < r["source_box"][3]]
        if len(pool) != 1:
            absent.append(expected["code"])
            continue
        row = pool[0]
        counts["matched_indexed_coordinates"] += 1
        leaf = expected["kind"] not in {"module", "choice_group", "facultative_unpopulated_module"}
        want = {"code": expected["code"], "title": clean(expected["title"]), "credits": expected["credit_units"],
                "hours": expected["hours"], "forms": {n: v for n, v in expected["controls_by_semester"].items() if v},
                "credits_by_semester": expected["semester_credits"], "hours_by_semester": expected["semester_hours_derived"],
                "counted": expected["count_in_plan"], "semesters": expected["active_semesters"], "leaf": leaf}
        actual_terms = {t["semester"]: t for t in row["terms"]}
        forms = {str(n): dict(Counter(c["label"] for c in t["controls"]))
                 for n,t in actual_terms.items() if t["controls"]}
        vector = {k: [actual_terms.get(n, {}).get("quantities", {}).get(k) for n in range(1,len(expected["semester_credits"])+1)]
                  for k in ("credits","hours")}
        found = {"code": row.get("code"), "title": clean(row.get("title")), "credits": row.get("credits"),
                 "hours": row.get("hours"), "forms": forms, "credits_by_semester": vector["credits"],
                 "hours_by_semester": vector["hours"], "counted": row.get("included_marker"),
                 "semesters": sorted(actual_terms), "leaf": row["category"] == "item"}
        if row.get("published_title") == want["title"] and found["title"] != want["title"]:
            counts["title_line_wrap_equivalences"] += 1
            found["title"] = row["published_title"]
        for k, v in want.items():
            counts[k+"_checked"] += 1
            if found[k] == v:
                counts[k+"_equal"] += 1
            else:
                deviations.append({"code": expected["code"], "locator": row["locator"], "field": k,
                                   "expected": v, "actual": found[k], "leaf": leaf})
    totals = baseline_totals(rows, doc["adapter"])
    return {"document": doc["id"], "source_sha256": doc["sha256"], "indexed_denominator": len(oracle["rows"]),
            "leaf_denominator": sum(r["kind"] not in {"module", "choice_group", "facultative_unpopulated_module"} for r in oracle["rows"]),
            "rows": dict(Counter(r["category"] for r in rows)), "comparison": dict(counts),
            "missing": absent, "deviations": deviations, "machine_ms": machine,
            "known_limits": oracle.get("ambiguities", []), "calculated": totals, "data_digest": digest(rows),
            "manual_row_corrections": sum(r["verification"].startswith("manual") for r in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--doc", type=Path, required=True)
    parser.add_argument("--oracle", type=Path)
    parser.add_argument("--adapters", nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    doc = read_json(args.doc)
    if args.adapters:
        output = measure(verify(args.pdf, doc), doc, args.adapters)
    else:
        output = verify_tusur(args.pdf, doc, read_json(args.oracle))
    write_json(args.out, output)
    if args.oracle and (output["missing"] or output["deviations"]):
        raise SystemExit("source oracle deviations remain")


if __name__ == "__main__":
    main()
