# Профориентация, рекомендации и сохранённые результаты

> Компоненты: `car.career_test` (CAR-001), `car.career_test_version` (CAR-002), `car.test_question` (CAR-003 + вложенный CAR-004), `car.test_attempt` (CAR-005), `car.test_result` (CAR-006, derived), `car.recommendation_algorithm` (CAR-007), `car.recommendation` (CAR-008, derived), `car.saved_result` (CAR-009), `car.saved_result_event`, `car.promotion`/`car.promotion_rule` (CAR-010/011 optional), `gov.retention_policy` (GOV-010); контракты `semantic-search`, `projection-rebuild`, `access-revocation`, `publication`; инварианты `INV-CAR-001/002/003`, `INV-GOV-002/003`, `INV-UNC-001/002`, `INV-TMP-001`; P-13/P-21/P-26/P-27/P-28/P-32.

## 1. Разделение контура

```
CareerTest (CAR-001) → TestVersion (CAR-002) → Question (CAR-003) + nested AnswerOption (CAR-004 value object)
  → TestAttempt (CAR-005 event, opaque/anonymous session, answers typed nested) → TestResult (CAR-006 derived: interest_profile, algorithm_version)
  → Recommendation (CAR-008 derived: test_result_ref + algorithm_version_ref + academic_data_release_ref + implementation_ref + relevance_score/rank/basis + promotion_ref optional + status active/stale/withdrawn/invalid)
  → SavedResult (CAR-009 immutable personal snapshot, opaque token hash, server canonical payload_digest, schema_version, release_ref, algorithm_version_ref, retention_policy_ref, status active/revoked/expired/deleted/invalid)
      + SavedResultEvent (audit: created/resolved/revoked/expired/deleted/access_denied; no raw token/PII)
Promotion (CAR-010 optional) + PromotionRule (CAR-011 optional): отдельно от объективной релевантности, обязательное disclosure_text при ranking_effect
```

- Профтест/рекомендации — отдельный производный/пользовательский контур, **не академические факты**. `car.test_result`/`car.recommendation` не источник истины; пересчитываемы по версиям.
- Попытка/ответы — персональные/обезличенные (opaque actor/session), доступ через service role/opaque token, не публичные; аккаунт не обязателен; ПДн минимизируются.
- `car.saved_result` — **не** академический выпуск и не заменяет `test_result`/`recommendation`; это неизменяемый снимок с версиями/политикой/аудитом.

## 2. Связь с версиями и P-21

- `car.recommendation` для `status=active` требует известные/совместимые: `test_result_ref`, `algorithm_version_ref`, `academic_data_release_ref`, `implementation_ref`; `relevance_score`, `rank`, `basis` (объяснение), `promotion_ref` отдельно/optional, `created_at`, `status active/stale/withdrawn/invalid`.
- `car.saved_result` для `active` требует `schema_version`, `release_ref` (валидный release, не произвольная строка), `algorithm_version_ref` (известная версия), `retention_policy_ref`, `payload_digest` (server-side canonical), `token_hash` unique (raw token never stored), `created_at`; unknown/legacy/устаревший release выразим только как `stale/invalid/legacy` (не активный).
- **P-21 (snapshot профтеста не соответствует bundle):** checked-in snapshot v1.0.1 release_key `8431e244…` vs bundle `296d966d…`; `/discover` fail-closed; 152/130/22 vs 127 parsed/25 unavailable, 14 916/3 750 review. Архитектура запрещает активную рекомендацию/снимок с несовместимым/неизвестным release/алгоритмом; при чтении/создании проверяется совместимость версий; несовпадение → stale/invalid, не подмена текущим. Генерация snapshot из активного release — требование Stage 05/06; реальное исправление продукта не выполнено в Stage 03.
- **P-27:** `release_ref`/`algorithm_version_ref`/`policy_ref` — валидируемые ссылки (FK/scoped), произвольный `release_key`/payload-ссылка запрещены; legacy записи с неизвестным release помечаются invalid/stale, не guessed.
- **P-32:** `payload_digest` вычисляется сервером из canonical payload; `payload_sha256` клиента не доверяется; несовпадение → отказ; PG prototype T09 проверяет CHECK server digest и revoke requires revoked_at.
- **P-26:** retention/revoke/expire/delete: статус + `saved_result_event` (append-only, tombstone after delete), `revoked_at`, payload минимизируется/удаляется по политике; `gov.retention_policy` задаёт сроки/поведение/legal basis (конкретные юридические сроки не выдумываются — `OB-17` OPEN); отзыв/удаление не стирает аудит.
- **P-28:** rate limit/quota публичного POST сохранения результата — эксплуатационный/API контракт (не предметная сущность); архитектура требует область прав/лимиты/наблюдаемость, реализация — Stage 05/06.

## 3. Доступ к сохранённым результатам

- Адресация только непрозрачным токеном; в БД хранится `token_hash` (SHA-256/аналог), не сырой токен; поиск/выдача по токену через `SECURITY DEFINER`/сервисную функцию с проверкой статуса, срока, политики, размера/схемы; без публичного перечисления/индексации; RLS/сервисная роль; raw token не логируется.
- Доступ после revoke/expire/delete/несовместимого release — запрещён; события доступа/отказов аудируются без чувствительных данных.
- Проверка целостности payload: canonical serialization + digest; schema_version; size limits; запрет лишних ПДн; payload не мутирует (новая версия/events).

## 4. Продвижение и релевантность

- `car.promotion`: опциональный контур (promoted_ref, sponsor_ref, period, channel, status, budget Money optional); `car.promotion_rule`: версия, rule_kind, audience_condition, ranking_effect optional, disclosure_text (обязателен при ranking_effect), valid_period, status.
- Объективная релевантность (`relevance_score`, `rank`, `basis`) отделена от `promotion_ref`; продвижение раскрывается пользователю; не меняет академические факты; optional extension (может отсутствовать); `INV-CAR-003`; P-13/аналитика отделены.

## 5. Политика хранения

- `gov.retention_policy`: policy_key+version, data_category, retention_period (текст/условие), revocation_behavior, deletion_behavior, legal_basis, status; применяется к `car.saved_result`, analytics, evidence/artifacts/logs; сроки не устанавливаются произвольно без подтверждённых требований; политика версионируется; исполнение идемпотентно; удаление payload → tombstone/аудит.
- Разделение: пользовательские данные (attempts/result/saved) ≠ академические факты (программы/планы/приём/выпуски); аналитика отдельно/опционально; браузерное состояние (localStorage) не каноническое.

## 6. Проверки и ограничения

- Stage 03: logical model/contracts (`semantic-search`, `projection-rebuild`, `access-revocation`), guard version checks (test rec versions? guard tests for freshness/access; contracts); PG prototype T09 saved result digest/revoke; validator provenance/access/publication policies; compatibility CMP-11/CMP-12; negative `MISSING_PROVENANCE` etc; defects list.
- Stage 01/02: P-21/P-26/P-27/P-28/P-32 documented; `prof_test_saved_results` 6 columns/7 constraints/1 index/0 FK, 2 SECURITY DEFINER functions; token/release/payload findings.
- Ограничения: реальная генерация snapshot/исправление P-21 — Stage 05/06; юридические сроки/согласие — OPEN; rate limiting/квоты — Stage 06; распределённая безопасность/утечка токена/секреты — вне логической модели; S19/UI профтеста не проверялся; E5/рекомендации quality thresholds — Stage 04.
