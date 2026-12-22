"""Read the TUSUR PDF summary and its detailed semester grid."""
from bisect import bisect_right
from collections import defaultdict
import re
from statistics import median

import fitz

from adapters import KINDS, clean, located, number, split_controls, term
from rudn_adapter import GROUP


DETAIL_HOURS = {"Лек", "Лаб", "Пр", "КРП", "СР", "Конт"}
SUMMARY_PREFIX = ("считатьвплане", "индекс", "наименование")


def compact(text):
    return "".join(clean(text).lower().split())


def without_footer(page, box):
    """Recover a cell whose table extraction interleaves a publisher URL."""
    clip = fitz.Rect(box)
    cells = []
    for span in page.get_texttrace():
        content = "".join(chr(c[0]) for c in span["chars"])
        if content.startswith(("http://", "https://")):
            continue
        lines = defaultdict(list)
        for codepoint, _, origin, bounds in span["chars"]:
            center = fitz.Rect(bounds).tl + (fitz.Rect(bounds).br - fitz.Rect(bounds).tl) * 0.5
            if center in clip:
                lines[round(origin[1], 2)].append((origin[0], chr(codepoint)))
        cells.extend((position, line) for position, line in lines.items())
    combined = defaultdict(list)
    for position, line in cells:
        combined[position].extend(line)
    return clean(" ".join("".join(c for _, c in sorted(line)) for _, line in sorted(combined.items())))


def detail_grid(page, table, matrix):
    row = matrix[0]
    starts = [i for i, value in enumerate(row) if re.search(r"Семестр\s+[1-8]\s+з.е.", clean(value))]
    if len(starts) != 8:
        return {}
    cells = max(table.rows, key=lambda source: sum(value is not None for value in source.cells)).cells
    edges = [cell[0] if cell is not None else table.bbox[2] for cell in cells]
    end = next((i for i, value in enumerate(row) if clean(value).startswith("Закрепленная кафедра")), len(edges))
    starts.append(end)
    words = page.get_text("words")
    headers = defaultdict(set)
    # Headers precede the first body row. Read their labels by exact column position.
    header_bottom = table.bbox[1] + (words[0][3]-words[0][1])*5
    header_bottom = min((w[1] for w in words if w[4].startswith(("Б1.", "Б.1."))), default=header_bottom)
    # The first aggregate may be above the first coded row, but has numeric cells only.
    for x0,y0,x1,y1,label,*_ in words:
        if y1 <= header_bottom and label in DETAIL_HOURS | {"з.е."}:
            headers[bisect_right(edges, (x0+x1)/2)-1].add(label)
    details = defaultdict(list)
    index_left, index_right = edges[2], edges[3]
    for x0,y0,x1,y1,code,*_ in words:
        if not (index_left <= x0 < index_right and re.match(r"^(Б[1-3]\.|ФТД\.)", code)):
            continue
        by_column = defaultdict(list)
        center_y = (y0+y1)/2
        for a,b,c,d,value,*_ in words:
            if b <= center_y <= d and re.fullmatch(r"\d+(?:[,.]\d+)?", value):
                by_column[bisect_right(edges, (a+c)/2)-1].append(number(value))
        quantities = {}
        for n, (left, right) in enumerate(zip(starts, starts[1:]), 1):
            components = {}
            seen_headers = set()
            for col in range(left, right):
                values = by_column[col]
                if len(headers[col]) != 1:
                    continue
                label = next(iter(headers[col]))
                qualified = label+" пр. подгот" if label in seen_headers and label in {"Пр", "СР"} else label
                seen_headers.add(label)
                if len(values) == 1:
                    components[qualified] = values[0]
            if components:
                quantities[n] = components
        details[code].append((f"p{page.number+1}:y{round(center_y,2)}", quantities))
    return details


def table_detail_grid(page, table, matrix):
    """Use explicit table cells when the PDF retains the full grid."""
    if len(matrix) < 4:
        return {}
    starts = [i for i,v in enumerate(matrix[1]) if re.fullmatch(r"Сем\.\s+[1-8]", clean(v))]
    if len(starts) != 8 or any([clean(v) for v in matrix[2][left:left+6]] !=
                                ["з.е.", "Лек", "Лаб", "Пр", "КРП", "СР"] for left in starts):
        return {}
    details = defaultdict(list)
    labels = ("з.е.", "Лек", "Лаб", "Пр", "КРП", "СР", "Конт")
    for pos, cells in enumerate(matrix[3:], 3):
        code = "".join(clean(cells[2]).split())
        if not re.match(r"^(Б[1-3]\.|ФТД\.)", code):
            continue
        quantities = {}
        for n, col in enumerate(starts, 1):
            observed = {label:number(value) for label,value in zip(labels,cells[col:col+7],strict=True) if clean(value)}
            if observed:
                quantities[n] = observed
        details[code].append((f"p{page.number+1}:r{pos+1}", quantities))
    return details


