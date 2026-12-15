# Эксплуатация, восстановление и наблюдаемость

> Контракт `contracts/recovery.json`; компоненты `pub.release`, `pub.release_manifest_entry`, `pub.release_activation`, `prv.source_artifact`, `prv.accepted_fact`, `gov.editorial_decision`, `search.search_document`, `search.embedding`, `car.saved_result`, `gov.retention_policy`; инварианты `INV-PUB-001/002`, `INV-TMP-002`, `INV-PRV-005`, `INV-GOV-002`; гипотезы H11.1/H11.2/H09.2 (IMPLEMENT), H04.2; P-03/Q-001/Q-021.

## 1. Классы данных и восстановимость

| Класс | Что входит | Можно ли потерять? | Можно ли пересчитать/получить заново? | Зависимости восстановления |
|---|---|---|---|---|
| Каноническая БД | core/prg/adm/cur/cls, provenance source/document/edition/observation/claim/evidence/accepted_fact, editorial decisions/proposals, release/manifest/activation/publication, access grants/roles, extensions/vocabulary | **нельзя терять** (подтверждённые committed данные/выпуски) | нет (источник истины) | base backup + WAL archive/PITR; schema/version metadata |
| Управляющие данные/решения | `gov.editorial_*`, `gov.proposal_event`, `idn.identity_change/match`, `gov.permission_grant`, `gov.retention_policy`, `ext.extension_definition` | нельзя терять (аудит/права/решения) | нет | входит в backup канонической/control БД; отдельный контроль целостности |
| Архив исходных материалов | raw artifact bytes/PDF/HTML/checklist, `prv.source_artifact` | зависит от политики (часть omitted/privacy/not_captured уже отсутствует) | **не всегда**: внешние сайты/документы могут измениться/исчезнуть; повторно получить не гарантируется | отдельный archival backup/object storage + checksums/locators; retention/access policy |
| История/версии | bitemporal versions, event_log, changelog/release history | нельзя терять в пределах установленного retention/аудита | частично (из событий/версий) | backup+WAL; retention policy; архивирование |
| Производные | `adm.seat_aggregate`, `adm.requirement_evaluation`, `cur.individual_trajectory`, `car.test_result`, `car.recommendation`, `search.search_document`, `search.embedding`, `gov.analytics_metric`, projections/Directus/academic_read | можно потерять (производные) | **да**, пересборка из канонических/release (полный пересчёт — эталон); аналитика — из событий, если сохранены | каноническая БД + release manifest + версии алгоритмов/моделей/формул |
| Пользовательские/персональные | `car.test_attempt`, `car.test_result`, `car.saved_result`/events, analytics events | по retention policy; после удаления payload остаётся tombstone/аудит | нет для удалённых; активные — backup | backup/retention/revocation; минимизация ПДн |
| Внешние сервисы/модели | внешние сайты, E5-модель/веса, Directus/Site Editor | не входят в БД; модель/вес не в публичном repo | модель можно получить отдельно; внешние страницы — нет гарантии | воспроизводимость модели/версии; артефакты/лицензии; внешние зависимости |

## 2. Стратегия резервного копирования и WAL (логическая)

- **Каноническая БД + управляющие данные:** базовая резервная копия (base backup) + непрерывное архивирование WAL/потоковая репликация для PITR; проверка integrity/checksums при восстановлении; тестовые восстановления регулярно; отдельные роли/доступ.
- **Артефакты:** отдельный архив сырых материалов с checksums/locators/retention; не смешивать с БД backup; при отсутствии артефакта явный `storage_status`/`availability_status`, не подделка.
- **Производные:** не обязательны в backup для истины; после восстановления канонической БД пересобираются; можно кэшировать backups проекций только как ускоритель с проверкой digest.
- **История/события:** входят в канонический backup/WAL; retention/архивирование старых версий/логов согласуется с политикой хранения; outbox/processed_event сохраняются для идемпотентности/повторной доставки.
- **Восстановление опубликованного выпуска:** после restore проверить manifest digest/entries, active activation/channel/scope, release history; пересобрать/проверить проекции; не открывать чтение до прохождения проверок; если активный release/часть данных не восстановимы — не выдавать частичный/смешанный выпуск.
- **Не обещать:** RPO/RTO без испытаний; production backup не проверялся (P-03/Q-001). H11.1/H11.2 подтверждены на стенде: после сохранения WAL восстановлены 3/3 за 2,95–3,33 с; обычная копия теряла 1 выпуск; пропущенный PDF обнаружен до выдачи; сборка из пакета 5,00–5,13 с, 0 дублей. Это локальный стенд, не промышленная гарантия.

## 3. Проектные цели RPO/RTO (предварительные, не подтверждены)

> Явно **проектные цели для Stage 04/05**, не результат измерения и не production SLA. Обоснование — критичность канонических/опубликованных данных и доступность чтения; фактические значения зависят от инфраструктуры/тарифов/частоты WAL/реплик.

