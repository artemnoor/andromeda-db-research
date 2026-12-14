# Журналы неуспешных запусков оболочки

Сохранены для честности; не являются подтверждением дефектов кода Andromeda (кроме отмеченных skipped интеграционных тестов).

1. **Первый запуск pytest из неверного рабочего каталога**:
   - команда была запущена из каталога исследования, а не из каталога проверяемого снимка;
   - pytest собрал `stage-07/code/editor_test.py` и завершился на этапе сбора:
     `FileNotFoundError: ... 'input\fixture.json'`,
     `ERROR stage-07/code/editor_test.py ... 1 error in 0.94s`;
   - исправлено повторным запуском из каталога проверяемого проекта с пустым `ACADEMIC_DATA_DATABASE_URL`:
     `181 passed, 29 skipped, 1 warning` (`evidence/pytest-baseline.log`).
2. **Неуспешные запуски локальных кластеров** — см. `evidence/cluster-runs/failed-attempts.md` и `README.md`.
3. **Пропущенные (skipped) интеграционные тесты** — 29 skipped в `evidence/pytest-baseline.log` из-за отсутствия выделенного PostgreSQL 16 / Directus; не скрыты и не переклассифицированы.

Исходные логи с локальными путями не переносились в публичный репозиторий (см. `stage-01/EXCLUDED_MATERIALS.md`).
