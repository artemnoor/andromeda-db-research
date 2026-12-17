# Historical independent audit tests executed against remediated product

- Audit suite (immutable): research audit commit `8b179039ef55f6ce20a91ba5f6bb8393d03c1093`,
  `reproduction-tests/` (17 tests), unmodified.
- Product under test: commit `91ea1b6bb0a4df5ab4060fc0755f631302c85037` (branch
  `db-v2/physical-implementation`).
- Environment: disposable local PostgreSQL 16.12; audit harness creates its own disposable databases.
- Raw outcome: **1 passed, 16 failed in 90.78s**.

The historical suite was authored on the pre-remediation product to **demonstrate defects**.
After remediation, tests that encode buggy behavior fail because the behavior is now rejected, and
two old positive helpers omit the new mandatory receipts / cross-org grants. The product's updated
and new regression suite (43 passed, `raw-results/final-product43.txt`) covers the positive paths.
These failures are expected historical outcomes, not evidence of product regression; final
acceptance requires independent re-audition with updated tests.

| Historical test | Outcome | Reason under remediated product |
| --- | --- | --- |
| `test_p0_publication.py::test_finding_audit_p01_cross_org_manifest_leaks_data_and_bypasses_scope_checks` | FAIL | Foreign component add now rejected `permission_denied` (F-01 fixed); old test expected leak. |
| `test_p0_publication.py::test_finding_audit_p01_foreign_program_and_implementation_families_validate_but_activate_requires_owner` | FAIL | Foreign components rejected and required org scope enforced (F-01/F-02/F-04 fixed). |
| `test_p0_publication.py::test_finding_audit_p02_read_joint_implementation_omits_agreement_party_scope` | FAIL | Joint participant consent/authority now required; old test added C without C authority (F-05/F-18 fixed). |
| `test_p0_publication.py::test_finding_audit_p03_manifest_completeness_and_version_consistency_gaps` | FAIL | Completeness/coverage/provenance validation now rejects old fixture (F-03 fixed). |
| `test_p0_security.py::test_finding_audit_p0_cross_org_editor_writes_foreign_identity_and_joint_objects` | FAIL | Cross-org writes now rejected `permission_denied` (F-05 fixed). |
| `test_p0_security.py::test_finding_audit_p0_admin_grant_can_expand_to_foreign_organization` | FAIL | Foreign grant/revoke now rejected `permission_denied` (F-06 fixed). |
| `test_p0_security.py::test_finding_audit_p0_receipt_accepts_contradictory_failed_observation_and_foreign_scope` | FAIL | Contradictory/failed observation/foreign receipt rejected (`observation_not_accepted`/`permission_denied`; F-07 fixed). |
| `test_p1_concurrency.py::test_finding_audit_p1_activation_timestamp_before_lock_inverts_history` | FAIL | Old fixture `publish_release` validation fails `entry_missing_receipt:*` (new mandatory receipts, F-12 contract) before reaching old race; race fixed/tested in product tests (F-08). |
| `test_p1_concurrency.py::test_finding_audit_p1_validate_idempotency_replays_failed_result_after_manifest_change` | FAIL | Same key on changed manifest now raises `idempotency_conflict` (F-08 fixed); old test expected a stale cached failure instead. |
| `test_p1_concurrency.py::test_finding_audit_p1_activation_inflight_completes_after_revocation` | FAIL | Old fixture release validation fails `entry_missing_receipt:*` (F-12 contract) before reaching old race; activation/revoke serialization fixed/tested in product tests (F-08/F-16). |
| `test_p1_concurrency.py::test_positive_concurrent_activation_idempotency_and_rollback_retry` | FAIL | Audited synthetic helper omits accepted-fact receipts; validation fails, so subsequent activation gives `invalid_release_state`; new product positive test covers concurrent activation/rollback with receipts. |
| `test_p1_identity_temporal.py::test_finding_audit_p1_unmerge_uses_clock_not_effective_at_for_redirect` | FAIL | B editor without authority on A target now rejected `permission_denied` at merge setup (F-05); F-09 redirect `effective_at` verified by new product test with both-org grants. |
| `test_p1_identity_temporal.py::test_positive_temporal_identity_overlap_unknown_and_reciprocal_merge` | FAIL | Reciprocal merge helper used A-only decision per side; F-05 now requires decisions/authority for both affected orgs (`rejected:permission_denied`). |
| `test_p1_reproducibility.py::test_finding_audit_p1_fresh_import_release_digest_is_not_reproducible` | FAIL | Digests are now equal across fresh imports (`64649932…`); old test asserted inequality (F-11 fixed). |
| `test_m3_import_audit.py::test_real_bmstu_import_roundtrip_control_rows_and_fresh_clone_hash_issue` | FAIL | Audit test hardcodes pre-remediation CRLF hashes; pinned hashes now match LF git blobs (F-10 fixed). |
| `test_m3_deploy_recovery.py::test_pg_dump_restore_preserves_release_and_reads` | FAIL | Old helper publishes BMSTU import without receipts; validation now requires receipts (F-12 contract); backup/restore passes in product `test_m6_recovery.py`. |
| `test_m3_deploy_recovery.py::test_guard_rejects_unsafe_targets` | PASS | Positive migration target guard remained compatible. |
