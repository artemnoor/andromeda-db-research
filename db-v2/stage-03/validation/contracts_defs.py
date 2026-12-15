# -*- coding: utf-8 -*-
"""Formal logical contracts for Stage 03 critical mechanisms.

Contracts are implementation-agnostic (PostgreSQL/backend library independent).
They specify observable semantics, invariants, errors, concurrency and tests.
"""
from __future__ import annotations

CONTRACTS = {
 "identity-resolution": {
  "contract_id": "identity-resolution",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Поиск точных подтверждённых соответствий, формирование кандидатов, проверка доказательств, редакционное решение, создание/обновление канонического объекта, обратимые merge/split/unmerge/rename/recode/transfer; линейность/алиасы выводятся из применённых изменений, исходные ID не удаляются.",
  "inputs": [
   "observation/claim/source locator (publisher, scheme, entity_type, value, period, organization scope)",
   "existing canonical internal IDs and their designations/scoped external identifiers",
   "candidate evidence refs and/or deterministic approved policy ref",
   "decision_ref for confirmation/identity change",
   "change request: merge/split/unmerge/rename/recode/transfer with source_refs/target_refs/effective_at/idempotency_key"
  ],
  "outputs": [
   "idn.identity_match record status proposed/confirmed/rejected/unmerged",
   "idn.identity_change record status proposed/applied/reverted with before/after snapshot refs",
   "canonical target_ref preserved; no deletion of source IDs; derived lineage/redirect view",
   "review task for ambiguous candidates; conflict/error details"
  ],
  "preconditions": [
   "internal canonical ID exists for every target/source object; object types validated",
   "external identifier has all scope components (scheme, issuer/publisher, entity_type, value, valid_period, organization scope if applicable)",
   "confirmation requires >=1 evidence_ref AND decision_ref (or approved deterministic policy); name/code/similarity alone is never sufficient",
   "merge requires >=2 distinct source IDs, valid target IDs, no self/duplicate/already merged/type mismatch/cycle; split requires existing merged/unsplit source; unmerge requires matching applied merge; rename/recode/transfer decision_ref required",
   "idempotency key with canonical payload digest"
  ],
  "postconditions": [
   "proposed match never mutates canonical identity or links",
   "confirmed match stores evidence_refs + decision_ref and unique active confirmed target per context",
   "merge marks absorbed IDs merged_into target without deleting them; snapshots before/after and relationships retained; unmerge restores absorbed snapshot without overwriting later target edits; split creates new IDs and history; repeat/cycle rejected",
   "all changes produce audit event/decision and preserve history",
   "same idempotency_key + same payload_digest returns same result; same key + different digest -> conflict error; no duplicate applied change"
  ],
  "invariants": ["INV-IDN-001", "INV-IDN-002", "INV-IDN-003", "INV-ORG-002", "INV-PRG-001", "INV-PRG-005", "INV-TMP-001", "INV-TMP-002"],
  "allowed_errors": ["invalid_scope", "missing_decision", "missing_evidence", "candidate_ambiguous", "cycle_detected", "self_merge", "already_merged", "already_split", "unmerge_without_merge", "type_mismatch", "idempotency_conflict", "stale_target"],
  "idempotency": {"key": "idempotency_key + canonical payload digest", "replay_same_payload": "return stored result without new rows", "same_key_different_payload": "error idempotency_conflict, no silent replay"},
  "concurrency": {"isolation": "serializable/transactional per affected identity group", "locks": "target/source identity rows or advisory lock on normalized identity group; cycle check in same transaction", "stale": "reject if base object version/snapshot changed between decision and apply"},
  "provenance_evidence": ["source/observation/claim refs", "evidence role/availability", "decision_ref with actor/time/rationale", "before/after snapshot refs", "external identifier scope and period"],
  "required_tests": ["same code different organizations -> no merge", "same name different content -> no merge", "candidate without evidence/decision -> proposed", "merge -> unmerge preserves later target edits and historical relations", "split -> new IDs, old history retained", "rename/recode preserves ID", "cycle/self/duplicate/already merged rejected", "external ID reuse creates new observation/candidate", "T45/Stage04 blind university test"],
  "references": ["db-v2/stage-02/identity-model.md", "db-v2/stage-02/ADR/ADR-004-identity.md", "db-v2/stage-02/validation/temporal_identity.py"],
  "notes": "Logic must prevent cyclic merge and loss of links; H01.1/H01.3/H08.2 remain open/contingent."
 },
 "ingestion": {
  "contract_id": "ingestion",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Source -> Acquisition -> Raw Artifact -> Extraction -> Observation -> Normalization -> Entity Resolution -> Validation -> Review -> Canonical Data -> Publication. Сырые данные сохраняются до преобразования; LLM-результат не доверяется автоматически; ошибки/неизвестность/quarantine явны.",
  "inputs": [
   "source descriptor (publisher/URL/channel/source_type/authority_level)",
   "raw bytes/stream/file/API response (HTML/JSON/CSV/Excel/PDF/OCR/text/manual edit/unknown)",
   "adapter_version/extraction_method/model_version, observed_at/fetched_at",
   "idempotency_key + canonical command payload digest; optional base digest for staged updates"
  ],
  "outputs": [
   "immutable prv.source_artifact (sha256, byte_size, storage_status, locator) even on failure",
   "prv.document / prv.document_edition / prv.document_fragment (locator/quote/digest/availability)",
   "prv.observation candidates with raw_value/extraction_status/method/version and recorded_at",
   "ingestion_run status/counters/errors; resolution_task/quarantine view item for failed/unconfirmed data",
   "normalized claim candidates or proposals; never direct canonical fact"
  ],
  "preconditions": [
   "source registered or registerable; adapter version and method recorded",
   "raw artifact checksum computed on capture; storage/availability policy known",
   "payload canonicalized deterministically (UTF-8, sorted keys for command digest)",
   "permission to ingest for organization/channel; no production access required"
  ],
  "postconditions": [
   "raw artifact preserved if capture succeeded even when later extraction fails; partial failure records per-run/row outcomes",
   "each observation has immutable provenance to artifact/fragment/method/time; repeated identical observation idempotent by provenance key (publisher, artifact, edition, locator, dataset, method+version, observed_at, value digest); conflicting values preserved as separate observations/claims",
   "normalization/interpretation/identity resolution/validation/review/acceptance/publication are separate stages; no stage silently promotes raw text or LLM output to canonical fact",
   "quarantine/review item created for extraction_failed/unverified/ambiguous/conflict; retry resumes safely without duplicates",
   "attempted canonical write is impossible for ingestion role (only observations/claims/proposals/decisions)"
  ],
  "invariants": ["INV-PRV-001", "INV-PRV-003", "INV-PRV-005", "INV-TMP-001", "INV-TMP-003", "INV-UNC-001", "INV-IDN-003"],
  "allowed_errors": ["unsupported_format", "checksum_mismatch", "extraction_failed", "partial_extraction", "ambiguous_locator", "duplicate_conflict", "idempotency_conflict", "review_required", "quarantined", "adapter_error"],
  "idempotency": {"key": "idempotency_key + canonical payload digest", "replay_same_payload": "return stored run/outcome; no duplicate artifact/observation", "same_key_different_payload": "error ingestion_idempotency_conflict", "same_content_other_source": "new artifact/source identity if publisher/issuer differs; not deduped by hash alone across issuers", "same_file_repeat": "identical artifact/observation link recognized by checksum + provenance key; no duplicate facts"},
  "concurrency": {"isolation": "per-command transaction for run/artifact/observations/proposal registration; no canonical direct writes", "locks": "idempotency unique constraint; artifact checksum unique within source/reference where appropriate; row-level review task claim/lease", "partial_failure": "staged/row-level outcomes; original artifact retained; retry safe; failed run explicit"},
  "provenance_evidence": ["source artifact sha256/url/fetched_at", "edition/fragment locator/hash/availability", "observation method/adapter/model version/observed_at/recorded_at/raw_value digest", "claim evidence links and conflict/task refs"],
  "required_tests": ["replay same key+payload no duplicates", "same key different payload conflict", "partial failure preserves artifact and valid rows", "same locator different values not collapsed", "different publishers same document number separate", "LLM extraction remains candidate", "quarantine/review", "resume after crash"],
  "references": ["db-v2/stage-02/provenance-semantics.md", "db-v2/stage-02/uncertainty-model.md", "db-v2/stage-03/ingestion-pipeline.md"],
  "notes": "H14.1 implemented; H14.2/H15.x deferred/rejected; H19.1/H19.2 deferred."
 },
 "fact-acceptance": {
  "contract_id": "fact-acceptance",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Принятие канонического факта из claim/observations/evidence через решение или утверждённую детерминированную политику; конфликты сохраняются; принятое значение принадлежит одному типизированному каноническому владельцу, а provenance-квитанция хранит ссылку+digest; старая история не стирается.",
  "inputs": [
   "prv.claim(s) with subject/predicate/typed value/scope/valid_period/observation_ref/status",
   "evidence links (supports/contradicts/mentions/availability) and contradiction/conflict group",
   "decision_ref (GOV-007) or approved policy_ref (PRV-011) with rationale/actor/decided_at",
   "target canonical component/row proposal or new typed assertion values"
  ],
  "outputs": [
   "typed canonical assertion/row in owning domain component with status accepted and evidence/decision refs",
   "prv.accepted_fact acceptance receipt linking claim_refs/basis/decision/scope/valid_period/canonical_target_ref/value_digest/first release ref",
   "updated contradiction/task status; history versions/supersedes preserved",
   "publication command/outbox event to include immutable revision in release manifest"
  ],
  "preconditions": [
   "subject/predicate/scope/valid_period explicit; predicate registered/typed; required context (campaign, organization, etc.) known or explicit uncertain_scope",
   "claim_refs >=1; accepted value typed and belongs to single canonical owner; no duplicates across owners",
   "decision or approved policy present; evidence may be missing only as explicit exception/limitation (not silently); resolution of conflict requires rationale/basis",
   "no stale base/version; target row accepted version known"
  ],
  "postconditions": [
   "evidence presence/absence alone never creates accepted fact; accepted requires decision/policy plus claim basis",
   "conflicting claims remain stored; only selected claim accepted; contradiction resolved/dismissed with decision; no deletion",
   "accepted value stored once in domain relation; receipt stores reference + digest, never a second mutable copy; valid/knowledge periods recorded; retro correction appends version",
   "fact included in release only via immutable manifest entry; release_ref recorded for first accepting release; publication history preserved",
   "atomic transaction includes canonical write + decision/task update + accepted receipt + outbox event"
  ],
  "invariants": ["INV-PRV-001", "INV-PRV-003", "INV-PRV-004", "INV-PRV-006", "INV-TMP-001", "INV-TMP-002", "INV-TMP-003", "INV-REF-001", "INV-ADM-001", "INV-ADM-005", "INV-ADM-007", "INV-ADM-002"],
  "allowed_errors": ["missing_basis", "missing_decision", "conflict_open", "policy_tie_indeterminate", "invalid_scope", "invalid_valid_period", "unknown_required_context", "stale_base_version", "duplicate_canonical_target", "value_type_mismatch"],
  "idempotency": {"key": "accepted_fact_idempotency_key / decision_id + claim set digest", "replay_same_payload": "existing receipt returned; no new canonical version", "same_key_different_payload": "conflict error", "new_evidence_same_value": "no duplicate accepted value; evidence links extended if policy permits"},
  "concurrency": {"isolation": "write transaction; accepted fact/decision/receipt/outbox atomic", "locks": "row/version check on target, conflict group lock; optimistic version for editorial base", "conflict": "if competing decision/conflict opened concurrently, serialize and reject stale decision; preserve both claims"},
  "provenance_evidence": ["claim_refs>=1", "decision_ref or policy_ref", "evidence_link roles/availability/strength", "source artifact/document edition/fragment locators/hashes", "valid_period/observed_at/recorded_at/decided_at", "release_ref/manifest entry"],
  "required_tests": ["evidence without decision not accepted", "two prices conflict->decision->one accepted/other retained", "retro correction appends accepted version and bitemporal query returns old/new by known_at", "unknown not accepted as zero", "release manifest inclusion/digest", "transaction rollback on failure"],
  "references": ["db-v2/stage-02/semantic-contract.md §4-6", "db-v2/stage-02/provenance-semantics.md", "db-v2/stage-03/provenance-model.md"],
  "notes": "Accepted fact is a receipt to single canonical owner; prevents universal fact duplication/EAV."
 },
 "temporal-query": {
  "contract_id": "temporal-query",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Раздельные valid/knowledge/observation/decision/publication времена; полуоткрытые интервалы [from,to); unknown≠infinity; bitemporal-запросы value_at/known_at/published_at/bitemporal_value_at/history; ретро-исправление новой версией.",
  "inputs": [
   "component temporal context: valid_from/valid_to/known flags, recorded_at, supersedes_ref, retracted_at, status",
   "event timestamps (observed_at, fetched_at, decided_at, published_at, retracted_at) timezone-aware",
   "query date valid_at (date), known_at (date/timestamptz), published_at (date), record kind"
  ],
  "outputs": [
   "result value/state or explicit unknown/contradictory/not_applicable/not_stated",
   "history versions ordered deterministically with status_history/supersedes",
   "reason codes: valid_period_unknown, no_record_known_at, retracted, contradictory",
   "bitemporal answer for (valid_at, known_at) answering what was valid on V according to knowledge at K"
  ],
  "preconditions": [
   "interval fields represent half-open interval; from=to is valid empty; from>to invalid; missing boundary without open flag is unknown; explicit open flags only",
   "knowledge time uses recorded_at only; never fallback to observed_at/created_at/published_at",
   "statuses and supersedes chain consistent; no mutation of previous versions"
  ],
  "postconditions": [
   "value_at(V) returns accepted value(s) active at V; overlapping accepted different values -> contradictory; superseded/retracted excluded according to status",
   "known_at(K) returns records with recorded_at<=K only; retro correction visible only for K>=correction recorded_at",
   "published_at(P) excludes publications retracted <=P and includes published_at<=P; status retracted without retracted_at not treated active",
   "history includes all versions; retro_correct appends version and preserves previous values/status; future valid_from does not affect earlier dates",
   "timezone/precision preserved; same-day order not rounded"
  ],
  "invariants": ["INV-TMP-001", "INV-TMP-002", "INV-TMP-003", "INV-UNC-001", "INV-PUB-002"],
  "allowed_errors": ["INVALID_INTERVAL", "unknown_period", "no_record_at_knowledge_time", "contradictory"],
  "idempotency": {"key": "version/(component,id,supersedes_ref,recorded_at,digest)", "replay_same_payload": "idempotent if same version identity", "new_version": "new recorded_at/supersedes"},
  "concurrency": {"isolation": "read repeatable snapshot/release-pinned; write append serialized per entity", "locks": "optimistic version/unique supersedes chain; no gap/overlap if component enforces one active valid value", "future_change": "allowed; hidden until valid_from and recorded_at both satisfied"},
  "provenance_evidence": ["all event timestamps and source refs retained", "version records immutable", "anomalies flagged not normalized"],
  "required_tests": ["D1 observation not knowledge", "D2 combined bitemporal 500k vs 520k", "D3 status/retraction history", "D5 same-day 09/10/11", "empty interval/from>to/unknown/open", "future change", "retraction/republish"],
  "references": ["db-v2/stage-02/temporal-semantics.md", "db-v2/stage-03/temporal-model.md", "prototypes/pg_smoke.py"],
  "notes": "Selective bitemporal: not every component full bitemporal; modes assigned per component."
 },
 "seat-aggregation": {
  "contract_id": "seat-aggregation",
  "version": "1.0.0",
  "status": "designed_stage03_reference_stage02_engine",
  "mechanism": "Единый эталонный агрегатор seat-aggregation-v2; query_kind обязателен без default; полный контекст; union/coverage completeness раздельно; bounds/statuses/conflict/unknown; API возвращает результат только этого контракта; ADM-010 проверяется тем же контрактом.",
  "inputs": [
   "query_kind in {pool_capacity, accessible_competition_capacity, dedicated_allocation, sum_dedicated_allocations, aggregate_capacity, observed_enrollment, single_allocation} — required, no default",
   "query_targets nonempty; query_context {campaign_ref, stage_ref, organization_ref, level_ref, study_form, funding_type_ref, quota_type_ref, basis_ref, as_of} — campaign_ref and valid ISO as_of required",
   "accepted ADM-008 allocations with seat_semantics/quantity_semantics/quantity or explicit epistemic status/target_refs/beneficiary_refs/campaign_ref/valid_period/parent_allocation_ref/status/canonical payload",
   "accepted ADM-009 relations overlap_kind/subset_direction/valid_period/status; evidence/decision basis"
  ],
  "outputs": [
   "aggregation_status in exact/partial_lower_bound/indeterminate/conflict/unknown/not_applicable/invalid_context",
   "value (only exact) or null; lower_bound/upper_bound where justified; rule_version='seat-aggregation-v2'",
   "completeness union_completeness coverage_completeness; included/excluded allocations with reasons; query_kind/context/covered_targets/missing_targets",
   "unknown dedicated allocation -> status=unknown reason dedicated_distribution_not_stated (not 0 / not pool capacity)"
  ],
  "preconditions": [
   "query_kind explicit and supported; missing/empty/non-string = AllocationInputError",
   "target_ids nonempty; query_context campaign_ref known/nonempty and as_of valid date; unknown wrapper of any filter -> invalid_context",
   "only accepted allocations active at as_of with known campaign/period/context eligible; unknown period/campaign/context -> uncertain_scope",
   "scope dimensions stage/organization/level/study_form unambiguous if omitted; filters applied when provided; across funding/quota/basis union only with proven disjoint/equal/subset structure"
  ],
  "postconditions": [
   "exact only if conditions 1-6 of Stage02 semantic-contract §2 hold: explicit query_kind, full known context, accepted active allocations, union completeness complete (maximal sets pairwise disjoint/equal/subset with known quantities, no uncertain scope/conflict), coverage_completeness complete with missing_targets=[]",
   "equal quantities equal count once; equal with different quantities -> conflict; subset only explicit direction, |A|>|B| -> conflict, cycle equal; parent counted once, children not added to parent, proven disjoint children sum > parent -> conflict; unknown parent + known child -> indeterminate not suppress",
   "same ID with different canonical payload -> conflict regardless order; identical ID repeat idempotent; absent relation != disjoint; partial intersection gives bounds [max,sum] indeterminate; missing coverage gives partial_lower_bound lower known subset value=null reason incomplete_target_coverage",
   "result deterministic independent of input order; persisted ADM-010 snapshot must match reference aggregator; no client independent formula allowed"
  ],
  "invariants": ["INV-ADM-001", "INV-ADM-002", "INV-ADM-006", "INV-ADM-007", "INV-UNC-001", "INV-UNC-002"],
  "allowed_errors": ["AllocationInputError: missing/unsupported query_kind", "invalid_context", "uncertain_scope", "conflict", "indeterminate", "unknown"],
  "idempotency": {"key": "(query_kind, targets, context, as_of, rule_version, accepted input digests)", "replay_same_payload": "same status/value/bounds/included set deterministically; snapshot reuse allowed only if input digests match", "changed input": "new computation version/snapshot; old results retained for history if published"},
  "concurrency": {"isolation": "reads from pinned release/snapshot; if computed against mutable accepted set, repeatable read/snapshot transaction", "locks": "no global lock; accept/decision writes own transaction; readers see committed accepted set per release", "stale": "if included allocation changed/retracted or release differs, recompute; never serve stale exact as current"},
  "provenance_evidence": ["included/excluded allocation ids and reasons", "query_kind/query_targets/query_context/as_of", "rule_version", "allocation evidence/decision refs retained", "input digest/snapshot"],
  "required_tests": ["Stage02 AP-01..AP-29 (33 cases/57 queries) including AP-01b 60/40, AP-26 partial coverage, AP-27 context errors, AP-28 unknown campaign, AP-29 ambiguous stage", "API/contract negative missing query_kind no default", "raw pool sum 7356 not total; naive 10758 rejected", "prototype PG structural query_kind check + reference aggregator conformance", "mutation tests for guards"],
  "references": ["db-v2/stage-02/semantic-contract.md §2", "db-v2/stage-02/validation/place_aggregation.py", "db-v2/stage-02/fixtures/admission_places.json", "db-v2/stage-03/admission-architecture.md"],
  "notes": "Normative semantics remains Stage 02 place_aggregation.py; Stage 03 does not reimplement/alter it. Missing relations/coverage must produce indeterminate/partial not exact."
 },
 "requirement-evaluation": {
  "contract_id": "requirement-evaluation",
  "version": "1.0.0",
  "status": "designed_stage03_reference_stage02_engine",
  "mechanism": "Оценка версионируемого дерева требований AND/OR/AT_LEAST и исключений с трёхзначной логикой; совместимые исключения компонуются, приоритет разрешает только конкретный конфликт, tie/unknown -> indeterminate; результат объясним и воспроизводим по версии правила и фактам.",
  "inputs": [
   "rule_set_ref/version with campaign/organization/applicant_category/scope/valid_period/status/root_node/source_document",
   "requirement tree nodes: operator AND/OR/AT_LEAST(min_count) or exam(min_score) or achievement(rule); unique ordinal siblings; acyclic single root",
   "rule exceptions: exception_kind waive/replace/lower_minimum/add_condition, target_scope/node, applicability_condition, added_condition_expression, priority, valid_period, status, category, source",
   "requirement facts typed with value/status observed_at/evidence; exempt fact statuses; as_of evaluation time"
  ],
  "outputs": [
   "result_status eligible/not_eligible/indeterminate; explanation/trace; applied_exceptions ordered/deterministic",
   "binding rule_set version, facts refs/digests, algorithm_version, computed_at",
   "reproducible result for old version/facts; no legal guarantee claim"
  ],
  "preconditions": [
   "rule set/tree valid shape and published; evaluation uses exactly one version",
   "facts have explicit status satisfied/not_satisfied/unknown/not_applicable; string values not coerced to bool",
   "exception valid_period contains as_of; rule_set/campaign/category match; expired/future/other rule sets excluded",
   "no arbitrary code execution in expression fields; DSL operators limited to AND/OR/AT_LEAST and typed conditions"
  ],
  "postconditions": [
   "compatible exceptions compose (e.g., waive X + add_condition Y; waive different nodes; lower different nodes; identical waive/replace); add_condition ANDed with result",
   "conflict defined per target/operation: replace+lower_minimum, replace+waive, waive+lower_minimum same node, differing lower values or replacements same node; priority resolves only that component; lower effects discarded only inside conflict component",
   "top conflict tie at equal priority -> indeterminate reason exception_priority_tie independent of input order; unknown applicability of independent exception -> indeterminate; unknown condition not false; low-priority unknown conflicting doesn't block higher-priority winner",
   "unknown fact -> indeterminate, never not_eligible/eligible; result explanation includes applied exceptions/trace; recomputation from same rule/facts matches"
  ],
  "invariants": ["INV-ADM-003", "INV-ADM-004", "INV-TMP-001", "INV-TMP-002", "INV-UNC-001", "INV-UNC-002"],
  "allowed_errors": ["invalid_rule_tree", "missing_rule_version", "unknown_fact", "exception_priority_tie", "unknown_exception_applicability", "incompatible_exception_effect", "unknown_condition", "invalid_scope"],
  "idempotency": {"key": "rule_set_id/version + facts digests + as_of + algorithm_version", "replay_same_payload": "same result/explanation; save snapshot optional/cache", "rule/fact change": "new evaluation; old version reproducible from old rule/facts"},
  "concurrency": {"isolation": "rule version immutable; facts/version pinned per evaluation", "locks": "new rule version publishing transaction; no mutation of published rules/nodes", "stale": "if rule/facts change, stale evaluation marked stale; not shown as current"},
  "provenance_evidence": ["source_document_ref document edition/fragment", "rule version/digest", "facts evidence_refs/observed_at", "applied exceptions/priority/trace", "algorithm_version"],
  "required_tests": ["Stage02 fixture requirements 17 cases + BMSTU real tree", "independent waive + add_condition", "priority only conflict; tie indeterminate", "unknown condition/fact", "expired/future exception", "wrong category/rule_set isolated", "old rule version replay"],
  "references": ["db-v2/stage-02/validation/requirement_engine.py", "db-v2/stage-02/ADR/ADR-012-exception-composition.md", "db-v2/stage-03/admission-architecture.md"],
  "notes": "No universal rule language/Rule DSL selected beyond typed tree + expression schema; arbitrary code forbidden."
 },
 "editorial-change": {
  "contract_id": "editorial-change",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04_S19",
  "mechanism": "Proposal -> immutable revision -> review -> decision -> publication command. Изменение канонических данных выполняется только через решение/принятие и попадает в опубликованное состояние только через Release. Оптимистическая проверка базовой версии, конфликты, idempotency, аудит.",
  "inputs": [
   "author actor with permission_grant scope (organization/module/object/operation/release/data_status)",
   "proposal_type create/update/correct/merge/split/publish/retract/other; target_ref; typed structured diff_payload; base_version/release id+digest",
   "evidence_refs optional/required per operation; idempotency_key",
   "review(s) verdict/comment; decision_kind/target_refs/actor/rationale/before/after; optional preview request"
  ],
  "outputs": [
   "gov.editorial_proposal with status lifecycle/version; immutable proposal_revision; editorial_review rows; editorial_decision immutable; proposal_event append",
   "conflict/stale error or conflicting proposal status; rebase option with new base",
   "outbox/publication command; no direct canonical mutation before decision/release"
  ],
  "preconditions": [
   "actor authorized for operation and scope; no anonymous write; proposal target exists or create allowed",
   "base_version/release is current or explicitly allowed rebase; structured diff valid for target logical component; scope limited to allowed fields/objects",
   "decision requires review? policy may require review before decision; reviewer != author where separation policy; evidence requirement for corrections/merges",
   "idempotency key with canonical request digest; optimistic aggregate version"
  ],
  "postconditions": [
   "stale base version rejected (StaleProposalError/conflict), no partial overwrite; concurrent proposals preserved",
   "each command atomic: proposal/revision/event/review/decision/outbox all-or-nothing; duplicate idempotency key same digest returns same outcome; different digest -> conflict",
   "proposal/review/decision/publication remain distinct states; approval is not publication; decision reversal is new decision preserving before/after",
   "published state changes only through publication contract/release activation; no bypass via direct canonical write by editorial service role",
   "preview/diff available without side effects; five concurrent editors tested in Stage04 not claimed closed by schema"
  ],
  "invariants": ["INV-GOV-001", "INV-GOV-002", "INV-TMP-002", "INV-TMP-003", "INV-PRV-001", "INV-PRV-004", "INV-PUB-001", "INV-PUB-002"],
  "allowed_errors": ["permission_denied", "stale_base_version", "idempotency_conflict", "invalid_transition", "missing_evidence", "scope_violation", "invalid_diff", "review_required", "conflict_with_other_proposal"],
  "idempotency": {"key": "idempotency_key + request_sha256(canonical payload + base)", "replay_same_payload": "stored proposal/decision/outcome returned; no duplicate events/revisions", "same_key_different_payload": "error idempotency_conflict"},
  "concurrency": {"isolation": "READ COMMITTED + version/CAS and unique (proposal_id, aggregate_version)/(proposal_id, idempotency_key); serializable for merge/split/release-critical", "locks": "row lock/optimistic CAS on proposal/target version; advisory lock on release activation; no global lock", "stale": "expected base release/version mismatch rejects; rebase creates new revision"},
  "provenance_evidence": ["author/reviewer/actor refs", "rationale/comment", "before/after values/snapshots", "evidence refs", "base release/version", "decision timestamps"],
  "required_tests": ["two authors same base -> one applies, other stale/conflict", "idempotent replay and payload conflict", "stale proposal rejected/rebase", "approval not publication", "scope permission negative", "rollback/failed transaction leaves no partial", "S19 five parallel editors (Stage04)"],
  "references": ["db-v2/stage-03/editorial-workflow.md", "db-v2/stage-03/transaction-model.md", "db-v2/stage-03/access-control.md"],
  "notes": "Stage 06 admin panel must call these contracts; site-editor/sqladmin not bypass."
 },
 "publication": {
  "contract_id": "publication",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Неизменяемые локальные ревизии/строки + глобальный release manifest (digest/entries) + валидация состава + атомарная активация указателя (один active на channel/scope) + события публикации/отзыва через transactional outbox; читатели привязаны к выпуску; rollback — новая активация.",
  "inputs": [
   "candidate canonical immutable rows/versions from accepted facts/decisions across components, selected per organization/global scope",
   "release scope/org/channel, release_key, base_release/expected digest (optional), source_bundle_digest (optional)",
   "validation policy/pre-release checks (manifest completeness, graph cycles, references, mandatory provenance/evidence bridge, schemas)",
   "actor/decision_ref; idempotency_key; publication/retraction command"
  ],
  "outputs": [
   "pub.release status draft→validated→active→archived/retracted with manifest_digest and release_key",
   "immutable pub.release_manifest_entry rows (component_id, immutable row/version ref, scope_org, content_digest, schema/reference versions)",
   "pub.release_activation active/past events with one active per channel/scope; pub.publication_event published/retracted",
   "transactional outbox event(s); derived projection rebuild jobs",
   "errors/validation report with no partial state on failure"
  ],
  "preconditions": [
   "all referenced canonical rows/versions immutable/validated/accepted; release includes mandatory component scopes per policy; manifest sorted deterministically; digest computed",
   "no conflicting active activation; feature/channel/scope known; actor authorized publisher for org/release",
   "base release expected matches if provided (stale base rejection); bundle/source digests valid",
   "pre-release graph/reference/provenance/classification review checks pass or explicit allowed gaps recorded (not auto approved)"
  ],
  "postconditions": [
   "release and manifest entries immutable once validated/active; digest reproducible by recomputation; only one active activation per channel/scope enforced",
   "activation transaction atomically switches pointer, creates activation event, updates previous status, writes outbox; readers see old or new release only, never mix",
   "previous release remains archived/retrievable; rollback via new activation referencing previous release; no mutation/deletion of history",
   "local revision sets allow changing one university without copying unchanged org datasets; unchanged datasets referenced by immutable versions",
   "publication/retraction events preserve actor/time/decision/reason; duplicate command/event handled idempotently; failed publication leaves active release unchanged"
  ],
  "invariants": ["INV-PUB-001", "INV-PUB-002", "INV-GOV-001", "INV-TMP-001", "INV-TMP-003", "INV-UNC-002", "INV-REF-001"],
  "allowed_errors": ["validation_failed", "manifest_incomplete", "stale_base_release", "release_immutable", "already_active", "concurrent_activation", "missing_decision", "permission_denied", "idempotency_conflict", "digest_mismatch"],
  "idempotency": {"key": "release_key/command idempotency_key + manifest_digest", "replay_same_payload": "return existing release/activation outcome; no duplicate activation/publication event", "same_key_different_payload": "error idempotency_conflict", "republish_same_bundle": "rebuild yields equivalent release/digest; no duplicates"},
  "concurrency": {"isolation": "one transaction for manifest validation/activation/outbox; repeatable read for reads pinned to release_key", "locks": "advisory xact lock on publication lock key + SELECT FOR UPDATE on active pointer/activation slot; serialize activations", "rollback": "failure rolls back all; active release unchanged; outbox event only if state committed"},
  "provenance_evidence": ["manifest entries/content digests", "source_bundle_digest/evidence refs", "decision_ref/actor/reason", "activation timestamps/previous release", "publication/retraction events"],
  "required_tests": ["prototype PG release manifest/one active/atomic switch/rollback", "concurrent activation serialized", "failed activation rollback no outbox", "readers pinned release no mix", "idempotent republish/no duplicate", "rollback new activation history retained", "100 unis single-org change manifest reuse (Stage04)"],
  "references": ["db-v2/stage-03/publication-protocol.md", "db-v2/stage-03/transaction-model.md", "db-v2/stage-03/recovery-model.md"],
  "notes": "H04.2/H09.2/H09.3/H11.2 implemented logically; full physical/read-scale Stage04/05."
 },
 "projection-rebuild": {
  "contract_id": "projection-rebuild",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Производные представления (каталог/сравнение/агрегаты/поисковые документы/векторы/показатели/траектории) имеют источник, версию входа/алгоритма, digest, статус актуальности и условия инвалидации; полный расчёт — независимый эталон; пересчёт идемпотентен; отзыв прав/устаревание исключают выдачу.",
  "inputs": [
   "source component/row version refs and content digests; release_ref; algorithm/rule/formula version; model/text version for search",
   "invalidation event/change set (dependencies) or full rebuild command; authorization_version/access scope",
   "idempotency_key/rebuild_run_id; optional target projection/snapshot id"
  ],
  "outputs": [
   "derived snapshot/document/embedding/metric with source_version/digest/algorithm_version/computed_at/status fresh|stale|deleted|revoked",
   "atomic replacement/version pointer for served projection, or stale flag/refusal if not rebuilt",
   "rebuild report (processed/skipped/errors/duration/digests); comparison with full recompute oracle",
   "search documents indexed only for fresh authorized scope"
  ],
  "preconditions": [
   "all source rows immutable/versioned and authorized for target audience; access scope derived from source/grant",
   "algorithm/formula version registered; rebuild run unique/idempotent",
   "no writes to canonical from projection worker; read-only access to canonical/release"
  ],
  "postconditions": [
   "derived output is rebuildable/reproducible from same source+version; not source of truth; full recompute matches incremental result",
   "invalidation marks old output stale/revoked immediately on source version change or access revocation; stale never served as fresh",
   "atomic swap: readers see previous complete projection or new complete projection; no partial rows",
   "idempotent rebuild same source/version/algo yields same content digest; concurrent rebuilds serialized or last version consistent",
   "search embedding tied to source text/content digest/model version; mismatch -> stale/invalid; access filter before ranking; insufficient evidence -> refusal"
  ],
  "invariants": ["INV-UNC-002", "INV-GOV-002", "INV-CAR-001", "INV-REF-001", "INV-TMP-002"],
  "allowed_errors": ["source_unavailable", "stale_source_version", "access_scope_changed", "algorithm_version_missing", "rebuild_in_progress", "digest_mismatch", "projection_stale"],
  "idempotency": {"key": "projection_id + source_digest_set + algorithm_version + access_version", "replay_same_payload": "same result/digest; no duplicate rows", "changed input": "new projection version; old marked stale/archived"},
  "concurrency": {"isolation": "build in staging/versioned snapshot; publish projection pointer atomically; readers pinned", "locks": "advisory lock per projection/scope; source snapshot repeatable read", "revocation": "bump authorization_version/status first; query-time check; rebuild/evict async but stale denied"},
  "provenance_evidence": ["source version/digest per derived row", "algorithm/formula/model version", "computed_at/rebuild run", "access scope/authorization_version", "comparison with full oracle"],
  "required_tests": ["stale after edit/without rebuild denied", "full vs incremental equality (Stage04)", "projection atomic swap/failure", "revocation 100 queries across projection/cache/search/export", "embedding version mismatch refusal", "rebuild derived after restore"],
  "references": ["db-v2/stage-03/search-and-projections.md", "db-v2/stage-03/transaction-model.md", "db-v2/stage-03/access-control.md"],
  "notes": "H09.1/H10.2/H16.2/H17.1/H20.2 decisions applied; H17.1 narrow static table rejected."
 },
 "semantic-search": {
  "contract_id": "semantic-search",
  "version": "1.0.0",
  "status": "designed_stage03_conditional_stage04",
  "mechanism": "Семантический поиск — производный слой: search_document + подготовленный E5 embedding, привязанные к версии текста/модели/данных/прав; структурные фильтры и проверка доступа до ранжирования; достаточность доказательства и отказ; поиск не устанавливает идентичность/истину.",
  "inputs": [
   "query text/structured filters (release/campaign/org/level/study_form/funding etc), caller access context/authorization_version",
   "published/accepted search_document version + text/content digest + data release ref + access scope",
   "prepared E5 embedding with model_version/dimensions/source_text_digest/status; optional lexical/structured index"
  ],
  "outputs": [
   "ranked candidates with source object IDs, release/version, score, evidence snippet/locator, promotion disclosure if any (separate)",
   "freshness/coverage/insufficiency status; refusal/clarification when evidence insufficient",
   "access-filtered result set only; no closed/revoked/stale items"
  ],
  "preconditions": [
   "search_document fresh and matches data release/text version/access scope; embedding prepared matches same text digest/model version",
   "access context resolved/authorized prior to ranking; structured filters validated against release/context",
   "no use for identity matching/canonical writes"
  ],
  "postconditions": [
   "query returns candidates only from authorized scope; revoked/closed/stale docs/invalid embeddings excluded before ranking",
   "nearest neighbor is a candidate not proof of identity/truth; if no sufficient evidence/threshold not met -> explicit insufficient_evidence/refusal, not nearest guess",
   "result includes source/version/evidence references; promotion disclosed separately and never alters objective relevance score",
   "semantic index can be rebuilt from canonical/release; vector not canonical fact; model/version change invalidates old vectors",
   "query log/anonymous telemetry separate optional and minimized"
  ],
  "invariants": ["INV-GOV-002", "INV-UNC-002", "INV-CAR-001", "INV-CAR-003", "INV-REF-001"],
  "allowed_errors": ["insufficient_evidence", "stale_index", "model_version_mismatch", "access_denied", "invalid_filter_context", "embedding_unavailable"],
  "idempotency": {"key": "query digest + release + index/model/authorization version", "replay_same_payload": "deterministic ranking/filters for same versions (ties explicit); cache allowed only within authorization_version", "changed": "invalidate/refetch; not serve old"},
  "concurrency": {"isolation": "read pinned release/authorization snapshot; access check per query", "locks": "search index updates/rebuild atomic per version; no canonical writes", "revocation": "authorization check before ranking; stale index denied/evicted; fallback structured query or refusal"},
  "provenance_evidence": ["source document/row/version", "text digest/model version/embedding digest", "data release", "evidence snippet/locator/score", "promotion disclosure separate"],
  "required_tests": ["access filters/revocation 100 queries", "stale embedding/text/model mismatch refused", "unknown/insufficient queries return refusal (target: not nearest)", "no excluded campaign/year results", "quality/load on real corpus Stage04; T45/search threshold open"],
  "references": ["db-v2/stage-03/search-and-projections.md", "db-v2/stage-11/decision.md", "db-v2/stage-07/retest.md"],
  "notes": "H16.2 conditional; H16.1/H16.3 rejected. Prepared vectors from Stage11 pilot; not industrial index."
 },
 "access-revocation": {
  "contract_id": "access-revocation",
  "version": "1.0.0",
  "status": "designed_stage03_prototype_smoke_requires_stage04",
  "mechanism": "RBAC actor/role/permission/grant с областью (организация/модуль/объект/операция/выпуск/статус) + RLS/защищённые представления/сервисные роли; отзыв атомарно меняет статус/версию полномочий и немедленно исключает данные из всех каналов, включая проекции/поиск/кеш/экспорт.",
  "inputs": [
   "actor/role/permission; grant scope fields and valid_period; decision/revocation command with actor/reason",
   "data classification/ownership/release/status; request context (organization, release, object, operation)",
   "derived projection/cache/search index/export authorization_version"
  ],
  "outputs": [
   "allow/deny decision with authorization_version; filtered rows only; audit event",
   "grant status active/revoked/expired; authorization_version incremented; invalidation/rebuild/eviction signal",
   "deny/empty result or 403/404 without leaking protected existence; no cached/derived protected data"
  ],
  "preconditions": [
   "actor identified/role resolved; permission grant exists active in scope/period; data classification maps to roles",
   "request pinned to release/scope; no reliance on client-side filter; security definer/search_path hardened",
   "owner/admin bypass threat model acknowledged; service roles limited; direct table privileges denied except controlled functions/views"
  ],
  "postconditions": [
   "all reads filtered by RLS/view/policy before data returned; anonymous only public allowed; writes require explicit grant",
   "revoke atomically sets status/revoked_at and bumps authorization_version; all subsequent queries deny immediately; projections/search/cache/export check version/status and never serve stale protected data",
   "SECURITY DEFINER functions validate actor/scope and do not bypass RLS/leak; direct owner/DBA bypass documented/audited separately",
   "denial/revocation audit event recorded without sensitive payload; derived rebuild uses current access scope",
   "no cross-organization leakage; shared/global objects readable per classification; joint programs readable per participant role/policy"
  ],
  "invariants": ["INV-GOV-002", "INV-GOV-001", "INV-CAR-002", "INV-PUB-001", "INV-PRV-005"],
  "allowed_errors": ["access_denied", "unauthenticated", "scope_mismatch", "grant_expired", "grant_revoked", "stale_authorization_version", "security_definer_denied"],
  "idempotency": {"key": "revoke command idempotency_key/grant_id+version", "replay_same_payload": "grant already revoked returns same state; version not double bumped unless new command", "changed": "new grant/revoke decision with audit"},
  "concurrency": {"isolation": "grant update/revoke transaction serialized; reader uses snapshot with authorization_version check; cache invalidation event", "locks": "row lock on grant/scope; advisory lock per org/scope if needed", "revocation": "immediate deny on committed revoke; async projection rebuild cannot re-expose data; queries check authorization_version/access list"},
  "provenance_evidence": ["grant decision/actor/valid_period/scope", "revoke reason/time", "authorization_version", "audit event", "data classification"],
  "required_tests": ["prototype PG RLS allow/deny/revoke immediate", "Stage04 100 queries post-revoke across API/view/search/cache/export", "SECURITY DEFINER path hardening negative", "owner bypass noted/controlled", "org isolation/joint program visibility", "anonymous/registered role matrix"],
  "references": ["db-v2/stage-03/access-control.md", "db-v2/stage-11/decision.md", "db-v2/stage-10/measurements.md"],
  "notes": "H10.1/H10.2 implemented logically; Stage11 warns one-cluster tests not distributed security proof."
 },
 "extension-registration": {
  "contract_id": "extension-registration",
  "version": "1.0.0",
  "status": "designed_stage03_prototype_smoke_requires_stage04",
  "mechanism": "Управляемый реестр расширений: extension_key/kind/definition/conceptual_type/applies_to/version/status/approval decision; типизированные значения/отношения; версионируемые справочники; права; API/search integration; критерии перехода в ядро. Не EAV/JSONB-заменитель модели.",
  "inputs": [
   "extension proposal: key, kind in entity_type/relation_type/property/reference_value/taxonomy/source_type/resource_type, semantic definition/boundaries, conceptual_type/unit/constraints, applies_to, organization scope/version",
   "approval decision_ref/actor; optional new vocabulary version/value; typed value/relation payload",
   "caller permission_grant for extensions admin; idempotency key"
  ],
  "outputs": [
   "ext.extension_definition approved version (immutable) or rejected/archived",
   "ext.vocabulary/vocabulary_value new version/value; ext.typed_extension_value or ext.extension_relation instance validated by definition",
   "API/search exposure only for approved registered definitions; audit/decision refs"
  ],
  "preconditions": [
   "definition has non-empty semantics, conceptual_type (for property), applies_to valid component/entity, unit if quantity, scope global/org; version unique",
   "approval decision by authorized actor; status proposed/approved; not conflicting with core semantics; no arbitrary JSONB container; no override of core invariants",
   "owner entity/row exists and in scope; value type matches exactly one typed column; relation endpoints match applies_to/type"
  ],
  "postconditions": [
   "unapproved/rejected/archived definitions cannot be used; new values/versions do not change meaning of existing references (pinned vocabulary version)",
   "typed value CHECK exactly one typed column matching conceptual_type; unit required when quantity; valid_period/recorded_at/supersedes; provenance/decision as required",
   "extension_relation only approved relation_type; cannot duplicate core relation semantics; core graduation requires ADR/migration/criteria",
   "permissions: only extensions admin approves; org-scoped values restricted by RLS; API/search include only approved keys; version mapping documented",
   "re-registration same key/version/payload idempotent; different payload conflict"
  ],
  "invariants": ["INV-EXT-001", "INV-EXT-002", "INV-REF-001", "INV-TMP-001", "INV-ORG-005"],
  "allowed_errors": ["unsupported_extension_kind", "missing_definition", "missing_type", "missing_decision", "unapproved_definition", "type_mismatch", "scope_violation", "duplicate_extension_key", "immutable_version", "idempotency_conflict"],
  "idempotency": {"key": "extension_key+version / command idempotency_key+payload digest", "replay_same_payload": "return existing definition/version; no duplicate", "changed": "new version required; published immutable"},
  "concurrency": {"isolation": "approval/version creation transaction; unique (extension_key,version); vocabulary version immutable after publish", "locks": "row lock on vocabulary/extension key; optimistic version", "stale": "new version based on current approved version; old references pinned"},
  "provenance_evidence": ["definition/boundaries/version", "approved_by_decision_ref", "applies_to/conceptual_type/unit/constraints", "value provenance/period", "API/search schema version"],
  "required_tests": ["prototype PG extension_definition approved + typed_extension_value CHECK negative unapproved/wrong type", "new unit type/property/relation fixtures", "vocabulary version immutability/new value no old change", "H12.1 JSONB not chosen", "search/access integration Stage04"],
  "references": ["db-v2/stage-02/extensibility-model.md", "db-v2/stage-03/extension-model.md", "db-v2/stage-03/ADR/ADR-016-extensibility.md"],
  "notes": "H12.2/H12.3 implemented; H12.1 deferred; new modules still require development."
 },
 "recovery": {
  "contract_id": "recovery",
  "version": "1.0.0",
  "status": "designed_stage03_requires_stage04",
  "mechanism": "Восстановление канонических данных из backup+WAL, управляющих/решений/policy данных из backup, архива сырых артефактов, проверка manifest digest, пересборка производных; различия RPO/RTO/retention; контролируемое восстановление опубликованного выпуска и истории.",
  "inputs": [
   "base backup + WAL archive/stream, artifact archive (raw source documents/objects), control/decision/rights backup",
   "release manifest/digests/entries, external immutable bundle/package if used, schema/version metadata",
   "recovery target time (PITR) or release_id; recovery credentials; bootstrap empty environment"
  ],
  "outputs": [
   "restored canonical database consistent to target time/release; verified schema revision/identity/checksums/manifest digest",
   "restored provenance chain/evidence availability status; missing non-restorable artifacts explicit",
   "rebuilt derived projections/search docs/embeddings/analytics aggregates from canonical; audit/recovery report",
   "active release/activation safely set (only after verification); no partial/mixed release served"
  ],
  "preconditions": [
   "backup/WAL/archive present and integrity checked; target environment isolated; production not touched in Stage03/04",
   "release manifest/digests available for restoration validation; non-recoverable external documents identified beforehand",
   "restore order respects dependencies (canonical/control/evidence → release manifest → derived); access/roles restored before service"
  ],
  "postconditions": [
   "no committed confirmed release/fact lost within verified RPO; restored state passes integrity/graph/reference/provenance validation before serving",
   "derived data rebuildable and verified against full recompute; stale/partial projections not served",
   "missing artifact/document detected before opening service; availability status explicit; provenance gaps not fabricated",
   "active release consistent one per channel/scope; release history/activations restored; publication events not lost/duplicated; idempotent replay possible",
   "RPO/RTO actual measured and recorded; project targets remain provisional until tested"
  ],
  "invariants": ["INV-PUB-001", "INV-PUB-002", "INV-TMP-002", "INV-PRV-005", "INV-GOV-002"],
  "allowed_errors": ["backup_missing", "wal_gap", "checksum_mismatch", "integrity_check_failed", "artifact_missing", "stale_release", "recovery_incomplete"],
  "idempotency": {"key": "restore_run_id / release rebuild digest", "replay_same_payload": "restore/rebuild can be repeated safely; no duplicate release entries/rows", "changed": "new restore attempt log; never overwrite audit"},
  "concurrency": {"isolation": "restore to isolated empty cluster; service disabled until validation; publication activation blocked during restore", "locks": "single recovery coordinator/advisory lock; no concurrent writers", "failure": "partial restore not exposed; keep old environment/read-only; retry from backup"},
  "provenance_evidence": ["backup base/WAL timeline", "artifact archive checksums/locators", "manifest digest verification", "validation/recovery report", "missing artifact detection"],
  "required_tests": ["Stage04 PITR restore to target; release restore manifest equality", "missing required PDF/artifact detected before opening", "derived rebuild after losing projections/vectors; equality with oracle", "double restore/rebuild idempotency", "RPO/RTO measurement and reporting; production backup separate"],
  "references": ["db-v2/stage-03/recovery-model.md", "db-v2/stage-03/ADR/ADR-015-temporal-model.md", "db-v2/stage-11/decision.md"],
  "notes": "H11.1/H11.2 implemented logically; production RPO/RTO/backup not verified."
 },
}
