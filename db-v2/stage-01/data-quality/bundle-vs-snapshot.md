> **Историческая сверка для снимка `1183cfc` (v3 → старый bundle v5).** Актуальная сверка `70d780f` / `d1f4c7a92b60` — в `../current-version-delta.md` и `../current-diagnostics/`. Значения digest/счётчиков ниже относятся к историческому снимку (CRLF `1b44c9ec…`, snapshot `4a904806…`), не к текущему `296d966d…`/`8431e244…`.

# Сверка локального снимка БД и закоммиченного bundle

> Это **не** сверка с production. Локальный снимок — `academic_data_2026_dev` (внутренний снимок от 2026-10-05/06, bundle v3, ревизия `de41afbb52c8`). Текущий bundle — закоммиченный `<audited-repo>/data/bmstu-2026` (маркер `bmstu-2026-bundle-v5`, проверен `bundle validate` и `bundle import --dry-run` без подключения к БД).

| Показатель | Локальный снимок v3 | Текущий bundle (dry-run, v5) | Источник |
|---|---:|---:|---|
| Digest / SHA-256 | `1340be05f838a3f6d4cce155ba89fbef2cfa112bbddf337123aca347386695c3` | `1b44c9ecbe03136acd31ce0898fa65975b7ed2d9d7a164c458da575e68bae5e0` | DQ63; `bundle-dryrun-current.log` |
| Mapper | `bmstu-2026-bundle-v3` | `bmstu-2026-bundle-v5` | DQ63; dry-run |
| Схема релиза в записи | `a7d2c91e4f60` (при Alembic `de41afbb52c8`) | schema_revision `a419d3e81b7c` (требуемый head) | DQ63; dry-run |
| Дата коммита/актуальности | 2026-10-03T17:58:41+03:00 | 2026-10-19 (validation_report generated_at; dry-run выполнен 2026-12-15) | DQ63; validation_report |
| directions | 53 | 53 | DQ74; dry-run |
| departments | 77 | 77 | DQ74; dry-run |
| direction_departments | 110 | 110 | DQ74; dry-run |
| educational_programs | 152 | 152 | DQ74; dry-run |
| educational_program_departments | 152 | 152 | DQ74; dry-run |
| catalog_courses | 750 | 750 | DQ74; dry-run |
| study_plans | 152 | 152 | DQ74; dry-run |
| curriculum_items | 14 165 | 14 165 | DQ74; dry-run |
| curriculum_evidence | 8 898 | 14 165 | DQ13; dry-run |
| competition_pools | 940 | 940 | DQ74; dry-run |
| competition_pool_offerings | 2 571 | 2 571 | DQ74; dry-run |
| competition_pool_evidence | 836 | 836 | DQ13; dry-run |
| program_offerings | 127 | 127 | DQ74; dry-run |
| admission_documents / pages | 17 / 74 | 17 / 74 | DQ74; dry-run |
| tuition_assertions | 340 | 340 | DQ74; dry-run |
| historical_admission_statistics | 783 | 889 | DQ74; dry-run |
| admission_statistics | 311 | 318 | DQ74; dry-run |
| source_artifacts | 498 | 551 | DQ74; dry-run |
| source_observations | 23 020 | 23 186 | DQ74; dry-run |
| source_evidence | 13 886 | 19 266 | DQ74; dry-run |
| manual_review_items | 560 | 560 | DQ74; dry-run |
| Открытые manual review | 560 (все open) | не проверялось отдельно (в dry-run row_counts 560) | DQ14 |
| classification runs/facts | 1 run / 14 915 facts (284.71 ₽, digest v3) | классификация не входит в bundle dry-run (отдельный importer) | classification_runs; docs SUBJECT_CLASSIFICATION |

## Выводы

1. **Текущий bundle v5 новее снимка v3**: исправлено покрытие curriculum evidence (с 8 898 до 14 165), добавлены 106 historical statistics и 7 admission statistics (318 vs 311; поле admitted_count), +53 source_artifacts, +3 380 source_observations, +5 380 source_evidence.
2. **Проблемы, сохраняющиеся и в v5**: `competition_pool_evidence` = 836 из 940 (104 пула без evidence bridge); 560 manual review; 940 пулов/2571 связей те же; `admission_statistics` по-прежнему содержит строки без score.
3. **Локальный снимок нельзя использовать как доказательство текущего production**: он снят на 8 миграций раньше head и на другой bundle digest; production-БД в этом аудите недоступна.
4. **Проверенный bundle v5 не совпадает с release_key производного snapshot фронтенда** (`prof-test-profile-snapshot.json`: `4a904806…:v5`, generated_at 2026-10-26, schema_revision `a419d3e81b7c`), см. problem-register P-21.
5. `data/bmstu-2026` — проверенная фикстура/пакет, а не live production; выводы о качестве данных текущего production не делаются.
