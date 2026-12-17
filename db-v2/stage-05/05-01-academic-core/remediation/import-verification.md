# Проверка реального импорта и воспроизводимости

Источник: публичный академический срез МГТУ, commit
`70d780f3d0c59f3ca2b6b8428136d039af93cfd7`; adapter version
`bmstu-academic-core-05.1.1-v1`. Проверка выполнена на свежем клоне product
`91ea1b6bb0a4df5ab4060fc0755f631302c85037` в одноразовом PostgreSQL 16.12.
Сырые данные — `raw-results/import-migration-evidence.json`.

## 1. Pinned source (F-10)

Pinned SHA-256 теперь соответствуют каноническим LF-байтам git blob коммита `70d780f`:

| Файл | SHA-256 |
| --- | --- |
| `universities.jsonl` | `3566b20c41116409fd66a8b16a35e6241fdafc58ac4c097cc57fbd52747ca053` |
| `departments.jsonl` | `10abbd29a41bf4f6e67f8010563eee03937b707b0b5bbe7c606ae6fa4f4e6922` |
| `directions.jsonl` | `72288c051e0b662903d6fd823385d8c92dc056b75efcb8f5b7b2f937940974af` |
| `educational_programs.jsonl` | `bb80c9335e33a5f0072692836eb574d91a002286ab298451bbc39530cab0bf71` |
| `program_offerings.jsonl` | `fbd7315407cf7fe80b4bc66f3ceccc6543339777a0448c6c41bab44cc964fc2a` |
| `classification/taxonomy.py` | `d15936465b20051c57655de7755f9f4172e3a54702fa39dcc675e169c1607f8c` |
| `ontology/discipline.py` | `26e19848f6d711d2e558f7d367fd9bbc08b6470e823baf83479a34cb7e1b5059` |

`.gitattributes` фиксирует `text eol=lf` для двух `.py`. `load_bundle` нормализует полные
CRLF-пары, отвергает lone CR и любое изменение байт (`SourceIntegrityError`). Тест
`test_remediation_f10_f19_pinned_source_lf_crlf_and_portability` проверяет git blob SHA,
LF- и CRLF-копии (одинаковый digest) и tampering.

## 2. Реальный импорт и provenance-цепочка (F-12, F-17)

| Метрика | Значение |
| --- | --- |
| `bundle_digest` | `2f69c714eb3374bb15dcb489f5162878348a8dd8d52b9fb62ef975a58d73d3bf` |
| `source_rows_total` | 410 |
| `observations_total` (source) | 410; в БД всего 412 (`+2` taxonomy observations) |
| `canonical_total` | 389 |
| `quarantined_total` | 21 (`missing_program_reference: 21`) |
| `external_identifiers` | 390 |
| `relations` | 226 (site 72, unknown administrative 77, legal membership 77) |
| Taxonomies | `bmstu-subject-domain-16`: 16 категорий; `taxonomy-22`: 22 категории; 2 версии / 38 категорий |
| Unknowns | unit_campus=5; language_not_stated=106; standard_unverified=106; study_form_not_stated=53; implementation_campus_unknown=0 |
| Claims / evidence links / accepted facts | **1459 / 1459 / 1459** |
| Null `organization_id` в observation/claim/evidence | 0 / 0 / 0 |
| Complete receipt chains (receipt→claim→evidence→observation ok) | 1459 / 1459 |
| Round-trip | 1096 проверено / 0 ошибок (`ok=true`) |
| DB counts | organization 1, org_unit 77, direction 53, program 152, implementation 106, org_relation 226, quarantine_item 21, taxonomy_version 2, taxonomy_category 38 |

Адаптер создаёт claims/evidence/receipts через публичные `prv.record_claim`,
`prv.link_evidence`, `prv.accept_fact` для каждого непустого поддерживаемого predicate
версии. `counts.provenance` в ingestion run содержит `{claims:1459, evidence_links:1459,
accepted_facts:1459}`; publication validation требует receipt для каждого такого predicate.

## 3. Выпуск и воспроизводимость digest (F-11)

- Первый выпуск на свежеимпортированной БД: 1479 entries, coverage `full`, validation
  `passed`, activation успешна.
- `manifest_digest = 64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0`.
- Тест `test_remediation_f11_f12_two_fresh_imports_are_reproducible_with_receipts` создаёт
  **две независимые чистые БД** и дважды выполняет реальный импорт + выпуск:
  совпадают `bundle_digest`, canonical refs/состав, `manifest_digest`, counts и provenance
  counts (1459). Детерминированные UUID выводятся из стабильных idempotency keys через
  `prv.deterministic_uuid`, поэтому digest не зависит от случайных UUID/порядка вставки.
- Старый опубликованный Stage 05.1 digest `98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e`
  относится к прежнему контракту случайных UUID и **не воспроизводится** под 0006 — это
  ожидаемое изменение контракта; новый воспроизводимый digest зафиксирован выше.

## 4. Прочие проверки выпуска и восстановления

- `test_m5_release.py`: v1/v2 с контролируемыми изменениями, конкурентная активация,
  rollback, retract, историческое чтение, неизменяемость, обнаружение повреждений.
- `test_m6_recovery.py`: `pg_dump`/`pg_restore` первого выпуска; после restore
  `read_active_release`/`verify_release` совпадают (valid=true, entries_checked=1479),
  повторная активация работает.
- `test_m6_deployment.py`: чистая установка двух БД даёт одинаковый schema fingerprint;
  повторный Alembic upgrade no-op; alembic head `0006_remediation`.

## 5. Ограничения импорта

- 21 quarantined offering остаётся в карантине (редакционное решение не принималось).
- taxonomy-22 импортирована как отдельная таксономия (22 категории), историческая миграция
  14 915/4 240 `needs_review` не выполнялась.
- Реальное совместное соглашение/новый вуз для слепой проверки отсутствуют (T45 OPEN);
  совместные сценарии в тестах синтетические и явно помечены.