def explicit_hours_grid(page):
    """Recognize the older edition's published per-semester total column."""
    words = page.get_text("words")
    centers = [(w[4], (w[0]+w[2])/2, (w[1]+w[3])/2) for w in words]
    bands = defaultdict(list)
    for label, x, y in centers:
        if label == "з.е.":
            bands[round(y, 1)].append(x)
    credit_columns = next((sorted(xs) for xs in bands.values() if len(xs) == 8), None)
    if not credit_columns or sum(label == "Семестр" for label,_,_ in centers) != 8:
        return {}
    header_y = next(y for label,x,y in centers if label == "з.е." and x == credit_columns[0])
    plan_totals = sorted(x for label,x,y in centers if label == "Итого" and abs(y-header_y) < 0.3)
    pairs = []
    for i, x in enumerate(credit_columns):
        right = credit_columns[i+1] if i+1 < len(credit_columns) else x+15
        totals = [v for v in plan_totals if x < v < right]
        if len(totals) != 1:
            return {}
        pairs.append((x, totals[0]))
    indices = [x for label,x,y in centers if label == "Индекс" and abs(y-header_y) < 0.3]
    if len(indices) != 1:
        return {}
    code_column = indices[0]
    shifts = (0, median(hours-credit for credit,hours in pairs)/2)
    details = defaultdict(list)
    for code, x, y in centers:
        if not (abs(x-code_column) < 8 and y > header_y and re.match(r"^(Б[1-3]\.|ФТД\.)", code)):
            continue
        numeric = [(position, number(label)) for label,position,baseline in centers
                   if abs(baseline-y) < 0.8 and re.fullmatch(r"\d+(?:[,.]\d+)?", label)]
        for shift in shifts:
            quantities = {}
            for n, (credit_x, hours_x) in enumerate(pairs, 1):
                values = {}
                for field, column in (("з.е.", credit_x), ("Итого", hours_x)):
                    candidates = [value for position,value in numeric if abs(position-column+shift) <= 1.8]
                    if len(candidates) == 1:
                        values[field] = candidates[0]
                if values:
                    quantities[n] = values
            entry = (f"p{page.number+1}:y{round(y,2)}", quantities)
            if entry not in details[code]:
                details[code].append(entry)
    return details


