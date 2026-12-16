# ADR-002 — Владение объектами, default-deny RLS и fail-closed доступ

- Статус: принято (Stage 05.1)
- Контекст: прикладные роли не должны иметь прямого DML/DDL; доступ зависит от организации,
  модуля, объекта, операции, выпуска, статуса данных и периода действия.
- Решение: все таблицы принадлежат `andromeda_db2_owner`; прикладные группы
  `importer/editor/reviewer/reader/service` не имеют табличных привилегий. RLS включён на всех
  таблицах без policies (default deny). Все операции идут через `SECURITY DEFINER` функции с
  `search_path = pg_catalog, pg_temp`; `PUBLIC` не имеет `EXECUTE`. Сессия выдаётся сервером как
  opaque token, привязанный к `session_user`; клиентские `andromeda.*` claims игнорируются.
  Шестимерный scope проверяется fail-closed (unknown/omitted → отказ); `valid_period` — полуинтервал
  по серверному времени; `not_applicable` не совпадает с произвольным значением. Отзыв grant
  бампает глобальную `gov.access_epoch`, что инвалидирует старые сессии; вставка нового grant epoch
  не бампает.
- Последствия: прямой SQL прикладных ролей даёт `42501`; глобальный epoch требует перевыпуска токена
  после изменения прав; owner/DBA bypass остаётся остаточным риском. Проверено
  `test_m1_foundation.py`, `test_m6_security.py`.
