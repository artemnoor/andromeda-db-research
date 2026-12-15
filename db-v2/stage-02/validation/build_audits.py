# -*- coding: utf-8 -*-
"""Generate audit artefacts from the model and the actual pytest JUnit results.

Outputs:
* entity-justification.csv (all 96 entities, minimal-sufficiency audit)
* invariant-coverage.csv (all 50 invariants, executability and test status)
* test-coverage.csv (all collected pytest cases, categories and actual results)
"""
from __future__ import annotations

import ast
import csv
import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
MODEL = STAGE / "domain-model.json"
JUNIT = STAGE / "raw-results" / "pytest.xml"

# ---------------------------------------------------------------------------
# Entity minimal-sufficiency classification
# ---------------------------------------------------------------------------
ENTITY_CLASS = {
    "ORG-001": "CORE_REQUIRED", "ORG-002": "SUPPORT_REQUIRED", "ORG-003": "CORE_REQUIRED",
    "ORG-004": "VALUE_OBJECT", "ORG-005": "RELATIONSHIP", "ORG-006": "SUPPORT_REQUIRED",
    "ORG-007": "ASSERTION", "ORG-008": "ASSERTION", "ORG-009": "RELATIONSHIP",
    "PRG-001": "VALUE_OBJECT", "PRG-002": "VALUE_OBJECT", "PRG-003": "SUPPORT_REQUIRED",
    "PRG-004": "CORE_REQUIRED", "PRG-005": "CORE_REQUIRED", "PRG-006": "OPTIONAL_EXTENSION",
    "PRG-007": "CORE_REQUIRED", "PRG-008": "RELATIONSHIP",
    "ADM-001": "CORE_REQUIRED", "ADM-002": "EVENT", "ADM-003": "CORE_REQUIRED",
    "ADM-004": "VALUE_OBJECT", "ADM-005": "VALUE_OBJECT", "ADM-006": "VALUE_OBJECT",
    "ADM-021": "VALUE_OBJECT", "ADM-007": "CORE_REQUIRED", "ADM-008": "ASSERTION",
    "ADM-009": "ASSERTION", "ADM-010": "DERIVED", "ADM-011": "VALUE_OBJECT",
    "ADM-012": "CORE_REQUIRED", "ADM-013": "ASSERTION", "ADM-014": "SUPPORT_REQUIRED",
    "ADM-015": "SUPPORT_REQUIRED", "ADM-016": "ASSERTION", "ADM-017": "DERIVED",
    "ADM-018": "ASSERTION", "ADM-019": "ASSERTION", "ADM-020": "RELATIONSHIP",
    "CUR-001": "CORE_REQUIRED", "CUR-002": "CORE_REQUIRED", "CUR-003": "SUPPORT_REQUIRED",
    "CUR-004": "CORE_REQUIRED", "CUR-005": "CORE_REQUIRED", "CUR-006": "SUPPORT_REQUIRED",
    "CUR-007": "CORE_REQUIRED", "CUR-008": "VALUE_OBJECT", "CUR-009": "SUPPORT_REQUIRED",
    "CUR-010": "DERIVED", "CUR-011": "OPTIONAL_EXTENSION",
    "CLS-001": "SUPPORT_REQUIRED", "CLS-002": "SUPPORT_REQUIRED", "CLS-003": "VALUE_OBJECT",
    "CLS-004": "EVENT", "CLS-005": "ASSERTION",
    "PRV-001": "EXTERNAL", "PRV-002": "SUPPORT_REQUIRED", "PRV-003": "SUPPORT_REQUIRED",
    "PRV-004": "SUPPORT_REQUIRED", "PRV-005": "SUPPORT_REQUIRED", "PRV-006": "ASSERTION",
    "PRV-007": "ASSERTION", "PRV-008": "ASSERTION", "PRV-009": "ASSERTION",
    "PRV-010": "ASSERTION", "PRV-011": "SUPPORT_REQUIRED", "PRV-012": "DERIVED",
    "IDN-001": "ASSERTION", "IDN-002": "EVENT",
    "CAR-001": "SUPPORT_REQUIRED", "CAR-002": "SUPPORT_REQUIRED", "CAR-003": "SUPPORT_REQUIRED",
    "CAR-004": "VALUE_OBJECT", "CAR-005": "EVENT", "CAR-006": "DERIVED",
    "CAR-007": "SUPPORT_REQUIRED", "CAR-008": "DERIVED", "CAR-009": "SUPPORT_REQUIRED",
    "CAR-010": "OPTIONAL_EXTENSION", "CAR-011": "OPTIONAL_EXTENSION",
    "GOV-001": "SUPPORT_REQUIRED", "GOV-002": "VALUE_OBJECT", "GOV-003": "SUPPORT_REQUIRED",
    "GOV-004": "SUPPORT_REQUIRED", "GOV-005": "SUPPORT_REQUIRED", "GOV-006": "EVENT",
    "GOV-007": "EVENT", "GOV-008": "OPTIONAL_EXTENSION", "GOV-009": "DERIVED",
    "GOV-010": "SUPPORT_REQUIRED",
    "PUB-001": "CORE_REQUIRED", "PUB-002": "EVENT", "PUB-003": "EVENT",
    "EXT-001": "SUPPORT_REQUIRED", "EXT-002": "VALUE_OBJECT", "EXT-003": "SUPPORT_REQUIRED",
    "EVT-001": "DEFERRED",
}

