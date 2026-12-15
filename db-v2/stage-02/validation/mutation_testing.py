# -*- coding: utf-8 -*-
"""Mutation testing on isolated temporary copies of the Stage 02 reference code.

Each mutant changes one semantic behavior, runs targeted tests in a fresh copy,
and records whether the tests detected the defect.  The working tree is never
modified by mutation operators.  Use this script from the repository checkout:

    python validation/mutation_testing.py

Results are written to raw-results/mutation-testing/.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent

MUTANTS = [
    {
        "id": "M01",
        "description": "A shared/identical pool repetition is counted as another allocation",
        "file": "validation/place_aggregation.py",
        "old": "            # Identical repeated representation is idempotent.\n            continue",
        "new": "            # MUTANT: treat identical repetition as another allocation.\n            aid = f\"{aid}__dup{idx}\"",
        "invariant": "INV-ADM-002 / INV-ADM-006 (shared pool counted once)",
        "tests": ["tests/test_place_aggregation.py::test_shared_pool_counted_once_and_semantics_explicit",
                  "tests/test_place_aggregation.py::test_external_review_defect_a_shared_pool_is_not_dedicated",
                  "tests/test_property_metamorphic.py::test_repeated_pool_link_does_not_increase_places"],
    },
    {
        "id": "M02",
        "description": "Pool capacity is returned as a dedicated allocation",
        "file": "validation/place_aggregation.py",
        "old": "    if query_kind in {\"dedicated_allocation\", \"sum_dedicated_allocations\"}:\n        if sem != \"dedicated_allocation\":\n            return False, \"semantics_mismatch\"",
        "new": "    if query_kind in {\"dedicated_allocation\", \"sum_dedicated_allocations\"}:\n        if sem not in {\"dedicated_allocation\", \"pool_capacity\"}:\n            return False, \"semantics_mismatch\"",
        "invariant": "INV-ADM-001 / INV-ADM-002 (capacity vs dedicated allocation)",
        "tests": ["tests/test_place_aggregation.py::test_external_review_defect_a_shared_pool_is_not_dedicated",
                  "tests/test_place_aggregation.py::test_reference_cases"],
    },
    {
        "id": "M03",
        "description": "Unknown quantity is converted to known zero",
        "file": "validation/place_aggregation.py",
        "old": "        if status in UNKNOWN_STATES:\n            return status, None",
        "new": "        if status in UNKNOWN_STATES:\n            return \"known\", 0",
        "invariant": "INV-ADM-007 / INV-UNC-001 (unknown is not zero)",
        "tests": ["tests/test_place_aggregation.py::test_unknown_is_not_zero",
                  "tests/test_place_aggregation.py::test_unknown_overlap",
                  "tests/test_place_aggregation.py::test_property_unknown_quantity_not_zero"],
    },
    {
        "id": "M04",
        "description": "Independent allocations with identical scope and no relation are merged as equal",
        "file": "validation/place_aggregation.py",
        "old": "    parent_of: dict[str, set[str]] = {i: set() for i in ids}\n    pair_rel: dict[tuple[str, str], str] = resolved",
        "new": "    for _x in ids:\n        for _y in ids:\n            if _x < _y and (_x, _y) not in resolved and allocations[_x].get(\"target_refs\") == allocations[_y].get(\"target_refs\"):\n                resolved[(_x, _y)] = \"equal\"\n    parent_of: dict[str, set[str]] = {i: set() for i in ids}\n    pair_rel: dict[tuple[str, str], str] = resolved",
        "invariant": "INV-ADM-002 (distinct assertions are not merged by scope)",
        "tests": ["tests/test_place_aggregation.py::test_external_review_defect_c1_same_scope_independent_allocations_not_merged",
                  "tests/test_place_aggregation.py::test_concrete_finite_set_counterexample_equal_100"],
    },
    {
        "id": "M05",
        "description": "Explicit partial overlap is ignored and treated as disjoint",
        "file": "validation/place_aggregation.py",
        "old": "        elif has_partial:\n            resolved[(i, j)] = \"partial_overlap\"",
        "new": "        elif has_partial:\n            resolved[(i, j)] = \"disjoint\"",
        "invariant": "INV-ADM-002 (explicit intersection cannot be ignored)",
        "tests": ["tests/test_place_aggregation.py::test_reference_cases",
                  "tests/test_place_aggregation.py::test_external_review_defect_c3_explicit_overlap_ignores_target_intersection"],
    },
    {
        "id": "M06",
        "description": "Subset relation is ignored and treated as independent",
        "file": "validation/place_aggregation.py",
        "old": "        elif kind == \"subset\":\n            direction = meta[\"relation_meta\"].get(f\"{i}|{j}|subset_direction\")\n            if direction == \"i_subset_j\":\n                parent_of[i].add(j)\n            elif direction == \"j_subset_i\":\n                parent_of[j].add(i)",
        "new": "        elif kind == \"subset\":\n            pass  # MUTANT: ignore subset edge",
        "invariant": "INV-ADM-002 (subset is not independent)",
        "tests": ["tests/test_place_aggregation.py::test_reference_cases",
                  "tests/test_place_aggregation.py::test_external_review_defect_c5_subset_direction_not_inferred_from_size"],
    },
    {
        "id": "M07",
        "description": "Equal-priority conflicting exceptions are applied instead of abstaining",
        "file": "validation/requirement_engine.py",
        "old": "        if top_conflict:\n            return {\"ok\": False, \"reasons\": [\"exception_priority_tie\"], \"effects\": [], \"dropped\": dropped,\n                    \"unknown\": [e[\"id\"] for e in top]}",
        "new": "        if top_conflict:\n            pass  # MUTANT: keep conflicting top effects",
        "invariant": "INV-ADM-004 (tie not resolved by order)",
        "tests": ["tests/test_requirements.py::test_conflicting_lower_minimum_same_node_same_priority_tie",
                  "tests/test_requirements.py::test_conflicting_same_priority_returns_indeterminate"],
    },
    {
        "id": "M08",
        "description": "Contradictory overlap evidence is resolved by picking a kind instead of conflict",
        "file": "validation/place_aggregation.py",
        "old": "        if conflict:\n            conflicts.add((i, j, \"contradictory_relation_evidence\"))\n            reasons.append(f\"contradictory_relation_evidence:{i}:{j}\")\n            resolved[(i, j)] = \"conflict\"\n            continue",
        "new": "        if conflict:\n            resolved[(i, j)] = \"disjoint\" if has_disjoint else (\"equal\" if effective_equal else \"partial_overlap\")\n            continue",
        "invariant": "INV-ADM-002 (contradictory relations are not order-resolved)",
        "tests": ["tests/test_place_aggregation.py::test_external_review_defect_c4_contradictory_relations_order_independent",
                  "tests/test_property_metamorphic.py::test_metamorphic_contradiction_never_resolved_by_order"],
    },
    {
        "id": "M09",
        "description": "Campaign context mismatch is ignored",
        "file": "validation/place_aggregation.py",
        "old": "            if str(av) != str(qv):\n                excluded.append({\"id\": aid, \"reason\": f\"context_mismatch:{dim}\"})",
        "new": "            if False and str(av) != str(qv):\n                excluded.append({\"id\": aid, \"reason\": f\"context_mismatch:{dim}\"})",
        "invariant": "INV-TMP-002 / INV-ADM-002 (campaign isolation)",
        "tests": ["tests/test_place_aggregation.py::test_external_review_defect_c8_campaign_isolation",
                  "tests/test_property_metamorphic.py::test_property_campaigns_never_mixed"],
    },
    {
        "id": "M10",
        "description": "Validity period end is ignored",
        "file": "validation/place_aggregation.py",
        "old": "        if st == \"inactive\":\n            excluded.append({\"id\": aid, \"reason\": \"outside_valid_period\"})\n            continue",
        "new": "        if False and st == \"inactive\":\n            excluded.append({\"id\": aid, \"reason\": \"outside_valid_period\"})\n            continue",
        "invariant": "INV-TMP-001 (validity period respected)",
        "tests": ["tests/test_place_aggregation.py::test_versioned_change_after_publication",
                  "tests/test_place_aggregation.py::test_reference_cases"],
    },
    {
        "id": "M11",
        "description": "Observation/creation time substitutes for knowledge receipt time",
        "file": "validation/temporal_identity.py",
        "old": "        if known_field not in r:\n            continue\n        rts = _ts(r.get(known_field))",
        "new": "        rts = _ts(r.get(known_field) or r.get(\"observed_at\") or r.get(\"created_at\"))",
        "invariant": "INV-TMP-002 / INV-TMP-003 (observation != knowledge time)",
        "tests": ["tests/test_temporal_identity.py::test_defect_d1_observation_is_not_knowledge_time",
                  "tests/test_property_metamorphic.py::test_known_time_never_falls_back_to_observed"],
    },
    {
        "id": "M12",
        "description": "Retroactive correction destroys earlier version history",
        "file": "validation/temporal_identity.py",
        "old": "    return [copy.deepcopy(r) for r in records] + [new]",
        "new": "    return [new]",
        "invariant": "INV-TMP-002 (history preserved)",
        "tests": ["tests/test_temporal_identity.py::test_defect_d2_combined_bitemporal_query",
                  "tests/test_temporal_identity.py::test_retroactive_correction_preserves_old_knowledge"],
    },
    {
        "id": "M13",
        "description": "Applicable exception is ignored",
        "file": "validation/requirement_engine.py",
        "old": "    applied_effects = ex_res[\"effects\"]",
        "new": "    applied_effects = []  # MUTANT: ignore applicable exception",
        "invariant": "INV-ADM-004 (applicable exception applied)",
        "tests": ["tests/test_requirements.py::test_independent_exceptions_same_priority_are_both_applied",
                  "tests/test_requirements.py::test_mixed_priority_exception_higher_wins"],
    },
    {
        "id": "M14",
        "description": "Expired exception is still applied",
        "file": "validation/requirement_engine.py",
        "old": "    if end is not None and d >= end:\n        return False",
        "new": "    if end is not None and d >= end:\n        return True",
        "invariant": "INV-ADM-004 (expired exception not applied)",
        "tests": ["tests/test_requirements.py::test_expired_and_future_exceptions_are_not_applied"],
    },
    {
        "id": "M15",
        "description": "Programs with equal name/code are auto-merged as confirmed identity",
        "file": "validation/temporal_identity.py",
        "old": "    if decision and evidence:",
        "new": "    if method:",
        "invariant": "INV-IDN-003 / INV-PRG-001 (name/code similarity only candidate)",
        "tests": ["tests/test_property_metamorphic.py::test_same_code_does_not_merge_programs",
                  "tests/test_temporal_identity.py::test_identity_candidate_not_auto_merged"],
    },
    {
        "id": "M16",
        "description": "A decision without evidence is treated as confirmed identity",
        "file": "validation/temporal_identity.py",
        "old": "    if decision and evidence:",
        "new": "    if decision:",
        "invariant": "INV-IDN-002 / INV-IDN-003 (missing evidence is not confirmation)",
        "tests": ["tests/test_temporal_identity.py::test_candidate_requires_both_decision_and_evidence"],
    },
    {
        "id": "M17",
        "description": "Missing query_kind is silently defaulted to aggregate_capacity",
        "file": "validation/place_aggregation.py",
        "old": "    if \"query_kind\" not in query or query.get(\"query_kind\") in (None, \"\"):\n        raise AllocationInputError(\"query_kind is required (no implicit default)\")\n    qkind = query.get(\"query_kind\")",
        "new": "    qkind = query.get(\"query_kind\") or \"aggregate_capacity\"",
        "invariant": "INV-ADM-002 (query_kind mandatory; no implicit default)",
        "tests": ["tests/test_edge_cases_02_1.py::test_missing_query_kind_is_rejected_without_default",
                  "tests/test_edge_cases_02_1.py::test_query_kind_empty_or_unknown_rejected",
                  "tests/test_place_aggregation.py::test_reference_cases"],
    },
    {
        "id": "M18",
        "description": "Incomplete coverage of requested targets is ignored for exactness",
        "file": "validation/place_aggregation.py",
        "old": "    covered_targets, missing_targets = _target_coverage(candidates, qkind, q_targets)",
        "new": "    covered_targets, missing_targets = sorted(q_targets), []  # MUTANT: ignore missing targets",
        "invariant": "INV-ADM-002 (union completeness != requested target coverage completeness)",
        "tests": ["tests/test_edge_cases_02_1.py::test_incomplete_requested_target_coverage_is_not_exact",
                  "tests/test_edge_cases_02_1.py::test_incomplete_coverage_for_aggregate_and_pool_queries",
                  "tests/test_place_aggregation.py::test_reference_cases"],
    },
    {
        "id": "M19",
        "description": "Missing, unknown or invalid query context is ignored instead of invalid_context",
        "file": "validation/place_aggregation.py",
        "old": "    if invalid_reasons:\n        return _invalid_context_result(qkind, q_ctx, invalid_reasons, q_targets)\n    as_of = q_ctx.get(\"as_of\")\n    try:\n        as_of_date = _parse_date(as_of)\n    except (TypeError, ValueError):\n        as_of_date = None\n    if as_of_date is None:\n        return _invalid_context_result(qkind, q_ctx, [\"invalid_query_context:as_of\"], q_targets)",
        "new": "    if invalid_reasons:\n        pass  # MUTANT: ignore missing/unknown query context\n    as_of = q_ctx.get(\"as_of\") or \"2026-06-01\"\n    try:\n        as_of_date = _parse_date(as_of)\n    except (TypeError, ValueError):\n        as_of_date = _parse_date(\"2026-06-01\")",
        "invariant": "INV-ADM-002 (campaign_ref and as_of mandatory known context; invalid_context)",
        "tests": ["tests/test_edge_cases_02_1.py::test_missing_campaign_ref_is_invalid_context_not_exact",
                  "tests/test_edge_cases_02_1.py::test_missing_as_of_is_invalid_context_not_exact",
                  "tests/test_edge_cases_02_1.py::test_unknown_query_context_value_is_invalid_context",
                  "tests/test_edge_cases_02_1.py::test_invalid_as_of_is_invalid_context_not_exact",
                  "tests/test_place_aggregation.py::test_reference_cases"],
    },
    {
        "id": "M20",
        "description": "Unknown/missing allocation campaign is excluded or counted instead of uncertain",
        "file": "validation/place_aggregation.py",
        "old": "            if _context_unknown(a, dim) or av in (None, \"\"):\n                ctx_unknown = f\"context_unknown:{dim}\"\n                break",
        "new": "            if False and (_context_unknown(a, dim) or av in (None, \"\")):\n                ctx_unknown = f\"context_unknown:{dim}\"\n                break",
        "invariant": "INV-ADM-002 / INV-TMP-002 (unknown allocation context -> uncertain_scope, not exact)",
        "tests": ["tests/test_edge_cases_02_1.py::test_unknown_allocation_campaign_is_not_exact_even_with_query_campaign",
                  "tests/test_edge_cases_02_1.py::test_unknown_and_missing_allocation_campaign_block_exact",
                  "tests/test_place_aggregation.py::test_reference_cases"],
    },
]


def _copy_stage(dst: Path) -> None:
    shutil.copytree(
        STAGE,
        dst,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "raw-results", "*.pyc"),
    )


def run_mutant(m: dict) -> dict:
    tmp_root = Path(tempfile.mkdtemp(prefix=f"andromeda-mut-{m['id']}-", dir=os.environ.get("TEMP") or None))
    stage_copy = tmp_root / "stage-02"
    try:
        _copy_stage(stage_copy)
        path = stage_copy / m["file"]
        text = path.read_text(encoding="utf-8")
        count = text.count(m["old"])
        if count != 1:
            return {
                **{k: m[k] for k in ("id", "description", "invariant", "file", "tests")},
                "replacement_occurrences": count,
                "killed": False,
                "outcome": "INVALID_MUTANT_REPLACEMENT",
                "test_returncode": None,
                "output_tail": "",
            }
        path.write_text(text.replace(m["old"], m["new"]), encoding="utf-8", newline="\n")
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:asyncio", *m["tests"]]
        env = dict(os.environ)
        env.pop("ANDROMEDA_PRODUCT_ROOT", None)
        env.pop("ANDROMEDA_UNIVERSITY_DOCS", None)
        proc = subprocess.run(cmd, cwd=str(stage_copy), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=env)
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        # Never publish machine-local absolute paths in raw artifacts.
        out = re.sub(r"[A-Za-z]:\\[^\s\"']*", "<local-path-removed>", out)
        # Collection/import crash is not evidence of a semantic kill.
        semantic_failure = proc.returncode != 0 and ("failed" in out or "FAILED" in out) and "ERROR collecting" not in out
        return {
            **{k: m[k] for k in ("id", "description", "invariant", "file", "tests")},
            "replacement_occurrences": count,
            "killed": bool(semantic_failure),
            "outcome": "KILLED" if semantic_failure else "SURVIVED",
            "test_returncode": proc.returncode,
            "output_tail": "\n".join(line.rstrip() for line in out.strip().splitlines()[-8:]),
        }
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


def main() -> int:
    out_dir = STAGE / "raw-results" / "mutation-testing"
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for m in MUTANTS:
        r = run_mutant(m)
        results.append(r)
        print(f"{r['id']}: {r['outcome']} - {m['description']}")
        log = out_dir / f"{r['id']}.txt"
        log.write_text(
            f"{r['id']} {r['outcome']}\nDescription: {r['description']}\nInvariant: {r['invariant']}\n"
            f"File: {r['file']}\nTests: {', '.join(r['tests'])}\nKilled: {r['killed']}\n\n{r['output_tail']}\n",
            encoding="utf-8",
            newline="\n",
        )
    killed = sum(1 for r in results if r["killed"])
    summary = {
        "total_mutants": len(results),
        "killed": killed,
        "survived": len(results) - killed,
        "all_killed": killed == len(results),
        "note": "Mutations applied only to isolated temp copies of stage-02; working tree unchanged. Each mutant was run with targeted behavioral tests.",
        "mutants": results,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0 if summary["all_killed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
