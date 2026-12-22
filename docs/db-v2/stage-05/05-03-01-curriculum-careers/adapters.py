"""Source adapters. Their output keeps original coordinates and nullable cells."""
import re
from collections import defaultdict
from pathlib import Path

import fitz
import openpyxl
from openpyxl.utils import get_column_letter


KINDS = {"1": "discipline", "2": "practice", "3": "gia"}
BM_FIELDS = ("credits", "hours", "contact", "lecture", "seminar", "laboratory", "self_other")
BM_SEM = ("credits", "hours", "contact", "self_other")


def clean(value):
    return " ".join(str(value).split()) if value is not None else ""


def number(value):
    if not clean(value):
        return None
    if isinstance(value, (int, float)):
        return value
    numeric = clean(value).replace(",", ".")
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", numeric):
        raise ValueError(f"unrecognized quantity {numeric!r}")
    return float(numeric) if "." in numeric else int(numeric)


def located(doc, year, locator, **fields):
    return dict(document=doc["id"], source_sha256=doc["sha256"],
                cohort=year, locator=locator, **fields)


def term(index, quantities, controls):
    return {"semester": index, "quantities": quantities, "controls": controls,
            "control_status": "observed" if controls else "unknown"}


def split_controls(value):
    text = clean(value)
    if not text:
        return []
    if re.fullmatch(r"[1-8]+", text):
        return list(map(int, text))
    tokens = re.findall(r"\d+", text)
    if not tokens or any(not re.fullmatch(r"[1-8]+", t) for t in tokens):
        raise ValueError(f"ambiguous semester list {text!r}")
    return list(map(int, "".join(tokens)))


def plx(path, doc):
    book = openpyxl.load_workbook(path, data_only=True)
    sheet = book["План"]
    data = list(sheet.values)
    heads = [clean(x).replace(" ", "") for x in data[2]]
    if heads[:3] != ["Считатьвплане", "Индекс", "Наименование"]:
        raise ValueError(f"unrecognized PLX header: {heads[:3]}")
    starts = [(int(m[1]), i) for i, value in enumerate(data[1])
              if (m := re.fullmatch(r"Семестр\s+(\d+)", clean(value)))]
    if [v for v, _ in starts] != list(range(1, 9)):
        raise ValueError(f"unrecognized PLX semester columns: {starts}")
    start = starts[0][1]
    end = heads.index("Компетенции") if "Компетенции" in heads else len(heads)
    starts.append((9, end))
    fact = next(i for i, key in enumerate(heads[:start]) if key == "Факт")
    hour = next(i for i, key in enumerate(heads[:start]) if key == "Поплану")
    ctrl = [i for i in range(3, fact) if i < heads.index("Экспертное") and heads[i]]
    year = int(doc["cohort"])
    output = []
    codes = {clean(row[1]) for row in data[3:] if clean(row[1]) and clean(row[2])}
    parents = {code.rpartition(".")[0] for code in codes}
    active_block = "unknown"
    for row_id, cells in enumerate(data[3:], 4):
        if not any(clean(x) for x in cells):
            continue
        marker, code, name = map(clean, cells[:3])
        place = f"План!A{row_id}:{get_column_letter(end+1)}{row_id}"
        try:
            terms = []
            by_term = defaultdict(list)
            for i in ctrl:
                for semester in split_controls(cells[i]):
                    by_term[semester].append({"label": clean(data[2][i]), "cell": f"{get_column_letter(i+1)}{row_id}"})
            for (n, left), (_, right) in zip(starts, starts[1:]):
                vals = {(heads[i] or f"column_{i+1}"): number(cells[i])
                        for i in range(left, right) if clean(cells[i])}
                if vals or by_term[n]:
                    quantities = {"credits": vals.get("з.е."), "hours": vals.get("Итого"), "detail": vals}
                    terms.append(term(n, quantities, by_term[n]))
            block_match = re.match(r"Блок\s*(\d)", marker)
            is_optional = marker.startswith("ФТД")
            if block_match or is_optional:
                active_block = block_match[1] if block_match else "FTD"
            block = active_block
            group_match = re.match(r"(.+\.ДВ\.\d+)(?:\.(.+))?$", code)
            category = "item" if name and code and marker in ("+", "-") else "header"
            choice = group_match[1] if group_match and group_match[2] else None
            option = choice + "." + group_match[2].split(".")[0] if choice else None
            if group_match and not group_match[2]:
                category = "choice"
            elif code in parents:
                category = "option_bundle" if option == code else "header"
            if category == "item" and not terms:
                category = "unparsed"
            scope = ("choice" if choice else "optional" if block == "FTD" else
                     "mandatory" if re.match(r"Б[1-3]\.О(?:\.|$)", code) else
                     "plan_required" if marker == "+" and ".ДВ." not in code else "unknown")
            output.append(located(doc, year, place, category=category, code=code,
                title=name or marker, block=block, kind="research" if "Научно-исследовательская работа" in name else KINDS.get(block, "optional" if block == "FTD" else "unknown"),
                choice=choice, choice_option=option, scope=scope, included_marker=marker,
                credits=number(cells[fact]), hours=number(cells[hour]), hour_unit="academic",
                terms=terms, competencies=[k.strip() for k in clean(cells[end]).split(";") if k.strip()] if end < len(cells) else [],
                method="openpyxl-plx-v1", verification="extracted"))
        except (ValueError, IndexError) as error:
            output.append(located(doc, year, place, category="unparsed", code=code,
                title=name or marker, reason=str(error), method="openpyxl-plx-v1", verification="needs_review"))
    return output


