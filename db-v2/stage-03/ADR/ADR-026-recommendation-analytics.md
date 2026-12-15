# ADR-026 — Рекомендации, сохранённые результаты и аналитика: отдельные контуры с версиями и политиками

**Статус:** accepted_stage03_logical. **Связи:** `recommendation-architecture.md`, `analytics-architecture.md`, `access-control.md`, `contracts/semantic-search.json`, `contracts/access-revocation.json`, P-13/P-21/P-26/P-27/P-28/P-32, REQ-CAR-01…05, REQ-GOV-04/05.

## Контекст
Профтест/рекомендации — производные пользовательские данные; сохранённый результат — personal snapshot с opaque token; аналитика — поведенческие события. Их нельзя смешивать с академическими фактами; P-21 snapshot не соответствует bundle; P-26 нет retention/revoke; P-27 произвольный release; P-32 клиентский digest; P-28 rate limit.

## Альтернативы
1. Хранить рекомендации/сохранённые результаты как академические факты — смешивает контуры, ломает версии/приватность; отклонено.
2. Клиентский результат без сервера — теряет воспроизводимость/безопасность; отклонено.
3. **Отдельные производные/персональные контуры: `car.*` + `car.saved_result/event` + `gov.analytics_event/metric` + `gov.retention_policy`; версии test/algorithm/release/classification; opaque token hash + server digest; analytics optional/обезличено/вне release** — принято.

## Решение
Recommendation active требует известные/совместимые test_result/algorithm_version/academic_release/implementation; stale/invalid при несовместимости; promotion отдельно с disclosure. Saved result: token_hash UNIQUE (raw token never stored), payload_digest server canonical CHECK, required schema/release/algorithm/policy refs, status/events revoke/expire/delete, retention policy без выдуманных юридических сроков, доступ только через opaque token/service path, P-26/P-27/P-32/P-28 закрываются на реализации Stage05/06. Analytics: события GOV-008 optional, anonymous/session, отдельная schema/модуль без canonical FK, metrics derived с версией/period/source_release; не входят в release manifest; retention/anonymization.

## Последствия
- (+) Академическая истина не загрязняется; версии/воспроизводимость/приватность/аудит; явные требования к продукту.
- (−) Нужны реализация retention/rate limit/snapshot generation/UI; юридические сроки/consent OPEN; аналитика/внешние события не в repo; S19/Stage04.
- Проверки: Stage03 contracts/guards; PG T09 saved result digest/revoke; validator publication/access policies; compatibility CMP-11/12/17; Stage02 career tests; mutation M13/M18.
