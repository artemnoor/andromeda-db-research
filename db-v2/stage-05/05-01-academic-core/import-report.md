# Stage 05.1 — отчёт импорта реального академического среза МГТУ

> Источник: публичный checked-in bundle продукта `artemnoor/andromeda` на commit
> `70d780f3d0c59f3ca2b6b8428136d039af93cfd7` (`v1.0.1`), каталог `backend/data/bmstu-2026`.
> Импорт выполнялся только в изолированную PostgreSQL 16.12 БД через прикладные роли (`importer`,
> `editor`, `reviewer`); production не опрашивался, приватные дампы не использовались.
> Сырые результаты: [`raw-results/m6/import-release-evidence.json`](raw-results/m6/import-release-evidence.json),
> [`raw-results/m5/pytest.txt`](raw-results/m5/pytest.txt).

## 1. Зафиксированный источник и контроль целостности

Адаптер `backend/db_v2/andromeda_db2/adapters/bmstu.py` проверяет commit-предка (`70d780f…`) и SHA-256
семи pinned-файлов; при расхождении выбрасывается `SourceIntegrityError` (тест
`test_tampered_pinned_source_is_rejected` PASS).

| Файл | SHA-256 |
| --- | --- |
| `backend/data/bmstu-2026/data/universities.jsonl` | `3566b20c41116409fd66a8b16a35e6241fdafc58ac4c097cc57fbd52747ca053` |
| `backend/data/bmstu-2026/data/departments.jsonl` | `10abbd29a41bf4f6e67f8010563eee03937b707b0b5bbe7c606ae6fa4f4e6922` |
| `backend/data/bmstu-2026/data/directions.jsonl` | `72288c051e0b662903d6fd823385d8c92dc056b75efcb8f5b7b2f937940974af` |
| `backend/data/bmstu-2026/data/educational_programs.jsonl` | `bb80c9335e33a5f0072692836eb574d91a002286ab298451bbc39530cab0bf71` |
| `backend/data/bmstu-2026/data/program_offerings.jsonl` | `fbd7315407cf7fe80b4bc66f3ceccc6543339777a0448c6c41bab44cc964fc2a` |
| `backend/services/api/src/andromeda_api/application/classification/taxonomy.py` | `db9f61f77251044aa611eae4cb9a3075e11e97da42dbb2462f6537fdf4bf3792` |
| `backend/domain/src/andromeda_ontology/ontology/discipline.py` | `c78042789716be117a9ea21a2a1902e779e160b563553eb1fd64ebbd4efeb79d` |

- `source_revision`: `70d780f3d0c59f3ca2b6b8428136d039af93cfd7`
- `bundle_digest` (агрегат импорта): `9e23924e238afa37ebe76fb202cd9989fdc00d0d13c59aefa3857c49f4a272b6`
- `adapter_version`: `bmstu-academic-core-05.1-v1`
- `source_commit_time`/время наблюдения: детерминированно из commit (`SOURCE_COMMIT_TIME`);
  provenance-записи создаются с observation/claim/evidence и решениями редактора.

## 2. Reconciliation по семействам source rows

| Семейство | Source rows | Observations | Canonical | Quarantined |
| --- | ---: | ---: | ---: | ---: |
| universities | 1 | 1 | 1 | 0 |
| departments | 77 | 77 | 77 | 0 |
| directions | 53 | 53 | 53 | 0 |
| educational_programs | 152 | 152 | 152 | 0 |
| program_offerings | 127 | 127 | 106 | 21 |
| **Итого** | **410** | **410** | **389** | **21** |

- Всего observations в БД после импорта: **412** (410 строк среза + 2 observation для версий таксономий).
- Карантин: **21** строка `program_offerings`, причина `missing_program_reference` (21/21); сырой payload и
  observation сохранены в `ing.quarantine_item`, canonical-реализация для них не создаётся.
- Canonical-объекты в БД: 1 организация, 77 подразделений (`org_unit`), 53 направления, 152 программы,
  152 профиля, 106 реализаций, 226 организационных отношений
  (77 legal membership + 72 site/territorial + 77 `administrative_subordination` с unknown-целью),
  1 кампус, 2 таксономии (16 + 22 = 38 категорий), 390 внешних идентификаторов.

## 3. Явные неизвестности (не подменяются значениями)

| Признак | Количество |
| --- | ---: |
| `unit_campus_unknown` | 5 |
| `implementation_study_form_not_stated` | 53 |
| `implementation_language_not_stated` | 106 |
| `implementation_standard_unverified` | 106 |
| `implementation_campus_unknown` | 0 |

- Для всех 106 реализаций `language IS NULL` + `language_status='not_stated'`.
- Для всех 106 реализаций `standard_id IS NULL` + `standard_state='unverified'`.
- Образовательные стандарты, совместные соглашения и дополнительные кампусы не выдумывались:
  `prg.education_standard = 0`, `core.joint_agreement = 0`, `core.campus = 1` (кампус МГТУ с
  `name_status='unverified'`).

## 4. Таксономии

| Ключ | Версия | Категорий | definition_digest |
| --- | --- | ---: | --- |
| `bmstu-subject-domain-16` | v1 | 16 | `db9f61f77251044aa611eae4cb9a3075e11e97da42dbb2462f6537fdf4bf3792` |
| `taxonomy-22` | `taxonomy-22.v1` | 22 | `c78042789716be117a9ea21a2a1902e779e160b563553eb1fd64ebbd4efeb79d` |

Таксономии импортируются раздельно; историческая миграция таксономии-22 (14 915/4 240 `needs_review`)
не выполнялась и остаётся открытым ограничением (см. `remaining-limitations.md`).

## 5. Round-trip и идемпотентность

- Round-trip проверка (`roundtrip_check`): проверено **1 096** сущностей/связей, ошибок **0**, `ok=true`.
- Повторный запуск импорта с тем же `run_key`/payload digest возвращает `replayed=true` и сохранённые
  counts, не создавая дублей (в БД остаётся 1 ingestion run, 152 программы, 106 реализаций, 226
  отношений, 21 карантин).
- Конфликтующий повтор с тем же idempotency key и другим payload digest отклоняется
  (`idempotency_conflict`).
- Подмена pinned-файла на 1 байт отклоняется `SourceIntegrityError` до записи в БД.

## 6. Состав манифеста первого выпуска

Первый выпуск `bmstu-academic-core-v1` строится из всех компонентов импорта — **1 479 записей**:

| component_kind | записей |
| --- | ---: |
| organization | 1 |
| campus | 1 |
| org_unit | 77 |
| direction | 53 |
| program | 152 |
| program_owner | 152 |
| profile | 152 |
| program_unit | 152 |
| implementation | 106 |
| implementation_unit | 108 |
| implementation_campus | 106 |
| designation | 153 |
| org_relation | 226 |
| taxonomy_version | 2 |
| taxonomy_category | 38 |
| **Итого** | **1 479** |

Результат публикации и проверки: `validation_status=passed`, `entry_count=1479`,
`manifest_digest=98f782942209a68457722121b4aa367ab518fe7b887be1aa32c5340f26c8894e`,
`verify_release.valid=true`, `entries_checked=1479` (подробнее — `release-verification.md`).

## 7. Ограничения импорта

- Импортирован только академический срез (5 семейств + 2 таксономии), не учебные планы, не приёмная
  кампания, не пользовательские/персональные данные.
- `taxonomy-22` и исторические расхождения DB 1.0 не мигрировались автоматически.
- 21 offering с отсутствующей ссылкой на программу остаётся в карантине до решения редактора.
