"""S13. Check model candidates against pinned evidence. Purely offline, no publisher."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
BLIND = ROOT / "independent/h9-input"
SNAPSHOT = "ced5f9918307adbe5d99fcd6836c56a2e2736746fe80ee7b9a077b9e55a49f1e"
PIN = "27477e26541961f467cfa6bb3c5927cf2e3d3425159fd5e4772b9a524944e2e7"
FIELDS = (
    "year",
    "level",
    "group_no",
    "code",
    "form",
    "total",
    "budget_total",
    "regular",
    "target",
    "special",
    "separate",
    "paid",
    "source_line",
)
HEAD = (
    "Всего по КЦП",
    "Основные места",
    "Целевая квота",
    "Особая квота",
    "Отдельная квота",
)
COLUMNS = (
    "№",
    "Конкурсная группа",
    "Перечень специальностей или направлений подготовки/образовательных программ",
    "Форма обучения",
    "Всего",
    "Контрольные цифры приема (КЦП)",
    "С оплатой обучения",
)


def need(test, message):
    if not test:
        raise ValueError(message)


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def independent(train, test):
    """Callers supply stable family keys, then edition or split identifiers."""

    def families(ids):
        return {key.split("/", 1)[0] for key in ids}

    return not families(train).intersection(families(test))


def decide(candidate, header, evidence, locator):
    if candidate is None:
        return "abstain"
    fields = {
        "amount",
        "year",
        "group",
        "metric",
        "status",
        "context_hash",
        "fragment",
        "evidence",
    }
    if not isinstance(candidate, dict) or set(candidate) != fields:
        return "shape"
    amount = candidate["amount"]
    if type(amount) is not int or amount < 0:
        return "type"
    if not header or not evidence or not locator:
        return "missing_source"
    if candidate["fragment"] != locator or candidate["evidence"] != evidence:
        return "source"
    if candidate["context_hash"] != digest(header.encode()):
        return "header"
    if candidate["status"] != "observed":
        return "status"
    parts = header.split(" / ")
    if len(parts) != 5 or not parts[0] or not parts[2].startswith("группа "):
        return "scope"
    group = parts[2].removeprefix("группа ")
    if (
        not group
        or (parts[1], group, parts[3], parts[4])
        != (candidate["year"], candidate["group"], "бюджет", "всего")
        or candidate["metric"] != "budget_total"
    ):
        return "scope"
    code, sep, value = evidence.rpartition(" | ")
    if (
        not code
        or not sep
        or not re.fullmatch(r"[0-9]+", value)
        or int(value) != amount
    ):
        return "amount"
    return "review"


def fixture(path):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    need(digest(raw) == PIN, "Unrecognized S13 source")
    row = json.loads(raw)["S13"]
    repeat = []
    for _ in range(5):
        cases = [
            decide(row["candidate"] | change, row["header"], row["text"], "f1")
            for change in [{}, *row["reject_patches"]]
        ]
        need(
            cases == ["review", "amount", "type", "scope", "scope", "source", "scope"],
            "S13",
        )
        repeat.append(cases)
    valid = row["candidate"]
    need(
        decide(None, row["header"], row["text"], "f1") == "abstain",
        "Refusal must not become zero",
    )
    need(decide({}, row["header"], row["text"], "f1") == "shape", "Empty answer")
    need(decide(valid, "", row["text"], "f1") == "missing_source", "Missing context")
    need(
        not independent(["doc/v1"], ["doc/v2"]) and independent(["old/v1"], ["new/v1"]),
        "Family overlap",
    )
    counts = Counter()
    for n in range(100):
        year = str(2027 + n % 4)
        head = f"Новый вуз {n} / {year} / группа G{n} / бюджет / всего"
        text = f"{n:03d} | {n * 7}"
        loc = f"doc{n}:1"
        correct = {
            "fragment": loc,
            "evidence": text,
            "context_hash": digest(head.encode()),
            "year": year,
            "group": f"G{n}",
            "metric": "budget_total",
            "amount": n * 7,
            "status": "observed",
        }
        altered = [
            {"amount": n * 7 + 1},
            {"group": "other"},
            {"year": "2020"},
            {"metric": "quota"},
            {"evidence": "0"},
            {"fragment": "other"},
            {"context_hash": "x"},
            {"status": "disputed"},
            {"amount": False},
            {"amount": None},
        ][n % 10]
        need(decide(correct, head, text, loc) == "review", "Lost original")
        outcome = decide(correct | altered, head, text, loc)
        need(outcome not in {"review", "abstain"}, "Mismatch missed")
        counts[outcome] += 1
    return {
        "sha256": PIN,
        "rounds": repeat,
        "injected_valid": 100,
        "injected_rejected": counts,
        "abstained": 1,
        "split_overlap_detected": True,
        "automatic_publications": 0,
    }


def clean(cell):
    return " ".join(cell.get_text(" ", strip=True).split())


def number(value):
    need(
        value == "-" or bool(re.fullmatch(r"[0-9]+", value)),
        "Unsupported numeric marker",
    )
    return None if value == "-" else int(value)


def extract(path):
    payload = path.read_bytes()
    need(digest(payload) == SNAPSHOT, "Unrecognized Tver snapshot")
    doc = BeautifulSoup(payload, "html.parser", from_encoding="utf-8")
    need(
        "Приемная кампания на 2026/2027 учебный год" in clean(doc),
        "Unconfirmed campaign",
    )
    groups, rows = {}, {}
    ignored = []
    for table, (level, degree) in zip(
        doc.select("table")[:2],
        [("bachelor", "Бакалавриат"), ("specialist", "Специалитет")],
        strict=True,
    ):
        head, quotas, title, *body = table.select("tr")
        need(tuple(clean(x) for x in head.select("th,td")) == COLUMNS, "Headings")
        need(tuple(clean(x) for x in quotas.select("th,td")) == HEAD, "Quotas")
        need(clean(title) == "Высшее образование - " + degree, "Degree")
        merged = {}
        for tr in body:
            cells = tr.find_all("td", recursive=False)
            need(len(cells) == 11, "Unexpected grid")
            values = []
            for pos, cell in enumerate(cells):
                hidden = "hide" in cell.get("class", ())
                need(hidden == (pos in merged), "Mismatched hidden DOM cells")
                text = clean(cell)
                if hidden:
                    visible, left = merged[pos]
                    if visible != text:
                        ignored.append({"line": tr.sourceline, "column": pos + 1})
                    text = visible
                    if left == 1:
                        del merged[pos]
                    else:
                        merged[pos] = visible, left - 1
                else:
                    span = int(cell.get("rowspan", 1))
                    need(
                        span > 0 and int(cell.get("colspan", 1)) == 1,
                        "Bad grid geometry",
                    )
                    if span > 1:
                        merged[pos] = text, span - 1
                values.append(text)
            seq, group, programs, form, *nums = values
            code = group.split()[0]
            need(
                bool(re.fullmatch(r"\d{2}\.\d{2}\.\d{2}", code)),
                "Missing group identifier",
            )
            key = level, seq
            group_row = groups.setdefault(
                key,
                {"labels": (group, programs), "total": number(nums[0]), "forms": {}},
            )
            need(
                group_row["labels"] == (group, programs)
                and group_row["total"] == number(nums[0]),
                "Diverging group identity or shared total",
            )
            need(
                form not in group_row["forms"] and tr.sourceline not in rows,
                "Duplicate form or location",
            )
            budget, *parts, paid = map(number, nums[1:])
            need(budget is not None, "Missing published budget")
            need(
                sum(v for v in parts if v is not None) == budget,
                "Published components disagree",
            )
            group_row["forms"][form] = (budget, paid)
            rows[tr.sourceline] = dict(
                zip(
                    FIELDS,
                    ("2026", level, seq, code, form, *nums, str(tr.sourceline)),
                    strict=True,
                )
            )
        need(not merged, "Truncated group")
    for group in groups.values():
        subtotal = sum(
            v for row in group["forms"].values() for v in row if v is not None
        )
        need(
            subtotal == group["total"],
            "Shared total disagrees with visible form amounts",
        )
    return rows, groups, ignored


def reading(file):
    with (BLIND / file).open(encoding="utf-8-sig", newline="") as src:
        items = list(csv.DictReader(src))
    locators = [int(item["source_line"]) for item in items]
    need(len(items) == len(set(locators)), "Duplicate response")
    return dict(zip(locators, items, strict=True))


def context(row):
    group = ":".join(row[k] for k in ("level", "group_no", "code", "form"))
    text = row["code"] + " | " + row["budget_total"]
    head = f"ТвГУ / {row['year']} / группа {group} / бюджет / всего"
    loc = SNAPSHOT + "#tr-L" + row["source_line"] + "-col6"
    return head, text, loc, group


def candidate(row):
    head, text, loc, group = context(row)
    return {
        "fragment": loc,
        "evidence": text,
        "context_hash": digest(head.encode()),
        "year": row["year"],
        "group": group,
        "metric": "budget_total",
        "amount": number(row["budget_total"]),
        "status": "observed",
    }


def real_controls(path):
    rows, groups, ignored = extract(path)
    manual, expanded, model = (
        reading(f)
        for f in ("seats/manual.csv", "seats/reading.csv", "candidates/reading.csv")
    )
    need(
        list(expanded) == list(model) == list(rows) and len(rows) == 50,
        "Omitted or reordered rows",
    )
    observed = [line for line, row in rows.items() if row["level"] == "bachelor"][:10]
    observed.extend(line for line, row in rows.items() if row["level"] == "specialist")
    need(list(manual) == observed and len(manual) == 14, "Changed independent sample")
    rejects, levels = Counter(), Counter()
    for line, row in rows.items():
        current = model[line]
        need(
            expanded[line] == row and manual.get(line, row) == row,
            "Full manual or parser mismatch",
        )
        need(
            set(current) == set(FIELDS[:7]) | {"source_line"},
            "Unexpected candidate fields",
        )
        need(all(row[k] == v for k, v in current.items()), "Disputed reading")
        # A proposed reading does not define the trusted header, source row or amount.
        source = context(row)[:3]
        proposed = candidate(current)
        need(decide(proposed, *source) == "review", "Refused a matching candidate")
        need(decide(None, *source) == "abstain", "Refusal became data")
        for field, altered in (
            ("group_no", "unknown"),
            ("form", "иная"),
            ("level", "other"),
            ("year", "2024"),
            ("source_line", "1"),
            ("code", "00.00.00"),
        ):
            wrong = candidate(current | {field: altered})
            need(decide(wrong, *source) not in {"review", "abstain"}, field)
            rejects[field] += 1
        for field, altered in (
            ("amount", proposed["amount"] + 1),
            ("amount", False),
            ("amount", None),
            ("evidence", "unrelated"),
            ("metric", "quota"),
            ("status", "published"),
            ("context_hash", "bad"),
            ("fragment", "other"),
        ):
            wrong = proposed | {field: altered}
            need(decide(wrong, *source) not in {"review", "abstain"}, field)
            rejects[field] += 1
        levels[row["level"]] += 1

    totals = {
        level: sum(
            item["total"] for (degree, _), item in groups.items() if degree == level
        )
        for level in levels
    }
    raw_sum = sum(int(v["total"]) for v in rows.values())
    extra = raw_sum - sum(totals.values())
    known_zeros = sum(v["budget_total"] == "0" for v in rows.values())
    gaps = sum(value == "-" for v in rows.values() for value in v.values())
    need(
        levels == {"bachelor": 46, "specialist": 4} and len(groups) == 41,
        "Changed study groups",
    )
    need(
        len(ignored) == 9 and all(item["column"] == 1 for item in ignored),
        "Hidden DOM entries",
    )
    need(
        totals == {"bachelor": 1701, "specialist": 150} and extra == 778,
        "Grouped totals",
    )
    need(
        gaps == 68 and known_zeros == 4 and sum(rejects.values()) == 700,
        "Missingness controls",
    )
    return {
        "source_sha256": SNAPSHOT,
        "extraction": "one model reading, plus a second model reading on the first 10 bachelor and all 4 specialist rows",
        "levels": levels,
        "reviewed_candidates": len(model),
        "second_read": len(manual),
        "parsed_control": len(expanded),
        "complete_groups": len(groups),
        "ignored_hidden_numbers": [v["line"] for v in ignored],
        "totals_once_per_group": totals,
        "naive_surplus": extra,
        "published_budget_zeros": known_zeros,
        "preserved_dashes": gaps,
        "synthetic_changes_rejected": rejects,
        "abstained": len(rows),
        "automatic_publications": 0,
        "destination": "review only",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    need(
        not any((path / ".git").exists() for path in out.parents),
        "Output must be outside Git",
    )
    result = {
        "status": "PASS",
        "synthetic": fixture(args.fixture),
        "real": real_controls(args.corpus / "bachelor.html"),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as dest:
        json.dump(result, dest, indent=2, ensure_ascii=False)
        dest.write("\n")
    print("S13 PASS. No automated publication.")


if __name__ == "__main__":
    main()
