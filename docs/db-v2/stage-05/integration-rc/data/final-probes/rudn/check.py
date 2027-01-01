"""Independent check. Usage: python check.py raw_dir control-sources.json"""

import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import fitz

root = Path(sys.argv[1])
sources = json.loads(Path(sys.argv[2]).read_bytes())
sources = [
    s
    for s in sources
    if s["id"].startswith("rudn-") and s["kind"] in ("plan", "rpd", "practice")
]
out = {
    "plans": {},
    "sources": [],
    "pymupdf": fitz.VersionBind,
    "poppler": subprocess.run(["pdftotext", "-v"], capture_output=True, check=True)
    .stderr.decode()
    .splitlines()[0],
}
programs = {
    "rudn-pi": ("2025", "Прикладная информатика", "prikladnaya-informatika"),
    "rudn-ai": (
        "2026",
        "Искусственный интеллект: разработка и обучение интеллектуальных систем",
        "iskusstvennyy-intellekt-razrabotka-i-obuchenie-intellektualynyh-sistem",
    ),
}


def clean(s):
    return " ".join((s or "").split())


def norm(s):
    return clean(s).casefold().replace("ё", "е")


def validate(condition, reason):
    if not condition:
        raise ValueError(reason)


def plan(src, path):
    year, name, url = programs[src["program"]]
    dataset = {
        "name": name,
        "year": year,
        "degree": "09.03.03",
        "mode": "очная",
        "page": "https://www.rudn.ru/sveden/education/programs/"
        + url
        + "-09.03.03.html",
    }
    out["plans"][src["program"]] = dataset
    rows = []
    with fitz.open(path) as d:
        cover = norm(d[0].get_text())
        assert (
            "09.03.03" in cover
            and norm(name) in cover
            and "очная" in cover
            and re.search(r"год начала подготовки.{0,50}" + year, cover)
        )
        for page in list(d)[1:]:
            (t,) = page.find_tables().tables
            m = [[clean(c) for c in r] for r in t.extract()]
            assert (
                m[2]
                == ["Считать в плане", "Индекс", "Наименование", "Факт", "По плану"]
                + ["з.е.", "Лек", "Лаб", "Пр"] * 8
            )
            weeks = []
            for n in range(8):
                j = 5 + n * 4
                h = re.fullmatch(rf"Семестр {n + 1} \[(\d*) ?нед\]", m[1][j])
                assert h and not any(t.rows[1].cells[j + 1 : j + 4])
                assert abs(t.rows[1].cells[j][2] - t.rows[2].cells[j + 3][2]) < 1
                weeks.append(int(h[1]) if h[1] else None)
            assert dataset.setdefault("weeks", weeks) == weeks
            for k, row in enumerate(m[3:], 4):
                rows.append((f"p{page.number + 1}:table1:r{k}", row))
    dataset["block1"] = rows[0][1]
    dataset["totals"] = [[x for x in r if x] for _, r in rows[-4:]]
    parents = {row[1].rpartition(".")[0] for _, row in rows}
    items = []
    for loc, row in rows:
        if row[1] and row[1] not in parents:
            terms = {
                str(i + 1): row[5 + i * 4 : 9 + i * 4]
                for i in range(8)
                if any(row[5 + i * 4 : 9 + i * 4])
            }
            items.append(
                {
                    "locator": loc,
                    "marker": row[0],
                    "code": row[1],
                    "title": row[2],
                    "credits": row[3],
                    "hours": row[4],
                    "terms": terms,
                }
            )
    dataset["items"] = items
    counted = [i for i in items if i["code"].startswith("Б") and i["marker"] == "+"]
    assert [sum(int(i[k] or 0) for i in counted) for k in ("credits", "hours")] == list(
        map(int, dataset["totals"][0][1:3])
    )
    dataset["recalculated_block1"] = []
    for n, w in enumerate(weeks, 1):
        sem = [
            i["terms"][str(n)]
            for i in counted
            if i["code"].startswith("Б1") and str(n) in i["terms"]
        ]
        row = (
            [sum(int(r[k] or 0) for r in sem) * (1 if k == 0 else w) for k in range(4)]
            if w
            else None
        )
        target = dataset["block1"][5 + (n - 1) * 4 : 5 + n * 4]
        if row:
            assert row == [int(x or 0) for x in target]
        else:
            assert not sem and not any(target)
        dataset["recalculated_block1"].append(row)
    dataset["headers"] = m[2]
    dataset["semester_headers"] = m[1][5::4]
    dataset["totals"][1][0] = "Недельная нагрузка в периодах обучения (акад.час/нед)"
    dataset["totals"][2][0] = (
        "Контактная работа(без элек. дисц. по ф.к. и спорту) (акад.час/нед)"
    )
    text = clean(
        subprocess.check_output(
            ["pdftotext", "-layout", "-f", "4", "-l", "4", str(path), "-"]
        ).decode()
    )
    assert all(" ".join(t) in text for t in dataset["totals"])


