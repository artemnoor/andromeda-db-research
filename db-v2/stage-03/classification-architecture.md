# Классификация и таксономии

> Компоненты: `cls.taxonomy` (CLS-001), `cls.taxonomy_version` (CLS-002), `cls.taxonomy_category` (CLS-003), `cls.classification_run` (CLS-004), `cls.classification_result` (CLS-005), `cls.classification_review` (доп. история проверок); `cur.discipline_content`/`cur.plan_component`; `gov.editorial_decision`; инварианты `INV-CLS-001/002/003`, `INV-EXT-002`, `INV-UNC-001/002`, `INV-TMP-001/002`; ADR-025; Q-015/P-08.

## 1. Две таксономии: факты продукта и решение

| Аспект | `bmstu-subject-domain-16` (v1) | `taxonomy-22` (`taxonomy-22.v1`) |
|---|---|---|
| Где существует | Продукт v1.0.1: `subject_taxonomies`, `subject_taxonomy_categories` (CHECK ordinal 1..16), API `GET /api/v1/subject-taxonomies/{key}/{version}`, импорт/repair классификации, Jev prompt/модель, `subject_classification_runs/classifications` | Ingestion-контракт `backend/services/ingestion/src/andromeda/modules/disciplines/contracts/classification.py` (`TAXONOMY_VERSION="taxonomy-22.v1"`, area weights), комментарий миграции `de41afbb52c8` как legacy Andromeda taxonomy |
| Фактическое использование | Действующая классификация каталога/экземпляров планов в продукте; 16 категорий; исторические 14 915/4 240 needs_review (v3 snapshot) относятся к продуктовой классификации; текущий bundle v1.0.1 классификацию не импортирует | Отдельный ingestion/discipline area-контракт; в проверяемой БД/API v1.0.1 активных записей/потребителей не обнаружено; не является версией 16-групповой |
| Назначение (Stage 03) | **Каноническая продуктовая таксономия** для классификации содержания/плана в подтверждённых сценариях каталога/планов | Сохранить как отдельную таксономию (identity `taxonomy_key='taxonomy-22'`) для возможного ingestion/legacy сценария; не смешивать и не объявлять канонической без нового сценария/ADR |

**Решение ADR-025:** не объединять и не выбирать одну «вместо другой» искусственно. `cls.taxonomy` имеет стабильный `taxonomy_key`; `bmstu-subject-domain-16` и `taxonomy-22` — разные identity; версии принадлежат таксономии; результаты классификации всегда привязаны к `taxonomy_version_ref`. Если назначение `taxonomy-22` не подтверждено продуктом — она остаётся ограниченной/legacy-таксономией (открытое обязательство `OB-07`/Q-015), не публикуется как замена 16-групповой.

## 2. Логическая модель

- **`cls.taxonomy`:** `taxonomy_key` UNIQUE стабильный, `name`, `purpose`, `publisher_ref`, `status active/archived/unknown`; не версия.
- **`cls.taxonomy_version`:** `taxonomy_ref` + `version_label` UNIQUE; `effective_period`, `definition_digest` (хэш состава категорий/определений), `published_at`, `status draft/published/archived`; published immutable; категории принадлежат версии; новая версия → новые результаты.
- **`cls.taxonomy_category`:** `taxonomy_version_ref` + `code` UNIQUE, `name`, `definition`, `ordinal`, `parent_category_ref` (в той же версии; иерархия ациклична, cycle-check транзакционный/при публикации); `ordinal` ограничение (для 16-групповой 1..16; для другой — по её определению). `CLS-003` — VALUE_OBJECT/справочник в составе версии.
- **`cls.classification_run`:** event/запуск: `taxonomy_version_ref`, `target_scope`, `provider/model_version/method`, `prompt/algorithm_version`, `input_digest`, `started_at/finished_at`, `status started/completed/failed`, counts; immutable; rerun = новый run; complete condition (expected=classified, failed=0) для активного импорта; не перезаписывает прошлые run.
- **`cls.classification_result`:** утверждение: `target_ref` (curriculum item/content/course), `taxonomy_version_ref`, `category_refs` typed collection ≥1, `confidence` nullable 0..1 (не approval), `review_status initial classified/needs_review`, `run_ref`, `input_digest`, `method/version`, `created_at`, `status classified/needs_review/approved/rejected/superseded`; результат неизменяем; несколько результатов/категорий допустимы с обоснованием; старая классификация сохраняется.
- **`cls.classification_review`:** event проверки/решения (`result_ref`, `reviewer_ref`, `decision_ref`, `reviewed_at`, `review_status approved/rejected/needs_review`, comment); `needs_review` не переходит в `approved` без decision; история проверок append-only; `review_status`/`decision_ref` результата отражают последнее действующее решение через проекцию/связь, не переписывая исходный результат.
- **Привязка к содержанию:** `cur.discipline_content` версионируется (`content_version`, `input_digest`); классификация привязана к input_digest/версии таксономии; изменение текста/таксономии/модели → новый run/результаты; воспроизводимость по сохранённым версиям/входу/модели (INV-CLS-003).