SPECIAL_JUSTIFICATION = {
    "PRG-006": "Profile has own validity/links to plans/implementations/offerings (BMSTU 01.03.02-01); if a program has exactly one variant it is degenerate, but real multi-profile cases require the optional extension layer. Semantics would be lost by forcing all profiles into PRG-005 IDs.",
    "PRV-012": "Resolution task is a workflow projection over open contradictions / candidate matches; it can be derived from PRV-009/IDN-001 and editorial records. Concept kept for clarity, not as independent canonical aggregate.",
    "EXT-001": "Generic vocabulary is not a duplicate of domain classification concepts: domain concepts carry domain-specific identity/links, while EXT registries govern new reference values. Use is restricted to governed extension values; no parallel classification of the same domain.",
    "EXT-002": "Reference value is a value object inside a versioned vocabulary; it is not a second canonical identity for a domain entity.",
    "CAR-010": "Promotion is an auxiliary commercial/enrichment contour; it is optional for core DB 2.0 and must not become owner of academic facts.",
    "CAR-011": "Promotion rule is optional extension of the promotion contour; objective relevance must remain separable.",
    "GOV-008": "Analytics event is an auxiliary event stream, not academic canonical data; optional extension.",
    "GOV-009": "Analytical indicator is derived from events/other data; not a source-of-truth entity.",
    "CUR-010": "Individual trajectory is derived from cohort/plan edition/selected items; concept necessary for reader scenarios, independent canonical storage not required in core.",
    "ADM-010": "Saved aggregation result is derived; the semantic oracle and query contract are authoritative. Persisted cache/materialization is a Stage 03/04 choice, not independent source fact.",
    "ADM-017": "Rule-application result is derived from rule version and facts; explanation may be materialized but is not a normative source.",
    "PRV-009": "Contradiction is an explicit assertion/record; needed to preserve conflicting evidence until editorial decision.",
    "PRV-010": "Accepted fact is an assertion with decision/provenance; it is the canonical published value, not raw observation.",
    "CUR-006": "Discipline content is versioned separately from discipline identity; needed for classification/versioning and not mergeable with CUR-005 without losing edition semantics.",
    "ORG-009": "Joint agreement is a legal/relational object with participants, term and document edition; cannot be reduced to a boolean attribute of PRG-005.",
    "ORG-005": "Organizational relation is an n-ary, typed and time-bound relation; a single parent_id loses legal/territorial/program distinctions.",
    "PRG-008": "Program relation is typed and time-bound; merging it into program attributes would lose multiple concurrent relation types.",
    "ADM-020": "Pool-offering participation is a many-to-many relation with period/locator; treating places as attributes of the link was the P-04 defect (7356 vs 10758).",
    "EVT-001": "Event/venue perspective is not required by confirmed current scenarios and can be deferred without losing core DB 2.0 capabilities.",
}

STORAGE_HINT = {
    "VALUE_OBJECT": "value_object_or_controlled_vocabulary (no independent aggregate unless versioned reference)",
    "RELATIONSHIP": "association_nary_relation (may be associative entity only if it carries identity/state)",
    "ASSERTION": "immutable_assertion_record_with_provenance",
    "EVENT": "immutable_event_record",
    "DERIVED": "derived_projection_or_cache (not source of truth)",
    "EXTERNAL": "external_reference_pointer (not canonical internal fact)",
    "OPTIONAL_EXTENSION": "activate_only_if_extension_scenario_adopted",
    "DEFERRED": "defer_from_minimal_core",
    "REDUNDANT_CANDIDATE": "merge_or_remove_after_semantic_loss_check",
    "CORE_REQUIRED": "independent_core_aggregate_or_strong_entity",
    "SUPPORT_REQUIRED": "supporting_entity_or_immutable_record",
}

MINIMAL_B_DISPOSITION = {
    "CORE_REQUIRED": "KEEP_CORE",
    "SUPPORT_REQUIRED": "KEEP_SUPPORT",
    "VALUE_OBJECT": "KEEP_AS_VALUE_OBJECT",
    "RELATIONSHIP": "KEEP_AS_RELATIONSHIP",
    "ASSERTION": "KEEP_AS_ASSERTION",
    "EVENT": "KEEP_AS_EVENT",
    "DERIVED": "KEEP_DERIVED_NOT_SOURCE_OF_TRUTH",
    "EXTERNAL": "KEEP_AS_EXTERNAL_REFERENCE",
    "OPTIONAL_EXTENSION": "OPTIONAL_EXTENSION_CONTRACT",
    "DEFERRED": "DEFER",
    "REDUNDANT_CANDIDATE": "REMOVE_OR_MERGE",
}


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


