# Stage 05.1 — Independent Implementation Audit

Независимая техническая приёмка физической реализации академического ядра Andromeda DB 2.0
(`backend/db_v2/`) на коммитах:

- Product: `artemnoor/andromeda` → `8d1da8f27a59a0ac05ca9dd5e997f64234e4b69a`
  (ветка `db-v2/physical-implementation`);
- Research: `artemnoor/andromeda-db-research` → `57061821a54746625c260dff1893359045d4bb8e`
  (ветка `db-v2/stage-05-physical-implementation`, база аудита);
- Сравнение с DB 1.0: `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`;
- Принятый Stage 04.3: `49935b7e229d0e0b28e0c9fad668b2a23b7f28e2`.

Аудит выполнен на чистом клоне в изолированном контуре PostgreSQL **16.12**
(`server_version_num = 160012`), только синтетические/разрешённые публичные данные.
Production не опрашивался; исходная реализация, её миграции и DB 1.0 не изменялись.

## Итоговое решение

**NO-GO для Stage 05.1 в текущем виде. NO-GO для Stage 05.2/05.3 и production.**
Условие повторной приёмки — устранение подтверждённых блокирующих дефектов F-01…F-08
(публикация/межорганизационная безопасность/целостность квитанций/конкурентность) и
повторный независимый прогон. Подробности — в [`GO-NO-GO.md`](GO-NO-GO.md),
[`audit-report.md`](audit-report.md), [`findings.csv`](findings.csv),
[`acceptance-matrix.csv`](acceptance-matrix.csv).

## Ключевые результаты

| Проверка | Результат |
| --- | --- |
| Повтор существующих 25 тестов (clean clone, PG16.12) | **25 passed / 0 failed / 0 skipped** (135.44 s) |
| Независимые тесты аудита | **17 passed / 0 failed / 0 skipped** (71.79 s) |
| Физическая схема | 8 схем, 79 таблиц + 1 view, 153 функции (93 SECURITY DEFINER), 79/79 RLS, 0 табличных/колоночных прав прикладных ролей, 0 PUBLIC EXECUTE, 0 SECURITY DEFINER без `search_path = pg_catalog, pg_temp` |
| Импорт МГТУ | 410 source rows → 389 canonical, 412 observations, 21 quarantine (`missing_program_reference`), 390 external ID, 2 таксономии (16+22=38), round-trip 1096/0 |
| Первый выпуск | 1479 entries; в независимом чистом импорте digest отличается от опубликованного `98f78294…` (F-11) |
| P0.1 (foreign components) | **CONFIRMED** — F-01 |
| P0.2 (неполный `release_required_orgs`) | **CONFIRMED** — F-02 |
| P0.3 (неполнота/несовместимость манифеста) | **CONFIRMED** — F-03 |
| Дополнительно | Подтверждены F-04…F-14, F-18; статические риски F-15…F-17, F-19; 2 утверждения предыдущего агента опровергнуты |
| Backup/restore | Независимый `pg_dump`/`pg_restore` — PASS |
| Производительность 1479 entries | validate ≈1.05–1.18 s, activate ≈0.96–1.08 s, read ≈0.68 s, verify ≈1.09 s; рост 1679→3079 entries: 1.40→3.04 s (суперлинейный риск F-14) |

## Состав каталога

| Артефакт | Назначение |
| --- | --- |
| [`audit-plan.md`](audit-plan.md) | План независимого аудита M0–M4, методы, границы |
| [`audit-report.md`](audit-report.md) | Полный отчёт: входной контроль, безопасность, целостность, импорт, конкурентность, физическая модель, производительность, выводы |
| [`findings.csv`](findings.csv) | 26 записей: CONFIRMED / STATIC_RISK / REFUTED / KNOWN_LIMITATION / BLOCKED |
| [`acceptance-matrix.csv`](acceptance-matrix.csv) | 21 условие приёмки Stage 05.1 с PASS/FAIL/PARTIAL/BLOCKED |
| [`function-access-registry.csv`](function-access-registry.csv) | Реестр 78 экспортируемых SECURITY DEFINER функций: роли, операция, область, проверка, обходы |
| [`remediation-plan.md`](remediation-plan.md) | Компактный план минимальных исправлений для DeepSeek |
| [`GO-NO-GO.md`](GO-NO-GO.md) | Решение и условия повторной приёмки |
| [`REPRODUCE.md`](REPRODUCE.md) | Команды независимого воспроизведения |
| [`reproduction-tests/`](reproduction-tests/) | Постоянные независимые тесты (`auditlib.py`, `conftest.py`, `test_*.py`) |
| [`raw-results/`](raw-results/) | Сырые результаты: pytest, inventory, performance, pinned-source, ORM parity |

## Проверенные и опровергнутые утверждения

Подтверждены: 79 таблиц/153 функции/93 SECURITY DEFINER/RLS/0 прав/25 тестов/410→389/21 quarantine/390 external ID/1096 round-trip/1479 entries/backup-restore.
Опровергнуты: универсальная оценка «валидация 1479 записей — десятки секунд» (на независимом стенде ≈1.05–1.18 s; REFUTED-01) и утверждение «расхождений ORM/фактической БД не выявлено» (ORM не содержит 187 CHECK, 126 индексов и большинства UNIQUE; REFUTED-02 → F-13).

## Воспроизведение

См. [`REPRODUCE.md`](REPRODUCE.md). Для независимого прогона достаточно PostgreSQL 16.12 binaries
и Python 3.11 с зависимостями продукта; тесты создают собственный одноразовый кластер и не
используют production/секреты.