def in_columns(words, starts, right):
    bounds = [*starts, right]
    cols = [[] for _ in starts]
    for x0, _, x1, _, token, *_ in words:
        x = (x0 + x1) / 2
        for i, (left, end) in enumerate(zip(bounds, bounds[1:])):
            if left <= x < end:
                cols[i].append(token)
                break
    return [" ".join(col) for col in cols]


def bmstu_pdf(path, doc):
    output = []
    with fitz.open(path) as pdf:
        year = None
        block = "unknown"
        section = "unknown"
        group = None
        slot_terms = []
        for page in pdf:
            text = page.get_text(sort=True)
            observed_year = re.search(r"(?:Год начала обучения\s*[—–-]\s*|\b)(20\d{2})(?=,\s*4 года,\s*очная)|Год начала обучения\s*[—–-]\s*(20\d{2})", clean(text))
            if observed_year and int(observed_year[1] or observed_year[2]) != year:
                year = int(observed_year[1] or observed_year[2])
                block, section, group = "unknown", "unknown", None
            table_found = False
            for table_id, table in enumerate(page.find_tables().tables, 1):
                cells = table.extract()
                if not cells or cells[0][0] != "Шифр":
                    continue
                table_found = True
                semesters = [(col, table.rows[0].cells[col]) for col, value in enumerate(cells[0])
                             if clean(value).startswith("Семестр ")]
                if len(semesters) != 8 or year is None:
                    raise ValueError(f"unknown BMSTU layout at page {page.number+1}")
                row_words = page.get_text("words", sort=True)
                for pos, original in enumerate(cells[4:], 4):
                    code, title, department = map(clean, original[:3])
                    if not title:
                        continue
                    loc = f"p{page.number+1}:table{table_id}:r{pos+1}"
                    y0, y1 = table.rows[pos].bbox[1::2]
                    words = [w for w in row_words if y0 <= (w[1] + w[3]) / 2 < y1]
                    source_box = list(table.rows[pos].bbox)
                    # The wrapped row starts the next page, with no department or numeric cells.
                    prior = output[-1] if output else None
                    if (pos == 4 and prior and prior["cohort"] == year and prior["category"] == "item"
                            and prior["title"].endswith(" включая") and not code and not department
                            and not any(clean(x) for x in original[3:]) and title[:1].islower()):
                        prior["title"] += " " + title
                        prior["continuation"] = {"locator": loc, "source_box": source_box}
                        output.append(located(doc, year, loc, category="continuation", code=code, title=title,
                            source_box=source_box, owner=prior["locator"], method=prior["method"], verification="extracted"))
                        continue
                    control = re.fullmatch(r"[БB]([1-3])", code)
                    if control or code == "ФТД" or title.startswith("Факультативные дисциплины"):
                        block = control[1] if control else "FTD"
                        section, group = ("mandatory" if block == "3" else "unknown"), None
                    if title == "Обязательная часть":
                        section, group = "mandatory", None
                    elif title.startswith("Часть, формируемая"):
                        section, group = "plan_required", None
                    if re.match(r"^Дисциплина по выбору\s*№", title) and not department:
                        group = loc
                        category = "choice"
                    elif department and not code and group:
                        category = "item"

                    elif code and re.fullmatch(r"\d+(?:[.\-]\d+)*", code):
                        category = "item"
                        group = None
                    elif code and department:
                        category = "unparsed"
                    else:
                        category = "header"
                    hour_unit = "astronomical" if "в астрономических часах" in title else "academic"
                    try:
                        totals = {key: number(value) for key, value in zip(BM_FIELDS, original[3:10])}
                        terms = []
                        for n, (_, bounds) in enumerate(semesters, 1):
                            start, _, stop, _ = bounds
                            tick = (stop - start) / 5
                            parts = in_columns(words, [start + k*tick for k in range(5)], stop)
                            if any(parts):
                                controls = [{"label": label, "cell": f"semester{n}.control"}
                                            for label in parts[-1].split()]
                                terms.append(term(n, dict(zip(BM_SEM, map(number, parts[:4]))), controls))
                        if category == "choice":
                            slot_terms = terms
                        term_basis = "observed"
                        if category == "item" and not terms and group:
                            terms = [term(t["semester"], {"credits": None, "hours": None}, []) for t in slot_terms]
                            term_basis = "choice_slot"
                        if category == "item" and not terms:
                            category = "unparsed"
                        output.append(located(doc, year, loc, category=category, code=code,
                            title=title, department=department, source_box=source_box, scope=("optional" if block == "FTD" else "choice" if group and group != loc else section),
                            block=block, kind="research" if "Научно-исследовательская работа" in title else KINDS.get(block, "optional" if block == "FTD" else "unknown"),
                            term_basis=term_basis, choice=group if category == "item" else None, credits=totals["credits"],
                            accounting="additional_noncredit" if "по физической культуре и спорту" in title
                                and totals["credits"] is None and totals["hours"] == 340 else "plan_basis",
                            hours=totals["hours"], quantities=totals, hour_unit=hour_unit, terms=terms,
                            competencies=[], method="pdf-bmstu-grid-v1", verification="extracted"))
                    except (ValueError, IndexError) as error:
                        output.append(located(doc, year, loc, category="unparsed", code=code,
                            title=title, reason=str(error), method="pdf-bmstu-grid-v1", verification="needs_review"))
            if not table_found:
                output.append(located(doc, year, f"p{page.number+1}", category="excluded_page",
                    title="No curriculum grid", method="pdf-bmstu-grid-v1", verification="needs_review"))
    physical_slots = {r["choice"] for r in output if r.get("choice")
                      and "по физической культуре и спорту" in r["title"]}
    for row in output:
        if (row["category"] == "choice" and row["locator"] in physical_slots
                and row.get("credits") is None and row.get("hours") == 340):
            row["accounting"] = "additional_noncredit"
    return output


