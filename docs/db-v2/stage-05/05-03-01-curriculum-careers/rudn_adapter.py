"""PLX-style PDF from the holdout university; preserve nested alternatives."""
import re

import fitz

from adapters import KINDS, clean, located, number, term

GROUP = re.compile(r"(.+\.ДВ\.\d+)(?:\.(.+))?$")


def grids(page):
    for i, table in enumerate(page.find_tables().tables, 1):
        matrix = table.extract()
        if len(matrix) < 4 or [clean(c) for c in matrix[2][:3]] != ["Считать в плане", "Индекс", "Наименование"]:
            continue
        indices = [col for col, header in enumerate(matrix[1]) if clean(header).startswith("Семестр ")]
        if len(indices) != 8 or any(b-a != 4 for a, b in zip(indices, indices[1:])):
            raise ValueError(f"unrecognized RUDN semester layout on p{page.number+1}")
        yield i, matrix, indices, table.rows


def rudn_pdf(path, doc):
    raw = []
    with fitz.open(path) as pdf:
        for page in pdf:
            for t, matrix, indices, geometry in grids(page):
                raw.extend((f"p{page.number+1}:table{t}:r{i}", row, indices, list(geometry[i-1].bbox))
                           for i, row in enumerate(matrix[3:], 4) if any(clean(c) for c in row))
    indexed = {clean(row[1]) for _, row, _, _ in raw if clean(row[1]) and clean(row[2])}
    parents = {code.rpartition(".")[0] for code in indexed}
    result = []
    block = "unknown"
    year = int(doc["cohort"])
    for locator, row, indices, source_box in raw:
        marker, code, name = map(clean, row[:3])
        title = name or marker
        header = re.match(r"Блок\s*(\d)", marker)
        if header or marker.startswith("ФТД"):
            block = header[1] if header else "FTD"
        try:
            terms = []
            for n, col in enumerate(indices, 1):
                cells = [number(value) for value in row[col:col+4]]
                if any(value is not None for value in cells):
                    detail = dict(zip(("credits", "lecture_source_units", "lab_source_units", "practice_source_units"), cells))
                    terms.append(term(n, {"credits": cells[0], "hours": None, "detail": detail}, []))
            match = GROUP.match(code)
            choice = match[1] if match and match[2] else None
            option = choice + "." + match[2].split(".")[0] if choice else None
            category = "header"
            if code and code in parents:
                category = "choice" if match and not match[2] else "option_bundle" if option == code else "header"
            elif code:
                category = "item" if terms else "unparsed"
            scope = ("optional" if block == "FTD" else "choice" if choice else
                     "mandatory" if ".О." in code or block == "3" else
                     "plan_required" if marker == "+" else "unknown")
            result.append(located(doc, year, locator, category=category, code=code, title=title,
                block=block, source_box=source_box, kind="research" if "Научно-исследовательская работа" in title else KINDS.get(block, "optional" if block == "FTD" else "unknown"),
                choice=choice, choice_option=option, scope=scope, included_marker=marker,
                credits=number(row[3]), hours=number(row[4]), hour_unit="academic",
                terms=terms, competencies=[], method="pdf-rudn-plx-v1", verification="extracted"))
        except (ValueError, IndexError) as error:
            result.append(located(doc, year, locator, category="unparsed", code=code, title=title,
                reason=str(error), method="pdf-rudn-plx-v1", verification="needs_review"))
    return result
