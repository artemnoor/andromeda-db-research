"""ETU 01.03.02. Reconcile only the explicitly selected facts. No network or DB."""

import json
import re
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
READINGS = {
    "first.json": "c642bc9adbb9caa17ae99ce956fb96308e9bed79bc1648b90726f516d84dfd5e",
    "observations.json": "126dad3e2dee8977a7e1b1f18faaf4c981d02b717ded00ae8c070454b3fc9579",
}
SOURCES = json.loads((HERE / "sources.json").read_bytes())
DOC_DATE = (
    "2026-12-26T17:54:00Z"  # End of the observation window, not publication time.
)


def check(ok, label):
    if not ok:
        raise ValueError(f"ETU review required at {label}")


def verified(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, path.name)
    return data


def compact(s):
    return "".join(s.lower().split())


def equal(x, y):
    return json.dumps(x, sort_keys=True) == json.dumps(y, sort_keys=True)


class Control:
    def __init__(self):
        self.by_group = Counter()

    def compare(self, group, label, first, second, observed):
        check(equal(first, second) and equal(first, observed), group + "/" + label)
        self.by_group[group] += 1
        return observed


def academic(a, b, raw, compare):
    # Project onto the allowlist. Do not copy the full API response to the database.
    program = {
        k: raw[k]
        for k in (
            "id",
            "cipher",
            "specialty",
            "profile",
            "studyLevel",
            "studyForm",
            "studyPeriod",
            "department",
            "planIds",
        )
    }
    for k, item in b["program"].items():
        root, *path = k.split(".")
        left = a["program"][root]
        check(left["source"] == "primary.json#/" + root and item["path"] == "$." + k, k)
        x, y = left["value"], program[root]
        for sub in path:
            x, y = x[sub], y[sub]
        compare("program", k, x, item["value"], y)
    check(
        program["studyLevel"]["title"] == "Бакалавриат"
        and program["studyForm"]["title"] == "Очная форма",
        "route",
    )
    check(program["studyPeriod"] == f"{b['duration_years']} года", "duration")
    check(program["cipher"] == "01.03.02", "direction")
    plans = []
    for n, (left, right, year) in enumerate(
        zip(a["plans"], b["cohorts"], raw["years"], strict=True)
    ):
        prefix = f"primary.json#/years/{n}"
        checked_path = f"$.years[{n}]"
        check(
            left["year_source"] == prefix
            and left["plan_source"] == prefix + "/plans/0",
            prefix,
        )
        (plan,), (record,) = year["plans"], right["plans"]
        check(year["planIds"] == [plan["id"]], prefix)
        idx = program["planIds"].index(plan["id"])
        check(
            left["root_id_source"] == f"primary.json#/planIds/{idx}"
            and record["root_link"]
            == {"path": f"$.planIds[{idx}]", "value": plan["id"]},
            prefix,
        )
        for group, keys, src, observed, ptr in [
            (
                "year",
                ("enrollYear", "studyYear", "course", "studentCount", "planIds"),
                right,
                year,
                checked_path,
            ),
            (
                "plan",
                ("id", "fileName", "opopFileName", "groups", "opopId"),
                record,
                plan,
                checked_path + ".plans[0]",
            ),
        ]:
            for field in keys:
                loc = ptr + "." + field
                if field == "opopId" and field not in observed:
                    check(
                        field not in left[group] and src[field]["missing_path"] == loc,
                        loc,
                    )
                    continue
                check(src[field]["path"] == loc, loc)
                compare(
                    group, loc, left[group][field], src[field]["value"], observed[field]
                )
        cohort = int(year["enrollYear"].split("-")[0])
        check(
            year["studyYear"] == "2026-2027" and cohort + year["course"] == 2027, prefix
        )
        plans.append(
            (
                cohort,
                f"/years/{n}/plans/0, /planIds/{idx}",
                dict(
                    external_plan_id=plan["id"],
                    course=year["course"],
                    study_year=2026,
                    plan_filename=plan["fileName"],
                    opop_filename=plan["opopFileName"],
                    **(
                        {"external_opop_id": plan["opopId"]} if "opopId" in plan else {}
                    ),
                ),
            )
        )
    check(
        len(plans) == len(set(program["planIds"])) == len(program["planIds"]) == 4
        and {p[2]["external_plan_id"] for p in plans} == set(program["planIds"]),
        "root plans",
    )
    return program, plans


def words(data, page):
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return doc[page - 1].get_text("words")


def clip(row, box):
    x0, y0, x1, y1 = box
    return "".join(
        w[4]
        for w in row
        if x0 <= (w[0] + w[2]) / 2 < x1 and y0 <= (w[1] + w[3]) / 2 < y1
    )