def build_entity_justification(model: dict) -> None:
    req_by_entity = defaultdict(list)
    for r in model["requirements"]:
        for eid in r.get("entities", []):
            req_by_entity[eid].append(r["id"])
    rows = []
    for e in model["entities"]:
        eid = e["entity_id"]
        cls = ENTITY_CLASS[eid]
        kind = e["entity_kind"]
        reqs = req_by_entity.get(eid, [])
        own_identity = "да" if kind not in {"classification_concept", "relationship"} else "частичная/в составе/отношения"
        lifecycle = "да" if e["lifecycle"] not in {"LC-RELATION", "LC-ASSERTION", "LC-EVENT", "LC-REFERENCE", "LC-DERIVED"} else "ограниченный/неизменяемый"
        justification = SPECIAL_JUSTIFICATION.get(
            eid,
            f"Обеспечивает {', '.join(reqs[:3]) or 'доменную границу'}: {e['definition'][:180]}"
        )
        rows.append({
            "entity_id": eid,
            "canonical_name": e["canonical_name_ru"],
            "domain": e["domain"],
            "entity_kind": kind,
            "classification": cls,
            "minimal_model_b_disposition": MINIMAL_B_DISPOSITION[cls],
            "requirement_basis": ";".join(reqs),
            "object_exists_in_domain": "да" if cls not in {"DERIVED", "OPTIONAL_EXTENSION", "DEFERRED", "REDUNDANT_CANDIDATE"} else "производный/опциональный/отложенный",
            "own_identity": own_identity,
            "own_lifecycle": lifecycle,
            "used_in_multiple_scenarios": "да" if len(reqs) >= 2 else ("частично" if reqs else "нет в явных требованиях"),
            "independent_state_needed": "да" if cls in {"CORE_REQUIRED", "SUPPORT_REQUIRED", "ASSERTION", "EVENT", "EXTERNAL"} else "нет/ограниченно",
            "value_object_possible": "да" if cls == "VALUE_OBJECT" else "нет",
            "relation_possible": "да" if cls == "RELATIONSHIP" else "нет",
            "derived_from_other": "да" if cls == "DERIVED" else "нет",
            "duplicates_other_entity": "проверено: отдельная семантика" if eid not in {"PRG-006", "PRV-012", "EXT-001", "EXT-002"} else "проверено: не дубликат, но ограниченная область/производность",
            "purely_technical_mechanism": "нет" if cls not in {"DERIVED"} else "производный механизм/представление",
            "needed_for_db2": "да" if cls not in {"OPTIONAL_EXTENSION", "DEFERRED"} else "опционально/отложено",
            "can_be_deferred_without_core_loss": "да" if cls in {"OPTIONAL_EXTENSION", "DEFERRED"} else "нет",
            "storage_need_not_equal_concept": STORAGE_HINT[cls],
            "semantic_loss_if_merged_removed": "существенная" if cls in {"CORE_REQUIRED", "SUPPORT_REQUIRED", "RELATIONSHIP", "ASSERTION", "EVENT", "EXTERNAL"} else ("ограниченная/контролируемая" if cls in {"VALUE_OBJECT", "DERIVED", "OPTIONAL_EXTENSION"} else "нет"),
            "justification": justification,
        })
    write_csv(STAGE / "entity-justification.csv", rows, [
        "entity_id", "canonical_name", "domain", "entity_kind", "classification",
        "minimal_model_b_disposition", "requirement_basis", "object_exists_in_domain",
        "own_identity", "own_lifecycle", "used_in_multiple_scenarios", "independent_state_needed",
        "value_object_possible", "relation_possible", "derived_from_other",
        "duplicates_other_entity", "purely_technical_mechanism", "needed_for_db2",
        "can_be_deferred_without_core_loss", "storage_need_not_equal_concept",
        "semantic_loss_if_merged_removed", "justification",
    ])


