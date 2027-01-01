# Проверки H9 и дополнительные чтения

Испытывались Product [`ff622afbde15aae7a487615293b9d7473b014064`](https://github.com/artemnoor/andromeda/tree/ff622afbde15aae7a487615293b9d7473b014064) и Research [`61d4d83d740809c808930e74c3b9b6f66f6898ba`](https://github.com/artemnoor/andromeda-db-research/tree/61d4d83d740809c808930e74c3b9b6f66f6898ba). Для проверки ссылок с номерами строк используйте эту пару. Публикация результатов включает более поздние изменения, перечисленные в [протоколе](../../validation/H9.md).

- [Установка и демо](installation/independent.md) и [8 проверяемых сумм выходов](installation/independent.json).
- [Статическая карта 21 группы потребителей](trace/consumers.csv) и [выводы](trace/review.md). Для 135 уникальных указателей сохранены [отпечатки строк](trace/line-hashes.json). Текст каждой строки без перевода строки кодируется в UTF-8. Пути `docs/` относятся к Research, `backend/` и `frontend/` к Product.
- [Обязательства](obligations/obligations.csv) и [границы локального допуска](obligations/review.md) проверялись до последующих опытов S10, S13, полного сопоставления компетенций и форм контроля.
- [Риск при отложенном поиске](transition/review.md) и [повторное ревью исправления](transition/followup.md).
- [Опыт S10](s10/review.md). Исполняемый клиент размещён отдельно в [data/s10](../../data/s10/README.md).
- [Чтение планов A](plan/reading.csv) и [чтение B](grid/reading.csv) с указанием координат. [Сопоставление](../../data/tver/check_grid.py).
- [Полное чтение чисел КЦП](candidates/reading.csv), [второе чтение 14 строк](seats/manual.csv) и [контроль по семи столбцам](seats/reading.csv). [Сопоставление](../../data/s13/README.md).

Рецензентами были независимые агенты. Они не заменяют реальных редакторов и согласование прав владельцем. Файлы проверки [контрольных сумм](static-checks.json) различают исходный байтовый ввод и нормализованную копию. В опубликованных текстах используются UTF-8, LF и строки без конечных пробелов.
