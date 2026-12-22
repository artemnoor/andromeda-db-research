"""Check the frozen transcription, source totals and applicant examples."""
import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path

from lab import ROOT, load, read_json, summarize, write_json
from model import digest, possible_selection, project


def audit(pairs):
    index = {(e["document"], e["cohort"], r["locator"]): r
             for e, rows in pairs for r in rows}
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
            fields = {
                "credits": str(r.get("credits")) if r.get("credits") is not None else "",
                "hours": str(r.get("hours")) if r.get("hours") is not None else "",
                "semesters": ",".join(str(t["semester"]) for t in r["terms"]),
                "control_signature": ",".join("/".join(c["label"] for c in t["controls"]) for t in r["terms"]).strip(","),
            }
            errors = {k: {"expected": expected[k], "actual": v} for k, v in fields.items() if expected[k] != v}
            if errors:
                mismatches.append(dict(locator=key, issue=errors))
    totals = []
    summaries = summarize(pairs)
    for result in summaries:
        comparison = result["assessment_totals"]
        published = [r for r in result["observed_totals"] if "в академических часах" in r["title"]]
        if not published:
            published = [r for r in result["observed_totals"] if r["title"].startswith(("Блок", "Б.1.", "Б.2.", "Б.3."))]
        if not published:
            continue
        p = {k: sum(row[k] or 0 for row in published) for k in ("credits", "hours")}
        by_term = defaultdict(lambda: {"credits": [], "hours": []})
        for row in published:
            for n, credits, hours in row["term_vector"]:
                if credits is not None:
                    by_term[n]["credits"].append(credits)
                if hours is not None:
                    by_term[n]["hours"].append(hours)
        term_errors = []
        term_unknown = []
        for total in result["published_course_hours"]:
            n = total["semester"]
            value = comparison["by_semester"].get(n, {}).get("hours")
            if value is None:
                term_unknown.append({"semester": n, "published_hours": total["hours"]})
            elif value != total["hours"]:
                term_errors.append({"semester": n, "field": "hours", "expected": total["hours"], "observed": value})
        for n, expected in sorted(by_term.items()):
            observed = comparison["by_semester"].get(n, {})
            for field, values in expected.items():
                if values and sum(values) != observed.get(field):
                    term_errors.append(dict(semester=n, field=field, expected=sum(values), observed=observed.get(field)))
        totals.append(dict(document=result["document"], cohort=result["cohort"], source=p,
            calculated=comparison["plan_sum"], match=p == comparison["plan_sum"], term_errors=term_errors, term_unknown=term_unknown))
    choice_edition = next(r for r in summaries if r["document"] == "nn-rpis-plan-2025")
    rules = choice_edition["choice"]
    group = "Б1.В.ДВ.02"
    conflict = possible_selection(rules, {group: rules[group]["options"][:2]})
    assert conflict == "incompatible"
    career = read_json(ROOT / "data/career.json")
    career["teaching"] += read_json(ROOT / "data/control-career.json")
    projections = project(pairs, career["teaching"], career["requirements"], "career-skills-v1")
    return {"sample": dict(checking), "mismatches": mismatches, "totals": totals,
            "choice_example": {"plan": choice_edition["document"], "group": group,
                               "options": rules[group]["options"][:2], "result": conflict},
            "path_states": dict(Counter(r["state"] for r in projections)), "path_digest": digest(projections),
            "semantic_corpus_digest": digest([x["semantic_digest"] for x in summaries]),
            "metrics": [{"document": s["document"], "cohort": s["cohort"], "organization": s["organization"],
                         "status": s["status"], "rows": s["rows"], "occurrences": s["occurrences"],
                         "with_control": s["with_control"], "coordinates": s["coordinates"],
                         "unresolved": s["unresolved"], "unknown_groups": s["assessment_totals"]["unknown_groups"]}
                        for s in summaries]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    pairs = load(args.raw, True)
    write_json(args.out, audit(pairs))


if __name__ == "__main__":
    main()
