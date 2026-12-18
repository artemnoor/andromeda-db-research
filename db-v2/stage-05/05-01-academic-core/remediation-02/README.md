# Академическое ядро DB 2.0 · Stage 05.1.2

Кандидат для независимого аудита от 18 декабря 2026 года. [Границы решения](GO-NO-GO.md) и [порядок воспроизведения](REPRODUCE.md).

| Репозиторий | Основание | Объект проверки |
|---|---|---|
| Product | `91ea1b6bb0a4df5ab4060fc0755f631302c85037` | [ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5](https://github.com/artemnoor/andromeda/tree/ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5/backend/db_v2) |
| Research | `69530c7ea92b43dd23d1712ee0dcd809e3e03231` → [повторный аудит](../re-audit/re-audit-report.md) `225493429a0b6e3c83b87435d2ff5c7baefdc2eb` | Каталог этого документа на `codex/stage-05-1-2`. Точный SHA даёт `git rev-parse HEAD` в соответствующем клоне. |

Обе рабочие ветки называются `codex/stage-05-1-2`. Исходные материалы аудита сохранены. Изменения продукта ограничены `backend/db_v2`. Лабораторные проверки выполнялись на одноразовых PostgreSQL 16.12.

* [Ревью](architecture-review.md), [пять схем](architecture-before-after.md), [первопричины](root-cause-analysis.md) и [инварианты](invariants.md).
* [Изменения и тесты](implementation-report.md), [обновление с данными](migration-report.md), [стоимость операций](performance-report.md).
* [Все 34 находки](findings-resolution.csv), [исходные 21 критерий](acceptance-matrix.csv), [требования и реализация](requirements-traceability.csv).
* [Расширение](extension-guide.md), [риски](remaining-risks.md), [решения](adr/), [проверки](regression-tests/) и [результаты](raw-results/).

В CSV `#test_…` указывает префикс имени pytest в текстовом протоколе. В одной ячейке может быть несколько тестов одного протокола. `FIXED_LOCAL` и `RECONFIRMED` отражают результат инженерной проверки автора изменений.
