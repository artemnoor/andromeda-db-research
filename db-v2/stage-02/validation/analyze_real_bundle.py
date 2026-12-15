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
from place_aggregation import aggregate_places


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
    offer_by_pool: dict[str, list[str]] = {}
    for r in pool_links:
        offer_by_pool.setdefault(r.get("target_key"), []).append(r.get("source_key"))

    # Convert *all* 940 pools and 2571 pool-offering links into the conceptual
    # ADM-008 assertion representation.  No relation between pools is invented:
    # the bundle has no evidence of disjointness/equality/subset between pools.
    semantic_campaign = Counter(p.get("linked_campaign_key") for p in pools)
    common_campaign = semantic_campaign.most_common(1)[0][0] if semantic_campaign else "campaign:bmstu:2026"
    allocations: list[dict] = []
    for p in pools:
        key = p.get("external_key")
        places = p.get("places")
        qval = places if isinstance(places, int) and not isinstance(places, bool) else {"status": "unknown"}
        beneficiaries = sorted(set(x for x in offer_by_pool.get(key, []) if x))
        rec = {
            "id": key,
            "seat_semantics": "pool_capacity",
            "quantity": qval,
            "quantity_semantics": "official_asserted",
            "distribution_kind": "shared_pool" if len(beneficiaries) > 1 else "independent",
            "target_scope_type": "pool",
            "target_refs": [key],
            "beneficiary_refs": beneficiaries,
            "campaign_ref": p.get("linked_campaign_key") or common_campaign,
            "status": "accepted",
            "valid_from": "2026-01-01",
            "valid_to": "2027-01-01",
        }
        if p.get("funding_type"):
            rec["funding_type_ref"] = p.get("funding_type")
        if p.get("quota_type"):
            rec["quota_type_ref"] = p.get("quota_type")
        allocations.append(rec)

    qctx = {"campaign_ref": common_campaign, "as_of": "2026-06-01"}

    def compact(res: dict) -> dict:
        return {
            "status": res.get("status"),
            "value": res.get("value"),
            "lower_bound": res.get("lower_bound"),
            "upper_bound": res.get("upper_bound"),
            "completeness": res.get("completeness"),
            "included_count": len(res.get("included", [])),
            "excluded_count": len(res.get("excluded", [])),
            "uncertain_count": len(res.get("uncertain_scope", [])),
            "reasons": res.get("reasons", []),
        }

    # 1. Each pool's own capacity: exact for known values, indeterminate for
    #    the 50 unknown-place pools, exact 0 for zero-place pools.
    pool_status_counts: Counter = Counter()
    pool_known_match = 0
    pool_zero_exact = 0
    pool_unknown_indeterminate = 0
    for p in pools:
        key = p.get("external_key")
        res = aggregate_places(
            allocations,
            {"query_kind": "pool_capacity", "target_ids": [key], "context": qctx},
            [],
        )
        pool_status_counts[res["status"]] += 1
        if p.get("places") is not None:
            if res["status"] == "exact" and res["value"] == p.get("places"):
                pool_known_match += 1
            if p.get("places") == 0 and res["status"] == "exact" and res["value"] == 0:
                pool_zero_exact += 1
        else:
            if res["status"] == "indeterminate" and res["value"] is None:
                pool_unknown_indeterminate += 1

    # 2. Accessible competition capacity per offering (all linked pools).
    offering_keys = sorted({o.get("external_key") for o in offerings if o.get("external_key")} |
                           {x for x in offer_by_pool.values() for x in x if x})
    offering_status_counts: Counter = Counter()
    offering_exact_examples: list[dict] = []
    offering_indeterminate_examples: list[dict] = []
    for ok in offering_keys:
        res = aggregate_places(
            allocations,
            {"query_kind": "accessible_competition_capacity", "target_ids": [ok], "context": qctx},
            [],
        )
        offering_status_counts[res["status"]] += 1
        summary = compact(res)
        summary["target"] = ok
        if res["status"] == "exact" and len(offering_exact_examples) < 3:
            offering_exact_examples.append(summary)
        if res["status"] == "indeterminate" and len(offering_indeterminate_examples) < 3:
            offering_indeterminate_examples.append(summary)

    # 3. Global "sum of all pools" is not proven total admission capacity:
    #    no disjointness/overlap evidence between pools, 50 unknown quantities.
    all_pools_res = aggregate_places(
        allocations,
        {"query_kind": "pool_capacity", "target_ids": sorted(pool_map), "context": qctx},
        [],
    )
    obvious_unknown_overlap_example = None
    # Find a real offering served by more than one pool with known places, to
    # demonstrate unknown overlap without inventing a relation.
    for ok in offering_keys:
        linked_pool_keys = [k for k, offs in offer_by_pool.items() if ok in set(offs)]
        if len(linked_pool_keys) >= 2:
            res = aggregate_places(
                allocations,
                {"query_kind": "accessible_competition_capacity", "target_ids": [ok], "context": qctx},
                [],
            )
            if res["status"] == "indeterminate":
                summary = compact(res)
                summary["target"] = ok
                summary["linked_pools"] = len(linked_pool_keys)
                obvious_unknown_overlap_example = summary
                break

    semantic_aggregation = {
        "rule_version": "seat-aggregation-v2",
        "converted_pools": len(allocations),
        "converted_pool_offering_links": len(pool_links),
        "conversion_note": "All 940 pools and 2571 offering_competes_in_pool links converted to ADM-008 pool_capacity assertions; no pool-pool overlap/subset/disjoint relation invented because the bundle provides none.",
        "campaign_ref": common_campaign,
        "analysis_as_of": "2026-06-01",
        "pool_capacity_status_counts": dict(pool_status_counts),
        "pool_known_values_verified": pool_known_match,
        "pool_zero_exact_verified": pool_zero_exact,
        "pool_unknown_place_indeterminate_verified": pool_unknown_indeterminate,
        "sum_individual_pool_capacities": sum(p["places"] for p in pools if p.get("places") is not None),
        "sum_is_proven_total_admission_capacity": False,
        "naive_join_sum_is_invalid": True,
        "all_pools_union_query": compact(all_pools_res),
        "offering_accessible_capacity": {
            "offerings_total": len(offering_keys),
            "status_counts": dict(offering_status_counts),
            "exact_examples": offering_exact_examples,
            "indeterminate_examples": offering_indeterminate_examples,
            "multi_pool_unknown_overlap_example": obvious_unknown_overlap_example,
        },
    }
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
            "semantic_sum_is_not_proven_total": True,
        },
        "semantic_aggregation": semantic_aggregation,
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
