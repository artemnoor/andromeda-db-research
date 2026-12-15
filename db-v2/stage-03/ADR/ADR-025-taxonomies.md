# ADR-025 — Две таксономии 16/22: сохранить раздельно, не объединять

**Статус:** accepted_stage03_logical. **Связи:** `classification-architecture.md`, Stage02 `curriculum-model.md` §6, Q-015, P-08, REQ-CLS-01/02/03, ADR-013, ADR-024.

## Контекст
В Stage 02/продукте сосуществуют:
- **16-групповая `bmstu-subject-domain-16` v1**: таблицы `subject_taxonomies/categories` (CHECK ordinal 1..16), API `/api/v1/subject-taxonomies/{key}/{version}`, импорт/repair и Jev-классификация каталога/планов; исторические 14 915/4 240 needs_review.
- **22-областная `taxonomy-22.v1`**: ingestion-контракт `backend/services/ingestion/src/andromeda/modules/disciplines/contracts/classification.py` (area weights), комментарий legacy-миграции `de41afbb52c8`; активных записей/потребителей в проверяемой БД/API v1.0.1 не обнаружено.
Это разные таксономии, не версии одной. Смешивать их нельзя.

## Альтернативы
1. Объединить/считать 22 версией 16 — искажает смысл/ordinal/категории; отклонено.
2. Выбрать только одну и удалить другую — потеря возможного ingestion/legacy сценария и истории; отклонено.
3. **Сохранить обе как отдельные `cls.taxonomy` identity/версии; 16 — каноническая продуктовая для подтверждённых сценариев; 22 — отдельная/legacy до подтверждения назначения; миграция исторических классификаций — Stage04/05** — принято.

## Решение
`cls.taxonomy.taxonomy_key` стабилен (`bmstu-subject-domain-16` и `taxonomy-22` раздельно); версии принадлежат таксономии; категории принадлежат версии; результаты классификации привязаны к версии; `needs_review` не auto-approved; реальная переклассификация сейчас не выполняется. План миграции: dry-run historical 14 915/4 240 с сохранением таксономии/статусов/связей/источников, выборочная проверка, resolution задачи, без публикации needs_review как approved. Если 22 не подтверждается продуктом — остаётся ограниченной/архивной, не заменяет 16.

## Последствия
- (+) Семантика/история сохранены; нет ложного смешения; продуктовая API совместимость; открытая неопределённость явно зафиксирована (Q-015/OB-07).
- (−) Назначение taxonomy-22 и миграция остаются открытыми; реальная классификация/historical данные требуют Stage04/05.
- Проверки: логическая модель `cls.taxonomy/version/category/result/review`; validator taxonomy/requirements; compatibility CMP-10; Stage02 334 tests; negative review status; Stage04 dry-run plan.