## 3. Повторный расчёт и миграция исторических данных

- **Повторный расчёт** при изменении модели/таксономии/текста: создаёт новый `cls.classification_run` и новые `cls.classification_result` с новыми версиями; старые результаты не удаляются/не переписываются; можно сравнить/выбрать решением; активная публикация — только approved/decision + release manifest.
- **Исторические данные v3:** 14 915 результатов классификации, 4 240 `needs_review` (28,43%), 149 названий с несколькими категориями (до 15); текущий публичный bundle v1.0.1 классификацию не содержит (0 строк после импорта); snapshot v1.0.1 — 14 916/3 750 review (P-21/P-08). В Stage 03 реальная переклассификация не выполняется; `needs_review` **не публикуется как approved**.
- **План миграции (Stage 04/05):** dry-run загрузки historical classification в `cls.*` с исходной таксономией/версией/run/input_digest, сохранением `needs_review`/review_status; выборочная/полная сверка counts и источников; никакого auto-approve; unresolved/duplicate названия → `cls.classification_review`/resolution tasks; отчёт о расхождениях; только после проверки — публикация approved-результатов в release. Требования к миграции: сохранить связь с `CUR-005/006/007`/источником; не смешивать 16/22; не подменять старые результаты новыми.
- **Критерии достаточности/уверенности:** confidence не является статусом проверки; `needs_review` — явный статус; порог/правила review — редакционная политика; несколько категорий допустимы при обосновании.

## 4. Совместимость с продуктом

- `GET /api/v1/subject-taxonomies/{key}/{version}` сохраняет ответ для `bmstu-subject-domain-16/v1` (CMP-10); модель поддерживает `cls.taxonomy/version/category`.
- `subject_classification_runs/classifications` → `cls.classification_run/result/review`; `review_status/decision_ref` разделяются; `needs_review` не показывается approved; P-08/P-21/P-29/P-30/P-33 продуктовые ограничения Stage 05/06.
- Импорт/repair: используют тот же taxonomy_key/version и classified counts; новая версия/результаты не перезаписывают старые; `taxonomy-22` не добавляется в API как 16-групповая.

## 5. Проверки и ограничения

- Stage 02: `test_instances`/`test_negative_instances` (taxonomy versions, review requires decision, multiple results), `test_curriculum_item_forms`, `INV-CLS-001/002/003`; 334 passed.
- Stage 03: logical model components + schema/validator (validator checks taxonomy version FK/cycle semantics? cycle check is logical/transactional; enforced by design + Stage04/05 physical check), guard tests include schema/class? guard extension not classification but `cls.classification_review` history; negative validator `missing provenance/history` etc; prototype doesn't include classification table (documented).
- Ограничения: Q-015/taxonomy-22 назначение и миграция OPEN; 4 240 needs_review не проверены; текущий bundle не содержит классификацию; реальные модели/полные вероятности/стоимость не измерялись в Stage 03; физические cycle checks/индексы — Stage 05; production snapshot mismatch P-21.
