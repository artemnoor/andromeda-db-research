"""Crosswalk against a blind transcription, then read the original cells at its coordinates."""

import json
import re
from collections import Counter
from pathlib import Path

from prepare import check_bytes

CONTROL = Path(__file__).with_name("spb-control.json")
KEYS = (
    "se",
    "se",
    "evening-spo",
    "evening-vo",
    "foreign",
    "se",
    "se",
    "online",
    "online",
    "spo",
    "vo",
    "foreign",
)


def reference(year):
    check_bytes(CONTROL, "01200e0edde980b310b7e22a4b021e541b6944e7e9506cfaacc40c2468db8642")
    data = json.loads(CONTROL.read_bytes())["rows"]
    result = {}
    for suffix, row in zip(KEYS, data, strict=True):
        if row["year"] == year:
            result.setdefault(f"spb-{suffix}-{year}", []).append(row)
    if not result:
        raise ValueError(f"No reference for {year}")
    return result


def require(ok, label):
    if not ok:
        raise ValueError(f"Unresolved SPbPU evidence: {label}")


def check_cards(cards, year):
    controls = reference(year)
    require(
        len(cards) == len(controls) and {c["id"] for c in cards} == controls.keys(),
        year,
    )
    positions = 0
    for card in cards:
        key = card["id"]
        rows = controls[key]
        first = rows[0]
        (fact,) = card["admission"]
        statement = fact["statement"]
        source = fact["source"]
        loc = source["locator"]
        require(card["source"] == source and source["sha256"] == first["sha256"], key)
        require(card["code"] == "09.03.04" and card["cohort"] == fact["year"] == year, key)
        route = card["route"]
        program = first["code"].endswith("_03")
        require(card["campus"] is None, key)
        require(route["scope"] == ("program" if program else "direction"), key)
        require(route["code"] == first["code"] and route["study_form"] == first["form"], key)
        require(route["name"] == first["title"].split(" (")[0], key)
        require(route["delivery_mode"] == ("online" if program else None), key)
        months = round(first["years"] * 12) if first["years"] else None
        require(route["duration_months"] == months, key)
        require(card["program"] + f"-{year}" == key and card["organization"] == "spb", key)
        require(
            statement.startswith(first["form"].capitalize() + " форма. " + first["institute"] + "."),
            key,
        )
        require(first["title"].split(" (")[0] in card["name"], key)
        if first["years"]:
            require(str(first["years"]).replace(".", ",") + " года" in card["name"], key)
        else:
            require(" года" not in card["name"], key)
        if first["code"].endswith("_03"):
            number = {None: 1, 3: 2, 2.5: 3}[first["years"]]
            require(f"строка {number}," in loc and "онлайн-программа" in statement, key)
            if number == 3:
                require("с. 59–60" in loc, key)
        elif first["scope"].startswith("отдельный"):
            number = 1 if first["base"] == "СПО" else 2
            require(f"строка {number}," in loc and first["base"] in card["name"], key)
        require(f"Приложение {first['appendix']}, с. {first['page']}" in loc, key)
        require(
            f"ИКНК с. {first['institute_page']}, форма с. {first['form_page']}." in loc,
            key,
        )
        require(re.findall(r"09\.03\.04(?:_\d+)?", loc) == [first["code"]], key)
        require(("Приложение 3, с. 73" if year == 2025 else "Пункт 10.1, с. 5") in loc, key)
        if first["appendix"] == 2:
            require("Можно выбрать" in statement and "Платные места" in statement, key)
        if first["scope"].startswith("отдельный"):
            require("Отдельный конкурс на платные места" in statement, key)
        expected = []
        for row in rows:
            basis = row["base"] or "Иностранные граждане и лица без гражданства"
            if "профильное СПО" in basis:
                require("05.00.00–29.00.00 и 35.00.00" in statement, key)
            if row["third_absence"]:
                require("Третьего испытания нет" in statement, key)
            funding = None if row["scope"].startswith("общий") else "Платные места"
            for slot, members in enumerate(row["ordered_one_of"], 1):
                for subject, score in members.items():
                    expected.append(
                        {
                            "basis": basis[0].upper() + basis[1:],
                            "subject": subject,
                            "slot": slot,
                            "funding": funding,
                            "minimum": score,
                            "minimum_state": "known",
                            "applicability": "documented",
                        }
                    )
                    require(subject.lower() in statement.lower(), key)
                    require(
                        (f"{subject.lower()} {score}" if year == 2025 else f"{score} баллов") in statement,
                        key,
                    )
        require(fact["exams"] == expected, key)
        positions += len(expected)
    return {
        "cards": len(cards),
        "rows": sum(map(len, controls.values())),
        "subjects": positions,
        "known": positions,
    }