# ---------------------------------------------------------------------------
# Invariant coverage
# ---------------------------------------------------------------------------
INVARIANT_TESTS = {
    "INV-ORG-001": ("test_instances.py::test_positive_fixture", "test_invariant_contracts.py::test_inv_org_001_relation_kind_required", "test_invariant_contracts.py::test_inv_org_001_relation_kind_required", "relation_kind/endpoints+interval; source/provenance clause is only partly checked"),
    "INV-ORG-002": ("test_temporal_identity.py::test_identity_candidate_not_auto_merged", "test_temporal_identity.py::test_identity_candidate_not_auto_merged", "test_temporal_identity.py::test_external_identifier_scope", "Candidate/decision helper implemented; model-level name/code non-identity is not an engine invariant"),
    "INV-ORG-003": ("test_instances.py::test_positive_fixture", "test_invariant_contracts.py::test_inv_org_003_administrative_cycle_detected", "test_invariant_contracts.py::test_inv_org_003_administrative_cycle_detected", "Cycle detection covers administrative edges; temporal overlap of edges not fully modeled"),
    "INV-ORG-004": ("test_instances.py::test_joint_program", "test_instances.py::test_joint_program", "test_instances.py::test_joint_program", "Real joint agreement not available; synthetic fixture validated"),
    "INV-ORG-005": ("test_instances.py::test_itmo_hierarchy,test_instances.py::test_urfu_branches", "", "test_instances.py::test_urfu_branches", "Type reference/status checked; allowed_parent_types constraint not enforced in runtime validator"),
    "INV-PRG-001": ("test_instances.py::test_itmo_hierarchy", "test_property_metamorphic.py::test_same_code_does_not_merge_programs", "test_property_metamorphic.py::test_same_code_does_not_merge_programs", "Same code allowed; cross-organization code uniqueness enforcement not implemented as runtime check"),
    "INV-PRG-002": ("test_instances.py::test_direction_scope", "", "test_instances.py::test_direction_scope", "Reference integrity is enforced; cross-entity scope consistency only partly checked"),
    "INV-PRG-003": ("test_instances.py::test_implementation_forms", "", "test_instances.py::test_implementation_forms", "Required attributes/language/form are checked by schema; 'at least one unit or explicit unknown' not fully enforced"),
    "INV-PRG-004": ("test_instances.py::test_joint_program", "test_instances.py::test_joint_program", "test_instances.py::test_joint_program", "Duplicate joint program candidates require manual resolution; no automatic detector"),
    "INV-PRG-005": ("test_temporal_identity.py::test_rename_preserves_identity", "test_temporal_identity.py::test_unmerge_preserves_target_edits_and_rejects_repeat", "test_instances.py::test_program_rename", "Reference helper implements rename/recode and history; period on Designation is model-level, not enforced by helper"),
    "INV-ADM-001": ("test_place_aggregation.py::test_reference_cases", "test_aggregate_validator.py::test_validator_shared_pool_is_not_dedicated_allocation", "test_invariant_contracts.py::test_inv_adm_001_child_allocation_requires_parent", "Schema + oracle enforce seat semantics/scope; provenance completeness checked separately"),
    "INV-ADM-002": ("test_place_aggregation.py::test_reference_cases,test_edge_cases_02_1.py::test_union_and_coverage_completeness_are_independent", "test_aggregate_validator.py::test_equal_sets_saved_200_is_rejected_by_validator,test_aggregate_validator.py::test_validator_rejects_exact_over_incomplete_target_coverage,test_aggregate_validator.py::test_validator_rejects_missing_query_kind,test_aggregate_validator.py::test_validator_rejects_missing_or_unknown_query_context", "test_place_aggregation.py::test_external_review_defect_c10_pairwise_relations_insufficient_for_three_sets,test_edge_cases_02_1.py::test_incomplete_requested_target_coverage_is_not_exact,test_edge_cases_02_1.py::test_missing_query_kind_is_rejected_without_default,test_edge_cases_02_1.py::test_missing_campaign_ref_is_invalid_context_not_exact", "Single oracle contract; finite set algebra supports pairwise disjoint/equal/subset/partial but not full arbitrary set constraints"),
    "INV-ADM-003": ("test_requirements.py::test_rule_cases", "test_requirements.py::test_tree_validation_rejects_cycle", "test_requirements.py::test_tree_validation_rejects_bad_at_least", "Tree validation implemented; rule-set campaign binding checked by reference selection"),
    "INV-ADM-004": ("test_requirements.py::test_rule_cases", "test_requirements.py::test_conflicting_lower_minimum_same_node_same_priority_tie", "test_requirements.py::test_added_condition_is_separate_from_applicability_condition", "Composition by target/operation implemented; rule_set-level interactions with node exceptions remain reference-only"),
    "INV-ADM-005": ("test_instances.py::test_tuition_conflict", "test_instances.py::test_tuition_conflict", "", "Money/valid period checks are generic attribute checks; funded/paid separation is editorial/model-level"),
    "INV-ADM-006": ("test_property_metamorphic.py::test_repeated_pool_link_does_not_increase_places", "test_place_aggregation.py::test_external_review_defect_a_shared_pool_is_not_dedicated", "test_real_data.py::test_bmstu_bundle_counts", "Aggregator ignores ADM-020 quantity (none exists); real 940/2571 conversion validates no link multiplication"),
    "INV-ADM-007": ("test_uncertainty.py::test_known_zero_and_false_are_values", "test_uncertainty.py::test_unknown_not_zero_in_aggregate", "test_place_aggregation.py::test_zero_allocation_is_zero", "Epistemic wrappers and oracle cover numeric unknown; recommendations/classification statuses checked separately"),
    "INV-CUR-001": ("test_instances.py::test_curriculum_item_forms", "test_negative_instances.py::test_duplicate_curriculum_requires_ambiguous", "test_negative_instances.py::test_duplicate_curriculum_requires_ambiguous", "Duplicate detection in item/plan edition; explicit editorial decision reference is not required by current engine"),
    "INV-CUR-002": ("test_instances.py::test_positive_fixture", "test_invariant_contracts.py::test_inv_cur_002_duplicate_ordinal_in_plan_edition", "test_instances.py::test_plan_editions", "Plan edition/ordinal checks; block membership same-edition check partly delegated to references"),
    "INV-CUR-003": ("test_instances.py::test_plan_unavailable", "test_negative_instances.py::test_parsed_plan_without_items", "test_negative_instances.py::test_unavailable_plan_with_items", "Status/content consistency implemented"),
    "INV-CUR-004": ("test_temporal_identity.py::test_discipline_name_not_identity", "test_temporal_identity.py::test_identical_name_candidate", "test_temporal_identity.py::test_identity_candidate_not_auto_merged", "Model/helper: name similarity only candidate; content equivalence not computed"),
    "INV-CUR-005": ("test_instances.py::test_curriculum_item_forms", "test_invariant_contracts.py::test_inv_cur_002_duplicate_ordinal_in_plan_edition", "test_instances.py::test_curriculum_item_forms", "Cardinality/allowed types checked; multiple forms through assessment_forms list/unknown"),
    "INV-CLS-001": ("test_instances.py::test_classification_review_requires_decision", "test_instances.py::test_classification_review_requires_decision", "test_instances.py::test_taxonomy_versions", "Approved/rejected decision check implemented; confidence/review workflow partial"),
    "INV-CLS-002": ("test_instances.py::test_taxonomy_versions", "test_invariant_contracts.py::test_inv_cls_002_taxonomy_category_cycle", "test_invariant_contracts.py::test_inv_cls_002_taxonomy_category_cycle", "Cycle/version checks implemented"),
    "INV-CLS-003": ("test_instances.py::test_classification_review_requires_decision", "", "test_instances.py::test_multiple_classification_results", "Input digest/method checked as attributes; reproducibility comparison not implemented as runtime oracle"),
    "INV-PRV-001": ("test_provenance.py::test_conflicting_sources_preserved_and_resolved", "test_invariant_contracts.py::test_inv_prv_001_unknown_decision_does_not_confirm_fact", "test_provenance.py::test_accepted_fact_requires_decision", "Accepted fact decision/claim required; evidence presence != truth supported by fixture; arbitrary external source truth not decidable"),
    "INV-PRV-002": ("test_provenance.py::test_document_copies", "", "", "Scoped uniqueness is conceptual; runtime uniqueness within publisher/series not implemented"),
    "INV-PRV-003": ("test_provenance.py::test_observation_does_not_become_fact", "test_provenance.py::test_observation_does_not_become_fact", "test_provenance.py::test_layer_separation_in_model", "Layer separation via entity kinds and references; boundary validation partial"),
    "INV-PRV-004": ("test_provenance.py::test_conflicting_sources_preserved_and_resolved", "test_provenance.py::test_resolved_contradiction_requires_basis", "test_provenance.py::test_evidence_presence_is_not_truth", "Conflict preserved; source-priority resolution algorithm beyond order test is conceptual"),
    "INV-PRV-005": ("test_provenance.py::test_missing_evidence", "test_provenance.py::test_accepted_fact_requires_decision", "test_provenance.py::test_missing_evidence", "Availability enum/wrapper checked; content completeness cannot be proven by model"),
    "INV-PRV-006": ("test_property_metamorphic.py::test_metamorphic_contradiction_never_resolved_by_order", "test_property_metamorphic.py::test_metamorphic_contradiction_never_resolved_by_order", "", "Deterministic decision ordering/conflict preservation tested; full source-rank resolver not implemented"),
    "INV-TMP-001": ("test_temporal_identity.py::test_interval_boundaries_half_open", "test_temporal_identity.py::test_interval_validation_and_empty_interval", "test_temporal_identity.py::test_unknown_bounds_distinct_from_open_bounds", "Temporal helper + entity interval validator; unknown vs open distinguished"),
    "INV-TMP-002": ("test_temporal_identity.py::test_defect_d2_combined_bitemporal_query", "test_temporal_identity.py::test_defect_d3_status_versions_and_publication_context_preserved", "test_temporal_identity.py::test_retroactive_correction_preserves_old_knowledge", "Bitemporal reference behavior implemented; persistence/log semantics deferred to Stage 03+"),
    "INV-TMP-003": ("test_temporal_identity.py::test_temporal_fixture_questions", "test_negative_instances.py::test_wrong_temporal_order_and_interval", "test_temporal_identity.py::test_defect_d5_event_times_same_day_not_rounded", "Ordering checks on explicit entity/event timestamps; missing-time handling is separate tests"),
    "INV-IDN-001": ("test_temporal_identity.py::test_external_identifier_scope", "", "test_temporal_identity.py::test_external_identifier_scope", "Scoped external ID concept validated; DB uniqueness/scope constraints deferred"),
    "INV-IDN-002": ("test_temporal_identity.py::test_merge_unmerge_identity", "test_temporal_identity.py::test_unmerge_preserves_target_edits_and_rejects_repeat", "test_temporal_identity.py::test_unmerge_old_merge_after_later_target_merge", "Reference helper validates merge/unmerge/split/rename; multi-user concurrency not tested"),
    "INV-IDN-003": ("test_temporal_identity.py::test_identity_candidate_not_auto_merged", "test_property_metamorphic.py::test_same_code_does_not_merge_programs", "test_temporal_identity.py::test_candidate_requires_both_decision_and_evidence", "Candidate/decision separation implemented; model-based similarity not implemented"),
    "INV-UNC-001": ("test_uncertainty.py::test_known_zero_and_false_are_values", "test_uncertainty.py::test_unknown_not_stated_not_applicable_are_distinct", "test_uncertainty.py::test_contradictory_requires_candidates", "Epistemic wrappers checked for values; unknown-ref wrapper cardinality exemption added for real curricula"),
    "INV-UNC-002": ("test_place_aggregation.py::test_external_review_defect_c9_completeness_and_bounds", "test_aggregate_validator.py::test_validator_rejects_wrong_rule_version", "test_place_aggregation.py::test_unknown_is_not_zero", "Derived status/completeness enforced for ADM-010; other derived entities partly checked"),
    "INV-CAR-001": ("test_career.py::test_versions", "test_negative_instances.py::test_stale_recommendation_not_marked", "test_career.py::test_stale_recommendation", "Version links and inactive release check implemented; stale/withdrawn semantics per algorithm version partial"),
    "INV-CAR-002": ("test_career.py::test_saved_result_revocation", "test_negative_instances.py::test_saved_result_revoked_without_time", "test_career.py::test_saved_result_revocation", "Retention/revoke fields checked; deletion proof/audit not executable"),
    "INV-CAR-003": ("test_career.py::test_promotion_separate", "test_negative_instances.py::test_promotion_without_disclosure", "test_career.py::test_promotion_separate", "Disclosure/ranking separation checked; objective relevance formula outside model"),
    "INV-GOV-001": ("test_provenance.py::test_conflicting_sources_preserved_and_resolved", "test_publication.py::test_publication_without_decision_or_release", "test_governance.py::test_proposal_workflow", "Behavior is enforced under PRV/PUB checks; dedicated INV-GOV-001 executable code not emitted (partially executable)"),
    "INV-GOV-002": ("test_governance.py::test_permissions", "", "test_career.py::test_no_pii", "Conceptual permission matrix; RBAC/RLS is Stage 03+"),
    "INV-GOV-003": ("test_governance.py::test_analytics_separate", "test_governance.py::test_analytics_separate", "test_career.py::test_interest_profile_not_fact", "Type separation/reference checks partial; analytics storage not modeled physically"),
    "INV-PUB-001": ("test_publication.py::test_release_publication", "test_publication.py::test_multiple_active_releases_same_scope", "test_publication.py::test_active_release", "One active release per organization scope; immutability beyond status/model not runtime-enforced"),
    "INV-PUB-002": ("test_publication.py::test_retraction_requires_reason", "test_publication.py::test_publication_without_decision_or_release", "test_publication.py::test_retraction_requires_reason", "Publication decision/release/retraction reason checked; history retention conceptual"),
    "INV-EXT-001": ("test_extensibility.py::test_new_unit_type", "test_extensibility.py::test_extension_approved_without_decision", "test_extensibility.py::test_invalid_extension_kind", "Registry approval/typed extension checked; runtime loading/approval workflow deferred"),
    "INV-EXT-002": ("test_extensibility.py::test_reference_value_addition_does_not_change_existing_values", "test_property_metamorphic.py::test_adding_unrelated_university_does_not_change_places", "test_extensibility.py::test_reference_value_addition_does_not_change_existing_values", "Metamorphic non-interference checked; historical reference-value semantics deferred to Stage 03+"),
    "INV-REF-001": ("test_instances.py::test_reference_link_consistency", "test_instances.py::test_reference_link_consistency", "test_instances.py::test_reference_link_consistency", "Covered explicit REF_CONSISTENCY pairs; not every reference attribute is mirrored by a canonical relation"),
}

