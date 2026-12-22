"""Audit independent source observations and the completeness of sums."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
import re

from adapters import clean
from lab import ROOT, load, read_json, reviewed, summarize, write_json
from model import digest, project, quantity_total


def legacy_checks(pairs):
    index = {(e["document"], e["cohort"], r["locator"]): r for e, rows in pairs for r in rows}
    checking = Counter()
    mismatches = []
    with (ROOT / "evidence/manual-checks.csv").open(newline="", encoding="utf-8-sig") as file:
        for expected in csv.DictReader(file, delimiter=";"):
            key = expected["document"], int(expected["cohort"]) if expected["cohort"] else None, expected["locator"]
            checking[expected["organization"]] += 1
            r = index.get(key)
            if r is None:
                mismatches.append(dict(locator=key, issue="row_missing"))
                continue
            terms = index[key[:2]+(r["choice"],)]["terms"] if r.get("term_basis") == "choice_slot" else r["terms"]
            fields = {
                "credits": str(r.get("credits")) if r.get("credits") is not None else "",
                "hours": str(r.get("hours")) if r.get("hours") is not None else "",
                "semesters": ",".join(str(t["semester"]) for t in terms),
                # The original worksheet's audit recorded unique control labels only.
                "control_signature": ",".join("/".join(dict.fromkeys(c["label"] for c in t["controls"]))
                                              for t in terms).strip(","),
            }
            errors = {k: {"expected": expected[k], "actual": v} for k, v in fields.items() if expected[k] != v}
            if errors:
                mismatches.append(dict(locator=key, issue=errors))
    return dict(sample=dict(checking), mismatches=mismatches)


def expected_rows():
    for item in read_json(ROOT / "remediation/blind-pdf.json")["rows"]:
        cells = item["semester_cells"]
        doc = item["file_id"]
        rudn = doc.startswith("rudn-")
        yield dict(university="РУДН" if rudn else "МГТУ", document_id=doc, cohort=item["cohort"],
            sha256=item["sha256"],
            locator={"page": item["page"], "row_anchor_bbox": item["row_locator"]["page_bbox_pt"]},
            code=item["code"], name=item["title"], credits=item["credit_units"], academic_hours=item["hours"],
            counted_in_plan_source=item["count_in_plan"], semesters=item["semesters"],
            semester_workload={str(c["semester"]): {"credits": c["credit_units"], "academic_hours": c["hours"]}
                               for c in cells},
            controls_by_semester=None if rudn else {str(c["semester"]): c["control"].split()
                                                    for c in cells if c["control"]},
            source_contact={str(c["semester"]): c.get("contact_grid_labels") for c in cells} if rudn else None,
            unavailable=item["unavailable"])
    yield from read_json(ROOT / "remediation/blind-xlsx.json")["records"]


def coordinate_match(locator, row):
    got = row["locator"]
    if isinstance(locator, str):
        return got.split(":")[0] == locator.split(":")[0]
    box = row.get("source_box")
    if box is None or not got.startswith(f"p{locator['page']}:"):
        return False
    top, bottom = locator["row_anchor_bbox"][1::2]
    return box[1] <= (top+bottom)/2 < box[3]


def check_blind(pairs, expected=None):
    rows_by_doc = {(edition["document"], edition["cohort"]): rows for edition, rows in pairs}
    counts = defaultdict(Counter)
    deviations = []
    for expected in expected_rows() if expected is None else expected:
        doc = expected["document_id"]
        key = doc, expected["cohort"]
        counter = counts[expected["university"]]
        counter["sample"] += 1
        counter["unavailable_fields"] += len(expected["unavailable"])
        pool = [r for r in rows_by_doc.get(key, []) if coordinate_match(expected["locator"], r)]
        locator = expected["locator"]
        if len(pool) != 1:
            counter["coordinate_error"] += 1
            deviations.append(dict(document=doc, locator=locator, candidates=[r["locator"] for r in pool]))
            continue
        row = pool[0]
        terms = {str(t["semester"]): t for t in row["terms"]} if row.get("term_basis") != "choice_slot" else {}
        checks = {"code": row.get("code") or None, "name": clean(row.get("title")), "credits": row.get("credits"),
                  "academic_hours": row.get("hours"), "semesters": list(map(int, terms))}
        target = {k: expected[k] for k in checks}
        target["name"] = clean(target["name"])
        if expected.get("observed_code_prefix") is not None:
            checks["observed_code_prefix"] = row.get("observed_code_prefix")
            target["observed_code_prefix"] = expected["observed_code_prefix"]
        unknown = set(expected["unavailable"])
        absence_checks = {}
        for field in ("code", "credits", "academic_hours"):
            if field in unknown and target[field] is None:
                absence_checks[field] = (checks.pop(field), target.pop(field))
        if expected.get("sha256"):
            checks["sha256"], target["sha256"] = row["source_sha256"], expected["sha256"]
        if expected.get("counted_in_plan_source") is not None:
            checks["counted"], target["counted"] = row.get("included_marker"), expected["counted_in_plan_source"]
        if expected.get("controls_by_semester") is not None:
            checks["controls_by_semester"] = {n: [rate(c["label"]) for c in t["controls"]]
                                             for n, t in terms.items() if t["controls"]}
            target["controls_by_semester"] = {n: [rate(x) for x in v] for n, v in expected["controls_by_semester"].items() if v}
        for n, quantities in expected.get("semester_workload", {}).items():
            for field, internal in (("credits", "credits"), ("academic_hours", "hours")):
                k = f"{n}.{field}"
                checks[k], target[k] = terms.get(n, {}).get("quantities", {}).get(internal), quantities[field]
        for n, credits in expected.get("semester_credits", {}).items():
            k = f"{n}.credits"
            checks[k], target[k] = terms.get(n, {}).get("quantities", {}).get("credits"), credits
        for n, amounts in (expected.get("source_contact") or {}).items():
            for field, internal in (("Лек", "lecture_source_units"), ("Лаб", "lab_source_units"), ("Пр", "practice_source_units")):
                k = f"{n}.{field}"
                checks[k], target[k] = terms.get(n, {}).get("quantities", {}).get("detail", {}).get(internal), amounts[field]
        if "controls_by_semester" in unknown and expected.get("controls_by_semester") is None:
            absence_checks["controls_by_semester"] = ([c for t in terms.values() for c in t["controls"]], [])
        errors = {k: {"expected": v, "actual": checks[k]} for k, v in target.items() if checks[k] != v}
        counter["checked_absences"] += len(absence_checks)
        errors.update({k: {"expected": v, "actual": a} for k,(a,v) in absence_checks.items() if a != v})
        counter["checked_fields"] += len(checks)
        counter["passed_fields"] += len(checks) - len(errors.keys() & checks.keys())
        counter["row_error" if errors else "row_equal"] += 1
        if errors:
            deviations.append(dict(document=doc, locator=locator, actual_locator=row["locator"], fields=errors))
    return {"by_university": {k: dict(v) for k, v in counts.items()}, "deviations": deviations}


def rate(label):
    letters = re.sub(r"\s", "", label).casefold().replace("ё", "е")
    return {"экз": "экзамен", "зчт": "зачет", "зчтсoц.": "зачетсоц."}.get(letters, letters)


def compare_totals(summary):
    comparison = summary["assessment_totals"]
    published = [r for r in summary["observed_totals"] if "в академических часах" in r["title"]]
    if not published:
        published = [r for r in summary["observed_totals"] if r["title"].startswith(("Блок", "Б.1.", "Б.2.", "Б.3."))]
    if not published:
        return None
    metrics = {}
    terms = defaultdict(lambda: {"credits": [], "hours": []})
    for key in ("credits", "hours"):
        metrics[key] = {"source": quantity_total([("known" if row[key] is not None else "unknown", row[key])
                                                for row in published]),
                        "calculated": comparison["plan_metrics"][key]}
    for row in published:
        for n, credits, hours in row["term_vector"]:
            for key, value in (("credits", credits), ("hours", hours)):
                terms[n][key].append(("known" if value is not None else "unknown", value))
    overrides = {r["semester"]: r for r in summary["published_course_hours"]}
    for n in sorted(set(terms) | set(overrides)):
        for key in ("credits", "hours"):
            source = quantity_total(terms[n][key])
            if n in overrides and overrides[n][key] is not None:
                source = quantity_total([("known", overrides[n][key])])
            actual = comparison["semester_metrics"].get(n, {}).get(key, quantity_total([]))
            metrics[f"s{n}.{key}"] = {"source": source, "calculated": actual}
    for metric in metrics.values():
        a, b = metric["source"]["value"], metric["calculated"]["value"]
        metric["status"] = "incomplete" if a is None or b is None else "equal" if a == b else "mismatch"
    return dict(document=summary["document"], cohort=summary["cohort"], metrics=metrics,
                match=all(value["status"] == "equal" for value in metrics.values()))


def audit(pairs, ledger, use_legacy=True):
    summaries = summarize(pairs)
    projections = project(pairs, ledger)
    return {
        "legacy": legacy_checks(pairs) if use_legacy else None, "blind": check_blind(pairs),
        "totals": [t for summary in summaries if (t := compare_totals(summary))],
        "path_states": dict(Counter(r["state"] for r in projections)), "path_digest": digest(projections),
        "semantic_corpus_digest": digest([x["semantic_digest"] for x in summaries]),
        "metrics": [{"document": s["document"], "cohort": s["cohort"], "organization": s["organization"],
                    "status": s["status"], "rows": s["rows"], "occurrences": s["occurrences"],
                    "with_control": s["with_control"], "coordinates": s["coordinates"],
                    "unresolved": s["unresolved"], "unknown_groups": s["assessment_totals"]["unknown_groups"]}
                    for s in summaries],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pairs = load(args.raw, True)
    write_json(args.out, audit(pairs, reviewed(args.raw, True)))


if __name__ == "__main__":
    main()
