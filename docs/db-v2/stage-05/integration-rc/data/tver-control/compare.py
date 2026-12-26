"""Join two sealed manual readings without substituting adapter output for either one."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tver"))
from intake import Corpus
from plan import Adapter


def need(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def plan(left, right, corpus, program):
    year = left["start"]
    need(
        year == right["cohort"] and left["academic_year"] == right["academic_year"],
        "academic year and cohort are distinct",
    )
    card, src = corpus.inputs(year)
    need(
        card["cohort"] == year
        and card["name"] == right["profile"] == program["profile"]
        and card["direction"] == right["direction"] == program["name"]
        and card["code"] == right["code"] == program["code"]
        and card["university"] in right["university"]
        and card["university"] in program["institution"]
        and program["faculty"] == right["faculty"]
        and card["route"]["study_form"] == right["mode"] == program["mode"].casefold()
        and card["route"]["duration_months"]
        == right["years"] * 12
        == program["years"] * 12
        and right["qualification"] == program["qualification"].casefold()
        and (not card["admission"]) == (year == 2025),
        "title, route or campaign",
    )
    edition = Adapter(year, "comparison").parse(src)[0]
    elements = {e["code"]: e for e in edition["elements"]}
    rows = left["rows"]
    compared = set()
    segments = 0
    accounting = []
    for a, b in zip(rows, right["page2_rows"], strict=True):
        need(
            (a["index"], a["name"], a["mark"], a["ze"], a["hours"], a["terms"])
            == (b["index"], b["name"], b["flag"], b["ze"], b["hours"], b["semesters"]),
            "independent rows",
        )
        if a["count_main"] != b["in_main_sum"]:
            accounting.append(a["row"])
        if a["role"] in ("aggregate", "choice_group"):
            continue
        row = elements[a["index"]]
        obs = row["observation"]
        need(
            (a["name"], a["mark"], a["ze"], a["hours"])
            == (
                row["title"],
                obs["sign"],
                int(obs["credits"]) if obs.get("credits") else None,
                int(obs["hours"]),
            ),
            "element",
        )
        terms = {}
        for term in row["terms"]:
            pairs = {q["measure"]: (q["value"], q["unit"]) for q in term["quantities"]}
            need(
                pairs["total"][1] == "academic_hour"
                and ("credits" not in pairs or pairs["credits"][1] == "з.е."),
                "units",
            )
            terms[str(term["semester"])] = [
                pairs.get("credits", (None, None))[0],
                pairs["total"][0],
            ]
        need(terms == a["terms"], "term quantities")
        compared.add(a["index"])
        segments += len(terms)
    # Two strategies count the group total or its flagged alternative.
    # The observed "+" flag does not say which option a student selects.
    need(accounting == [38, 39, 56, 57, 61, 62], "unreviewed accounting difference")
    for pos in accounting[::2]:
        group, option = rows[pos - 1 : pos + 1]
        need(
            group["role"] == "choice_group"
            and option["role"] == "alternative"
            and option["index"].startswith(group["index"] + ".")
            and group["terms"] == option["terms"],
            "choice group",
        )
    totals = right["calculated"]
    need(
        left["main"][:2] == totals["main"]
        and left["main"][2:] == [totals["main_semesters"][str(n)] for n in range(1, 9)]
        and left["with_optional"][:2] == totals["including_optional"],
        "totals",
    )
    need(
        len(compared) == len(edition["elements"]) == 60
        and len(rows) == 77
        and segments == 98,
        "row scope",
    )
    return {
        "start": year,
        "read_rows": len(rows),
        "differences_in_raw_fields": 0,
        "accounting_rows": accounting,
        "elements": len(compared),
        "semesters_with_credits_or_hours": segments,
        "main": totals["main"],
        "with_optional": totals["including_optional"],
    }


def admission(left, right, corpus):
    seats = corpus.facts["seats"]
    for field in seats:
        key = {"regular": "main"}.get(field, field)
        need(
            left["seats"][{"budget": "kcp"}.get(key, key)]
            == right["admission"]["seats"][key]
            == seats[field],
            "places",
        )
    need(
        left["campaign"] == right["admission"]["campaign"] == "2026/2027"
        and corpus.admission[0]["year"] == 2026
        and left["annual_rub"]
        == right["admission"]["tuition"]["rub_per_year"]
        == corpus.facts["annual_rub"],
        "campaign",
    )
    catalog = corpus.facts["catalog_undated"]["facts"]
    need(
        left["catalog"]["budget"]
        == right["catalog"]["budget_label"]
        == int(catalog["Бюджетных мест"])
        and left["catalog"]["paid"]
        == right["catalog"]["paid"]
        == int(catalog["Платных мест"])
        and left["catalog"]["previous_passing"]
        == right["catalog"]["last_year_score"]
        == int(catalog["Проходной балл прошлого года"]),
        "undated catalogue",
    )
    exams = right["admission"]["exams"]
    a = sorted(
        (e["subject"], e["kind"], e["priority"], e["minimum"], e["maximum"])
        for e in left["exams"]
    )
    b = sorted(
        (e["subject"], k, e["priority"], e["min"], e["max"])
        for e in exams["subjects"]
        for k in exams["types"]
    )
    parsed = sorted(
        (e["subject"], e["basis"], e["slot"], e["minimum"])
        for e in corpus.admission[0]["exams"]
    )
    need(
        a == b
        and len(parsed) == 8
        and parsed == [e[:4] for e in a]
        and all(e[-1] == 100 for e in a),
        "exams",
    )
    return {
        "campaign": left["campaign"],
        "categories": seats,
        "undated_budget_label": left["catalog"]["budget"],
        "typed_exams": len(parsed),
        "maxima_in_statement_only": len(parsed),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    for frozen in ["first.sha256", "SHA256SUMS"]:
        for line in (HERE / frozen).read_text().splitlines():
            sha, name = line.split()
            need(digest(HERE / name) == sha, "changed reading")
    a, b = read(HERE / "first.json"), read(HERE / "observations.json")
    indexes = read(HERE / "manifest.json")
    need(digest(HERE / "manifest.json") == b["sha256"]["manifest.json"], "manifest")
    for item in indexes:
        name = item["file"]
        need(
            item["sha256"]
            == a["sha256"][name]
            == b["sha256"][name]
            == digest(args.corpus / name),
            "changed source",
        )
    corpus = Corpus(args.corpus)
    report = {
        "originals": len(indexes),
        "plans": [
            plan(x, y, corpus, a["program"])
            for x, y in zip(a["plans"], b["plans"], strict=True)
        ],
        "admission": admission(a["admission"], b, corpus),
    }
    with args.out.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