| Компонент | Проектный RPO (цель) | Проектный RTO (цель) | Обоснование/оговорка |
|---|---|---|---|
| Каноническая БД/управляющие данные/история | ≤ 5 минут (при непрерывном WAL-архиве; для zero-loss — синхронная репликация/подтверждение архива) | ≤ 4 часов (полное восстановление + проверка целостности) | требует проверки Stage04/05; без WAL RPO не гарантируется; production не подтверждён |
| Опубликованный выпуск (read) | RPO 0 для committed/активированных данных при выполненной WAL-стратегии | ≤ 1–4 часов (переключение на восстановленную/предыдущую validated-реплику/выпуск) | зависит от реплик/резервов; возврат к предыдущему выпуску не заменяет восстановление потерянных данных |
| Архив сырых артефактов | по retention/политике; потеря допустима только как явный gap | восстановление по мере доступности внешнего источника/архива | внешние документы невосстановимы при отсутствии копии; 0 сохранённых в bundle — уже gap |
| Производные (проекции/поиск/векторы) | можно потерять (пересборка) | ≤ 24 часов (полный rebuild на целевом объёме — измерить Stage04) | не источник истины; Stage04 должен измерить rebuild/embedding lag |
| Пользовательские сохранённые результаты | по retention policy/legal basis (OPEN) | по policy | удаление/отзыв необратимы по дизайну; аудит сохраняется |

## 4. Сценарии восстановления Stage 04

1. **PITR канонической БД** в изолированный кластер: восстановить до точки до/после последней активации, сверить counts/digests/историю, убедиться в отсутствии потери committed release.
2. **Восстановление выпуска из manifest/пакета:** пересобрать release из immutable bundle/entries, проверить digest/ответы, повторить сборку дважды — 0 дублей.
3. **Восстановление после потери производных:** удалить/повредить проекции/поисковые документы/векторы/аналитические показатели; восстановить каноническую БД; пересобрать derived; сверить с полным оракулом; убедиться, что stale/partial не выдаются.
4. **Отсутствующий обязательный артефакт:** удалить PDF/фрагмент; проверить, что система обнаруживает до открытия выдачи/помечает gap, не подделывает документ.
5. **Частичный отказ восстановления/повтор:** прервать restore/rebuild; убедиться, что сервис не открыт с частичным состоянием; повтор идемпотентен; журнал восстановления сохраняется.
6. **Восстановление после сбоя публикации:** сбой между manifest и activation/outbox; active остаётся прежним; повтор безопасен (PG prototype T13).
7. **Проверка прав после restore:** RLS/grants/revocation/authorization_version восстановлены; отозванные права не оживают; защищённые проекции не раскрыты.
8. **Production backup/restore** — отдельный доступ/этап; не заявлять PASS без него.

## 5. Наблюдаемость (метрики и проверки)

| Метрика | Что измеряет | Источник/периодичность | Порог/реакция (предварительно) |
|---|---|---|---|
| Ошибки импорта (`ingestion_errors`) | failed/partial runs, unsupported format, checksum mismatch | `ing.ingestion_run`, quarantine/логи | рост → блокировка публикации/разбор; цель — видимость 100% ошибок |
| Размер очереди проверки (`review_queue_size`, age) | open `prv.resolution_task`/conflicts | `prv.resolution_task`/contradiction | рост/старение → редакционный ресурс; S19/нагрузка |
| Задержка публикации (`publication_lag`) | от validated/ready до activation | `pub.release`/activation timestamps | предварительный p95; измерить Stage04 |
| Возраст проекций (`projection_age`, stale count) | fresh/stale/rebuild lag | derived status/computed_at | stale не выдаётся; rebuild alert |
| Количество конфликтов (`conflicts_open`) | contradictions/identity conflicts/policy ties | `prv.contradiction`, `idn.identity_match`, evaluation | unresolved → review; не скрывать |
| Полнота доказательств (`evidence_bridge_coverage`, availability gaps) | доля фактов с evidence/bridge; missing/withheld | `prv.evidence_link`/artifact/fragment | для публикации — bridge или явный gap; 104 pool gap baseline |
| Задержка пересчёта (`rebuild_latency`, embedding lag) | время полного/инкрементального rebuild | rebuild runs/projection status | Stage04/05 измерить; H09.1/H10.2/H16.2 |
| Ошибки доступа (`access_denied`, RLS/policy violations) | отказы/попытки обхода/утечки | audit/access logs | аномалии → реакция; 0 успешных после revoke |
| Состояние резервного копирования (`backup_age`, WAL archive status, last restore test) | свежесть base/WAL/архива, результат restore | backup/restore metadata (Stage05) | нет свежего backup/WAL → алерт; RPO/RTO подтверждать испытаниями |
| Свежесть/доступность поиска/векторов | stale embeddings/text/model mismatch | `search.*` status | не использовать stale; отказ/пересборка |
| Качество/покрытие данных | пропуски/неизвестность/неразмеченные NULL | data gaps/metrics | не превращать unknown в 0; Stage04 data quality |

Логи/аудит не должны содержать секреты/сырые токены/ПДн; доступ к логам — по ролям; retention — по политике.

## 6. Проверки и ограничения

- Stage 03: contract `recovery`; PG prototype transactional rollback/outbox (T13) и release manifest/activation (T05) — только логические механизмы; полный backup/PITR/restore не выполнялся (нет production/целевой инфраструктуры).
- Исследование: H11.1/H11.2 подтверждены на локальном стенде; H04.2 snapshots/events; обычная копия теряла выпуск.
- Ограничения: production parity/backup/PITR/RPO/RTO не проверялись (P-03/Q-001/Q-021); RPO/RTO выше — проектные цели; тарифы/стоимость хранения WAL/артефактов OPEN (S17); Directus/Playwright/внешние зависимости; юридические сроки retention OPEN; восстановление внешних документов не гарантировано.
