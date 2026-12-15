# ADR-023 — Доступ: RBAC + RLS/защищённые представления + query-time revocation

**Статус:** accepted_stage03_logical. **Связи:** `access-control.md`, `contracts/access-revocation.json`, H10.1/H10.2, P-14/P-26/P-28, REQ-GOV-01/02/04, INV-GOV-001/002.

## Контекст
В продукте v1.0.1 нет RBAC/SSO для записи (single-admin/site-editor/sqladmin read-only; CLI actor check); сохранённые результаты доступны по opaque токену без retention/revoke; публичный POST без rate limit; проекции/Directus/поиск/кеш/экспорт могут обходить фильтры. Исследование H10.1/H10.2: RLS/защищённые представления + версия полномочий в производном ответе устраняли утечки при отзыве (0/100), но один кластер не доказывает распределённую безопасность.

## Альтернативы
1. Только application-фильтры — обход через SQL/проекции/экспорт/кеш; отклонено.
2. Только RLS — не покрывает кеш/поиск/экспорт/security definer/владельца; недостаточно.
3. **RBAC (actor/role/permission/permission_grant с областями) + PostgreSQL RLS/защищённые представления/сервисные роли + query-time проверка authorization_version + протокол отзыва/аудит + threat model owner/definer** — принято.

## Решение
Различать чтение/изменение/проверку/публикацию/просмотр доказательств/черновиков/пользовательских данных/технические операции; область: организация/модуль/объект/операция/выпуск/статус. RLS/views/security definer с фиксированным search_path; приложение не имеет DML канонических таблиц; отзыв атомарно меняет grant/version и немедленно закрывает данные в API/проекциях/поиске/кеше/экспорте; аудит/метрики ошибок; DBA/owner bypass явно документирован. Rate limit/quota — эксплуатационный контракт (P-28) Stage05/06. `gov.retention_policy` управляет retention/revocation для saved result/analytics/evidence.

## Последствия
- (+) Единая проверка до выдачи для всех каналов; отзыв немедленный; аудит; совместимость с RLS/views Stage05.
- (−) Физические политики/роли/SSO/Directus/Playwright — Stage05/06; owner/DBA обходит RLS; распределённая безопасность/кеши/экспорт требуют отдельных проверок; юридические сроки открыты.
- Проверки: PG T08 RLS before 1/after revoke 0/direct insert denied/owner bypass noted; guard access/revocation; mutation M13; validator access policy; negative test; Stage04 100 queries negative plan.
