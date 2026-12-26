"""Independent, fixed-layout observations. No writing to a live database or guessing missing fields."""

import argparse
import hashlib
import io
import json
import re
import urllib.request
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import fitz
from bs4 import BeautifulSoup
from openpyxl import load_workbook

REGISTRY = json.loads(Path(__file__).with_name("sources.json").read_bytes())


def read(root, name):
    data = (root / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != REGISTRY[name]["sha256"]:
        raise ValueError(f"{name}: not the registered source")
    return data


def drift(name):
    if not name.endswith((".html", ".xlsx")):
        raise ValueError("PDF and PNG require the registered original")
    with urllib.request.urlopen(REGISTRY[name]["url"], timeout=60) as response:
        payload = response.read(5_000_001)
    if len(payload) > 5_000_000:
        raise ValueError("response too large")
    digest = hashlib.sha256(payload).hexdigest()
    return payload, {
        "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sha256": digest,
        "same_bytes": digest == REGISTRY[name]["sha256"],
    }


def fetch(root):
    root.mkdir(exist_ok=True, parents=True)
    for name, item in REGISTRY.items():
        path = root / name
        if not path.exists():
            try:
                with urllib.request.urlopen(item["url"], timeout=60) as response:
                    data = response.read(45 * 1024 * 1024)
            except OSError as err:
                print(name, type(err).__name__)
                continue
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                print(name, "changed or unexpected response, not saved")
                continue
            with path.open("xb") as file:
                file.write(data)
        read(root, name)
        print(name, "exact")


def soup(root, name, live=None):
    return BeautifulSoup(
        (live[name] if live else read(root, name)).decode("utf8"), "html.parser"
    )


def workload(payload, modern):
    evidence = {}
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for page_no in (1, 2, 3, 5):
            appendix = page_no == 5
            centers = (
                [684, 720, 755, 790, 825, 860, 897]
                if appendix
                else [643, 704, 753, 787, 820, 852, 887]
                if modern
                else [619, 667, 700, 731, 763, 796]
            )
            page = doc[page_no - 1]
            words = page.get_text("words")
            indices = [
                (y, key)
                for x, y, z, q, key, *_ in words
                if (120 < x < 180 if appendix else 40 < x < 95)
                and re.fullmatch(
                    r"(?:М\.)?[1234]\.\d+(?:\.\d+)?|Б[1-4](?:\.[БВ](?:\.ВВ)?)?", key
                )
            ]
            if page_no == 3:
                ends = [
                    y
                    for x, y, z, q, v, *_ in words
                    if abs((x + z) / 2 - centers[0]) < 4 and re.fullmatch(r"\d{5}", v)
                ]
                assert len(ends) == 1
                indices.append((ends[0], "TOTAL"))
            for y, key in indices:
                anchor = ("appendix/" if appendix else "") + key
                assert anchor not in evidence
                cols = {}
                for x, y2, z, _, v, *_ in words:
                    middle = (x + z) / 2
                    if (
                        abs(y2 - y) > 4
                        or not centers[0] - 17 < middle < centers[-1] + 16
                    ):
                        continue
                    col = min(
                        range(len(centers)), key=lambda i: abs(centers[i] - middle)
                    )
                    assert col not in cols, (page_no, anchor, cols, v)
                    cols[col] = Decimal(v.replace(",", "."))
                vector = [cols.get(i) for i in range(len(centers))]
                if len(vector) == 6:
                    vector.insert(1, None)
                if not modern and appendix:
                    assert vector[1] is None
                assert vector[0] is not None, (page_no, anchor)
                evidence[anchor] = vector
    return evidence


def plans(root):
    tables = []
    output = {}
    for modern, name in enumerate(("urfu.pdf", "urfu-new.pdf")):
        data = read(root, name)
        with fitz.open(stream=data, filetype="pdf") as doc:
            assert len(doc) == 5
            text = " ".join(doc[0].get_text().split())
            assert (
                "Номер учебного плана: 9285" in text
                and "Номер версии учебного плана: 1" in text
            )
            assert f'"{30 + modern}" июля 2026' in text and "06.03.01" in text
            assert "Биология" in text and "5 лет" in text
        t = workload(data, modern)
        tables.append(t)
        assert len(t) == 148 - modern
        leaf = [row[0] for key, row in t.items() if key[0] in "123"]
        appendix = [row[0] for key, row in t.items() if key.startswith("appendix/1.")]
        assert len(leaf) == 72
        assert (
            sum(leaf) + t["Б1.Б.ВВ"][0] + t["Б1.В.ВВ"][0]
            == sum(t[b][0] for b in ("Б1", "Б2", "Б3"))
            == 11104
        )
        assert t["appendix/Б1"][0] == 1908 and sum(appendix) == 2772
        negatives = {
            k: str(v[-1]) for k, v in t.items() if any((n or 0) < 0 for n in v)
        }
        assert negatives == ({"М.1.2": "-7.45", "1.2.1": "-24"} if modern else {})
        assert t["TOTAL"][0] == (10800 if modern else 11104) and t["1.2.1"][0] == 304
        output[name] = {
            "numeric_rows_including_total": len(t),
            "base_leaves": len(leaf),
            "appendix_leaves": len(appendix),
            "sum_blocks_1_to_3": 11104,
            "sum_appendix_leaves": 2772,
            "choice_budget": 1908,
            "negative_independent_hours": negatives,
            "columns": [
                "total",
                "contact",
                "classroom",
                "lecture",
                "practice",
                "lab",
                "independent",
            ],
            "observations": {
                key: [None if x is None else str(x) for x in t[key]]
                for key in ("1.2.1", "1.6.1", "Б1.В.ВВ", "appendix/Б1.В.ВВ", "TOTAL")
            },
            "numeric_sha256": hashlib.sha256(
                json.dumps(t, default=str, sort_keys=True).encode()
            ).hexdigest(),
        }
    a, b = tables
    assert a.keys() - b.keys() == {"appendix/Б1.Б"} and not b.keys() - a.keys()
    assert [k for k in b if a[k][0] != b[k][0]] == ["TOTAL"]
    return output


def package(data):
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        assert (
            len(book.infolist()) == 11
            and sum(f.file_size for f in book.infolist()) < 4_000_000
        )
        parts = {
            f.filename: hashlib.sha256(book.read(f)).hexdigest()
            for f in book.infolist()
        }
    assert len(parts) == 11
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def spreadsheet(root, extra, live=None):
    info = REGISTRY["itmo.xlsx"]
    data = live["itmo.xlsx"] if live else read(root, "itmo.xlsx")
    assert package(data) == info["parts_sha256"]
    checked = set()
    for path in extra:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        assert (
            digest in info["equivalent_packages"]
            and package(raw) == info["parts_sha256"]
        )
        checked.add(digest)
    book = load_workbook(io.BytesIO(data))
    assert book.sheetnames == ["Лист1"]
    sheet = book.active
    assert not sheet.merged_cells.ranges
    assert [c.value for c in sheet[1][:8]] == [f"{i} семестр" for i in range(1, 9)]
    cells = [
        c for row in sheet.iter_rows(min_row=2) for c in row if c.value is not None
    ]
    assert len(cells) == 80 and all(c.column <= 8 and c.data_type == "s" for c in cells)
    return {
        "semesters": [sum(c.column == i for c in cells) for i in range(1, 9)],
        "verified_additional_snapshots": sorted(checked),
        "ev028_recovered": False,
        "parts": 11,
    }


def campaigns(root, live=None):
    # Independent reading of the second web table and the scan's physical pages 83,84,85.
    url = REGISTRY["itmo-signed.pdf"]["url"]
    assert soup(root, "itmo80.html", live).find("a", href=url)
    with fitz.open(stream=read(root, "itmo-signed.pdf"), filetype="pdf") as doc:
        assert all(doc[n - 1].get_images() for n in (63, 83, 84, 85))
    web = soup(root, "itmo74.html", live).select("table")[1]

    def rows(table):
        for row in table.select("tr"):
            cells = [c.get_text(" ", strip=True).lower() for c in row.select("td")]
            if cells:
                yield cells

    observed = {}
    for code, _, first, second, third in rows(web):
        key = code.removeprefix("код ")
        assert key not in observed and third == "вступительное испытание 3 русский язык"
        second = second.removeprefix("вступительное испытание 2 ")
        if "рисунок и композиция" in second:
            second = "рисунок и композиция"
        observed[key] = (first.removeprefix("вступительное испытание 1 "), second)
    m = "математика в информационно-коммуникационных технологиях"
    b = "математика в эко- и биотехнологиях"
    e = "математика в инженерных науках"
    ph = "физика в инженерных науках"
    chem = "химия в эко- и биотехнологиях"
    bio = "биология в эко- и биотехнологиях"
    it = "информационные технологии"
    pages = {
        83: "01.03.02 02.03.03 03.03.02 04.03.01 05.03.06 09.03.01 09.03.02 09.03.03 09.03.04 10.03.01 11.03.02",
        84: "11.03.03 12.03.01 12.03.03 12.03.04 12.03.05 13.03.02 15.03.04 15.03.06 16.03.01 18.03.01 18.03.02 19.03.01 24.03.02 27.03.04 27.03.05",
        85: "38.03.05 45.03.04 54.03.01",
    }
    slots = {
        83: [(m, it), (m, it), (e, ph), (b, chem), (b, bio)] + [(m, it)] * 6,
        84: [
            (m, it),
            (m, ph),
            (e, ph),
            (b, bio),
            (e, ph),
            (m, ph),
            (m, it),
            (m, it),
            (e, ph),
        ]
        + [(b, chem)] * 3
        + [(m, it)] * 3,
        85: [
            (m, "общество и право"),
            (m, "английский язык в гуманитарных и экономических науках"),
            ("литература для визуального искусства", "рисунок и композиция"),
        ],
    }
    signed = {
        code: pair
        for p in pages
        for code, pair in zip(pages[p].split(), slots[p], strict=True)
    }
    assert (
        len(observed) == 28
        and len(signed) == 29
        and signed.keys() - observed.keys() == {"15.03.04"}
    )
    conflicts = {k for k in observed if observed[k] != signed[k]}
    assert conflicts == {"12.03.01", "13.03.02"} and all(
        observed[k] == (m, it) for k in conflicts
    )
    minima = soup(root, "itmo73.html", live)
    general, special = [
        {
            key.removeprefix("общеобразовательный предмет "): int(value.split()[-1])
            for key, value in rows(table)
        }
        for table in minima.select("table")
    ]
    assert "Компьютерные технологии" in minima.get_text(" ", strip=True)
    assert (
        general["русский язык"]
        == general["рисунок и композиция"]
        == general["математика"]
        == 60
    )
    assert special["математика"] == special["информатика и икт"] == 75
    unknown = sum(
        item not in general and item not in special
        for pair in signed.values()
        for item in pair
    )
    assert unknown == 57
    ai = soup(root, "itmo-ai.html", live)
    assert "Минимальные баллы 60 Русский язык 75 Информатика 75 Математика" in " ".join(
        ai.stripped_strings
    )
    assert any(
        REGISTRY["itmo.xlsx"]["url"].split("/export")[0] in link["href"]
        for link in ai.select("a[href]")
    )
    return {
        "verified_slots": 87,
        "matched_rows": 26,
        "conflicts": sorted(conflicts),
        "absent_on_web": "15.03.04",
        "unknown_professional_minima": unknown,
        "eligible_for_auto_acceptance": 0,
    }


def career(root, live=None):
    page = soup(root, "cde-careers.html", live)
    marker = "November 2026 – The Erasmus Mundus Joint Master has 92 graduates from which 26 alumni"
    assert marker in " ".join(page.get_text(" ", strip=True).split())
    assert page.find("img", src=REGISTRY["cde-careers.png"]["url"])
    assert read(root, "cde-careers.png").startswith(b"\x89PNG")
    return {
        "as_of": "2026-11",
        "graduates": 92,
        "funded_phd_acceptance_or_part_time_phd": 26,
        "cohort": None,
        "transition_counts": None,
    }


def main():
    if not __debug__:
        raise ValueError("assertions required")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--corpus", type=Path, required=True)
    p.add_argument("--fetch", action="store_true")
    p.add_argument(
        "--compare-live",
        action="store_true",
        help="Diagnose current HTML and XLSX without saving them or submitting them to the SDK",
    )
    p.add_argument("--out", type=Path)
    p.add_argument("--package", type=Path, action="append", default=[])
    args = p.parse_args()
    root = args.corpus
    if args.fetch:
        fetch(root)
        if not args.out:
            return
    if args.out is None:
        p.error("--out required for verification")
    live, changes = {}, {}
    for name in REGISTRY:
        if args.compare_live and name.endswith((".xlsx", ".html")):
            live[name], changes[name] = drift(name)
        else:
            read(root, name)
    assert soup(root, "urfu-catalog.html", live).find(
        "a", href="/media/documents/00114550.pdf"
    )
    report = {
        "urfu": plans(root),
        "itmo": spreadsheet(root, args.package, live),
        "campaign": campaigns(root, live),
        "alumni": career(root, live),
    }
    if changes:
        report["live_diagnostic_only"] = changes
    args.out.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf8", newline="\n"
    )
    print(
        "PASS",
        "live semantic diagnostics only" if changes else "all registered originals",
    )


if __name__ == "__main__":
    main()
