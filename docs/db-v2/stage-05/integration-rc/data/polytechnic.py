"""Recognize the two dated SPbPU admissions tables. Fail closed on layout drift."""

import argparse
import json
import re
from pathlib import Path

import fitz

from campaigns import DOCUMENTS, polytechnic
from prepare import check_bytes


def recognize(pages):
    """Return slots in priority order, preserving alternatives inside a slot."""
    compact = {key: " ".join(page.split()) for key, page in pages.items()}
    minima = re.findall(
        r"каждое (?:общеобразовательное вступительное испытание|вступительное испытание на базе "
        r"профессионального образования) – (\d+) баллов",
        compact[5],
    )
    if len(minima) != 2 or minima[0] != minima[1]:
        raise ValueError("unresolved thresholds")
    if "51 ОЧНАЯ ФОРМА ОБУЧЕНИЯ" not in compact[51] or any(
        "ОЧНО-ЗАОЧНАЯ ФОРМА ОБУЧЕНИЯ" not in compact[n] for n in (59, 60)
    ):
        raise ValueError("unresolved study mode")
    ordinary = re.findall(
        r"09\.03\.04 Программная инженерия на базе среднего общего образования "
        r"(Математика) (Физика или Информатика) (Русский язык) на базе профессионального образования "
        r"(Элементы высшей математики) (Информационные технологии)",
        compact[51],
    )
    if len(ordinary) != 1:
        raise ValueError("unresolved regular route")
    rows = compact[59].split("09.03.04_03 ")[1:]
    if len(rows) != 3 or "онлайн-программа 2,5 года)" not in compact[60]:
        raise ValueError("incomplete split or duplicate code")
    regular = re.fullmatch(
        r"Разработка программного обеспечения \(ускоренная онлайн-программа\) на базе среднего общего образования "
        r"(Информатика) (Физика) (Русский язык) на базе профессионального образования "
        r"(Информационные технологии) (Элементы высшей математики)",
        rows[0].strip(),
    )
    if not regular:
        raise ValueError("unresolved online route")
    answers = {}
    for key, subjects, mode in [("se", ordinary[0], "очная"), ("online", regular.groups(), "очно-заочная")]:
        answers[key] = {
            "mode": mode,
            "school": [subjects[0], subjects[1].split(" или "), subjects[2]],
            "professional": [subjects[3], subjects[4], subjects[2]],
        }
    for key, row, prefix in [
        (
            "spo",
            rows[1],
            "среднего профессионального образования соответствующего профиля, ускоренная онлайн-программа 3 года)",
        ),
        ("vo", rows[2], "высшего образования, ускоренная"),
    ]:
        parsed = re.fullmatch(
            r"Разработка программного обеспечения \(для лиц, поступающих на базе "
            + re.escape(prefix)
            + r" на базе профессионального образования (Информационные технологии) "
            r"(Элементы высшей математики) (Основы непрерывного образования)",
            row.strip(),
        )
        if not parsed:
            raise ValueError(f"unresolved acceleration scope {key}")
        answers[key] = {"mode": "очно-заочная", "school": None, "professional": list(parsed.groups())}
    return {"minimum": int(minima[0]), "routes": answers}


def verify(path, earlier):
    check_bytes(path, DOCUMENTS["adm-spb"]["sha256"])
    check_bytes(earlier, DOCUMENTS["adm-spb25"]["sha256"])
    with fitz.open(path) as doc:
        pages = {n: doc[n - 1].get_text() for n in (5, 51, 59, 60)}
    result = recognize(pages)
    with fitz.open(earlier) as doc:
        old = " ".join(doc[49].get_text().split())
    if (
        "09.03.04 Программная инженерия на базе среднего общего образования Математика Физика или Информатика Русский язык"
        not in old
    ):
        raise ValueError("2025 control failed")
    for key, name, year, entry in polytechnic():
        if year != 2026:
            continue
        route = result["routes"][key.removeprefix("spb-")]
        terms = [route["mode"], str(result["minimum"]), *route["professional"]]
        if route["school"]:
            first, choices, last = route["school"]
            terms.extend([first, *choices, last])
        if not all(term.casefold() in entry["statement"].casefold() for term in terms):
            raise ValueError(f"{name}: discrepancy with reviewed fields")
    rejects = []
    for n, term in [
        (59, "09.03.04_03"),
        (59, "3 года"),
        (60, "2,5 года"),
        (5, "47"),
        (51, "09.03.04 Программная инженерия"),
    ]:
        normalized = " ".join(pages[n].split())
        if term not in normalized:
            raise ValueError(f"mutation missed its target on {n}, {term}")
        try:
            recognize({**pages, n: normalized.replace(term, "", 1)})
        except ValueError:
            rejects.append([n, term])
        else:
            raise ValueError(f"unrecognized drift on {n}, {term}")
    return dict(result, rejected_mutations=rejects)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaigns", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    evidence = verify(args.campaigns / "adm-spb.pdf", args.campaigns / "adm-spb25.pdf")
    args.out.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