def match(rec, pages):
    prog = rec["program"]
    year, name, _ = programs[prog]
    first = norm(pages[0])
    validate(
        "09.03.03" in first
        and norm(name) in first.split("освоение дисциплины")[-1]
        and year + " г." in first,
        "cover",
    )
    candidates = [(n + 1, clean(p)) for n, p in enumerate(pages) if "Таблица 4.1" in p]
    validate(len(candidates) == 1, "table_count")
    n, p = candidates[0]
    p = clean(re.sub(r"\n[ \t]+\d+\s*$", "", pages[n - 1]))
    rec["page"] = n
    title = re.search("Общая трудоемкость дисциплины «(.+?)» составляет", p)
    validate(title and norm(title[1]) in first, "title")
    items = [
        i for i in out["plans"][prog]["items"] if norm(i["title"]) == norm(title[1])
    ]
    validate(len(items) == 1, "title_match")
    (i,) = items
    rec["code"] = i["code"]
    validate("для очной формы обучения" in p, "mode")
    m = re.search(r"ВСЕГО, ак\.ч\.\s+((?:\d+ )+)Контактная работа", p)
    validate(m, "semester_header")
    sem = m[1].split()
    validate(sem == list(i["terms"]), "semesters")
    names = [
        "contact",
        "lecture",
        "lab",
        "practice",
        "self",
        "control",
        "hours",
        "credits",
    ]
    a = {}
    for key, label in zip(
        names,
        [
            "Контактная работа, ак.ч.",
            "Лекции (ЛК)",
            "Лабораторные работы (ЛР)",
            "Практические/семинарские занятия (СЗ)",
            "Самостоятельная работа обучающихся, ак.ч.",
            "Контроль (экзамен/зачет с оценкой), ак.ч.",
            "Общая трудоемкость дисциплины ак.ч.",
            "зач.ед.",
        ],
    ):
        m = re.search(re.escape(label) + r" ((?:\d+(?: |$))+)", p)
        validate(m, key + "_label")
        v = list(map(int, m[1].split()))
        validate(len(v) == len(sem) + 1 and sum(v[1:]) == v[0], key + "_total")
        a[key] = v
    rec["observed"] = a
    validate(
        str(a["hours"][0]) == i["hours"] and str(a["credits"][0]) == i["credits"],
        "plan_totals",
    )
    for j, s in enumerate(sem, 1):
        validate(
            a["contact"][j] == sum(a[k][j] for k in names[1:4])
            and a["hours"][j] == sum(a[k][j] for k in ("contact", "self", "control")),
            "balance",
        )
        validate(i["terms"][s][0] == str(a["credits"][j]), "credit_split")
        w = out["plans"][prog]["weeks"][int(s) - 1]
        validate(
            w
            and all(
                float(v or 0) * w == a[key][j]
                for v, key in zip(i["terms"][s][1:], names[1:4])
            ),
            "contact_split",
        )
    rec["semesters"] = sem
    return "matched"


if not __debug__:
    raise RuntimeError("Assertions required")
if Path.cwd().resolve() == Path(__file__).parent.resolve():
    raise RuntimeError("Run from an empty private working directory")
if Path("evidence.json").exists() and "--refresh" not in sys.argv:
    raise RuntimeError("Select a fresh output directory")
