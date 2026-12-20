"""Append an independently assessed column set to both frozen 0017 matrices.

python matrix.py NEW_DIR
The first columns remain literal historical records. File names in older
columns are relative to the stage that wrote that column.
"""

import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE / "0017"
CURRENT = HERE / "sdk-18"

# Each assessment references exported results plus optional unique pytest names.
AC = {
    1: (
        "Границы сверены по двум парам клонов. Изменения продукта только в backend/db_v2. Сверены 36 файлов до 0011, 14 из 0012, 5 из 0013, 2 из 0014, 4 из 0015, 2 из 0016 и 5 из 0017.",
        "results/run.json results/schema.json verification.md",
        "",
    ),
    2: (
        "Чистая установка 0001–0017 на PostgreSQL 16.12. Режим production, внешний адрес и неверное имя отклоняются.",
        "results/schema.json",
        "test_migration_repeat_and_guard",
    ),
    3: (
        "Один head 0017_temporal_basis. Повтор без изменений, откат при взаимной блокировке, пересчёт плана и одновременное обновление проверены. Отпечатки схем совпали. Проверен wheel.",
        "results/schema.json results/checks.json initial/deadlock-cda2e91.json comparisons/cases-migration.json",
        "test_clean_deploy_reproducible_schema_and_repeat_migration test_upgrade_retries_whole_transaction_after_deadlock test_two_upgrades_wait_for_the_same_migration_plan test_retry_limit_and_nonrecoverable_states",
    ),
    4: (
        "До установки дополнительных деклараций 89 таблиц с RLS, 13 представлений, 321 функция, из них 135 SECURITY DEFINER. Прямых грантов таблиц, колонок и последовательностей у прикладных ролей нет.",
        "results/schema.json",
        "test_schema_models_and_security_posture",
    ),
    5: (
        "Сверены типы, ключи, ограничения и индексы. Установленные версии попадают в метаданные. Контроль обнаруживает намеренное расхождение. Триггеры и права проверяются средствами PostgreSQL.",
        "results/schema.json results/suites.json",
        "test_orm_schema_contract_authority_and_alembic_guard test_orm_includes_installed_versions_and_detects_real_drift test_old_and_new_draft_entries_keep_exact_replay_and_duplicate_checks",
    ),
    6: (
        "Пройдены организационные версии, циклы, отношения и изменение участников. Правки соглашения сохраняют исходный выпуск.",
        "results/suites.json",
        "test_administrative_cycles_temporal_and_concurrent test_late_role_preserves_published_agreement test_published_agreement_upgrade_and_copy_after_new_scope",
    ),
    7: (
        "Обе таксономии, стандарты, направления, программы и реализации. Проверены окно участия, совместная реализация и отдельные реальные срезы.",
        "results/import.json results/slices.json",
        "test_known_standard_and_joint_program_implementation test_joint_program_sets_membership_periods test_two_signer_windows_and_a_separate_direct_role",
    ),
    8: (
        "Получены 1459 проверенных цепочек и квитанций. В basis-v2 нет неклассифицированных значений. У структурных данных собственное основание.",
        "results/import.json results/checks.json",
        "test_sealed_evidence_contract test_no_receipt_without_support",
    ),
    9: (
        "Версии, владельцы, области, предикаты, содержание, источники и решения проверены для встроенных путей и расширений. Подтверждены закрытие, REUSE, возобновление, ручные правки и точные байты файлов. Работа с dict_row и отказ от вложенного завершения проверены для обеих ролей. В общей БД совпадают метки поставок, но различается владелец источника. Для гербария проверено точное соответствие всех 30 квитанций восьми версиям. Идентификатор владельца сопоставляется как UUID.",
        "ac09.md results/ac09.json results/import.json results/checks.json comparisons/cases-0014.json initial/file-observations.json comparisons/trails.json comparisons/cases-files.json comparisons/cases-0016.json comparisons/cases-pilot.json comparisons/cases-shared.json domain-review.md",
        "test_same_bytes_different_observation_cannot_replay test_atomic_named_file_set_replays_across_order_and_shared_bytes test_file_input_cannot_substitute_bytes_on_an_old_artifact test_file_observation_shared_between_distinct_attempts test_captured_file_evidence_and_conflicting_edition test_primary_evidence_replay_keeps_the_selected_link test_previous_primary_receipts_are_not_rewritten_or_guessed test_bundle_transaction_coverage test_physical_effects_and_distinct_input_count test_pinned_resume_after_committed_quarantine test_unattached_bmstu_then_recovery test_bound_correction_and_new_item_match_effects_and_seal test_failed_0012_reuse_recovers_the_same_receipts_after_upgrade test_claim_finish_replay_with_mapping_rows test_describe_preserves_cursor_rows test_finish_during_open_writer_fails_without_waiting test_same_source_label_has_distinct_evidence test_shared_library test_one_decision_per_file_and_late_delivery_replay test_bound_writer_matches_normalized_organization test_bundle_preserves_both_links_and_exact_receipt_membership",
    ),
    10: (
        "Материализация всех встроенных путей split и декларативного типа. Перекодировка, история ветвления, области, повтор, обновление и конфликт старых снимков проверены. Уточнён порядок записи кодов. Для разделения равнозначные представления одного UUID совпадают. Одиночный исходный код можно сохранить и как ключ, и как ссылку. Добавление связи не меняет прежние версии.",
        "ac10.md ac10-proof.json initial/transactions.json results/checks.json comparisons/cases-0014.json comparisons/cases-0016.json comparisons/cases-shared.json",
        "test_direct_and_recode_agree_on_periods test_only_overlapping_rows_determine_the_conflict_owner test_long_acyclic_lineage_has_no_arbitrary_cutoff test_latest_applied_pointer_is_separate_from_effective_time test_all_split_domains_and_replay test_split_joint_paths_and_revocation test_stale_recode_must_retry test_nested_split_history test_ac10_upgrade test_recode_respects_predecessor_knowledge_time test_split_normalizes_equivalent_uuid_spellings test_one_column_as_business_key_and_link test_add_relationship_without_changing_original_header",
    ),
    11: (
        "Интервалы [начало, конец), явная открытость и неизвестность. Выбор по дате, ретроисправление, поздний COMMIT, часовые пояса и сохранённый состав. Список квитанций и их связи с утверждениями сверяются независимо от текущей пригодности. Проверены замены, конкурирующие ветви и отзыв связей.",
        "results/suites.json results/restore.json comparisons/cases-0016.json comparisons/cases-pilot.json",
        "test_late_commit_and_proof test_0008_taxonomy_original_writer_zone test_upgrade_partial_correction_and_historical_proof test_non_adjacent_transitive_replacements_preserve_earlier_snapshots test_relation_timed_replacement test_academic_receipt_must_apply_to_release test_transitive_receipt_correction_uses_the_same_date_as_the_reader test_sealed_receipt_ids_survive_withdrawal_and_new_evidence test_pre_0017_receipt_set_is_irrecoverable test_late_commit_does_not_change_frozen_receipt_membership test_cycle_guard_uses_both_axes_and_displacement test_future_replacement_cannot_be_withdrawn_before_recording test_future_receipt_cannot_be_withdrawn_before_recording test_empty_legacy_interval_cannot_displace_a_predecessor",
    ),
    12: (
        "Проверены роли, срок, области, отзыв до отправки, границы возможности отзыва и межорганизационная изоляция.",
        "results/scope.json results/checks.json",
        "test_access_matrix_full_fail_closed_and_direct_sql test_revoke_serializes_handoff_but_cannot_recall_bytes",
    ),
    13: (
        "Обход 108 прикладных функций, 156 пар функция и роль, 525 исходов. Положительные и предметные сценарии дополняют проверку общих границ.",
        "review.md results/schema.json results/scope.json",
        "test_nf06_dependency_inventory test_registered_kind_codes_and_matches_follow_its_own_channel test_inline_scalars_match_the_published_truth_table_and_transaction_key",
    ),
    14: (
        "Проверены точное множество, граф зависимостей между каналами, покрытие фактов и повторное вычисление оснований. Старый снимок черновика не запечатывается. Ссылки всех 21 видов академических записей и три предметные даты сверены до и после обновления.",
        "review.md results/domains.json initial/probes.json",
        "test_adjacent_validity_full_and_exact test_bounded_only_follows_selected_roots test_stale_manifest_never_seals_a_different_set test_upgrade_preserves_every_academic_dependency test_invalid_edge_is_not_an_empty_set test_domain_point_read_checks_a_leaf_even_with_no_dependencies",
    ),
    15: (
        "Состав владельцев проверяется для всех операций. История участников и разрешения партнёров проверены при изменении состава.",
        "results/campus.json results/checks.json",
        "test_remediation_f02_required_orgs_is_complete_and_authorizes_all_routes test_missing_partner_diagnostics_require_authority",
    ),
    16: (
        "Решение на конкретный выпуск и состав. Прежняя история, откат, отзыв, активация и события проверены.",
        "results/campus.json results/restore.json results/checks.json",
        "test_decision_target_set_activation_and_retraction test_decision_cannot_approve_different_release",
    ),
    17: (
        "Отдельные соединения, идемпотентность, запись и закрытие, отзыв и активация. Устаревший снимок получает явный конфликт. Сценарии до исправления сохранены.",
        "initial/transactions.json results/suites.json results/checks.json",
        "test_two_transactions_split_same_source test_effect_transaction_and_finish_serialization test_stale_registration_must_retry test_long_reader_does_not_block_installing_an_unrelated_type",
    ),
    18: (
        "МГТУ. Контрольные итоги и digest набора и состава сохранены. Отдельно проверены повторы, другой ключ и 1096 обратных преобразований.",
        "results/import.json results/ac09.json initial/baseline/import.json",
        "test_real_import_counts_quarantine_idempotency_and_roundtrip",
    ),
    19: (
        "Логическое восстановление, смешанные версии доказательств, новый повтор после восстановления и физический PITR на loopback.",
        "restore-extension.md results/restore.json results/pitr.json",
        "test_pg_dump_restore_preserves_release_verification test_restore_extension",
    ),
    20: (
        "Измерены сборка, проверка, активация, чтение, рост схем, объём и WAL. Нагрузки и ограничения описаны отдельно.",
        "performance.md results/benchmark.json results/large.json results/fleet.json results/growth.json comparisons/universities.json comparisons/paired-0017.json comparisons/lookups-0017.json comparisons/dependencies.json",
        "test_remediation_f14_publication_scaling_over_10k_entries test_catalog_growth test_fresh_manifest_entry_probes_are_bounded",
    ),
    21: (
        "Декларативный тип, новая связанная таблица, одновременные поставщики, составные ключи, частичное обновление, повторное разрешение ссылок и 21 шаг инструкции проверены без правок Academic. Предметные инварианты по-прежнему требуют явной проверки. Три типа в одном пакете, ссылки между таблицами и внутри иерархии, общий столбец, явное и автоматическое сопоставление проверены в SDK dev18.",
        "review.md domains.md verification.md final-review.md results/checks.json results/domains.json results/run.json comparisons/onboarding.json comparisons/quality.json comparisons/cases-0014.json comparisons/feed.json comparisons/trails.json new-type.md architecture.md comparisons/cases-0016.json comparisons/cases-pilot.json domain-review.md comparisons/cases-shared.json comparisons/cases-draft.json",
        "test_add_another_table_cli test_add_table_after_publication_keeps_original_bindings test_link_lists_and_versioned_links_preserve_supplier_identity test_key_plus_an_absent_optional_link_needs_explicit_field test_same_bytes_for_preview_and_write_after_path_replaced test_optional_only_schema_requires_a_nonempty_object test_two_sources_can_reuse_a_layout_and_link_the_right_objects test_generate_and_check_an_evidence_map_without_exposing_rows test_reference_array_to_qualified_and_earlier_unqualified_keys test_installed_wheel test_domains test_compose_ordinary_tables_then_publish_and_replay test_refuse_skips_duplicates_partial_and_order_drift test_additive_package_corrections_and_new_rows_replay test_short_field_names_in_import_reuse_and_publication test_load_books_without_rewriting_shelves_and_correct_one_book test_paired_registry test_typed_delivery_and_publication_keep_application_row_factory test_source_columns_form_one_key test_key_and_foreign_key_share_a_column test_known_and_revised_rows_stay_separate test_save_private_projection_and_verify_each_retry test_one_decision_per_file_and_late_delivery_replay test_competing_replacements_are_visible_but_not_publishable test_replacement_is_transitive_across_shorter_windows test_repeatable_read_must_retry_a_concurrent_relation_change test_preview_is_deterministic_and_exact test_tree_in_any_row_order_and_source_dates test_generate_or_require_an_explicit_mapping test_empty_root_and_malformed_input_give_actionable_diagnostics test_bad_definition_or_rows_leave_no_partial_draft test_bundle_preserves_both_links_and_exact_receipt_membership",
    ),
}

