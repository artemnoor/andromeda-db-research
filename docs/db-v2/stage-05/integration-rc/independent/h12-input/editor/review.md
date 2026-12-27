# Независимое статическое pre-release ревью основания отзыва

Проверена незакоммиченная дельта к H12, включая новые файлы. Product 15a0b2434ea47199aa07965994cfd14b4fa2684a, Research f7c7f90d1a39799e33519bbfe0fb3225d76cc271. Ссылки указаны от корней соответствующих репозиториев. Требования Research — `db-v2/stage-02/requirements-traceability.csv:60` (REQ-PUB-03) и `db-v2/stage-02/business-invariants.csv:48` (INV-PUB-002). Это разбор исходников до исправлений. Браузер, БД, сеть и тесты не запускались.

## C/D · FAIL по коду клиента при потере ответа

Product, `frontend/app/routes/editor.tsx:59–105,177–199` (Editor, run, submitChange), `frontend/src/features/cohorts/use-live.ts:8–12,30–46,61–84` (useLive, useLiveView), `frontend/src/features/cohorts/api.ts:130–140` (change).

1. Отправить отзыв на выпуске A. Дать серверу зафиксировать B и оборвать доставку ответа клиенту.
2. Вернуться во вкладку или дождаться фонового чтения. Текущая карточка уже снята, поэтому GET вернёт 404.
3. Ожидается возможность вручную запросить квитанцию той же команды. Теперь current отсутствует, форма отзыва снята, submitChange требует current. Команда осталась в retry, но отправить её нельзя. Для проверки основания нужен неизвестный B. Запросить его по A нельзя. После следующей публикации и общий текущий выпуск уже другой.

В `frontend/tests/db2/editor.test.tsx` тест «requires a separate reason and reuses a command only for an identical retry» моделирует 403 при доступной карточке. Нужен также сценарий выше с повтором исходных параметров из памяти вкладки независимо от current. Проверить replayed=true, неизменность UUID команды, выпуск B, единственное решение и чтение причины по B. Отделить смену редактора или программы от повтора. Утраты записи в БД этот сценарий не показывает.

## C · PARTIAL по проверке конфликта

Product, `frontend/app/routes/editor.tsx:25–29,156–192` (Editor). После смены A на B сохранённая причина блокирует отзыв. Любое следующее изменение текста присваивает base текущего B. При обновлении между нажатиями предупреждение исчезает, хотя редактор не нажимал «Причина сверена с новым выпуском». Это ограничение интерфейса при требовании явной сверки. Сервер получает B и проверяет его корректно. Для явной сверки сохранить исходную базу до подтверждения либо полной очистки. В `frontend/tests/db2/editor.test.tsx` тест «requires review after a revoke conflict and clears the reason when changing program» стоит дополнить вводом символа перед подтверждением.

## D/E · Что подтверждено чтением кода

- Product, `backend/db_v2/andromeda_db2/migrations/versions/0038_withdrawal_reason.py` (upgrade) продолжает 0037. В `backend/db_v2/andromeda_db2/sql/0038_withdrawal_reason.sql:36–54,148–181` portal.activate включает причину в отпечаток, возвращает прежнюю квитанцию до проверки текущего выпуска, сохраняет основание в решении и добавляет выпуск, дельту и событие. Обновляется указатель карточки. Старый повтор без основания возможен для уже выполненной команды на уровне SQL. Новый публичный вызов требует reason.
- Там же с строки 187 portal.withdrawal_at читает конкретную пару карточки и выпуска отзыва, сверяет решение, автора и организацию, проверяет права участников, различает legacy_unknown и recorded. В `backend/db_v2/tests/test_withdrawal_reason.py` проверяются конкуренция, изменение причины, повтор после миграции и отказ после добавления партнёра. В `backend/db_v2/tests/test_catalog_interval.py` прежняя команда с 0030 остаётся исторической.
- Product, `backend/db_v2/andromeda_db2/portal.py` (Portal.revoke, Portal.withdrawal), `backend/services/api/src/andromeda_api/routers/v2.py` (RevokeCommand, revoke, withdrawal), `frontend/src/features/cohorts/api.ts` (withdrawal) и WithdrawalPanel в редакторе образуют отдельный путь чтения по ID. Проверка 401 и сопоставление причины, старого ответа, SDK, времени и решения предусмотрены в Research, `docs/db-v2/stage-05/integration-rc/operations.py:258–310,500,697–711` (check_withdrawal, check_recovery, scenario). Сценарий с известным ID не покрывает потерю квитанции.
- В просмотренных действующих клиентах дополнительных вызовов нового отзыва без причины не обнаружено. Research сохраняет исторические проверки и использует адаптации `docs/db-v2/stage-05/integration-rc/parity/current_probe.py` и `docs/db-v2/stage-05/integration-rc/parity/offer_identity.py`. Исполнение и восстановление остаются предметом полной приёмки.