def pdf_control(a, b, docs, program, compare):
    # The second annotation supplies physical coordinates, the first is an independent value check.
    evidence = b["evidence"]
    values = {}
    regions = {}
    cells = {}
    for key in (
        "year",
        "direction",
        "competition",
        "exams",
        "choice",
        "best",
        "scale",
        "budget",
        "paid",
        "seats",
        "domestic",
        "foreign",
        "old_exams",
        "old_budget",
        "old_paid",
    ):
        loc = evidence[key]
        row = words(docs[loc["file"]], loc["page"])
        values[key] = clip(row, loc["bbox"])
        regions[key] = {k: clip(row, bb) for k, bb in loc.get("regions", {}).items()}
        if key in (
            "direction",
            "competition",
            "exams",
            "budget",
            "paid",
            "seats",
            "domestic",
            "foreign",
        ):
            check(
                values[key].startswith(
                    program["cipher"] + program["specialty"].replace(" ", "")
                ),
                key,
            )
        if key in ("direction", "competition", "exams", "seats"):
            check("2026/27" in regions[key]["header"], key)
        cells[key] = {}
        for name, cell in loc.get("cells", {}).items():
            box = cell["bbox"]
            text = clip(row, box)
            check(text == cell["text_no_spaces"], key + "/" + name)
            if key in ("budget", "paid"):
                header = clip(row, [box[0], 56, box[2], box[1]])
                check(
                    compact(b["exams"]["subjects"][name]) in compact(header),
                    key + "/" + name,
                )
            if text == "-":
                check(name == "correspondence", key)
                continue
            check(re.fullmatch(r"\d+(,0)?", text), key)
            cells[key][name] = int(text.split(",")[0])
    for key in ("old_budget", "old_exams"):
        file = evidence[key]["file"]
        compare(
            "excluded",
            file,
            next(x["reason"] for x in a["excluded"] if x["source"]["file"] == file),
            next(x["year"] for x in b["excluded_from_2026"] if x["file"] == file),
            re.search(r"20\d\d/\d\d", regions[key]["header"])[0],
        )
    check(values["old_paid"].endswith("55506055"), "legacy thresholds")
    lc, rc = a["campaign"], b["competition"]
    compare(
        "campaign",
        "year",
        lc["academic_year"],
        rc["year"],
        re.search(r"20\d\d/\d\d", values["year"])[0],
    )
    compare("campaign", "code", lc["code"], rc["code"], program["cipher"])
    compare(
        "campaign",
        "scope",
        compact(lc["competition"]),
        compact(rc["scope"]),
        regions["competition"]["mode"],
    )
    check(
        not regions["competition"]["program_blank"]
        and rc["specific_program"] is None
        and lc["program_cell"].startswith("пусто"),
        "profile",
    )
    compare(
        "campaign",
        "form and funding",
        compact(lc["form"] + "".join(lc["funding"])),
        compact(rc["form"] + "".join(rc["funding"])),
        compact(regions["competition"]["form_funding"]),
    )
    check(
        "одномуилинесколькимпредметам" in values["choice"]
        and "наиболеевысокий" in values["best"]
        and "неменееминимального" in values["best"],
        "choice",
    )
    compare(
        "exam",
        "maximum",
        a["minimum"]["maximum"],
        b["exams"]["max_per_exam_points"],
        int(re.search(r"(\d+)баллов", values["scale"])[1]),
    )
    route = b["exams"]["routes"][0]
    slots = a["exams"][0]["slots"]
    check(
        route["basis"] == "СОО"
        and a["exams"][0]["basis"] == "Среднее общее образование",
        "basis",
    )
    exam_rows = []
    for rank, (slot, codes, entry) in enumerate(
        zip(
            slots,
            route["priority_slots"],
            re.findall(r"(\d)\.([^0-9]+)", regions["exams"]["general"]),
            strict=True,
        ),
        1,
    ):
        check(slot["credit"] == 1 and rank == slot["rank"] == int(entry[0]), "priority")
        compare(
            "slots",
            str(rank),
            list(map(compact, slot["subjects"])),
            [compact(b["exams"]["subjects"][c]) for c in codes],
            entry[1].split("или"),
        )
        for code in codes:
            for funding, fund in (("budget", "Бюджет"), ("paid", "Контракт")):
                check(fund.lower() in regions[funding]["header"].lower(), funding)
                (left,) = [
                    v
                    for v in a["minimum"]["values"]
                    if v["subject"].lower() == b["exams"]["subjects"][code]
                ]
                box = evidence[funding]["cells"][code]["bbox"]
                check(box[0] <= left[funding + "_x"] < box[2], "column")
                minimum = compare(
                    "minima",
                    funding + code,
                    left[funding],
                    b["exams"]["minimum_per_exam_points"][funding][code],
                    cells[funding][code],
                )
                exam_rows.append(
                    {
                        "basis": "СОО",
                        "funding": fund,
                        "subject": left["subject"],
                        "slot": rank,
                        "minimum": minimum,
                        "minimum_state": "known",
                        "applicability": "documented",
                    }
                )
    check(len(exam_rows) == 8, "coverage")
    check(
        "Всеговт.ч.особаяквотавт.ч.отдельнаяквотавт.ч.целеваяквота"
        in regions["seats"]["header"].replace("-", ""),
        "quotas",
    )
    seats = cells["seats"]
    l, r = a["seats"], b["seats"]
    compare("places", "budget", l["budget_total"], r["budget"], seats["budget"])
    compare("places", "paid", l["paid"], r["paid"], seats["paid"])
    for en, ru in (
        ("special", "особая"),
        ("separate", "отдельная"),
        ("target", "целевая"),
    ):
        compare(
            "places",
            en,
            l["included_quotas"][ru],
            r["included_in_budget"][ru],
            seats[en],
        )
    initial = seats["budget"] - sum(seats[k] for k in ("special", "separate", "target"))
    compare(
        "derived",
        "main",
        l["derived_main_budget"]["value"],
        r["derived_initial_main_budget"]["value"],
        initial,
    )
    l, r = a["tuition"], b["tuition"]
    check(
        "гражданРФиприравненныхкним" in regions["domestic"]["title"]
        and "гражданиностранныхгосударствилицбезгражданства"
        in regions["foreign"]["title"],
        "categories",
    )
    for group in ("domestic", "foreign"):
        title = regions[group]["title"]
        check(
            "2026/2027" in title
            and "1-гокурса" in title
            and compact(l["order"]) == compact(r["order"])
            and compact(l["order"]) in compact(title)
            and "Стоимостьобучениявсеместр,руб." in regions[group]["header"],
            group,
        )
    check(
        l["rates"][0]["category"] == r["rates"][0]["category"]
        and [row["extra_russian_required"] for row in r["rates"][1:]] == [False, True]
        and "без необходимости" in l["rates"][1]["category"]
        and "с необходимостью" in l["rates"][2]["category"],
        "language",
    )
    fees = {}
    for index, (key, name) in enumerate(
        (("domestic", "full"), ("foreign", "no_extra"), ("foreign", "extra"))
    ):
        fees[name] = compare(
            "fees",
            name,
            l["rates"][index]["amount"],
            r["rates"][index]["amount"],
            cells[key][name],
        )
    spo = clip(words(docs["spo.pdf"], 1), [0, 116, 860, 155])
    codes = re.findall(r"\d\d\.\d\d\.\d\d|\d{8}", spo)
    check(
        codes == [program["cipher"], "09.00.00", "10.00.00", "06130100"]
        and "(Казахстан)" in spo,
        "additional SPO evidence",
    )
    return exam_rows, seats, fees, codes[1:]


