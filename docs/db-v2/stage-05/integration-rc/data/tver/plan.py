"""Read the Tver two-page PLX export. All coordinates in PDF points."""

from bisect import bisect_right
from collections import defaultdict

import pymupdf
from andromeda_db2.sandbox import need

CODE = "01.03.02"
DIRECTION = "Прикладная математика и информатика"
TITLE = "Искусственный интеллект и анализ данных"
UNIVERSITY = "Тверской государственный университет"
PROGRAM = "tversu-ai"
CONTROLS = ("Экзамен", "Зачет", "Зачет с оц.", "КР", "РГР")
MEASURES = (
    "credits",
    "total",
    "lecture",
    "lecture_training",
    "lab",
    "lab_training",
    "practice",
    "practice_training",
    "КСР",
    "СРБП",
    "independent",
    "control",
)


def aligned(center, start, step, width, family):
    column = round((center - start) / step)
    need(
        0 <= column < width and abs(center - start - column * step) < 0.2,
        f"Unaligned {family} column",
    )
    return column


def field(x, right):
    center = (x + right) / 2
    if x < 84:
        if x < 27:
            return "heading"
        if x < 33:
            return "sign"
        return "code" if x < 45 else "title"
    if x < 754:
        need(right - x < 6.1 and center < 754, "Ambiguous PLX numeric span")
    if center < 114:
        return CONTROLS[aligned(center, 86.93, 6.0965, len(CONTROLS), "control")]
    if center < 162:
        names = (
            "credits",
            "expert",
            "hours",
            "class",
            "independent",
            "control",
            "training",
        )
        return names[aligned(center, 117.79, 6.86, len(names), "quantity")]
    if center < 754:
        col = aligned(center, 165.42, 6.0965, 97, "semester")
        measure = (
            "independent_training"
            if col == 95
            else "control"
            if col == 96
            else MEASURES[col % 12]
        )
        return 1 + min(7, col // 12), measure
    return "unit" if x < 759 else "competences"


def grid(page):
    # Horizontal lines crossing the first cell delimit rows, including wrapped titles.
    edges = sorted(
        {
            round((r.y0 + r.y1) / 2, 2)
            for obj in page.get_drawings()
            if 25 < (r := obj["rect"]).x0 < 26
            and r.y0 > 36
            and r.height < 0.2
            and r.width > 5
        }
    )
    need(len(edges) > 2, "Unrecognized PLX grid")
    rows = [defaultdict(list) for _ in edges[1:]]
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", ()):
            # PLX can combine adjacent cells in one text line, even with
            # different baselines. Ignore synthetic spaces between cells.
            groups = defaultdict(list)
            for span in line["spans"]:
                value = span["text"]
                if not value.strip():
                    continue
                x, y, right, bottom = span["bbox"]
                row = bisect_right(edges, (y + bottom) / 2) - 1
                if not 0 <= row < len(rows):
                    continue
                if 84 <= x < 754:
                    need(
                        value.strip().isascii() and value.strip().isdigit(),
                        "Invalid PLX numeric span",
                    )
                groups[row, field(x, right)].append(value)
            for (row, key), parts in groups.items():
                rows[row][key].append(" ".join("".join(parts).split()))
    return [{k: " ".join(v).replace("- ", "-") for k, v in row.items()} for row in rows]


def terms(row, locator):
    out = []
    for semester in range(1, 9):
        known = {
            k[1]: int(v)
            for k, v in row.items()
            if isinstance(k, tuple) and k[0] == semester
        }
        controls = [
            {"kind": k, "locator": locator + " / " + k}
            for k in CONTROLS
            if str(semester) in row.get(k, "")
        ]
        if not known and not controls:
            continue
        # Training columns describe subsets. Never add those to the workload.
        need(
            sum(
                known.get(k, 0)
                for k in (
                    "lecture",
                    "lab",
                    "practice",
                    "КСР",
                    "СРБП",
                    "independent",
                    "control",
                )
            )
            == known.get("total"),
            "Semester workload mismatch " + locator,
        )
        quantities = [
            {
                "measure": k,
                "unit": "з.е." if k == "credits" else "academic_hour",
                "state": "known" if k in known else "unknown",
                "value": known.get(k),
            }
            for k in sorted(known.keys() | {"credits"})
        ]
        out.append(
            {
                "semester": semester,
                "quantities": quantities,
                "controls": controls,
                "control_state": "observed" if controls else "unknown",
            }
        )
    need(
        sum(int(row.get((s, "total"), 0)) for s in range(1, 9)) == int(row["hours"]),
        "Hours mismatch " + locator,
    )
    credits = [int(row[s, "credits"]) for s in range(1, 9) if (s, "credits") in row]
    need(
        (sum(credits) if credits else None)
        == (int(row["credits"]) if "credits" in row else None),
        "Credit mismatch",
    )
    need(
        sum(len(row.get(k, "")) for k in CONTROLS)
        == sum(len(t["controls"]) for t in out),
        "Unparsed controls",
    )
    return out


class Adapter:
    version = "tver-plx-v2"

    def __init__(self, year, implementation):
        self.year = year
        self.implementation = implementation

    def parse(self, source):
        with pymupdf.open(stream=source.payload, filetype="pdf") as doc:
            cover = doc[0].get_text()
            need(
                len(doc) == 2
                and all(
                    t in cover
                    for t in (
                        TITLE,
                        UNIVERSITY,
                        CODE,
                        DIRECTION.upper(),
                        "Форма обучения: Очная",
                        "Квалификация: Бакалавр",
                        "Срок получения образования: 4 г.",
                        f"Год начала подготовки (по учебному плану)\n{self.year}",
                    )
                ),
                "Cover mismatch",
            )
            rows = grid(doc[1])
        indexed = {r["code"]: r for r in rows if "code" in r}
        need(len(indexed) == sum("code" in r for r in rows), "Duplicate PLX index")
        parents = {
            c for c in indexed if any(other.startswith(c + ".") for other in indexed)
        }
        groups = [
            {"key": c, "locator": "с. 2 / " + c, "minimum": None, "maximum": None}
            for c in sorted(parents)
            if ".ДВ." in c
        ]
        elements = []
        for code, r in indexed.items():
            if code in parents:
                continue
            choice = next(
                (g["key"] for g in groups if code.startswith(g["key"] + ".")), None
            )
            scope = (
                "choice"
                if choice
                else "optional"
                if code.startswith("ФТД.")
                else "plan_required"
                if ".В." in code
                else "mandatory"
            )
            need(
                r["sign"] == "+" or choice and r["sign"] == "-", "Unexpected count flag"
            )
            locator = "с. 2 / " + code
            obs = {k: v for k, v in r.items() if isinstance(k, str)}
            elements.append(
                {
                    "code": code,
                    "locator": locator,
                    "title": r["title"],
                    "block": code.split(".")[0],
                    "scope": scope,
                    "choice": choice,
                    "parent": None,
                    "kind": "item",
                    "selectable": bool(choice),
                    "terms": terms(r, locator),
                    "observation": obs,
                }
            )
        self.competences = {c: r.get("competences") for c, r in indexed.items()}
        self.check(rows, indexed, parents, elements)
        self.group_titles = [
            {"group_key": g["key"], "name": indexed[g["key"]]["title"], "source_locator": g["locator"]}
            for g in groups if indexed[g["key"]].get("title")
        ]
        self.edition = {
            "plan": PROGRAM + ":plan",
            "cohort": self.year,
            "implementation_version": self.implementation,
            "coverage": "parsed",
            "groups": groups,
            "elements": elements,
        }
        return [self.edition]

    def check(self, rows, indexed, parents, elements):
        counted = [e["code"] for e in elements if e["observation"]["sign"] == "+"]
        totals = {}
        for prefix, r in [(c, indexed[c]) for c in sorted(parents)] + [
            ("Б" + r["heading"][5] if r["heading"].startswith("Блок ") else "ФТД", r)
            for r in rows
            if r.get("heading", "").startswith(("Блок ", "ФТД."))
        ]:
            children = [indexed[c] for c in counted if c.startswith(prefix + ".")]
            need(
                children and (".ДВ." not in prefix or len(children) == 1),
                "Missing or ambiguous rollup",
            )
            for key in ["credits", "hours"] + [
                (s, k) for s in range(1, 9) for k in ("credits", "total")
            ]:
                values = [int(c[key]) for c in children if key in c]
                need(
                    (sum(values) if values else None)
                    == (int(r[key]) if key in r else None),
                    f"Subtotal mismatch {prefix} {key}",
                )
            if "." not in prefix:
                totals[prefix] = {
                    "credits": int(r["credits"]),
                    "academic_hours": int(r["hours"]),
                }
        need(set(totals) == {"Б1", "Б2", "Б3", "ФТД"}, "Missing blocks")
        self.metrics = {
            "rows": len(rows),
            "indexed": len(indexed),
            "subtotals": len(parents),
            "items": len(elements),
            "counted_with_optional": len(counted),
            "terms": sum(len(e["terms"]) for e in elements),
            "controls": sum(len(t["controls"]) for e in elements for t in e["terms"]),
            "known_quantities": sum(
                q["state"] == "known"
                for e in elements
                for t in e["terms"]
                for q in t["quantities"]
            ),
            "blank_credits": sum(
                q["state"] == "unknown"
                for e in elements
                for t in e["terms"]
                for q in t["quantities"]
            ),
            "blocks": totals,
            "main": {
                k: sum(v[k] for b, v in totals.items() if b != "ФТД")
                for k in totals["Б1"]
            },
        }
