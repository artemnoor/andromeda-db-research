"""Read-only crosswalk for the two pinned RUDN plans. No DB, temporary PDFs or network."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import fitz

HERE = Path(__file__).resolve().parent
KINDS = ("lecture", "lab", "practice")
MEASURES = tuple(k + "_source_units" for k in KINDS)
FIELDS = (
    "lecture",
    "lab",
    "practice",
    "contact",
    "self",
    "control",
    "hours",
    "credits",
)
FILES = ("lab.py", "model.py", "adapters.py", "rudn_adapter.py", "product_adapter.py")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(name):
    return json.loads((HERE / name).read_bytes())


def require(flag, reason):
    if not flag:
        raise ValueError(reason)


def number(s):
    return float(s) if s else None


def unique(rows, key):
    index = {item[key]: item for item in rows}
    require(len(index) == len(rows), "duplicate " + key)
    return index


def rect(v):
    return [round(x, 3) for x in v] if v else None


def grid(doc, observations):
    # One-based physical locators, including table headers. Table.extract() omits
    # parts of overflowing footer labels, not used as quantity evidence.
    checked = {}
    for p in list(doc)[1:]:
        tables = p.find_tables().tables
        require(len(tables) == 1, "table count")
        t = tables[0]
        matrix = [[" ".join((c or "").split()) for c in r] for r in t.extract()]
        require(matrix[2][5:] == ["з.е.", "Лек", "Лаб", "Пр"] * 8, "semesters")
        for i, r in enumerate(matrix[3:], 4):
            if not any(r):
                continue
            loc = f"p{p.number + 1}:table1:r{i}"
            obs = observations[loc]
            require(
                rect(obs["source_box"]) == rect(t.rows[i - 1].bbox), loc + ": geometry"
            )
            require(
                r[1] == obs.get("code", "") and (r[2] or r[0]) == obs.get("title"),
                loc + ": identity",
            )
            checked[loc] = (r, [rect(c) for c in t.rows[i - 1].cells])
    require(checked.keys() == observations.keys(), "observation count")
    return checked


def additions(evidence, raw, manifest):
    supplements = {"pinned": [], "fresh": []}
    matched = {}
    for source, rows in [
        ("pinned", evidence["sources"]),
        ("fresh", read("fresh.json")),
    ]:
        for r in rows:
            if r["status"] != "matched":
                continue
            meta = manifest[r["id"]]
            require(
                meta["url"] == r["url"]
                and meta["program"] == r["program"]
                and meta["kind"] == "rpd",
                r["id"],
            )
            require(re.fullmatch(r"[a-f0-9]{64}", r["sha256"]), r["id"])
            if source == "pinned":
                require(
                    r["sha256"] == meta["sha256"] == digest(raw / (r["id"] + ".pdf")),
                    r["id"],
                )
            else:
                require(not meta.get("sha256") and r["http"] == 200, r["id"])
            key = (r["program"], r["code"])
            require(key not in matched, "duplicate RPD match")
            matched[key] = (source, r)
    return matched, supplements


def append_rpd(supplements, source, r, edition, item):
    a = r["observed"]
    sem = r["semesters"]
    require(
        sem == list(item["terms"]) and len(set(sem)) == len(sem), "semester sequence"
    )
    for field in FIELDS:
        require(
            len(a[field]) == len(sem) + 1 and a[field][0] == sum(a[field][1:]),
            "RPD total",
        )
    require(
        a["hours"][0] == number(item["hours"])
        and a["credits"][0] == number(item["credits"]),
        "course totals",
    )
    terms = {}
    for j, s in enumerate(sem, 1):
        vals = {k: a[k][j] for k in FIELDS}
        require(
            vals["contact"] == sum(vals[k] for k in KINDS)
            and vals["hours"] == vals["self"] + vals["contact"] + vals["control"],
            "RPD balance",
        )
        require(vals["credits"] == number(item["terms"][s][0]), "RPD credits")
        terms[s] = vals
    supplements[source].append(
        {
            "document": edition["document"],
            "plan_sha256": edition["source_sha256"],
            "cohort": edition["cohort"],
            "locator": item["locator"],
            "code": item["code"],
            "included_marker": item["marker"],
            "rpd": r["id"],
            "rpd_sha256": r["sha256"],
            "url": r["url"],
            "retrieved_at": r.get("date") or r["retrieved_at"],
            "page": r["page"],
            "table": "4.1",
            "terms": terms,
        }
    )
    return terms


def audit_term(term, cells, boxes, weeks, verified, c, slice_name):
    sem = term["semester"]
    q = term["quantities"]
    c["terms"] += 1
    require(
        not term["controls"] and term["control_state"] == "unknown",
        "form no longer unknown",
    )
    c["forms_unknown"] += 1
    mids = [(v["measure"], v["unit"]) for v in q]
    require(len(mids) == len(set(mids)), "duplicate measure + unit")
    for v in q:
        require(v["state"] == ("unknown" if v["value"] is None else "known"), "state")
    credits = [v for v in q if v["measure"] == "credits"]
    require(
        [v["value"] for v in credits if v["unit"] == "ZET"] == [number(cells[0])], "ZET"
    )
    if len(credits) > 1:
        require(
            all(v["value"] == number(cells[0]) for v in credits), "conflicting credits"
        )
        c["duplicate_credit_terms"] += 1
        c["duplicate_known" if cells[0] else "duplicate_unknown"] += 1
    c["academic_credit_terms"] += int(any(v["unit"] == "academic" for v in credits))
    rest = unique([v for v in q if v["measure"] != "credits"], "measure")
    require(
        rest["hours"]["unit"] == "academic" and rest["hours"]["value"] is None,
        "semester total",
    )
    c["hours_unknown"] += 1
    require(not set(rest).difference((*MEASURES, "hours")), "extra semester measures")
    for k, label, cell in zip(KINDS, MEASURES, cells[1:]):
        if label not in rest:
            c["source_detail_absent"] += 1
            continue
        v = rest[label]
        require(v["value"] == number(cell), "detail cell")
        c["detail_unit_" + v["unit"]] += 1
        if cell:
            c["detail_populated_" + v["unit"]] += 1
        if verified is not None:
            require(
                weeks and (number(cell) or 0) * weeks == verified[k], "detail × weeks"
            )
            if cell and v["value"] != verified[k]:
                c["observed_scale_differences"] += 1
                c[slice_name + "_scale_differences"] += 1
                if v["unit"] == "academic":
                    c["academic_scale_differences"] += 1
    if verified is not None:
        c["terms_with_rpd"] += 1
    return {
        "semester": sem,
        "first_column": 6 + 4 * (sem - 1),
        "boxes": boxes,
        "cells": cells,
        "measures": [[v["measure"], v["unit"], v["state"], v["value"]] for v in q],
    }


def run(args):
    labroot = args.lab.resolve()
    sys.path.insert(0, str(labroot))
    import lab
    import product_adapter

    evidence = read("evidence.json")
    hashes = {name: digest(labroot / name) for name in FILES}
    manifest = unique(
        [d for d in lab.documents(True) if d["id"].startswith("rudn-")], "id"
    )
    matches, supplements = additions(evidence, args.raw, manifest)
    ids = {s["id"] for s in evidence["sources"] if s["status"] == "plan"}
    require(ids == {"rudn-ai-plan-2026", "rudn-pi-plan-2025"}, "scope")
    output = {
        "sdk": version("andromeda-db2"),
        "pymupdf": fitz.VersionBind,
        "research_sha256": hashes,
        "inputs": {k: digest(HERE / k) for k in ("evidence.json", "fresh.json")},
        "plans": {},
        "supplement_candidates": supplements,
    }
    for e, obs in lab.load(args.raw, control=True, include=ids):
        prog = e["program"]
        src = manifest[e["document"]]
        pdf = args.raw / (src["id"] + ".pdf")
        blob = product_adapter.capture(pdf, src)
        ref = next(s for s in evidence["sources"] if s["id"] == src["id"])
        require(
            blob.sha256 == ref["sha256"] == e["source_sha256"]
            and blob.source_key == src["id"],
            "source binding",
        )
        # No implementation UUID is fetched or asserted. normalize only stringifies it.
        result = product_adapter.normalize(e, obs, None)
        plan = evidence["plans"][prog]
        require(
            result["plan"] == prog + ":plan" and result["cohort"] == int(plan["year"]),
            "edition",
        )
        rows = unique(obs, "locator")
        with fitz.open(pdf) as doc:
            matrix = grid(doc, rows)
        items = unique(plan["items"], "locator")
        elements = unique(result["elements"], "locator")
        require(
            set(items) == {l for l, r in elements.items() if r["kind"] == "item"},
            "item set",
        )
        require(
            set(elements)
            == {
                l for l, r in rows.items() if r["category"] in ("item", "option_bundle")
            },
            "element set",
        )
        c = Counter(
            observations=len(rows), items=len(items), bundles=len(elements) - len(items)
        )
        lines = []
        for loc, obsrow in rows.items():
            r, boxes = matrix[loc]
            line = {
                "locator": loc,
                "box": rect(obsrow["source_box"]),
                "category": obsrow["category"],
                "code": r[1],
            }
            lines.append(line)
            if loc not in elements:
                continue
            el = elements[loc]
            require(
                el["observation"] == obsrow
                and el["code"] == r[1]
                and el["title"] == r[2],
                "normalized identity",
            )
            require(
                obsrow["source_sha256"] == e["source_sha256"]
                and obsrow["document"] == src["id"]
                and obsrow["cohort"] == e["cohort"],
                "element binding",
            )
            line.update(
                parent=el["parent"],
                choice=el["choice"],
                scope=el["scope"],
                selectable=el["selectable"],
                marker=r[0],
            )
            if loc not in items:
                require(not el["terms"], "bundle terms")
                continue
            item = items[loc]
            require(
                r[:5]
                == [item[k] for k in ("marker", "code", "title", "credits", "hours")],
                "raw evidence",
            )
            require(
                obsrow["included_marker"] == r[0]
                and obsrow["hours"] == number(r[4])
                and obsrow["credits"] == number(r[3])
                and obsrow["hour_unit"] == "academic",
                "aggregate",
            )
            line.update(
                credits=obsrow["credits"],
                academic_hours=obsrow["hours"],
                total_boxes=boxes[3:5],
                terms=[],
            )
            matched = matches.pop((prog, item["code"]), None)
            verified = {}
            if matched:
                source, record = matched
                line.update(rpd=record["id"], slice=source)
                c[source + "_items"] += 1
                verified = append_rpd(supplements, source, record, e, item)
                c[source + "_terms"] += len(verified)
            require(
                [str(t["semester"]) for t in el["terms"]] == list(item["terms"]),
                "term set",
            )
            for term in el["terms"]:
                n = term["semester"]
                j = 5 + 4 * (n - 1)
                cells = r[j : j + 4]
                require(cells == item["terms"][str(n)], "semester cells")
                line["terms"].append(
                    audit_term(
                        term,
                        cells,
                        boxes[j : j + 4],
                        plan["weeks"][n - 1],
                        verified.get(str(n)),
                        c,
                        line.get("slice"),
                    )
                )
        output["plans"][prog] = {
            "edition": e["id"],
            "document": src["id"],
            "url": src["url"],
            "sha256": src["sha256"],
            "counts": dict(c),
            "rows": lines,
        }
        print(prog, dict(c))
    require(
        not matches and set(output["plans"]) == set(evidence["plans"]),
        "unmatched source",
    )
    require(
        hashes == {name: digest(labroot / name) for name in FILES},
        "adapter changed during verification",
    )
    require(
        [(len(v), sum(len(s["terms"]) for s in v)) for v in supplements.values()]
        == [(100, 135), (6, 7)],
        "coverage changed",
    )
    require(
        args.output.suffix == ".json"
        and args.output.resolve()
        not in {(HERE / name).resolve() for name in ("fresh.json", "evidence.json")},
        "invalid output",
    )
    args.output.write_text(
        json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf8",
    )
    if args.require_clean:
        for p in output["plans"].values():
            require(
                not any(
                    p["counts"].get(k)
                    for k in (
                        "duplicate_credit_terms",
                        "academic_credit_terms",
                        "detail_unit_academic",
                        "source_detail_absent",
                        "detail_unit_ZET",
                    )
                ),
                "unsafe units or lost details",
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("lab", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-clean", action="store_true")
    options = parser.parse_args()
    if options.output.exists():
        parser.error("Choose a new private output file")
    run(options)