if "--refresh" in sys.argv:
    import datetime

    import requests

    out["plans"] = json.loads(Path("evidence.json").read_bytes())["plans"]
    file = Path("fresh.json")
    results = (
        {r["id"]: r for r in json.loads(file.read_bytes())} if file.exists() else {}
    )
    for src in sources:
        if src.get("sha256") or results.get(src["id"], {}).get("status") == "matched":
            continue
        rec = {k: src[k] for k in ["program", "id", "url"]}
        try:
            response = requests.get(src["url"], timeout=45)
            rec.update(
                http=response.status_code,
                date=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            )
            if response.status_code == 200 and response.content.startswith(b"%PDF"):
                rec.update(
                    size=len(response.content),
                    sha256=hashlib.sha256(response.content).hexdigest(),
                )
                pages = (
                    subprocess.check_output(
                        ["pdftotext", "-layout", "-", "-"],
                        input=response.content,
                        stderr=subprocess.DEVNULL,
                    )
                    .decode()
                    .split(chr(12))
                )
                rec["status"] = match(rec, pages)
        except requests.RequestException as e:
            rec["status"] = type(e).__name__
        except ValueError as e:
            rec["status"] = str(e)
        print(rec["id"], rec.get("status"))
        results[src["id"]] = rec
        file.write_text(
            json.dumps(list(results.values()), ensure_ascii=False, indent=2),
            encoding="utf8",
        )
    sys.exit()
for src in sorted(sources, key=lambda x: x["kind"]):
    rec = {k: src.get(k) for k in ["program", "id", "url", "sha256", "retrieved_at"]}
    out["sources"].append(rec)
    path = root / (src["id"] + ".pdf")
    if not src.get("sha256"):
        rec["status"] = "unavailable"
        continue
    assert hashlib.sha256(path.read_bytes()).hexdigest() == rec["sha256"]
    if src["kind"] == "plan":
        plan(src, path)
        rec["status"] = "plan"
        continue
    pages = (
        subprocess.check_output(
            ["pdftotext", "-layout", str(path), "-"], stderr=subprocess.DEVNULL
        )
        .decode()
        .split("\f")
    )
    rec["explicit_candidates"] = [
        n + 1
        for n, p in enumerate(pages)
        if re.search(
            r"экзамен|зач[ёе]т\b",
            norm(p).replace("контроль (экзамен/зачет с оценкой)", ""),
        )
    ]
    if src["kind"] == "practice":
        rec["status"] = "practice_only"
        continue
    try:
        rec["status"] = match(rec, pages)
    except ValueError as e:
        rec["status"] = str(e)
for prog in programs:
    entries = [r for r in out["sources"] if r["program"] == prog]
    hits = [r for r in entries if r["status"] == "matched"]
    for s in hits:
        if sum(x["code"] == s["code"] for x in hits) > 1:
            s["status"] = "duplicate"
    hits = [s for s in entries if s["status"] == "matched"]
    summary = {
        "statuses": dict(Counter(s["status"] for s in entries)),
        "courses": len(hits),
        "semesters": sum(len(h["semesters"]) for h in hits),
    }
    out["plans"][prog]["coverage"] = summary
    print(prog, summary)
out["checks"] = {
    "rudn-pi-practice-3": {1: "2024 г.", 21: "09.0.03", 27: "зачет с оценкой"},
    "rudn-pi-practice-4": {1: "2025 г.", 14: "09.0.03", 21: "зачет с оценкой"},
    "rudn-pi-rpd-157": {4: "государственный экзамен (ГЭ)"},
    "rudn-ai-rpd-1": {6: "ГЭ не предусмотрен"},
}
for name, pages in out["checks"].items():
    with fitz.open(root / (name + ".pdf")) as pdf:
        for n, s in pages.items():
            assert s in clean(pdf[n - 1].get_text())
out["protocol"] = [
    "SHA256 raw bytes against control-sources.json",
    "Plan: cover, 8 merged semester headers, 4 columns per term, leaf items, + only for totals, exclude FTD from main totals",
    "RPD: cover, program, mode, title, table 4.1 via pdftotext -layout, semester set, credit and hour sums, contact and workload identities, week check, reject duplicates",
    "Forms: explicit_candidates are search hits only, no automatic form inference",
]
out["manual_date_utc"] = "2026-12-26"
Path("evidence.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
)
