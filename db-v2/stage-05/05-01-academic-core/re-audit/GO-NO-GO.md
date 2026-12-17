# GO / NO-GO — Stage 05.1.1 independent re-audit

## Решение

- **Stage 05.1 (изолированный академический контур): NO-GO.**
- **Stage 05.2/05.3: NO-GO** (отдельное решение; зависимости не готовы; Stage 05.2 не начинался).
- **Production: NO-GO / BLOCKED-01** (production не опрашивался; parity/PITR/RPO/RTO требуют отдельного разрешённого контура).

## Основание

Product `91ea1b6bb0a4df5ab4060fc0755f631302c85037`, research base `69530c7ea92b43dd23d1712ee0dcd809e3e03231`, PostgreSQL 16.12. Повторная проверка подтвердила существенный прогресс (15/19 F-находок VERIFIED_FIXED, 43/43 продуктовых тестов, 19/19 независимых тестов/характеризаций, воспроизводимый импорт 1459 receipts, чистый deploy/upgrade), но выявила подтверждённые блокирующие остаточные дефекты:

1. **NF-06 (P0, F-05 residual):** A-only редактор всё ещё может:
   - зарегистрировать внешний идентификатор в своей области с subject чужой организации B;
   - создать implementation для своей программы со ссылкой на education_standard B;
   - создать joint_agreement для своей программы со ссылкой на document_edition B.
   Это нарушает P0-требование межорганизационной изоляции и acceptance criterion F-05.
2. **NF-04 (P0, migration/legacy):** после 0005→0006 legacy-выпуски получают `legacy_undeclared`, но их сохранённые `content_digest` несовместимы с новым `manifest_content` (исключение `recorded_at`), поэтому `verify_release` сообщает `entry_digest_mismatch` для всех записей; non-draft legacy-выпуски нельзя переобъявить (`release_immutable`) или перевалидировать (`invalid_release_transition`); draft с entries также нельзя перевалидировать. Нормативный путь обработки `legacy_undeclared` для ранее сформированных/валидированных/активированных выпусков отсутствует.
3. **NF-01 (P1, F-03 residual):** bounded criteria произвольны и не проверяются на соответствие составу манифеста — срез может ложно описывать свой охват и проходить validation.
4. **NF-02 (P1, F-03 residual):** full snapshot партнёра B совместной программы не включает зависимое направление A; full-выпуск B не проходит closure.
5. **NF-03 (P1):** `pub.set_release_coverage` проверяет только `scope_org_id`, а не все `release_required_orgs`; A-only редактор меняет coverage смешанного A+B черновика без прав на B.
6. **NF-05 (P1, F-17 residual):** неоднозначный legacy claim с двумя organization scopes при backfill молча получает один `organization_id` и не попадает в отчёт как unresolved.
7. **NF-07 (P1, F-15 residual):** `split_identity` принимает существующий active identity ID как target и переиспользует старый ID.
8. **NF-08 (P2, F-08 residual):** `validate_release` idempotency digest не включает `coverage_criteria`; смена criteria при том же ключе возвращает устаревший кэш без `idempotency_conflict`.

## Что подтверждено и не является блокером

- Точные SHA, границы diff (только `backend/db_v2/**` + `.gitattributes`), неизменность `0001…0005`, чистый deploy 6 миграций, повторный no-op, guard, schema fingerprint.
- 43/43 продуктовых тестов независимо; 79 таблиц + 1 view, 170 функций, 102 SECURITY DEFINER с безопасным search_path, 79/79 RLS enabled, 0 прав прикладных ролей, 0 PUBLIC EXECUTE, owner `andromeda_db2_owner`.
- F-01, F-02, F-04, F-06, F-07, F-08 (исходные сценарии), F-09, F-10, F-11, F-12, F-13 (SQL-authority contract), F-14 (линейный benchmark), F-16, F-18, F-19 — VERIFIED_FIXED.
- Реальный импорт: 1459 claims / 1459 evidence / 1459 accepted receipts, все 1459 проходят `prv.assert_receipt` и полную цепочку; 9 видов компонентов трассированы до исходной строки; `manifest_digest=64649932…` воспроизводится; LF/CRLF контракт соблюдён.
- F-14 benchmark: validate 4.42/5.02/5.05 s, manifest build 3.52/6.02/15.31 s, activate 2.56/3.19/4.95 s, read 1.09/1.58/2.09 s для 1479/3479/10479 entries.
- KL-01 (commit-time visibility), KL-02 (owner/DBA bypass, сетевое окно, login/SSO/TLS/outbox), KL-03 (T45, taxonomy-22 history, 21 quarantine) — ACCEPTED_LIMITATION; BLOCKED-01/02 — BLOCKED. Они не являются автоматическими блокерами локальной реализации следующего модуля, но production остаётся NO-GO.

## Условия повторного рассмотрения

1. Устранить NF-06 (все три вектора + регрессионные тесты), NF-04 (миграционная совместимость legacy-выпусков и нормативный путь coverage/revalidation без удаления истории), NF-01/NF-02 (полнота/критерии bounded и full snapshot совместных зависимостей), NF-03 (полный scope `set_release_coverage`), NF-05 (fail-closed ambiguous backfill), NF-07 (новые ID split), NF-08 (полный idempotency payload).
2. Повторить независимый прогон 43 продуктовых тестов + обновлённый набор повторной приёмки на PostgreSQL 16.12, включая миграцию representative legacy-состояний и два fresh import.
3. После закрытия — отдельное решение GO/CONDITIONAL GO для Stage 05.1 и отдельное решение о допуске к Stage 05.2. До этого Stage 05.2 не начинать; product-ветку и `main` не изменять.
