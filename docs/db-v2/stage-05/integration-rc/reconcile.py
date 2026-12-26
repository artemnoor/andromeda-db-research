"""Compare every named regression and semantic digest with the pinned input run."""

from __future__ import annotations

import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent / "05-03-01-curriculum-careers"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def identities(paths, *, research=False):
    results = {}
    for path in paths:
        for case in ET.parse(path).iter("testcase"):
            module = case.get("classname")
            if research:
                # The XML class includes the invocation directory with pytest >= 9.
                module = module.split("05-03-01-curriculum-careers.")[-1]
            key = module + "::" + case.get("name")
            require(key not in results, "duplicate case " + key)
            results[key] = next(
                (
                    name
                    for name in ("error", "skipped", "failure")
                    if case.find(name) is not None
                ),
                "passed",
            )
    return results


def read(path):
    return json.loads(path.read_bytes())


def check_inventory(actual, expected, label):
    require(len(expected) == len(set(expected)), "duplicate expected test")
    missing, extra = set(expected) - actual.keys(), actual.keys() - set(expected)
    require(
        not missing and not extra,
        (label, "missing tests", sorted(missing), "unreviewed tests", sorted(extra)),
    )


def summary(out, *, historical=None):
    product = identities(sorted((out / "product-tests").glob("group-*/pytest.xml")))
    research = identities([out / "research.xml"], research=True)
    stats = read(out / "product-tests/summary.json")
    require(
        not any(stats["process_status"]) and not stats["unmatched"],
        "collection failure",
    )
    if historical:
        accepted = {
            "product": sorted(
                identities((historical / "product-tests").glob("group-*/pytest.xml"))
            ),
            "research": sorted(
                identities([historical / "research-guard.xml"], research=True)
            ),
        }
        require(
            len(accepted["product"]) == 547 and len(accepted["research"]) == 37,
            "original counts",
        )
    else:
        accepted = read(ROOT / "identities.json")
        # Collected independently of this run and of its reverse-order repeat.
        # Neither run may silently omit the same new module or parameter.
        check_inventory(product, read(ROOT / "order/expected-product.json"), "product")
        check_inventory(research, accepted["research"], "research")
    compared = {}
    for name, actual in (("product", product), ("research", research)):
        previous = set(accepted[name])
        missing = previous - actual.keys()
        failures = [k for k, v in actual.items() if v != "passed"]
        require(not missing and not failures, (name, sorted(missing), failures))
        compared[name] = {
            "total": len(actual),
            "retained": len(previous),
            "statuses": dict(Counter(actual.values())),
            "new": sorted(actual.keys() - previous),
            "digest": hashlib.sha256("\n".join(sorted(actual)).encode()).hexdigest(),
        }
    if historical:
        prior = identities(
            [historical.parent / "stage0532-runs/clean/research.xml"], research=True
        )
        require(
            len(prior) == 23 and prior.keys() <= research.keys(),
            "earlier operations missing",
        )
        accepted["research_23"] = sorted(prior)
    require(set(accepted["research_23"]) <= research.keys(), "23 earlier operations")
    compared["research"]["operations"] = len(accepted["research_23"])
    old = read(LAB / "remediation/results/test-identities.json")
    for kind, current in (("research", research), ("product", product)):
        names = {
            module + "::" + case
            for module, case, status in old[kind]["items"]
            if status == "passed"
        }
        require(names <= current.keys(), "earlier subset missing")
        compared[kind]["earlier"] = len(names)
    require(
        stats["preserved_tests"] == 338 and stats["modules"] >= 81, "accepted subset"
    )
    audit = read(out / "corpus/audit.json")
    metrics = Counter(
        m["status"] for row in audit["totals"] for m in row["metrics"].values()
    )
    require(metrics == {"equal": 302, "incomplete": 94}, "unexplained metric change")
    require(
        not audit["legacy"]["mismatches"] and not audit["blind"]["deviations"],
        "coordinate drift",
    )
    require(sum(audit["legacy"]["sample"].values()) == 105, "initial samples")
    blind = audit["blind"]["by_university"]
    require(
        {k: v["sample"] for k, v in blind.items()}
        == {"ИТМО": 31, "МГТУ": 22, "ННГУ": 38, "РУДН": 22, "ТГУ": 29},
        "blind sample coverage",
    )
    require(
        all(
            v["row_equal"] == v["sample"] and v["checked_fields"] == v["passed_fields"]
            for v in blind.values()
        )
        and sum(v["checked_fields"] for v in blind.values()) == 1275,
        "blind row or field loss",
    )
    cases = {}
    for count, path in ((138, "corpus/impact.json"), (162, "impact-current.json")):
        d = read(out / path)
        require(d["baseline_pairs"] == count and len(d["scenarios"]) == 12, "matrix")
        cases[str(count)] = {k: v["digest"] for k, v in d["scenarios"].items()}
    proj = read(out / "projection.json")
    require(len(proj["cases"]) == 14 and proj["history_preserved"], "projection")
    cases["product"] = {k: v["digest"] for k, v in proj["cases"].items()}
    pg = read(out / "product-corpus.json")
    deliveries = {
        x["document"]: x["source_sha256"]
        for entry in pg["organizations"].values()
        for x in entry["supplies"]
    }
    require(
        pg["stress"] and len(deliveries) == 21 and int(pg["postgres"]) == 160012,
        "stress",
    )
    require(pg["format_probe"]["replay"]["status"] == "quarantined", "DSTU")
    require(pg["application_tables"] >= 158, "incomplete table coverage")
    details = {
        "metrics": dict(metrics),
        "semantic_corpus": audit["semantic_corpus_digest"],
        "path_digest": audit["path_digest"],
        "deliveries": deliveries,
        "cases": cases,
    }
    if historical:
        require(
            pg["application_tables"] == 158 and stats["modules"] == 81,
            "baseline schema",
        )
        (ROOT / "identities.json").write_text(
            json.dumps(accepted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    else:
        baseline = read(ROOT / "baseline.json")["semantic"]
        # Product hashes use stable plan/cohort/function keys and link numbers.
        for key in ("metrics", "semantic_corpus", "path_digest", "deliveries"):
            require(baseline[key] == details[key], "changed " + key)
        for count in ("138", "162", "product"):
            require(
                baseline["cases"][count] == cases[count], "changed scenario " + count
            )
    statuses = {
        f.stem: f.read_text(encoding="utf-8").strip().split()[-2:]
        for f in out.glob("*.status")
    }
    required = {
        "product-tests",
        "research",
        "verify",
        "impact",
        "dstu",
        "classification",
        "projection",
        "product-corpus",
    }
    require(
        required <= statuses.keys() and all(statuses[k][0] == "0" for k in required),
        "process failure",
    )
    return {
        "sdk": pg["sdk"],
        "postgres": pg["postgres"],
        "tables": pg["application_tables"],
        "tests": compared,
        "modules": stats["modules"],
        "semantic": details,
        "processes": statuses,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--historical",
        type=Path,
        help="Original local 05.3.2 acceptance directory, only for freezing baseline",
    )
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    result = summary(args.out, historical=args.historical)
    args.report.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print("Reconciled", result["modules"], "modules and", result["tables"], "tables")
