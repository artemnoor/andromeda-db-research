"""Run acquisition, corpus measurement and the two applicant query directions."""
import argparse
from collections import Counter
import concurrent.futures
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from urllib.parse import urlparse

import requests

from adapters import extract
from model import baseline_totals, choice_rules, compare_editions, digest, editions, possible_selection, project, validate_career

ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")


def documents(control=False):
    base = read_json(ROOT / "data/sources.json") + read_json(ROOT / "data/additional-sources.json")
    return [*base, *read_json(ROOT / "data/control-sources.json")] if control else base


def source_file(root, source):
    return root / (source["id"] + "." + source["ext"])


def verify(path, source):
    actual = sha256(path.read_bytes()).hexdigest()
    if actual != source["sha256"]:
        raise ValueError(f"{source['id']}: byte digest mismatch, expected {source['sha256']}, observed {actual}")
    return path


def fetch(root, sources):
    root.mkdir(exist_ok=True, parents=True)

    def download(source):
        path = source_file(root, source)
        if path.exists():
            return verify(path, source)
        url = source["url"]
        if urlparse(url).scheme != "https":
            raise ValueError(f"{source['id']}: no verified HTTPS acquisition")
        response = requests.get(url, timeout=(10, 55))
        response.raise_for_status()
        payload = response.content
        found = sha256(payload).hexdigest()
        if found != source["sha256"]:
            raise ValueError(f"{source['id']}: published bytes changed, SHA-256={found}")
        path.write_bytes(payload)
        return path

    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        futures = {pool.submit(download, s): s["id"] for s in sources if s.get("sha256")}
        failures = {}
        for future in concurrent.futures.as_completed(futures):
            try:
                future.result()
            except (OSError, ValueError, requests.RequestException) as error:
                failures[futures[future]] = str(error)
        return failures


def load(root, control=False, include=None, timings=None):
    programs = read_json(ROOT / "data/programs.json") + read_json(ROOT / "data/additional-programs.json")
    if control:
        programs += read_json(ROOT / "data/control-programs.json")
    by_key = {p["id"]: p for p in programs}
    result = []
    for doc in documents(control):
        if not doc.get("adapter") or include and doc["id"] not in include:
            continue
        start = perf_counter()
        path = verify(source_file(root, doc), doc)
        rows = extract(path, doc)
        result.extend(editions(by_key[doc["program"]], doc, rows))
        if timings is not None:
            timings[doc["id"]] = round((perf_counter()-start)*1000,3)
    return result


def summarize(pairs):
    results = []
    for edition, rows in pairs:
        method = rows[0]["method"]
        adapter = {"openpyxl-plx-v1": "plx", "pdf-bmstu-grid-v1": "bmstu_pdf", "pdf-rudn-plx-v1": "rudn_pdf", "pdf-tsu-plx-v1": "tsu_pdf"}.get(method, method)
        results.append(dict(program=edition["program"], organization=edition["organization"],
                            cohort=edition["cohort"], document=edition["document"], status=edition["status"],
                            rows=dict(Counter(r["category"] for r in rows)),
                            blocks=dict(Counter(r["kind"] for r in edition["elements"])),
                            occurrences=len(edition["occurrences"]),
                            with_control=sum(bool(r["controls"]) for r in edition["occurrences"]),
                            coordinates=sum(bool(r["locator"] and r["source_sha256"]) for r in rows),
                            unresolved=[{k: r.get(k) for k in ("locator", "title", "reason")}
                                        for r in rows if r["category"] == "unparsed"],
                            choice=choice_rules(rows, adapter),
                            observed_totals=[dict(locator=r["locator"], title=r["title"], credits=r.get("credits"),
                                hours=r.get("hours"), term_vector=[(t["semester"], t["quantities"]["credits"],
                                    t["quantities"]["hours"]) for t in r["terms"]])
                                for r in rows if r["category"]=="header" and r["title"].startswith(("Блок", "Б.1.", "Б.2.", "Б.3.", "Общая трудоемкость"))],
                            published_course_hours=[dict(locator=r["locator"], semester=r["terms"][0]["semester"],
                                credits=r["credits"], hours=r["hours"]) for r in rows if r["category"]=="published_course_total"],
                            assessment_totals=baseline_totals(rows, adapter),
                            semantic_digest=digest([edition, rows])))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True, help="Local snapshots outside git")
    parser.add_argument("--control", action="store_true", help="Include post-freeze sources")
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--plan", nargs="*")
    subject = parser.add_mutually_exclusive_group()
    subject.add_argument("--program")
    subject.add_argument("--role")
    parser.add_argument("--cohort", type=int)
    parser.add_argument("--selection", type=Path, help="JSON object of group coordinates and selected options")
    args = parser.parse_args()
    if args.fetch:
        failures = fetch(args.raw, documents(args.control))
        if failures:
            print(json.dumps({"fetch_failures": failures}, ensure_ascii=False, indent=2))
            return 1
    pairs = load(args.raw, args.control, set(args.plan or ()))
    links = read_json(ROOT / "data/career.json")
    if args.control:
        links["teaching"] += read_json(ROOT / "data/control-career.json")
    validate_career(links, documents(args.control))
    paths = project(pairs, links["teaching"], links["requirements"], "career-skills-v1")
    if args.program or args.role:
        paths = [r for r in paths if (not args.program or args.program == r["program"])
                 and (not args.cohort or args.cohort == r["cohort"])
                 and (not args.role or args.role == r["requirement"]["role"])]
        selected = [(e, rows) for e, rows in pairs if (not args.cohort or e["cohort"] == args.cohort)
                    and (not args.program or e["program"] == args.program)]
        if args.program:
            details = []
            for (e, rows), summary in zip(selected, summarize(selected), strict=True):
                entry = {key: value for key, value in e.items() if key != "occurrences"}
                entry["projection"] = summary
                if args.selection:
                    entry["selection"] = possible_selection(summary["choice"], read_json(args.selection))
                if e["status"] == "outline":
                    entry["observed_outline"] = rows
                details.append(entry)
            output = {"editions": details, "career": paths}
        else:
            output = {"role": args.role, "career": paths, "programs": summarize(selected)}
    else:
        output = {"editions": summarize(pairs), "comparisons": compare_editions(pairs),
                  "paths": paths, "paths_by_state": dict(Counter(r["state"] for r in paths))}
    if args.output:
        write_json(args.output, output)
    else:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