def cell(words, x, y):
    return " ".join(
        w[4] for w in words if x[0] < (w[0] + w[2]) / 2 < x[1] and y[0] < (w[1] + w[3]) / 2 < y[1]
    )


def check_pdf(path, year):
    import fitz

    groups = reference(year)
    sample = next(iter(groups.values()))[0]
    check_bytes(path, sample["sha256"])
    with fitz.open(path) as doc:
        pages = {n + 1: " ".join(page.get_text().split()) for n, page in enumerate(doc)}
        # Count publisher codes in all table pages, not only pages already in the control.
        found = Counter(
            (n, code) for n, p in pages.items() if n >= 43 for code in re.findall(r"09\.03\.04(?:_\d+)?", p)
        )
        require(
            found == Counter((rows[0]["page"], rows[0]["code"]) for rows in groups.values()),
            year,
        )
        if year == 2026:
            scores = re.findall(
                r"каждое (?:общеобразовательное вступительное испытание|вступительное испытание "
                r"на базе профессионального образования) – (\d+) баллов",
                pages[5],
            )
            require(scores == ["47", "47"], 5)
            require("05.00.00 – 29.00.00, 35.00.00" in pages[9], 9)
        foreign = pages[39 if year == 2025 else 41]
        require(
            "могут по своему выбору" in foreign
            and ("в приложении 3" if year == 2025 else "в пункте 10.1") in foreign,
            year,
        )
        require("на платные места отдельного конкурса" in pages[9], year)
        for key, rows in groups.items():
            first = rows[0]
            x = first["x"]
            merged = first["y"][0], rows[-1]["y"][1]
            words = doc[first["page"] - 1].get_text("words")
            require(cell(words, x[:2], merged) == first["code"], key)
            title = cell(words, x[1:3], merged)
            if first["years"] == 2.5:
                title += " " + cell(doc[59].get_text("words"), x[1:3], (126, 157))
            require(title.startswith(first["title"].split(" (")[0]), key)
            if first["years"]:
                require(str(first["years"]).replace(".", ",") + " года)" in title, key)
            if first["scope"].startswith("отдельный"):
                term = "высшего" if first["base"] == "ВО" else "среднего профессионального"
                require(f"на базе {term} образования" in title, key)
            require(first["institute"] in pages[first["institute_page"]], key)
            require(
                re.search(
                    r"(?<!\S)" + first["form"].upper() + " ФОРМА ОБУЧЕНИЯ",
                    pages[first["form_page"]],
                ),
                key,
            )
            for row in rows:
                if row["base"]:
                    label = "среднего общего" if row["base"] == "СОО" else "профессионального"
                    require(
                        cell(words, x[2:4], row["y"]) == f"на базе {label} образования",
                        key,
                    )
                for i, members in enumerate(row["ordered_one_of"]):
                    y = merged if i == 2 else row["y"]
                    require(cell(words, x[-4 + i :][:2], y) == " или ".join(members), key)
                    if year == 2025:
                        for subject, minimum in members.items():
                            require(
                                re.findall(re.escape(subject) + r" (\d+)", pages[73]) == [str(minimum)],
                                key,
                            )
                    else:
                        require(set(members.values()) == {47}, key)
                if row["third_absence"]:
                    require(cell(words, x[-2:], row["y"]) == "-", key)
    return sample["sha256"]
