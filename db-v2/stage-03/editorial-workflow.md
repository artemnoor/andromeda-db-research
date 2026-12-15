# Редакционный контур

> Компоненты: `gov.editorial_proposal` (GOV-004), `gov.proposal_revision` (GOV-005), `gov.editorial_review` (GOV-006), `gov.editorial_decision` (GOV-007), `gov.proposal_event` (technical audit), `gov.permission_grant`, `pub.release`; контракт `contracts/editorial-change.json`; инварианты `INV-GOV-001/002`, `INV-TMP-002/003`, `INV-PRV-001/004`, `INV-PUB-001/002`; гипотезы H08.1 (IMPLEMENT), H08.2 (DEFER), H21.1/H21.2 (DEFER), H03.1/H03.2 (IMPLEMENT); ADR-019, ADR-023.

## 1. Разделение сущностей

```
Редакционное предложение (GOV-004): proposal_type, target_ref, author_ref, status, current_revision_ref, evidence_refs, created_at, version/CAS
  → Ревизия предложения (GOV-005): revision_number UNIQUE(proposal_ref, revision_number), diff_payload structured typed diff, base_version/release digest, author_ref, status, created_at; immutable
      → Проверка/согласование (GOV-006): reviewer_ref, review_kind, verdict approve/reject/changes_requested/abstain, comment, reviewed_at; событие, не решение
          → Редакционное решение (GOV-007): decision_kind, target_refs, actor_ref, decided_at, rationale, evidence_refs optional, before_value/after_value, status effective/reverted; immutable
              → Команда публикации → Publication contract (release manifest/activation)
```

- **Предложение ≠ ревизия ≠ проверка ≠ решение ≠ публикация.** Проверка не меняет канонические данные; одобрение не публикует; публикация не является решением/версией/документом.
- **Изменение канонических данных** выполняется только через принятое решение/принятие факта и контракт факта; **изменение опубликованного состояния** — только через выпуск/активацию. Редактор не может автоматически изменить опубликованные факты без процедуры.
- **Аудит:** proposal_event append-only (UNIQUE(proposal_id, aggregate_version) и UNIQUE(proposal_id, idempotency_key)); история ревизий/проверок/решений сохраняется; отмена решения — новое решение со ссылкой на исходное.

## 2. Обязательные свойства

- **Основание изменения:** rationale/evidence_refs/decision_ref; для исправлений/слияний/публикаций evidence required по политике; для решений сохраняются before/after.
- **Авторство:** actor_ref + permission_grant scope; reviewer != author при separation policy; анонимные операции не допускаются к записи.
- **Проверка исходной версии:** proposal_revision хранит base_version/base_release_id+digest; при применении проверяется актуальность (CAS/optimistic lock); устаревшее предложение отклоняется (`stale_base_version`) или переводится в conflicting с возможностью rebase (новая ревизия).
- **Обнаружение конфликтов:** уникальные ограничения на версии/ключи идемпотентности; конфликт с другим предложением/решением не разрешается последним записавшим; сохраняются оба, требуется решение/rebase.
- **Восстановление предыдущего состояния:** решения/версии сохраняют before/after; отмена/реверс — новым решением; выпуск можно вернуть новой активацией предыдущего immutable release.
- **Ограничение области редактирования:** permission_grant scope (организация/модуль/объект/операция/выпуск/статус данных) + проверка структуры diff_payload по целевому логическому компоненту; поля вне разрешённой области отклоняются.
- **Предпросмотр/diff:** proposal_revision содержит структурированный diff (без побочных эффектов); API может вернуть preview последствий; H21.2 (batch preview) не объявлен закрытым — UI-эксперимент S19 в Stage 04/06.

## 3. Конкурентность и идемпотентность

- Каждая команда идемпотентна: `idempotency_key + canonical payload digest`; тот же ключ + иной payload → `idempotency_conflict` (не replay); тот же ключ + тот же payload → сохранённый результат.
- Оптимистическая проверка версии (H08.1): proposal.version/aggregate_version CAS; stale base release/version → ошибка; конкурентные изменения не теряются (проигравший сохраняется/конфликтует).
- Транзакция: proposal/revision/event/review/decision/outbox — атомарно; при сбое ничего не применяется частично.
- **Пять одновременно работающих редакторов (S19):** контракт это поддерживает (CAS/version/idempotency/scope/конфликты), но **S19 не закрыт**: требуются пять реальных сессий/участников и измерение в Stage 04/06. PG prototype T10 проверяет логический CAS на 5 попытках (1 успех, 4 stale), не заменяет S19 UX-эксперимент.
- Сериализация по затронутой группе (H08.2) — DEFER: по умолчанию оптимистическая проверка; точечные блокировки только там, где нужна корректность (активация release, merge/split identity, критические графовые проверки).

## 4. Совместимость с существующими контурами

- Текущий продукт: CLI/CSV `proposals`/`proposal_revisions`/`proposal_events`/`proposal_evidence_refs` (application services `ProposalApplicationService`, `publish_proposal`) — совместимость через `compatibility-matrix.csv` CMP-14; сохраняются idempotency_key/request_hash/transitions/evidence binding; добавляются RBAC/SSO, scope, пять редакторов, отделение review от decision, привязка к publication manifest.
- `site-editor` (SQLite, контент сайта, single-admin, `defaults.json` отсутствует) и `sqladmin` (read-only) — вспомогательные/внешние контуры (CMP-15); не являются каноническим редакционным контуром академических данных, не должны обходить бизнес-инварианты. P-19/P-31 остаются продуктовыми ограничениями.
- Stage 06 должен строить админ-панель поверх контрактов `editorial-change`/`publication`, а не через прямой DML канонических таблиц.

## 5. Проверки и ограничения

- Stage 02: `test_governance.py`, `test_publication.py`, `test_semantic_safety.py`, invariant tests; 334 passed.
- Stage 03: contract `editorial-change`; guard `validate_editorial_base`; PG prototype T10 CAS 5 editors; mutation M14 killed; validator `MISSING_ACCESS_POLICY`/publication policies; compatibility matrix CMP-14; negative tests; 20/20 mutations.
- Ограничения: H08.2/H21.1/H21.2 DEFER; S19 OPEN; site-editor/sqladmin runtime не проверялись; RBAC/SSO и физические права/RLS — Stage 05/06; юридическая подпись/электронный документооборот вне логической модели; нет production-аудита редакторов.
