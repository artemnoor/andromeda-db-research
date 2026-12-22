"""Project selected official 2026 tables without interpreting unresolved cells."""

import json
import re
import sys
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import pdfplumber
from bs4 import BeautifulSoup

CODE = re.compile(r"\b\d{2}\.\d{2}\.\d{2}\b")
NUMBER = re.compile(r"^[0-9]+$")
SUBJECT = {
    "информатика и икт": "информатика",
    "математика (профильная)": "математика",
}


def norm(label):
    cell = " ".join(label.lower().replace("ё", "е").split()).strip()
    return SUBJECT.get(cell, cell)


def clean(cell):
    return " ".join(" ".join(cell.stripped_strings).split())


def table(root, name, number):
    soup = BeautifulSoup((root / (name + ".html")).read_bytes(), "html.parser")
    return [tr.find_all(["td", "th"], recursive=False) for tr in soup.select("table")[number - 1].select("tr")]


def slots(subjects, minimum, priority):
    return [{"subject": norm(subject), "minimum": minimum, "priority": priority}
            for subject in subjects]


def itmo(root):
    thresholds = []
    for index in (1, 2):
        values = {}
        for cells in table(root, "itmo-thresholds", index)[1:]:
            subject, count = [clean(cell) for cell in cells]
            values[norm(subject.removeprefix("Общеобразовательный предмет "))] = int(
                count.removeprefix("Минимальное количество баллов ")
            )
        thresholds.append(values)
    result = []
    for row, cells in enumerate(table(root, "itmo-exams", 1)[1:], 2):
        code = CODE.search(clean(cells[0])).group()
        subjects = [re.sub(r"^Вступительное испытание [1-9] ", "", clean(cell)) for cell in cells[2:]]
        for mode, threshold in [("general", thresholds[0])] + (
            [("computer-technologies", thresholds[1])] if code == "01.03.02" else []
        ):
            route = []
            for index, body in enumerate(subjects, 1):
                for part in re.split(r" или ", norm(body)):
                    if part.startswith("дополнительное"):
                        part = "рисунок и композиция"
                    route.extend(slots([part], threshold[part], index))
            result.append({
                "id": f"itmo-{row}-{mode}", "code": code, "variant": mode, "form": "full-time",
                "source": "itmo-exams", "location": f"table 1 row {row}",
                "threshold_source": "itmo-thresholds", "threshold_location": f"table {1 if mode == 'general' else 2}",
                "items": route,
            })
    pending = [{
        "id": f"itmo-spo-{row}", "source": "itmo-exams", "location": f"table 2 row {row}",
        "code": CODE.search(clean(cells[0])).group(),
        "reason": "requires_independent_spo_threshold_map",
    } for row, cells in enumerate(table(root, "itmo-exams", 2)[1:], 2)]
    return result, pending


def hse_exam_tables(root):
    result = []
    for index in (1, 2):
        form = code = current = None
        for line, cells in enumerate(table(root, "hse-exams", index)[1:], 2):
            values = [clean(cell) for cell in cells]
            if len(values) == 1:
                if "форма обучения" in values[0].lower():
                    form = norm(values[0]).removesuffix(" форма обучения")
                match = CODE.search(values[0])
                if match:
                    code = match.group()
                current = None
                continue
            if len(values) == 6:
                number, _, online = values[:3]
                assert NUMBER.fullmatch(number) and form and code
                current = {
                    "id": f"hse-{index}-{line}", "code": code, "variant": "online" if online else "campus",
                    "form": form, "source": "hse-exams", "location": f"table {index} row {line}", "items": [],
                }
                result.append(current)
            else:
                assert len(values) == 3 and current is not None
            subject, priority, threshold = values[-3:]
            assert NUMBER.fullmatch(priority) and NUMBER.fullmatch(threshold)
            current["items"].extend(slots(subject.split("/"), int(threshold), int(priority)))
    assert len({row["id"] for row in result}) == len(result)
    return result


def numeric(cell):
    notes = []
    for sup in cell.select("sup"):
        links = [a.get("href") for a in sup.find_all("a")]
        parent_anchor = sup.find_parent("a")
        if parent_anchor is not None:
            links.append(parent_anchor.get("href"))
        assert links and all(link.startswith("#") for link in links), clean(cell)
        notes.extend(links)
        sup.decompose()
    value = clean(cell).replace(" ", "")
    if value in ("", "-", "–", "—"):
        return {"value": None, "footnotes": notes}
    if not NUMBER.fullmatch(value):
        return {"value": None, "footnotes": notes, "reason": "unparsed_number"}
    return {"value": int(value), "footnotes": notes}