def itmo_public_grid(path, doc):
    sheet = openpyxl.load_workbook(path, data_only=True).worksheets[0]
    if [clean(sheet.cell(1, i).value) for i in range(1, 9)] != [f"{i} семестр" for i in range(1, 9)]:
        raise ValueError("unrecognized ITMO outline header")
    return [located(doc, None, f"{sheet.title}!{cell.coordinate}", category="public_outline",
                   code=None, title=clean(cell.value), terms=[term(i, {"credits": None, "hours": None}, [])],
                   scope="unknown", method="itmo-public-outline-v1", verification="extracted")
            for row in sheet.iter_rows(min_row=2, max_col=8) for i, cell in enumerate(row, 1)
            if clean(cell.value)]


def extract(path: Path, doc):
    if doc["adapter"] == "tusur_pdf":
        from tusur_adapter import tusur_pdf
        return tusur_pdf(path, doc)
    if doc["adapter"] == "tsu_pdf":
        from tsu_adapter import tsu_pdf
        return tsu_pdf(path, doc)
    if doc["adapter"] == "rudn_pdf":
        from rudn_adapter import rudn_pdf
        return rudn_pdf(path, doc)
    adapter = {"plx": plx, "bmstu_pdf": bmstu_pdf, "itmo_grid": itmo_public_grid}[doc["adapter"]]
    return adapter(path, doc)