# These are local dispositions. A link to AC-xx means its tests and artifacts
# above were rerun. No historical assessment or external prerequisite changes.
FINDINGS = {
    "F-01": (
        "LOCAL",
        15,
        "Манифест с чужим компонентом отклоняется. Положительный выпуск читается.",
        "test_remediation_f01_foreign_components_rejected_from_release",
    ),
    "F-02": (
        "LOCAL",
        15,
        "Проверяются текущие и прежние участники A+B, включая смену заявленного состава.",
        "test_nf03_all_existing_and_declared_organizations_must_authorize",
    ),
    "F-03": (
        "LOCAL",
        14,
        "Проверены соседние версии и точная выборка по дате.",
        "test_adjacent_validity_full_and_exact",
    ),
    "F-04": (
        "LOCAL",
        15,
        "Соглашение и транзитивный состав партнёра входят в проверку.",
        "test_nf02_partner_closure_and_sealed_policy",
    ),
    "F-05": (
        "LOCAL",
        13,
        "Проверены межорганизационные ссылки в прикладном контуре и повтор.",
        "test_remediation_f05_cross_org_writes_blocked_and_authorized_joint_allowed",
    ),
    "F-06": (
        "LOCAL",
        12,
        "Границы грантов проверены на допустимых и отклонённых операциях.",
        "test_remediation_f06_grant_scope_boundaries",
    ),
    "F-07": (
        "LOCAL",
        9,
        "Проверки области, канонической версии и supports пройдены.",
        "test_remediation_f07_receipt_integrity_and_checked_reads",
    ),
    "F-08": (
        "LOCAL",
        17,
        "Параллельная валидация, активация, отзыв и новый критерий при повторе проверены.",
        "test_remediation_f08_activation_blocked_by_inflight_revocation",
    ),
    "F-09": (
        "LOCAL",
        10,
        "После unmerge сохранены правки цели и время действия перенаправления.",
        "test_remediation_f09_unmerge_uses_effective_at_for_redirect",
    ),
    "F-10": (
        "LOCAL",
        18,
        "Закреплённое содержимое и контроль изменений исходного набора сохранены.",
        "test_tampered_pinned_source_is_rejected",
    ),
    "F-11": (
        "LOCAL",
        18,
        "Две чистые загрузки и повтор с тем же результатом подтверждены.",
        "test_remediation_f11_f12_two_fresh_imports_are_reproducible_with_receipts",
    ),
    "F-12": (
        "LOCAL",
        8,
        "1459 цепочек и 897 структурных записей. Состав покрытия проверяется отдельно.",
        "test_sealed_evidence_contract",
    ),
    "F-13": (
        "LOCAL",
        5,
        "Проверка физических инвариантов обнаруживает расхождение в установленном расширении.",
        "test_orm_includes_installed_versions_and_detects_real_drift",
    ),
    "F-14": (
        "LOCAL",
        20,
        "Бюджет на 10479 проверен. Цена одиночной и пакетной записи показана отдельно.",
        "test_remediation_f14_publication_scaling_over_10k_entries",
    ),
    "F-15": (
        "LOCAL",
        10,
        "После split доступна предметная запись у всех встроенных видов и зарегистрированных расширений.",
        "test_all_split_domains_and_replay test_split_extension_module_and_history",
    ),
    "F-16": (
        "LOCAL",
        12,
        "Передача данных и отзыв прав сериализованы до фактической отправки.",
        "test_revoke_serializes_handoff_but_cannot_recall_bytes",
    ),
    "F-17": (
        "LOCAL",
        9,
        "Происхождение проверено для новых и спорных старых записей.",
        "test_nf05_already_backfilled_claim_review",
    ),
    "F-18": (
        "LOCAL",
        6,
        "Сроки участия партнёров и обязательный охват совместной программы проверены.",
        "test_joint_program_sets_membership_periods",
    ),
    "F-19": (
        "LOCAL",
        18,
        "LF, CRLF и контроль подмены закреплённого набора.",
        "test_remediation_f10_f19_pinned_source_lf_crlf_and_portability",
    ),
    "REFUTED-01": (
        "REFUTED",
        20,
        "Универсальная оценка времени по одному набору по-прежнему не следует из измерений.",
        "",
    ),
    "REFUTED-02": (
        "REFUTED",
        5,
        "Проверка физического контракта не означает взаимозаменяемость ORM, SQL и триггеров.",
        "",
    ),
    "KL-01": (
        "LIMIT",
        11,
        "Для прежних данных без сохранённого снимка неизвестно, какой набор был виден.",
        "test_late_commit_and_proof",
    ),
    "KL-02": (
        "LIMIT",
        12,
        "Ранее отправленные байты, внешние сети, кэши и действия DBA вне доказательства.",
        "test_revoke_serializes_handoff_but_cannot_recall_bytes",
    ),
    "KL-03": (
        "LIMIT",
        18,
        "Набор МГТУ ограничен закреплённым срезом. T45 и полный перенос исторических данных остаются отдельными задачами.",
        "",
    ),
    "BLOCKED-01": (
        "PARTIAL",
        19,
        "Пройден локальный PITR с WAL. Удалённая инфраструктура и производственная эквивалентность не проверялись.",
        "",
    ),
    "BLOCKED-02": (
        "PARTIAL",
        7,
        "ИТМО и УрФУ представлены срезами. Полных корпусов и реального межвузовского договора в эксперименте нет.",
        "test_real_slices",
    ),
    "NF-01": (
        "LOCAL",
        14,
        "Свободный текст и расхождение точного состава отклонены.",
        "test_nf01_invalid_criteria_are_atomic",
    ),
    "NF-02": (
        "LOCAL",
        14,
        "Полный состав включает направление и зависимости партнёра.",
        "test_nf02_partner_closure_and_sealed_policy",
    ),
    "NF-03": (
        "LOCAL",
        15,
        "Организация A не может поменять выпуск A+B без полномочий B.",
        "test_nf03_all_existing_and_declared_organizations_must_authorize",
    ),
    "NF-04": (
        "LOCAL",
        19,
        "Сохранены пять исторических выпусков МГТУ, преемственность и откат при ошибке. Граница KL-01 остаётся.",
        "test_nf04_nf05_0005_bmstu_legacy_history",
    ),
    "NF-05": (
        "LOCAL",
        9,
        "Для спорной связи сохранены кандидаты, требуется явное решение.",
        "test_nf05_already_backfilled_claim_review",
    ),
    "NF-06": (
        "LOCAL",
        10,
        "Проверены субъект, издатель, свидетельство, соответствие и история перенаправления.",
        "test_nf06_match_checks_target_candidate_and_evidence",
    ),
    "NF-07": (
        "LOCAL",
        10,
        "Права на источник и цель перепроверяются и при повторной материализации.",
        "test_split_typed_organization_requires_both_scopes_even_on_replay",
    ),
    "NF-08": (
        "LOCAL",
        17,
        "Эквивалентная выборка допускает повтор. При новом критерии нужен новый ключ.",
        "test_nf01_nf08_exact_set_difference_replay_and_conflict",
    ),
    "IA-01": (
        "LOCAL",
        14,
        "Полный выпуск задаётся датой и областью. Заменяются только покрытые исправлением дни.",
        "test_partner_window test_upgrade_partial_correction_and_historical_proof",
    ),
    "IA-02": (
        "LOCAL",
        9,
        "Повтор закрытой попытки, согласованность журнала, карантин, возобновление и конфликты проверены.",
        "test_terminal_replay test_repeatable_read_cannot_seal_stale_queue",
    ),
    "IA-03": (
        "LOCAL",
        17,
        "Обычный, обратный, перемешанный и повторный прогоны сверены по каждому имени. Подтверждение на отдельных кластерах.",
        "",
    ),
    "IA-04": (
        "LIMIT",
        11,
        "Для новых выпусков сохранены состав и основание. Исторический снимок старых транзакций и неизвестные зоны не изобретаются. Состав квитанций фиксируется с 0017. Для более ранних проверок соответствующий признак ложен.",
        "test_late_commit_and_proof test_0008_taxonomy_original_writer_zone test_pre_0017_receipt_set_is_irrecoverable test_late_commit_does_not_change_frozen_receipt_membership test_sealed_receipt_ids_survive_withdrawal_and_new_evidence",
    ),
}