def tusur_pdf(path, doc):
    raw = []
    detailed = defaultdict(list)
    heading = None
    with fitz.open(path) as pdf:
        for page in pdf:
            explicit = explicit_hours_grid(page)
            if explicit:
                for code, values in explicit.items():
                    detailed[code].extend(values)
                continue
            tables = page.find_tables().tables
            for index, table in enumerate(tables, 1):
                matrix = table.extract()
                if not matrix:
                    continue
                if len(matrix[0]) >= 60 and (table_details := table_detail_grid(page, table, matrix)):
                    for code, values in table_details.items():
                        detailed[code].extend(values)
                    continue
                if len(matrix[0]) >= 60 and clean(matrix[0][0]).startswith("- -"):
                    for code, values in detail_grid(page, table, matrix).items():
                        detailed[code].extend(values)
                    continue
                found = next((i for i,r in enumerate(matrix[:4])
                              if tuple(map(compact, r[1:4])) in (SUMMARY_PREFIX, ("считатьв", *SUMMARY_PREFIX[1:]))), None)
                if found is not None:
                    heading = [compact(v) for v in matrix[found]]
                    first = found + 1
                elif raw and len(matrix[0]) == len(heading) and clean(matrix[0][1]) in {"+", "-"}:
                    first = 0
                else:
                    continue
                for pos, cells in enumerate(matrix[first:], first):
                    geo = table.rows[pos]
                    fields = [clean(v) for v in cells]
                    observed_title = fields[3]
                    fields[3] = clean(re.sub(r"-\s*\n\s*(?=[^\W\d_])", "-", cells[3] or ""))
                    if any(fields) and (fields[1] not in {"+", "-", ""} or any(
                            fragment in fields[2] for fragment in ("tusur", ".ru"))):
                        fields[:4] = [without_footer(page, box) if box else "" for box in geo.cells[:4]]
                    if any(fields):
                        raw.append((f"p{page.number+1}:table{index}:r{pos+1}", list(geo.bbox), fields, observed_title))
    if not raw or any(x not in heading for x in ("факт", "поплану", "з.е.")):
        raise ValueError("unrecognized TUSUR curriculum summary")
    sem = [col for col, v in enumerate(heading) if v == "з.е."]
    if len(sem) != 8:
        raise ValueError("unrecognized TUSUR semester count")
    codes = {"".join(fields[2].split()) for _, _, fields, _ in raw if fields[2]}
    parents = {parent for parent in codes if any(code.startswith(parent+".") for code in codes)}
    noncredit_groups = {fields[2] for _, _, fields, _ in raw if fields[2] in parents and
                        "физической культур" in fields[3].casefold() and not fields[heading.index("факт")]}
    labels = {"экзамен": "Экзамен", "зачет": "Зачет", "зачетсоц.": "Зачет с оц.",
              "кп": "КП", "дкр": "ДКР", "др": "Др", "кр": "КР"}
    totals = heading.index("факт"), heading.index("поплану")
    output = []
    block = "unknown"
    for loc, box, fields, observed_title in raw:
        caption, marker, published_code, name = fields[:4]
        code = "".join(published_code.split())
        if (match := re.match(r"Блок\s*([1-3])", caption)):
            block = match[1]
        elif caption.startswith("ФТД."):
            block = "FTD"
        try:
            terms = []
            forms = defaultdict(list)
            for col, label in enumerate(heading[:totals[0]]):
                if label in labels:
                    for n in split_controls(fields[col]):
                        forms[n].append({"label": labels[label], "cell": f"{loc}:c{col+1}"})
            credits, hours = (number(fields[i]) for i in totals)
            expected = {n: number(fields[col]) for n,col in enumerate(sem, 1)}
            candidates = [(coordinate, values) for coordinate, values in (detailed.get(code) or detailed.get(code.upper()) or []) if all(
                expected[n] == values.get(n, {}).get("з.е.") for n in expected)]
            balanced = [(coordinate, values) for coordinate,values in candidates if
                        sum(v.get("Итого", sum(v[k] for k in DETAIL_HOURS if k in v)) for v in values.values()) == hours]
            eligible = balanced or candidates
            chosen, values = eligible[0] if len(eligible) == 1 else (None, {})
            workloads = {n: v["Итого"] if "Итого" in v else sum(v[k] for k in DETAIL_HOURS if k in v)
                         for n,v in values.items()}
            hours_confirmed = chosen and hours is not None and sum(workloads.values()) == hours
            for n in expected:
                if expected[n] is None and not forms[n] and n not in values:
                    continue
                detail = values.get(n, {})
                observed = term(n, {"credits": expected[n], "hours": workloads.get(n) if hours_confirmed else None,
                                    "detail": detail}, forms[n])
                if chosen and detail:
                    observed["details_locator"] = chosen
                terms.append(observed)
            choice_match = GROUP.fullmatch(code)
            choice = choice_match[1] if choice_match and choice_match[2] else None
            option = choice + "." + choice_match[2].split(".")[0] if choice else None
            if code in parents:
                category = "choice" if choice_match and not choice else "option_bundle" if choice and option == code else "header"
            elif code and block == "FTD" and not terms and credits is None and hours is None:
                category = "header"
            elif code:
                category = "item" if marker in {"+", "-"} and name and terms else "unparsed"
            else:
                category = "unparsed" if marker else "header"
            noncredit = credits is None and choice and any(choice.startswith(key+".") for key in noncredit_groups)
            if noncredit:
                for t in terms:
                    if t["quantities"]["credits"] is None:
                        t["quantities"]["quantity_states"] = {"credits": "not_applicable"}
            scope = ("optional" if block == "FTD" else "choice" if choice else
                     "mandatory" if (".О." in code or block == "3") and marker == "+" else
                     "plan_required" if marker == "+" else "unknown")
            output.append(located(doc, int(doc["cohort"]), loc, category=category, code=code, title=name or caption,
                block=block, kind="research" if "Научно-исследовательская" in name else KINDS.get(block, "unknown"),
                choice=choice, choice_option=option, scope=scope, included_marker=marker, source_box=box,
                credits=credits, hours=hours, hour_unit="academic", terms=terms,
                **({"published_code": published_code} if published_code != code else {}),
                **({"published_title": observed_title} if name != observed_title else {}),
                quantity_states={"credits": "not_applicable"} if noncredit else {},
                details_status="observed_and_balanced" if hours_confirmed else
                "observed_not_balanced" if chosen else "ambiguous" if candidates else "unavailable",
                method="pdf-tusur-plan-v1", verification="extracted" if category != "unparsed" else "needs_review"))
        except (ValueError, IndexError) as error:
            output.append(located(doc, int(doc["cohort"]), loc, category="unparsed", code=code,
                title=name or caption, reason=str(error), source_box=box,
                method="pdf-tusur-plan-v1", verification="needs_review"))
    return output
