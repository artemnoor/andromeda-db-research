# -*- coding: utf-8 -*-
"""Read-only aggregate analysis of the public BMSTU 2026 bundle (70d780f).

No row contents are published; only counts and a few already-public catalog
examples are included.  The product repository is not modified.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from collections import Counter


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def analyze(product_root: str) -> dict:
    data = os.path.join(product_root, "backend", "data", "bmstu-2026", "data")
    if not os.path.isdir(data):
        raise FileNotFoundError(data)
    pools = load(os.path.join(data, "competition_pools.jsonl"))
    links = load(os.path.join(data, "relationships.jsonl"))
    programs = load(os.path.join(data, "educational_programs.jsonl"))
    directions = load(os.path.join(data, "directions.jsonl"))
    departments = load(os.path.join(data, "departments.jsonl"))
    plans = load(os.path.join(data, "study_plans.jsonl"))
    items = load(os.path.join(data, "curriculum_items.jsonl"))
    offerings = load(os.path.join(data, "program_offerings.jsonl"))
    tuition = load(os.path.join(data, "tuition.jsonl"))
    stats = load(os.path.join(data, "historical_admission_statistics.jsonl"))
    current_stats = load(os.path.join(data, "admission_statistics.jsonl"))
    pool_map = {p.get("external_key"): p for p in pools}
    pool_links = [r for r in links if r.get("relation_type") == "offering_competes_in_pool"]
    naive = 0
    naive_links = 0
    for r in pool_links:
        p = pool_map.get(r.get("target_key"))
        if p is not None and p.get("places") is not None:
            naive += p["places"]
            naive_links += 1
    per_pool = Counter(r.get("target_key") for r in pool_links)
    statuses = Counter(p.get("status") for p in plans)
    dup_codes = {k: v for k, v in Counter(p.get("code") for p in programs).items() if v > 1}
    direction_codes = Counter(p.get("direction_code") for p in programs)
    multi_dir = {k: v for k, v in direction_codes.items() if v > 1}
    try:
        git_head = subprocess.check_output(["git", "-C", product_root, "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        git_head = ""
    return {
        "source": {
            "repository": "https://github.com/artemnoor/andromeda",
            "commit": git_head or "70d780f3d0c59f3ca2b6b8428136d039af93cfd7",
            "expected_commit": "70d780f3d0c59f3ca2b6b8428136d039af93cfd7",
            "git_head": git_head,
            "tag": "v1.0.1",
            "bundle": "backend/data/bmstu-2026",
            "note": "read-only aggregate analysis; no rows beyond public catalog examples are reproduced",
        },
        "files": {
            "competition_pools": {"rows": len(pools), "sha256": sha256(os.path.join(data, "competition_pools.jsonl"))},
            "relationships": {"rows": len(links), "sha256": sha256(os.path.join(data, "relationships.jsonl"))},
            "educational_programs": {"rows": len(programs), "sha256": sha256(os.path.join(data, "educational_programs.jsonl"))},
            "directions": {"rows": len(directions), "sha256": sha256(os.path.join(data, "directions.jsonl"))},
            "departments": {"rows": len(departments), "sha256": sha256(os.path.join(data, "departments.jsonl"))},
            "study_plans": {"rows": len(plans), "sha256": sha256(os.path.join(data, "study_plans.jsonl"))},
            "curriculum_items": {"rows": len(items), "sha256": sha256(os.path.join(data, "curriculum_items.jsonl"))},
            "program_offerings": {"rows": len(offerings), "sha256": sha256(os.path.join(data, "program_offerings.jsonl"))},
            "tuition": {"rows": len(tuition), "sha256": sha256(os.path.join(data, "tuition.jsonl"))},
            "historical_admission_statistics": {"rows": len(stats), "sha256": sha256(os.path.join(data, "historical_admission_statistics.jsonl"))},
            "admission_statistics": {"rows": len(current_stats), "sha256": sha256(os.path.join(data, "admission_statistics.jsonl"))},
        },
        "catalog": {"directions": len(directions), "programs": len(programs), "departments": len(departments)},
        "curriculum": {"plans": len(plans), "plan_statuses": dict(statuses), "items": len(items),
                       "plans_parsed": sum(1 for p in plans if p.get("status") == "parsed_and_profile_identity_verified" or p.get("status") == "parsed_via_user_confirmed_catalog_link"),
                       "plans_unavailable": sum(1 for p in plans if p.get("status") in {"linked_public_resource_has_no_file", "public_plan_metadata_unavailable"})},
        "admission": {
            "offerings": len(offerings),
            "pools": len(pools),
            "pool_offering_links": len(pool_links),
            "pools_with_places": sum(1 for p in pools if p.get("places") is not None),
            "pools_without_places": sum(1 for p in pools if p.get("places") is None),
            "pools_zero_places": sum(1 for p in pools if p.get("places") == 0),
            "sum_pool_places": sum(p["places"] for p in pools if p.get("places") is not None),
            "naive_link_join_places": naive,
            "naive_join_links_with_places": naive_links,
            "pools_linked": len(per_pool),
            "pools_linked_to_multiple_offerings": sum(1 for v in per_pool.values() if v > 1),
            "pool_link_multiplicity": dict(Counter(per_pool.values())),
            "tuition_rows": len(tuition),
            "historical_statistics_rows": len(stats),
            "admission_statistics_rows": len(current_stats),
        },
        "identity": {
            "program_codes_with_multiplicity": dup_codes,
            "direction_codes_with_multiple_programs": dict(sorted(multi_dir.items(), key=lambda kv: -kv[1])[:15]),
        },
        "public_examples": {
            "BmstuDirection01_03_02_programs": [p.get("name") for p in programs if p.get("direction_code") == "01.03.02"][:5],
            "first_tuition": {k: tuition[0].get(k) for k in ("direction_code", "annual_amount_rub", "currency", "study_year_label")} if tuition else None,
        },
    }


def main():
    root = os.environ.get("ANDROMEDA_PRODUCT_ROOT") or (sys.argv[1] if len(sys.argv) > 1 else "")
    if not root:
        print("ANDROMEDA_PRODUCT_ROOT is required", file=sys.stderr)
        return 2
    result = analyze(root)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "raw-results", "bmstu-bundle-analysis.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result["admission"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
