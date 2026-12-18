# Проверяемые инварианты

| Инвариант | Механизм | Свидетельство в backend/db_v2/tests |
|---|---|---|
| Новый тип или новая UUID-ссылка требуют рассмотрения области | Список разрешённых видов, пустая область отклоняется. Проверка каталога колонок и сигнатур для затронутых таблиц. | `test_0512_isolation.py::test_nf06_dependency_inventory` |
| Право проверяется до повторного ответа. Отказ не оставляет изменения. | `gov.authorize_joint`, `prv.linked_orgs`, первичные ключи, откат SQL и резервирования | Параметрические случаи `test_nf06_external_link_replay_and_recode` и `test_nf06_linked_version_create_append_and_replay` |
| Split создаёт не менее двух новых ID того же вида | Общая блокировка, PK identity и проверка числа вставленных строк. Предыдущий ID сохраняет историю. | `test_nf07_split_new_only_history_replay` и `test_nf07_concurrent_split_overlapping_targets` |
| Текущий результат и история проверяют путь перенаправления | `idn._lineage_orgs`, half-open интервал, решения merge/unmerge | `test_nf06_resolved_read_checks_redirect_owners`, `test_remediation_concurrency.py` |
| Неизвестная граница времени отличается от явно открытой | valid_from/to с флагами open. recorded_at отражает запись сервером. effective_at определяет начало действия решения. supersedes указывает предыдущую версию. | `test_m4_identity_provenance.py`, `test_m6_provenance_publication.py` |
| Состав выпуска задан независимо от загруженных строк | Полные корни и транзитивное замыкание либо равенство точному набору с проверкой допустимости. В обоих случаях обязательны политика, ссылки, время и доказательства. | `test_0512_coverage.py` и [отдельный набор](regression-tests/test_coverage.py) |
| Проверка и публикация сохраняют историю | Серверное время оценки, digest набора, сохранённое подтверждение, атомарная активация в канале, проверка после отзыва | `test_m5_release.py`, `test_0512_legacy.py` |
| Каждое принимаемое значение имеет основание, структурная запись — проверяемый источник | `prv.supporting_evidence`, `prv.traceable_observation`, `prv.assert_receipt` | `test_0512_evidence.py`, `test_remediation_security.py`, [срез](raw-results/provenance.json) |
| Ни один старый выпуск не получает автоматического подтверждения покрытия | Версия на записи, раздельные integrity_verified, coverage_verified и valid, контролируемый successor | `test_0512_legacy.py` |

Для исторического чтения используется записанная версия и время активации. Прошлая версия не становится текущей от повторной проверки. Решение о доступе всегда принимается по текущим полномочиям. Набор тестов не реконструирует состояние до фактического COMMIT (KL-01).