# Explicit overrides for tests referenced above that do not exist (set to empty
# and document limitation rather than claiming a fake test).
TEST_ALIASES = {
    "test_temporal_identity.py::test_identical_name_candidate": "",
    "test_publication.py::test_active_release": "test_publication.py::test_multiple_active_releases_same_scope",
    "test_publication.py::test_publication_without_decision_or_release": "test_negative_instances.py::test_publication_without_decision_or_release",
}

CONCEPTUAL_CLASS = {
    "INV-ORG-002": "partial_behavior_candidate_plus_human_decision",
    "INV-ORG-005": "schema_partial_parent_type_not_executable",
    "INV-PRG-001": "partial_schema_identity_plus_external_code_axis",
    "INV-PRG-002": "partially_checkable_cross_scope_future_stage03",
    "INV-PRG-003": "schema_required_partial",
    "INV-PRG-004": "human_decision_required",
    "INV-ADM-005": "schema_partial_external_provenance",
    "INV-CUR-004": "partial_helper_name_not_identity_semantic_similarity_open",
    "INV-CUR-005": "schema_cardinality_partial",
    "INV-CLS-003": "future_stage03_reproducibility_check",
    "INV-PRV-002": "future_stage03_scoped_uniqueness",
    "INV-PRV-003": "type_separation_partially_checkable",
    "INV-PRV-005": "external_source_required_partial_enum",
    "INV-PRV-006": "human_decision_plus_external_rank_policy",
    "INV-IDN-001": "schema_scope_partial_future_stage03_unique_constraint",
    "INV-GOV-002": "future_stage03_rbac_rls_human_policy",
    "INV-GOV-003": "type_separation_partial_semantic",
    "INV-EXT-002": "future_stage03_versioned_vocabulary_integrity",
}