def negative_checks(a, b, docs, program):
    """Alter in-memory copies only, after reading the pinned originals."""
    rejected = []

    def expect(name, fn, *args):
        try:
            fn(*args, Control().compare)
        except ValueError as exc:
            if "ETU review required at " not in str(exc):
                raise
            rejected.append(name)
        else:
            raise AssertionError(name)

    raw = json.loads(docs["primary.json"])
    raw["years"][0]["plans"][0]["id"] = raw["planIds"][0]
    expect("root_order_instead_of_link", academic, a, b["academic"], raw)

    modified = deepcopy(b)
    modified["seats"]["budget"] += modified["seats"]["included_in_budget"]["целевая"]
    expect("quota_added_twice", pdf_control, a, modified, docs, program)
    modified = deepcopy(b)
    modified["tuition"]["rates"][1]["amount"] = modified["tuition"]["rates"][2][
        "amount"
    ]
    expect("wrong_language_category", pdf_control, a, modified, docs, program)
    modified = deepcopy(a)
    modified["exams"][0]["slots"][1]["credit"] = 2
    expect("double_credit", pdf_control, modified, b, docs, program)
    left, right = deepcopy(a), deepcopy(b)
    # Both reviewers copy an old physics minimum. Independent PDF cells must still veto it.
    next(v for v in left["minimum"]["values"] if v["subject"] == "Физика")["paid"] = 50
    right["exams"]["minimum_per_exam_points"]["paid"]["PH"] = 50
    expect("both_readings_copy_legacy_score", pdf_control, left, right, docs, program)
    return rejected


def extract(corpus):
    a, b = [
        json.loads(verified(HERE / filename, digest))
        for filename, digest in READINGS.items()
    ]
    docs = {
        file: verified(corpus / file, desc["sha256"]) for file, desc in SOURCES.items()
    }
    for file in docs.keys() - {"spo.pdf"}:
        check(
            a["sources"][file]["sha256"]
            == b["sources"][file]["sha256"]
            == SOURCES[file]["sha256"],
            file,
        )
    control = Control()
    program, plans = academic(
        a, b["academic"], json.loads(docs["primary.json"]), control.compare
    )
    exams, seats, fees, spo = pdf_control(a, b, docs, program, control.compare)
    return (
        program,
        plans,
        exams,
        seats,
        fees,
        {
            "answers": READINGS,
            "originals": {name: src["sha256"] for name, src in SOURCES.items()},
            "matched": control.by_group,
            "matched_total": control.by_group.total(),
            "disagreements": 0,
            "synthetic_rejections": negative_checks(a, b, docs, program),
            "out_of_scope": [
                "SPO and HE exam routes",
                "special rights",
                "ranking and ties",
                "individual eligibility",
            ],
            "missing_opop_ids": [
                p["external_plan_id"]
                for _, _, p in plans
                if "external_opop_id" not in p
            ],
            "missing_plan_contents": len(plans),
            "additional_spo_undated": spo,
            "excluded_2022": ["exams.pdf", "minimum.pdf"],
        },
    )