def hse_other_tables(root):
    tuition, seats = [], []
    for source, width, output in [("hse-fees", 2, tuition), ("hse-places", 8, seats)]:
        code = form = None
        for line, cells in enumerate(table(root, source, 1)[1:], 2):
            if len(cells) == 1:
                label = norm(clean(cells[0]))
                if label in ("очное обучение", "очно-заочное обучение", "заочное обучение",
                             "очная форма обучения", "очно-заочная форма обучения", "заочная форма обучения"):
                    form = label
                matched = CODE.search(label)
                if matched:
                    code = matched.group()
                continue
            assert len(cells) == width
            base = {"id": f"{source}-{line}", "code": code, "form": form, "source": source,
                        "location": f"table 1 row {line}"}
            if width == 2:
                rate = clean(cells[1]).replace(" ", "").replace(",", ".")
                amount = str(Decimal(rate) * 1000) if re.fullmatch(r"\d+(?:\.\d+)?", rate) else None
                output.append({**base, "amount_rub": amount})
            else:
                categories = ("budget", "special_quota", "target_quota", "separate_quota", "paid", "foreign_paid")
                output.append({**base, "counts": {key: numeric(cell) for key, cell in zip(
                    categories, cells[2:], strict=True
                )}})
    return tuition, seats


def unn_cells(path, offset, pages=2):
    extracted = {}
    with pdfplumber.open(path) as document:
        for page in document.pages[offset:offset + pages]:
            code = current = russian = None
            for grid in page.extract_tables():
                for cells in grid:
                    if len(cells) != 10:
                        continue
                    if cells[2] and CODE.fullmatch(cells[2].strip()):
                        code = cells[2].strip()
                    if cells[8] and cells[9] and NUMBER.fullmatch(cells[9].strip()):
                        russian = [norm(cells[8]), int(cells[9])]
                    if cells[3] in ("СОО", "СПО"):
                        assert code and russian and cells[4] and cells[5]
                        current = [[[norm(cells[4]), int(cells[5])]], [], [russian]]
                        key = (page.page_number - offset, code, cells[3])
                        assert key not in extracted
                        extracted[key] = current
                    if current and cells[6] and cells[7] and NUMBER.fullmatch(cells[7].strip()):
                        current[1].append([norm(cells[6]), int(cells[7])])
    return extracted


def check_unn_cells(root, manual):
    """Reconcile the standalone annex against the dated orders."""
    expected = {}
    for row in manual:
        page = int(row["location"].split()[1].removesuffix(";"))
        key = (page, row["code"], row["variant"])
        expected[key] = [[[norm(s), n] for s, n in choices] for choices in row["slots"]]
    standalone = unn_cells(root / "unn-annex2-revision.pdf", 0)
    assert standalone == expected
    before = unn_cells(root / "unn-approved.pdf", 48)
    assert before.keys() == standalone.keys()
    changed = {key for key, base in before.items() if standalone[key] != base}
    assert changed == {(2, "18.03.01", "СОО"), (2, "04.05.01", "СОО")}
    amendment = unn_cells(root / "unn-amendment.pdf", 4, pages=1)
    correction = (2, "18.03.01", "СОО")
    assert amendment[1, correction[1], correction[2]] == standalone[correction]
    return [{
        "code": key[1],
        "variant": key[2],
        "initial_source": "unn-approved",
        "initial_location": "page 50",
        "initial_slots": before[key],
        "standalone_source": "unn-annex2-revision",
        "standalone_location": "page 2",
        "standalone_slots": standalone[key],
        **({"status": "superseded_by_order", "decision_source": "unn-amendment",
            "decision_location": "page 1 and page 5; order 224-OD", "valid_from": "2026-03-01"}
           if key == correction else {"status": "unresolved"}),
    } for key in sorted(changed)]


def run(root, manual):
    manifest = json.loads((Path(__file__).parent / "sources.json").read_text("utf8"))
    for source, row in manifest.items():
        path = root / row["file"]
        assert sha256(path.read_bytes()).hexdigest() == row["sha256"], source
    routes, pending = itmo(root)
    routes.extend(hse_exam_tables(root))
    revisions = check_unn_cells(root, manual["routes"])
    by_route = {(r["code"], r["variant"]): r for r in revisions}
    for row in manual["routes"]:
        revision = by_route.get((row["code"], row["variant"]))
        if revision and revision["status"] == "unresolved":
            pending.append({**{k: row[k] for k in ("id", "code", "source", "location")},
                            "reason": "unresolved_threshold_in_official_documents"})
            continue
        items = [item for index, subject_options in enumerate(row["slots"], 1)
                 for subject, minimum in subject_options for item in slots([subject], minimum, index)]
        routes.append({**{k: v for k, v in row.items() if k != "slots"}, "items": items,
                       **({"valid_from": revision["valid_from"], "decision_source": revision["decision_source"]}
                          if revision else {})})
    tuition, seats = hse_other_tables(root)
    return {"routes": routes, "unmapped_routes": pending, "tuition": tuition,
            "seats": seats, "deadlines": manual["deadlines"], "merits": manual["merits"],
            "source_revisions": revisions}


if __name__ == "__main__":
    root, target = map(Path, sys.argv[1:])
    manual = json.loads((Path(__file__).parent / "manual.json").read_text("utf8"))
    data = run(root, manual)
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
