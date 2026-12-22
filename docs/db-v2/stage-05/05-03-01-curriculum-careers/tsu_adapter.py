"""Tomsk State University PDF plan export and exact code joins to course tables."""
from collections import defaultdict
import re

import fitz

from adapters import KINDS, clean, located, number, split_controls, term
from rudn_adapter import GROUP


def direct_practice_option(code, choice, terms):
    """Recognize a complete base index before a clipped practice suffix."""
    if (choice and re.fullmatch(rf"{re.escape(choice)}\.[0-9]+\(", code)
            and terms and all(t.get("hours_locator") for t in terms)):
        return code.removesuffix("(")
    return None


def tsu_pdf(path, doc):
    raw = []
    course_detail = defaultdict(list)
    course_totals = {}
    year = int(doc["cohort"])
    with fitz.open(path) as pdf:
        for page in pdf:
            text = page.get_text()
            if "Формы пром. атт." not in text and not re.search(r"\bКУРС\s+[1-4]\b", text):
                continue
            for i, t in enumerate(page.find_tables().tables, 1):
                m = t.extract()
                if len(m) < 4:
                    continue
                page_ref = f"p{page.number+1}:table{i}:r"
                if [clean(c) for c in m[2][:3]] == ["Считать в плане", "Индекс", "Наименование"]:
                    if t.col_count != 27 or [clean(c) for c in m[2][16:24]] != ["з.е."] * 8:
                        raise ValueError(f"unrecognized TSU plan columns on p{page.number+1}")
                    raw.extend((page_ref+str(r), row, [clean(c) for c in m[2]], list(t.rows[r-1].bbox))
                               for r, row in enumerate(m[3:], 4) if any(clean(c) for c in row))
                elif [clean(c) for c in m[0][:3]] == ["№", "Индекс", "Наименование"]:
                    for col, head in enumerate(m[0]):
                        if not (match := re.fullmatch(r"Семестр\s+([1-8])", clean(head))):
                            continue
                        semester = int(match[1])
                        expected = [clean(m[1][col]), clean(m[2][col+1]), clean(m[1][col+12])]
                        if expected != ["Контроль", "Всего", "з.е."]:
                            raise ValueError(f"unrecognized TSU course columns at {page_ref}1")
                        for n, row in enumerate(m[3:], 4):
                            hours = number(row[col+1])
                            if hours is None:
                                continue
                            source = dict(semester=semester, hours=hours, credits=number(row[col+12]),
                                          coordinate=f"{page_ref}{n}:c{col+2}")
                            if clean(row[0]).startswith("ИТОГО по ОП"):
                                course_totals[semester] = source
                            code = clean(row[1])
                            if code and clean(row[2]):
                                source.update(code=code.split("(")[0], title=clean(row[2]))
                                course_detail[semester].append(source)
    if not raw:
        raise ValueError("no summary plan tables")
    codes = {clean(row[1]) for _, row, _, _ in raw if clean(row[1]) and clean(row[2])}
    parents = {code.rpartition(".")[0] for code in codes}
    result = []
    block = "unknown"
    for locator, row, headings, source_box in raw:
        marker, code, name = map(clean, row[:3])
        title = name or marker
        observation_title = title
        fixes = {
            "p3:table1:r30": "Проектно-технологическая практика; профессиональный трек",
            "p3:table1:r31": "Научно-исследовательская практика; трек наукоемкой разработки"
        }
        if doc["id"] == "tsu-pe-2025" and locator in fixes:
            title = fixes[locator]
        header = re.match(r"Б\.?([1-3])\.", marker)
        if header or marker.startswith("ФТД"):
            block = header[1] if header else "FTD"
        try:
            terms = []
            by_term = defaultdict(list)
            for i in range(3, 7):
                for semester in split_controls(row[i]):
                    by_term[semester].append({"label": headings[i], "cell": f"{locator}:c{i+1}"})
            for semester, value in enumerate(row[16:24], 1):
                credits = number(value)
                if credits is None and not by_term[semester]:
                    continue
                candidates = []
                base_code = code.split("(")[0]
                if code and code not in parents:
                    candidates = [s for s in course_detail[semester] if s["credits"] == credits
                                  and (s["code"] == base_code or
                                       base_code.endswith(".") and s["code"].startswith(base_code) and s["title"] == name)]
                detail = candidates[0] if len(candidates) == 1 else {}
                t = term(semester, {"credits": credits, "hours": detail.get("hours")}, by_term[semester])
                if detail:
                    t["hours_locator"] = detail["coordinate"]
                terms.append(t)
            match = GROUP.match(code)
            choice = match[1] if match and match[2] else None
            option = choice+"."+match[2].split(".")[0] if choice else None
            category = "header"
            if code and code in parents:
                category = "choice" if match and not match[2] else "option_bundle" if option == code else "header"
            elif code:
                category = "item" if terms else "unparsed"
            scope = ("optional" if block == "FTD" else "choice" if choice else
                     "mandatory" if (".О." in code or block == "3") and marker == "+" else
                     "plan_required" if marker == "+" else "unknown")
            # The practice suffix can cross the cell boundary while the
            # complete base index remains uniquely joined in every course table.
            recovered_option = direct_practice_option(code, choice, terms) if category == "item" else None
            option_evidence = {}
            if recovered_option:
                option = recovered_option
                option_evidence = {"choice_role": "direct"}
            result.append(located(doc, year, locator, category=category, code=None if code.endswith((".", "(")) else code, title=title,
                observed_code_prefix=code if code.endswith((".", "(")) else None,
                block=block, source_box=source_box, kind="research" if "Научно-исследовательская" in title else KINDS.get(block, "optional" if block == "FTD" else "unknown"),
                choice=choice, choice_option=option, scope=scope, included_marker=marker,
                credits=number(row[7]), hours=number(row[8]), hour_unit="academic",
                terms=terms, competencies=[k.strip() for k in clean(row[26]).split(";") if k.strip()],
                method="pdf-tsu-plx-v1", verification="manual_title_review" if title != observation_title else "extracted",
                observed_title=observation_title, **option_evidence))
        except (ValueError, IndexError) as error:
            result.append(located(doc, year, locator, category="unparsed", code=code, title=title,
                reason=str(error), method="pdf-tsu-plx-v1", verification="needs_review"))
    for semester, source in sorted(course_totals.items()):
        result.append(located(doc, year, source["coordinate"], category="published_course_total",
            code="", title="ИТОГО по ОП (без факультативов)", block="course_total",
            credits=source["credits"], hours=source["hours"], hour_unit="academic",
            terms=[term(semester, {"credits": source["credits"], "hours": source["hours"]}, [])],
            method="pdf-tsu-plx-v1", verification="extracted"))
    return result
