# RC10 · Независимая сверка мест

Проверен локальный diff Product к 1b4275be1fd823471767a46f5cd928d724f50edd. SHA-256 исходных файлов в hashes.txt совпадают с перечнем автора. Исходные результаты сохранены отдельно. Это синтетические вызовы Python в памяти без БД, HTTP, реальных данных и установки wheel.

Из backend/db_v2 с PYTHONPATH текущего каталога выполнить через Python из backend/.venv по очереди команду python -B <каталог проверки>/probe.py, затем так же extra.py и api.py. Для probe.py и extra.py требуется исходная фикстура case из tests/test_adm_proof_scope.py. Сравнить с before.txt, extra-before.txt и api-before.txt. Номера строк относятся к исходной редакции.

| Проверка | Ожидание и наблюдение | Основание |
|---|---|---|
| PASS · Контроль | Пул A без фильтра организации, proof для A. Получено exact 11, повторная валидация пройдена. | probe.py |
| FAIL · Отбор | С добавлением B той же цели в другой кампании, вне срока, с непринятым статусом или иным выбранным финансированием ожидалось прежнее 11. Все четыре случая дали invalid_context. Сравнение организаций предшествует отбору применимых строк. Порядок сохранён с предыдущей версии. | adm/reference/place_aggregation.py 1248–1259, 394–426. В test_adm_proof_scope.py 133–148 другая цель. |
| FAIL · Ошибка ввода | Для неизвестной или нетипизированной цели SDK возвращает invalid_context с неприемлемой целью в missing_targets. Его же валидатор выбрасывает GuardError. Нужен единый контракт ошибки ввода. | adm/engine.py 74–104, adm/reference/proof.py 155–171, 392–395 |
| FAIL · Повторная проверка | Сохранённый exact проходит при status=indeterminate и отдельно при непустом uncertain_scope. Ожидался отказ. covered_targets=None проверен справочно, поле необязательное. | adm/reference/proof.py 425–459. Stage 03 admission-architecture.md 41 и logical-attributes.csv 260 |
| FAIL · Отзыв | При явной передаче внешнего доказательства того же ID с invalidated_at до now встроенный старый документ сохраняет exact. Без встроенной копии отказ по дайджесту. Ожидался отказ при разногласии. Приоритет встроенной копии существовал ранее. | extra.py, adm/reference/proof.py 465–477. Stage 03 completeness-contract.md 48–52 |
| FAIL · Нижняя граница | Для p и отсутствующего q две непересекающиеся строки budget и paid по 11 без фильтра дают partial_lower_bound 22. Частичное доказательство только для budget меняет результат на invalid_context, теряется подтверждённое подмножество p. Ожидалось сохранение границы при запрете exact. | extra.py, adm/reference/place_aggregation.py 1333–1353. Stage 03 completeness-contract.md 54 |
| PASS · Прикладной API | 5 видов вопроса с фильтрами и без, 10/10 вызовов answer_seats. Во всех ответах value=None и запрошенная цель в missing_targets. Повторная валидация сериализованного SeatAnswer прошла. | api.py, andromeda_api/routers/v2.py 392–412, application/seat_aggregation.py 165–225, adm/details.py 126–140 |

Итог исходного среза — FAIL для SDK. Исправления требуют повторения примеров на новой редакции.
