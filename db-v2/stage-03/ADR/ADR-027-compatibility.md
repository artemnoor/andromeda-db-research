# ADR-027 — Совместимость с продуктом и критерии перехода расширений в ядро

**Статус:** accepted_stage03_logical. **Связи:** `compatibility-matrix.csv` (20 строк), `extension-model.md` §3, `editorial-workflow.md`, P-04/P-19/P-21/P-25/P-26/P-27/P-29/P-32/P-33, REQ-A-01/A-02, H18.2.

## Контекст
Существующий продукт v1.0.1 имеет публичные GET API, POST prof-test save/resolve, React/legacy UI, CLI ingestion/proposals/publication, Directus/academic_read/sqladmin, site-editor (SQLite). Часть нового поведения исправляет ошибочную семантику (P-04/P-21/P-25/P-26/P-27/P-32), а не просто расширяет DTO. Нельзя обещать полную обратную совместимость, если она закрепляет ошибку.

## Альтернативы
1. Полная обратная совместимость любой ценой (сохранить старые поля/поведение) — закрепляет двойной учёт мест/ложный exact/устаревший snapshot/P-32; отклонено.
2. Полный разрыв контрактов без переходного слоя — дорогая миграция клиентов; отклонено.
3. **Versioned compatibility views/DTO для допустимых чтений + явные breaking/semantic изменения для ошибочных контрактов + план миграции/невосстановимых данных в compatibility-matrix.csv + критерии перехода расширений в ядро** — принято.

## Решение
Каждый существующий контракт (API release/directions/departments/programs/catalog/plans/campaigns/pools/requirements/tuition/statistics/taxonomy/prof-test/saved results/comparison/editorial CLI/site-editor/sqladmin/Directus/ingestion/publication/projections/roles/analytics) сопоставлен с каноническими данными, логическими компонентами, трансформациями, сохраняемым/изменяемым, data_to_migrate, non_automatic_recovery и Stage04 тестом. P-04: `query_kind`/aggregator обязательны, клиентская сумма запрещена; P-21: сохранённые результаты/рекомендации fail-closed при несовместимом release; P-26/27/32: retention/revoke, валидируемые refs, server digest; P-25: серверный контракт. Расширения переходят в ядро по критериям `extension-model.md` §3 (подтверждённые сценарии, общие ограничения/контракты, ADR/миграция/тесты, без дублирования ядра). P-33 (stale tests), P-29 (docs), P-30 (stale report), P-31 (site-editor defaults) — продуктовые исправления Stage05/06, не архитектурные.

## Последствия
- (+) Прозрачная миграция/совместимость; ошибки не закрепляются; Stage06 получает готовые контракты; каждый контракт имеет Stage04 проверку.
- (−) Потребуются изменения API/UI/CLI и миграция данных; не всё автоматически восстановимо (старые решения/несохранённые артефакты/release keys); продукт в Stage03 не менялся.
- Проверки: compatibility-matrix 20 rows (validator >=15), preflight; contract registry 13; negative `INVALID_SCENARIO` etc.
