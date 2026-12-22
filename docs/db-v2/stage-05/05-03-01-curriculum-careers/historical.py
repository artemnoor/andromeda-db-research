"""Read the pinned historical git objects and rerun the available Stage 04 control."""
import argparse
import ast
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from lab import ROOT, write_json
from model import classification, digest, verify_taxonomy

BASE = "70d780f3d0c59f3ca2b6b8428136d039af93cfd7"
BUNDLE = "backend/data/bmstu-2026/data/"
TAX16 = "backend/services/api/src/andromeda_api/application/classification/taxonomy.py"
TAX22 = "backend/domain/src/andromeda_ontology/ontology/discipline.py"
PROFILE = "frontend/public/data/prof-test-profile-snapshot.json"


def git_blob(product, path):
    return subprocess.check_output(["git", "-C", str(product), "show", f"{BASE}:{path}"])


def taxonomy_sources(product):
    definitions = ast.parse(git_blob(product, TAX16)).body
    choices = next(ast.literal_eval(n.value) for n in definitions
                   if isinstance(n, ast.AnnAssign) and n.target.id == "CATEGORIES")
    nodes = ast.parse(git_blob(product, TAX22)).body
    area = next(n for n in nodes if isinstance(n, ast.ClassDef) and n.name == "DisciplineAreaCode")
    return [
        {"id": "bmstu-subject-domain-16", "version": "v1", "source": TAX16,
         "categories": [{"code": r[0], "ordinal": i, "parent": None} for i, r in enumerate(choices, 1)]},
        {"id": "taxonomy-22", "version": "taxonomy-22.v1", "source": TAX22,
         "categories": [{"code": ast.literal_eval(r.value), "ordinal": i, "parent": None}
                        for i, r in enumerate((n for n in area.body if isinstance(n, ast.Assign)), 1)]},
    ]


def historical(product):
    taxonomies = taxonomy_sources(product)
    if [len(t["categories"]) for t in taxonomies] != [16, 22]:
        raise ValueError("unexpected historical taxonomy sizes")
    for taxonomy in taxonomies:
        verify_taxonomy(taxonomy)
    report = json.loads((ROOT.parents[3] / "db-v2/stage-04/raw-results/core043.json").read_bytes())
    # Same ordered selection as academic043, without unrelated admission inputs.
    def rows(name):
        return [json.loads(row) for row in git_blob(product, BUNDLE + name + ".jsonl").splitlines() if row]
    programs = rows("educational_programs")
    plans = rows("study_plans")
    items = rows("curriculum_items")
    offers = rows("program_offerings")
    homes = defaultdict(list)
    for row in items:
        homes[row["curriculum_key"]].append(row)
    by_program = {p["program_key"]: p for p in plans if p["external_key"] in homes}
    candidate = {r["educational_program_key"]: r for r in offers if r["educational_program_key"] in by_program}
    main = next(r["external_key"] for r in programs if r["direction_code"] == "01.03.02")
    longest = max(candidate, key=lambda k: (len(homes[by_program[k]["external_key"]]), k))
    multi = next(r for r in candidate.values() if len(r["department_keys_in_document"]) > 1)
    duplicates = sorted((r for r in programs if r["code"] == multi["direction_code"]),
                        key=lambda r: r["external_key"])[:2]
    selected = list(dict.fromkeys([main, multi["educational_program_key"], longest,
                                  *(r["external_key"] for r in duplicates)]))
    actual = []
    for key in selected:
        if key not in by_program:
            continue
        plan = by_program[key]
        group = homes[plan["external_key"]]
        actual.append({"plan": plan["external_key"], "cohort": plan.get("start_year"),
                       "rows": len(group), "digest": digest(group),
                       "semesters": sorted({r["semester"] for r in group if r["semester"] is not None}),
                       "null_semesters": sum(r["semester"] is None for r in group),
                       "null_forms": sum(not r.get("assessment_type") for r in group)})
    observed = report["first_release"]["plans"]
    for found, row in zip(actual, observed, strict=True):
        if any(found[k] != row[k] for k in ("rows", "semesters", "null_semesters", "null_forms")):
            raise ValueError(f"historical control mismatch: {found} != {row}")
    if sum(r["rows"] for r in actual) != 328:
        raise ValueError("unexpected historical control denominator")
    profile = json.loads(git_blob(product, PROFILE))
    snapshot_counts = {r["plan_key"]: r["plan_item_count"] for r in profile["profiles"]}
    bundle_counts = {key: len(rows) for key, rows in homes.items()}
    joined = snapshot_counts.keys() & bundle_counts.keys()
    profile_only = snapshot_counts.keys() - bundle_counts.keys()
    bundle_only = bundle_counts.keys() - snapshot_counts.keys()
    deltas = {key: snapshot_counts[key]-bundle_counts[key] for key in joined}
    reconciliation = {
        "matching_plan_keys": len(joined), "same_plan_count": sum(v == 0 for v in deltas.values()),
        "matched_plan_count_delta": sum(deltas.values()),
        "profile_only_plans": len(profile_only), "profile_only_rows": sum(snapshot_counts[k] for k in profile_only),
        "bundle_only_plans": len(bundle_only), "bundle_only_rows": sum(bundle_counts[k] for k in bundle_only),
        "source_row_sha256": profile["source_curriculum_sha256"],
        "profiles_plan_item_count_total": sum(snapshot_counts.values()), "snapshot_row_count": profile["total_curriculum_rows"],
        "matched_plans_with_different_counts": {k:v for k,v in sorted(deltas.items()) if v},
    }
    controls = []
    for t in taxonomies:
        first = t["categories"][0]["code"]
        source = {"historical_taxonomy_test": "synthetic input with independent review transitions"}
        controls.append([classification(source, t, "synthetic-v1", [first], "needs_review"),
                         classification(source, t, "synthetic-v1", [first], "approved",
                                        f"synthetic independent decision for {t['id']}")])
    result = {"product": BASE, "taxonomy_catalogs": taxonomies, "synthetic_review_controls": controls,
              "snapshot": {k: profile[k] for k in ["total_curriculum_rows", "selected_plan_count",
                             "program_count", "classified_rows", "assigned_rows", "review_rows"]},
              "bundle": {"plans": len(plans), "plans_with_rows": len(homes), "rows": len(items),
                         "sha256": sha256(git_blob(product, BUNDLE + "curriculum_items.jsonl")).hexdigest()},
              "count_reconciliation_by_plan_key": reconciliation, "historical_control": actual, "historical_control_rows": sum(r["rows"] for r in actual),
              "availability": "Stage 04 original plan files and historical 14915-row review export absent from this control"}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_json(args.output, historical(args.product))