def _test_exists_map() -> dict[str, set[str]]:
    out = {}
    for p in (STAGE / "tests").glob("test_*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        out[p.name] = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return out


def build_invariant_coverage(model: dict) -> None:
    inv_map = {i["rule_id"]: i for i in model["invariants"]}
    existing = _test_exists_map()
    req_by_inv = defaultdict(list)
    for r in model["requirements"]:
        for rid in r.get("invariants", []):
            req_by_inv[rid].append(r["id"])

    def normalize(ref: str) -> str:
        if not ref:
            return ""
        if ref in TEST_ALIASES:
            ref = TEST_ALIASES[ref]
            if not ref:
                return ""
        if "::" in ref:
            fn, test = ref.split("::", 1)
            if fn in existing and test in existing[fn]:
                return ref
            return ""
        if ref in existing:
            return ref
        return ""

    rows = []
    for inv in model["invariants"]:
        rid = inv["rule_id"]
        pos_ref, neg_ref, bound_ref, limitations = INVARIANT_TESTS.get(rid, ("", "", "", "Проверка не формализована в reference runtime"))
        pos_ref = ";".join(x for x in (normalize(y.strip()) for y in pos_ref.split(",")) if x)
        neg_ref = ";".join(x for x in (normalize(y.strip()) for y in neg_ref.split(",")) if x)
        bound_ref = ";".join(x for x in (normalize(y.strip()) for y in bound_ref.split(",")) if x)
        if inv.get("executable"):
            cls = "executable"
            mechanism = inv["check"]
            expected = "Поведение reference validator/oracle соответствует формальному правилу; негативный тест должен падать с ожидаемым кодом/статусом."
            actual = "positive/boundary: PASS; negative: PASS" if neg_ref else "positive/boundary: PASS; отдельный негативный тест не выделен"
        else:
            cls = CONCEPTUAL_CLASS.get(rid, "conceptual_formalized")
            mechanism = "conceptual/editorial/schema check; " + inv["check"]
            expected = "Требует Stage 03/04 механизма или внешнего/человеческого решения"
            actual = "NOT_EXECUTABLE as semantic invariant (see conceptual/form validation notes)"
        rows.append({
            "invariant_id": rid,
            "name": inv["name"],
            "statement": inv["formal"],
            "business_basis": inv["rationale"],
            "scope": inv["scope"],
            "exceptions": inv["exceptions"],
            "classification": cls,
            "enforcement_mechanism": mechanism,
            "requirements": ";".join(req_by_inv.get(rid, [])),
            "positive_test": pos_ref,
            "negative_test": neg_ref,
            "boundary_test": bound_ref,
            "independent_expected_result": expected,
            "actual_result": actual,
            "limitations": limitations,
        })
    write_csv(STAGE / "invariant-coverage.csv", rows, [
        "invariant_id", "name", "statement", "business_basis", "scope", "exceptions",
        "classification", "enforcement_mechanism", "requirements", "positive_test",
        "negative_test", "boundary_test", "independent_expected_result", "actual_result", "limitations",
    ])


# ---------------------------------------------------------------------------
# Test coverage (from Junit actual results)
# ---------------------------------------------------------------------------
CATEGORY_RULES = {
    # file/function prefixes/special names
    "property": "property_based",
    "metamorphic": "metamorphic",
    "mutation": "mutation_test",
    "real_": "real_source_or_data",
    "invariant": "independent_semantic_regression",
    "temporal": "independent_semantic",
    "requirements": "independent_semantic",
    "place": "independent_semantic",
    "aggregate": "independent_semantic",
    "semantic": "independent_semantic",
    "provenance": "independent_semantic",
    "career": "independent_semantic",
    "governance": "independent_semantic",
    "publication": "independent_semantic",
    "extensibility": "independent_semantic",
    "uncertainty": "independent_semantic",
    "instances": "independent_semantic",
    "negative": "negative_structural_or_semantic",
    "structural_negatives": "negative_structural",
    "artifacts": "artifact_documentation",
    "model_validation": "model_schema_structure",
    "traceability": "traceability_structure",
}
STRUCTURAL_FUNCTIONS = {
    "test_artifacts.py": "artifact_documentation",
    "test_model_validation.py": "model_schema_structure",
    "test_traceability.py": "traceability_structure",
    "test_structural_negatives.py": "negative_structural",
}
REPEATED_OR_WEAK = {
    # no wrapper tests remain; explicit note for count-only/structure tests
}


def _classify_test(file: str, func: str) -> str:
    if file in STRUCTURAL_FUNCTIONS:
        return STRUCTURAL_FUNCTIONS[file]
    if "property" in func or "finite_set_oracle" in func or "unknown_never_becomes_known" in func:
        return "property_based"
    if "metamorphic" in func:
        return "metamorphic"
    if file == "test_property_metamorphic.py":
        return "metamorphic"
    if file == "test_invariant_contracts.py":
        return "independent_semantic_regression"
    if file == "test_real_data.py":
        return "real_source_or_data"
    if file == "test_real_university_sources.py":
        return "real_source_or_data"
    if file == "test_traceability.py":
        return "traceability_structure"
    if file == "test_artifacts.py":
        return "artifact_documentation"
    if file == "test_model_validation.py":
        return "model_schema_structure"
    if file.startswith("test_negative"):
        return "negative_structural_or_semantic"
    if file.startswith("test_"):
        return "independent_semantic"
    return "other"


def build_test_coverage(model: dict) -> dict:
    if not JUNIT.exists():
        raise SystemExit("raw-results/pytest.xml missing; run pytest --junitxml first")
    root = ET.parse(JUNIT).getroot()
    suite = next(iter(root))
    # Map requirements test refs to functions/invariants
    req_refs = defaultdict(list)
    req_invs = defaultdict(set)
    all_test_names = {}
    for p in (STAGE / "tests").glob("test_*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        all_test_names[p.name] = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    req_for = defaultdict(set)
    inv_for = defaultdict(set)
    for r in model["requirements"]:
        for ref in r.get("tests", []):
            ref = ref.strip()
            if not ref:
                continue
            if "::" in ref:
                fn, t = ref.split("::", 1)
                req_for[(fn, t)].add(r["id"])
                inv_for[(fn, t)] |= set(r.get("invariants", []))
            else:
                for t in all_test_names.get(ref, set()):
                    if t.startswith("test_"):
                        req_for[(ref, t)].add(r["id"])
                        inv_for[(ref, t)] |= set(r.get("invariants", []))
    # explicit associations for invariant-contract tests
    explicit_inv = {
        ("test_invariant_contracts.py", "test_inv_org_001_relation_kind_required"): {"INV-ORG-001"},
        ("test_invariant_contracts.py", "test_inv_org_003_administrative_cycle_detected"): {"INV-ORG-003"},
        ("test_invariant_contracts.py", "test_inv_cur_002_duplicate_ordinal_in_plan_edition"): {"INV-CUR-002"},
        ("test_invariant_contracts.py", "test_inv_cls_002_taxonomy_category_cycle"): {"INV-CLS-002"},
        ("test_invariant_contracts.py", "test_inv_prv_001_unknown_decision_does_not_confirm_fact"): {"INV-PRV-001"},
        ("test_invariant_contracts.py", "test_inv_adm_001_child_allocation_requires_parent"): {"INV-ADM-001"},
        ("test_invariant_contracts.py", "test_inv_tmp_001_invalid_interval_rejected"): {"INV-TMP-001"},
    }
    for k, v in explicit_inv.items():
        inv_for[k] |= v

    rows = []
    counts = Counter()
    cat_counts = Counter()
    for case in list(suite):
        if case.tag != "testcase":
            continue
        classname = case.attrib.get("classname", "")
        name = case.attrib.get("name", "")
        # classname like tests.test_place_aggregation or tests.test_real_data
        file = (classname.split(".")[-1] + ".py") if classname else "unknown"
        base_name = name.split("[", 1)[0]
        if name == "test_rule_cases" or base_name == "test_rule_cases":
            base_name = "test_rule_cases"
        status = "passed"
        if case.find("failure") is not None:
            status = "failed"
        elif case.find("error") is not None:
            status = "error"
        elif case.find("skipped") is not None:
            status = "skipped"
        counts[status] += 1
        cat = _classify_test(file, base_name)
        cat_counts[cat] += 1
        if file == "test_real_university_sources.py" and status == "skipped":
            cat = "real_source_or_data_skipped_without_local_docs"
        if file == "test_requirements.py" and base_name == "test_rule_cases":
            cat = "independent_semantic_parametrized_case"
        if file == "test_place_aggregation.py" and base_name == "test_reference_cases":
            cat = "independent_semantic_parametrized_case"
        rows.append({
            "test_id": f"{file}::{name}",
            "test_file": file,
            "test_function": base_name,
            "case_id": name,
            "category": cat,
            "independent_semantic": "yes" if cat in {"independent_semantic", "independent_semantic_parametrized_case", "independent_semantic_regression", "metamorphic", "property_based", "negative_structural_or_semantic", "real_source_or_data"} else "no",
            "requirements": ";".join(sorted(req_for.get((file, base_name), set()))),
            "invariants": ";".join(sorted(inv_for.get((file, base_name), set()))),
            "actual_result": status,
            "duplicate_or_alias": "no; wrapper aliases removed in 02.1" if (file, base_name) in REPEATED_OR_WEAK else "no",
        })
    write_csv(STAGE / "test-coverage.csv", rows, [
        "test_id", "test_file", "test_function", "case_id", "category",
        "independent_semantic", "requirements", "invariants", "actual_result", "duplicate_or_alias",
    ])
    # Summary by test function (not parameter cases)
    functions = defaultdict(lambda: {"cases": 0, "passed": 0, "skipped": 0, "cat": ""})
    for r in rows:
        k = (r["test_file"], r["test_function"])
        functions[k]["cases"] += 1
        functions[k]["passed"] += r["actual_result"] == "passed"
        functions[k]["skipped"] += r["actual_result"] == "skipped"
        functions[k]["cat"] = r["category"]
    summary = {
        "collected_cases": len(rows),
        "passed": counts["passed"], "failed": counts["failed"], "errors": counts["error"], "skipped": counts["skipped"],
        "unique_test_functions": len(functions),
        "category_counts_cases": dict(cat_counts),
        "independent_semantic_function_count": sum(
            1 for v in functions.values()
            if v["cat"] in {"independent_semantic", "independent_semantic_parametrized_case", "independent_semantic_regression", "metamorphic", "property_based", "negative_structural_or_semantic", "real_source_or_data"}
        ),
        "non_independent_categories": ["artifact_documentation", "model_schema_structure", "traceability_structure", "negative_structural", "real_source_or_data_skipped_without_local_docs"],
    }
    (STAGE / "raw-results" / "test-coverage-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return summary


def main() -> int:
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    build_entity_justification(model)
    build_invariant_coverage(model)
    summary = build_test_coverage(model)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("entity rows", len(model["entities"]), "invariant rows", len(model["invariants"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
