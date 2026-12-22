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
from career_evidence import load_reviewed
from model import baseline_totals, choice_rules, compare_editions, digest, editions, project, route_query, source_adapter

ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")


def documents(control=False, holdout=False):
    base = read_json(ROOT / "data/sources.json") + read_json(ROOT / "data/additional-sources.json")
    if control:
        base += read_json(ROOT / "data/control-sources.json")
    if holdout:
        base += read_json(ROOT / "remediation/holdout-sources.json")
    return base


def programs(control=False, holdout=False):
    catalog = read_json(ROOT / "data/programs.json") + read_json(ROOT / "data/additional-programs.json")
    if control:
        catalog += read_json(ROOT / "data/control-programs.json")
    if holdout:
        catalog += read_json(ROOT / "remediation/holdout-programs.json")
    return {p["id"]: p for p in catalog}


def reviewed(raw, control=False, new_raw=None):
    return load_reviewed((raw, new_raw), documents(control, new_raw is not None), control, new_raw is not None)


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


def load(root, control=False, include=None, timings=None, new_raw=None):
    catalog = programs(control, new_raw is not None)
    result = []
    for doc in documents(control, new_raw is not None):
        if not doc.get("adapter") or include and doc["id"] not in include:
            continue
        start = perf_counter()
        folder = new_raw if doc.get("corpus") == "holdout" else root
        path = verify(source_file(folder, doc), doc)
        rows = extract(path, doc)
        if not rows:
            raise ValueError(f"{doc['id']}: adapter produced no observations")
        result.extend(editions(catalog[doc["program"]], doc, rows))
        if timings is not None:
            timings[doc["id"]] = round((perf_counter()-start)*1000,3)
    return result


def summarize(pairs):
    results = []
    for edition, rows in pairs:
        adapter = source_adapter(rows)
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
    parser.add_argument("--control", action="store_true", help="Include Stage 05.3.1 RUDN sources")
    parser.add_argument("--new-raw", type=Path, help="Local Stage 05.3.1-R holdout snapshots")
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
        if args.new_raw:
            failures.update(fetch(args.new_raw, read_json(ROOT / "remediation/holdout-sources.json")))
        if failures:
            print(json.dumps({"fetch_failures": failures}, ensure_ascii=False, indent=2))
            return 1
    pairs = load(args.raw, args.control, set(args.plan or ()), new_raw=args.new_raw)
    paths = project(pairs, reviewed(args.raw, args.control, args.new_raw))
    if args.program or args.role:
        paths = [r for r in paths if (not args.program or args.program == r["program"])
                 and (not args.cohort or args.cohort == r["cohort"])
                 and (not args.role or args.role == r["requirement"]["role"])]
        selected = [(e, rows) for e, rows in pairs if (not args.cohort or e["cohort"] == args.cohort)
                    and (not args.program or e["program"] == args.program)]
        request = read_json(args.selection) if args.selection else None
        if request is not None and (not isinstance(request, dict) or
                "selection" not in request and len(selected) != 1):
            raise ValueError("specify an edition, or document and cohort, for cross-program selections")
        output = {"career": paths}
        if args.program:
            details = []
            for (e, rows), summary in zip(selected, summarize(selected), strict=True):
                entry = {key: value for key, value in e.items() if key != "occurrences"}
                entry["projection"] = summary
                if e["status"] == "outline":
                    entry["observed_outline"] = rows
                details.append(entry)
            output["editions"] = details
        else:
            output.update(role=args.role, programs=summarize(selected))
        if request is not None:
            routes = [route_query(e, rows, [p for p in paths if p["edition"]==e["id"]], request)
                      for e, rows in selected]
            if not routes or all(r["status"] == "invalid_scope" for r in routes):
                routes.append({"status": "invalid_scope", "edition": None, "career": [], "excluded": []})
            output["program_career"] = paths
            output["career"] = [p for route in routes for p in route["career"]]
            output["routes"] = routes
            if args.program and len(selected) == 1:
                output["editions"][0]["selection"] = routes[0]["status"]
    else:
        if args.selection:
            raise ValueError("selection needs an explicit program or role query")
        output = {"editions": summarize(pairs), "comparisons": compare_editions(pairs),
                  "paths": paths, "paths_by_state": dict(Counter(r["state"] for r in paths))}
    if args.output:
        write_json(args.output, output)
    else:
        print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