def build(out):
    def result(stem):
        return json.loads(
            (CURRENT / "results" / f"{stem}.json").read_text(encoding="utf-8-sig")
        )

    tests = {
        node.split("::")[-1].split("[")[0] for node in result("collection")["tests"]
    }
    for job in result("checks").values():
        tests.update(t.split("[")[0] for t in job["tests"])
    tests.update(result("positive"))

    def relative(ref):
        if ref.startswith(("results/", "comparisons/")) or ref in (
            "performance.md",
            "verification.md",
            "domain-review.md",
        ):
            return ref
        return "../" + ref

    ac = {
        f"AC-{i:02}": (
            "PASS_LOCAL",
            why,
            " ".join(relative(r) for r in evidence.split()),
            names,
        )
        for i, (why, evidence, names) in AC.items()
    }
    findings = {
        k: (status, why, f"acceptance.csv#AC-{n:02}", names)
        for k, (status, n, why, names) in FINDINGS.items()
    }
    for name, updates in (("acceptance.csv", ac), ("findings.csv", findings)):
        with (OLD / name).open(encoding="utf-8-sig", newline="") as src:
            data = list(csv.DictReader(src))
        if {r["id"] for r in data} != set(updates) or len(data) != len(updates):
            raise ValueError(f"{name} historical ID drift")
        for r in data:
            status, why, refs, names = updates[r["id"]]
            missing = set(names.split()) - tests
            if missing:
                raise ValueError(f"{r['id']} missing {sorted(missing)}")
            for ref in refs.split():
                if ref.startswith("acceptance.csv#"):
                    if ref.split("#")[1] not in ac:
                        raise ValueError(ref)
                elif not (CURRENT / ref).is_file():
                    raise FileNotFoundError(ref)
            r.update(
                assessment_sdk18=status,
                reason_sdk18=why,
                evidence_sdk18=refs,
                tests_sdk18=names,
            )
        with (out / name).open("x", encoding="utf-8", newline="") as dest:
            w = csv.DictWriter(dest, fieldnames=list(data[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(data)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    target = cli.parse_args().out
    target.mkdir(parents=True, exist_ok=False)
    build(target)
