# -*- coding: utf-8 -*-
"""Generate Stage 02 traceability mappings from the model and Stage 01 research."""
from __future__ import annotations

import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
STAGE = os.path.dirname(HERE)
STAGE01 = os.path.join(os.path.dirname(STAGE), "stage-01")


def write_csv(name, rows, fields):
    with open(os.path.join(STAGE, name), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


PROBLEMS = [
    ("P-01", "Неполная защита неизменяемости committed-выпусков", "DIRECT", "REQ-PUB-01;REQ-PUB-02", "PUB-001;PUB-002", "INV-PUB-001", "MODEL+STAGE03", "Модель различает выпуск/активацию и запрещает мутацию активного выпуска; физические триггеры/права — Stage 03.", "Остаётся риск DML в обход приложения.", "MODELED", "EV-001;EV-024"),
    ("P-03", "Production-БД/бэкапы/восстановление не проверены", "NONE", "", "", "", "AUDIT_LIMITATION", "Концептуальная модель не может подтвердить production; нужен отдельный доступ/этап.", "Production parity/RPO/RTO неизвестны.", "AUDIT_LIMITATION", "EV-001;EV-002"),
    ("P-04", "Двойной учёт мест при наивном JOIN", "DIRECT", "REQ-ADM-06;REQ-ADM-07;REQ-UNC-02", "ADM-008;ADM-009;ADM-010", "INV-ADM-001;INV-ADM-002;INV-ADM-006;INV-ADM-007", "MODEL+STAGE03", "ADM-008 с областью/видом/семантикой; ADM-009; агрегатор; API должен вызывать агрегатор.", "Сырые пулы API могут остаться; UI/consumer обход.", "MODELED", "EV-007;EV-026"),
    ("P-05", "Пробелы provenance", "DIRECT", "REQ-PRV-01;REQ-PRV-02;REQ-PRV-04", "PRV-001;PRV-002;PRV-005;PRV-008;PRV-010", "INV-PRV-001;INV-PRV-005", "MODEL+STAGE03", "Отсутствие артефакта/фрагмента — явное состояние; accepted fact имеет основание/исключение.", "Retention/архив и независимая проверка — Stage 03/04.", "MODELED", "EV-006;EV-001"),
    ("P-06", "Повторяющиеся коды программ", "DIRECT", "REQ-PRG-01;REQ-IDN-01;REQ-IDN-03", "PRG-004;PRG-005;ORG-008;IDN-001", "INV-PRG-001;INV-IDN-001;INV-IDN-003", "MODEL", "Код имеет область; одинаковый код не сливает программы; ITMO подтверждает две программы 01.03.02.", "Поиск/UI может продолжать ранжировать по коду; Stage 03 контракт.", "MODELED", "EV-011;EV-026"),
    ("P-07", "Неразрешённые ссылки/принадлежность кафедрам", "DIRECT", "REQ-ORG-05;REQ-CUR-05", "ORG-003;ORG-005;PRG-007;CUR-007;PRV-012", "INV-ORG-001;INV-CUR-001;INV-IDN-003", "MODEL+STAGE03", "Явные типы отношений/исполнителей и очередь разрешения; multiple departments поддерживаются.", "Исторические unresolved строки требуют ручного решения.", "PARTIAL", "EV-004;EV-001"),
    ("P-08", "Классификация: needs_review/расхождение таксономий", "DIRECT", "REQ-CLS-01;REQ-CLS-02;REQ-CLS-03", "CLS-001;CLS-002;CLS-003;CLS-004;CLS-005;GOV-007", "INV-CLS-001;INV-CLS-002;INV-CLS-003", "MODEL+STAGE04", "Версии таксономии/результаты/ review_status/решения; 16 и 22 версии не смешиваются.", "Текущий bundle не содержит классификацию; исторические 4 240 needs_review требуют проверки.", "MODELED", "EV-023;EV-001"),
    ("P-09", "Ограниченная темпоральность", "DIRECT", "REQ-TMP-01;REQ-TMP-02;REQ-TMP-03", "PRV-006;PRV-007;PRV-010;GOV-007;PUB-003", "INV-TMP-001;INV-TMP-002;INV-TMP-003", "MODEL+STAGE03", "Различены действие/знание/решение/публикация; ретро-исправление сохраняет прошлое.", "Физическое хранение истории — Stage 03; миграция NULL-периодов.", "MODELED", "EV-001;EV-025"),
    ("P-10", "Область кампуса/филиала/региона не нормализована", "DIRECT", "REQ-ORG-06;REQ-PRG-03;REQ-ADM-02", "ORG-006;ORG-005;PRG-007;ADM-018;ADM-019", "INV-ORG-001;INV-PRG-003", "MODEL+STAGE03", "Кампус/филиал/административная принадлежность — разные сущности/отношения; область реализации/цены/статистики явная.", "Миграция строк campus_scope — Stage 03/04.", "MODELED", "EV-010;EV-016;EV-017"),
    ("P-11", "Разрешение конфликтов manual_review не журналируется", "DIRECT", "REQ-PRV-03;REQ-GOV-02;REQ-GOV-03", "PRV-009;PRV-012;GOV-007", "INV-PRV-004;INV-PRV-006;INV-TMP-002", "MODEL+STAGE03", "Конфликт/задача/решение/основание/до-после; аудит обязателен.", "Исторические решения без журнала не восстановимы полностью.", "MODELED", "EV-001;EV-024"),
    ("P-13", "Пользовательское состояние/аналитика вне БД", "DIRECT", "REQ-GOV-04;REQ-GOV-05;REQ-CAR-04", "CAR-009;GOV-008;GOV-009;GOV-010", "INV-CAR-002;INV-GOV-003", "MODEL+STAGE03", "Границы: сохранённый результат/события/метрики отделены; retention/consent.", "Аккаунты/история/аналитика остаются внешними/будущими.", "PARTIAL", "EV-001;EV-013"),
    ("P-14", "Нет RBAC/SSO для записи; single-admin", "DIRECT", "REQ-GOV-01;REQ-GOV-02", "GOV-001;GOV-002;GOV-003;GOV-004;GOV-007", "INV-GOV-001;INV-GOV-002", "MODEL+STAGE03", "Концептуальные субъекты/роли/права/аудит; окончательная RBAC/RLS — Stage 03.", "Runtime site-editor/sqladmin не проверялся.", "PARTIAL", "EV-001;EV-024"),
    ("P-15", "Поиск только по подстроке", "NONE", "REQ-C-01", "CUR-011;PRG-005;CLS-005", "", "STAGE03/STAGE05", "Поиск — производный слой; модель требует версии входа/текста/доступа, но не физический индекс.", "Семантический поиск не входит в обязательное ядро.", "EXTERNAL", "EV-019;EV-021"),
    ("P-16", "Публикация/read-model/retention", "DIRECT", "REQ-PUB-01;REQ-PUB-02;REQ-GOV-04", "PUB-001;PUB-002;PUB-003;GOV-010", "INV-PUB-001;INV-PUB-002", "MODEL+STAGE03", "Выпуск/публикация/архив/хранение разделены; active release immutable.", "Полный пересчёт/retention — Stage 03.", "MODELED", "EV-001;EV-024"),
    ("P-17", "Ограниченная расширяемость (BMSTU-only)", "DIRECT", "REQ-ORG-01;REQ-PRG-01;REQ-EXT-01;REQ-EXT-03", "ORG-004;EXT-001;EXT-002;EXT-003", "INV-EXT-001;INV-EXT-002", "MODEL+STAGE03", "Типы подразделений/справочники/расширения; ИТМО/УрФУ проверены.", "Новые вузы требуют независимой проверки/разметки (T45).", "MODELED", "EV-010;EV-014;EV-019"),
    ("P-18", "Несогласованный словарь", "DIRECT", "REQ-PRG-01;REQ-CUR-04;REQ-ORG-04", "глоссарий;PRG-004;PRG-005;PRG-007;CUR-005;CUR-007", "INV-PRG-001;INV-CUR-004", "MODEL", "Термины определены, внутренние термины вынесены; код/название не ID.", "Локальные термины вузов в справочниках/расширениях.", "MODELED", "glossary.md;EV-010;EV-014"),
    ("P-19", "Редактирование только CLI/CSV", "DIRECT", "REQ-GOV-02;REQ-GOV-03", "GOV-004;GOV-005;GOV-006;GOV-007", "INV-GOV-001", "MODEL+STAGE03", "Workflow предложение→проверка→решение→публикация; UI — Stage 03+.", "Текущие site-editor/sqladmin не закрывают модерацию.", "PARTIAL", "EV-001;EV-024"),
    ("P-20", "PG16-требование закрыто проверкой PG16.12", "NONE", "", "", "", "NOT_APPLICABLE", "Техническая проблема закрыта аудитом; модель не зависит от версии.", "Нет.", "NOT_APPLICABLE", "EV-001;EV-025"),
    ("P-21", "Производный snapshot профтеста не соответствует bundle", "DIRECT", "REQ-CAR-03;REQ-CAR-04;REQ-PUB-01", "CAR-008;CAR-009;PUB-001;CAR-007", "INV-CAR-001;INV-CAR-002;INV-PUB-001", "MODEL+STAGE03", "Рекомендация/сохранённый результат обязаны ссылаться на версии; stale/revoked.", "Генерация snapshot и fail-closed discover — Stage 03/продукт.", "MODELED", "EV-012;EV-013;EV-025"),
    ("P-22", "Неполнота приёмных данных/метрик", "DIRECT", "REQ-UNC-01;REQ-UNC-02;REQ-ADM-09", "ADM-008;ADM-018;ADM-019;PRV-007", "INV-UNC-001;INV-UNC-002;INV-ADM-007", "MODEL+STAGE04", "Явные unknown/not_stated/withheld; 0 и false — известные значения; агрегаты раскрывают неполноту.", "Данные источников остаются неполными; нужна разметка.", "MODELED", "EV-025;EV-001"),
    ("P-25", "Дублирование расчётов в клиентах", "DIRECT", "REQ-ADM-07;REQ-UNC-02", "ADM-010;GOV-009;CAR-008", "INV-ADM-002;INV-UNC-002", "MODEL+STAGE03", "Агрегаты/показатели — производные с версией правила; серверный контракт — Stage 03.", "Клиенты могут продолжать считать локально.", "PARTIAL", "EV-001;EV-026"),
    ("P-26", "prof_test_saved_results без retention/удаления/отзыва", "DIRECT", "REQ-CAR-04;REQ-GOV-04", "CAR-009;GOV-010", "INV-CAR-002", "MODEL+STAGE03", "Retention policy, revoke/delete/expiry, token hash, минимизация ПДн.", "Реализация удаления/аудита — Stage 03; legal basis открыт.", "MODELED", "EV-012;EV-001"),
    ("P-27", "release_key/payload ссылки без FK/валидации", "DIRECT", "REQ-CAR-04;REQ-PUB-01", "CAR-009;PUB-001", "INV-CAR-002;INV-PUB-001", "MODEL+STAGE03", "Обязательная ссылка на выпуск/алгоритм/политику; произвольный release запрещён.", "Текущая таблица immutable; миграция/ограничения — Stage 03.", "MODELED", "EV-012;EV-001"),
    ("P-28", "Публичный POST без rate limit/квоты", "NONE", "REQ-GOV-01", "CAR-009", "INV-GOV-002", "STAGE03", "Это эксплуатационное/API-ограничение, не предметная сущность; модель требует права/политики.", "Rate limit/квоты — Stage 03/продукт.", "EXTERNAL", "EV-012;EV-001"),
    ("P-29", "Документация противоречит коду", "NONE", "", "", "", "PRODUCT_DOCS", "Не решается концептуальной моделью; нужно обновление документации/OpenAPI.", "Docs drift сохраняется.", "NOT_APPLICABLE", "EV-002;EV-001"),
    ("P-30", "validation_report.json stale", "NONE", "REQ-PRV-01", "PUB-001;PRV-002", "", "PRODUCT_PIPELINE", "Модель различает артефакт/выпуск/манифест; генерация отчёта — продукт/Stage 03.", "Stale report может вводить в заблуждение.", "EXTERNAL", "EV-003;EV-001"),
    ("P-31", "site-editor без defaults.json", "NONE", "", "GOV-004;PUB-003", "", "PRODUCT/EXTERNAL", "Контент-контур внешний/вспомогательный; концептуальная модель не требует defaults.json.", "Runtime остаётся заблокированным.", "NOT_APPLICABLE", "EV-001;EV-002"),
    ("P-32", "prof_test_saved_result_create доверяет payload_sha256", "DIRECT", "REQ-CAR-04", "CAR-009", "INV-CAR-002", "MODEL+STAGE03", "Payload digest должен проверяться канонизацией/правилом, а не доверяться клиенту.", "Криптографическая проверка — Stage 03.", "MODELED", "EV-012;EV-001"),
    ("P-33", "Интеграционные тесты ожидают старые счётчики", "NONE", "", "", "", "PRODUCT_TESTS", "Тестовая проблема продукта; концептуальная модель не меняет ожидания.", "P-33 остаётся у продукта.", "NOT_APPLICABLE", "EV-001;EV-003"),
]


def build_problem_traceability():
    fields = ["problem_id", "title", "model_relevance", "requirement_ids", "model_parts", "invariant_ids", "resolution_type", "stage_action", "residual_risk", "status", "evidence"]
    write_csv("problem-traceability.csv", [dict(zip(fields, p)) for p in PROBLEMS], fields)


ASIS = [
    ("universities", "table", "Организация + код + город + сайт + note", "ORG-001;ORG-006;ORG-008", "Организация, кампус/локация, внешний код", "SPLIT", "Разделить организацию, локацию и внешний идентификатор; код — в области издателя.", "Смешение города и кампуса; код как ID", "Город/сайт остаются атрибутами/утверждениями, а не ID", "Разрешается через ORG-006/ORG-008 и периоды", "EV-004;EV-005", "REQ-ORG-01;REQ-IDN-01"),
    ("directions", "table", "Направление + код + название + уровень/срок", "PRG-002;PRG-004;PRG-005", "Классификатор, направление в организации, программа", "SPLIT", "Выделить внешний классификатор и локальное направление; программу не выводить из строки направления.", "Код направления смешан с программой/профилем", "Одинаковый код в разных вузах/нескольких программах допустим", "Разделение уровней и внутренних ID", "EV-004;EV-011", "REQ-PRG-01;REQ-PRG-02"),
    ("departments", "table", "Кафедра + faculty_name строкой + адрес/campus_scope", "ORG-003;ORG-004;ORG-005;ORG-006", "Подразделение, тип, орготношение, кампус", "SPLIT", "faculty_name → типизированное отношение/подразделение, campus_scope → кампус.", "Один parent-child и string-иерархия", "Тип/родитель/территория выражаются отдельно", "Не выводить подчинение из адреса/названия", "EV-004;EV-010;EV-014", "REQ-ORG-01;REQ-ORG-04;REQ-ORG-06"),
    ("direction_departments", "table", "Связь направление-кафедра + source_relation_type", "ORG-005;REL-026", "Типизированное участие/ответственность", "TRANSFORM", "Сохранить source_relation_type как основание, добавить семантический тип и период.", "Смешение owner/coordinator/teaching", "Роль должна быть явной; несколько кафедр допустимы", "Unknown role → needs_review, не догадка", "EV-004;EV-005", "REQ-ORG-04;REQ-PRG-03"),
    ("educational_programs", "table", "Профиль/программа + code + department + campus", "PRG-005;PRG-006;PRG-007", "Программа, профиль, реализация", "SPLIT", "Разделить программу, профиль и реализацию; форму/язык/срок/кампус отнести к реализации.", "Одна строка смешивает 4 объекта; profile_code не ID", "Идентичность программы — внутренний ID; code — внешний/локальный", "Профиль может отсутствовать; несколько реализаций", "EV-004;EV-011", "REQ-PRG-01;REQ-PRG-03"),
    ("educational_program_departments", "table", "Связь программа-кафедра + relation_type/verification", "REL-026;ORG-003", "Ответственность/исполнение", "TRANSFORM", "Сохранить verification_status и relation_type как типизированное отношение.", "owner/coordinator/teaching смешаны", "Совместная программа имеет несколько участников", "Роль/период/статус явные", "EV-005;EV-001", "REQ-PRG-04;REQ-ORG-05"),
    ("catalog_courses", "table", "Описание курса, привязанное к программе", "CUR-005;CUR-006;CUR-011", "Дисциплина, содержание, образовательный ресурс", "SPLIT", "Отделить ресурс/аннотацию от канонической дисциплины и версии содержания.", "Название курса как дисциплина", "Содержание может быть неизвестно/неполно", "Классификация должна ссылаться на вход/версию", "EV-002;EV-023", "REQ-CUR-04;REQ-CUR-07"),
    ("study_plans", "table", "План + program + год + profile + статус + метаданные", "CUR-001;CUR-002;CUR-003;CUR-011", "План, редакция, когорта/применимость, документ", "SPLIT", "Выделить план, редакцию, применимость/год набора и документ; unavailable не удаляет план.", "План = программа/документ; NULL год", "Версия/период/документ могут быть неизвестны", "Unknown applicability маркируется; парсинг не онтология", "EV-004;EV-025", "REQ-CUR-01;REQ-CUR-02"),
    ("curriculum_items", "table", "Строка плана: дисциплина/семестр/часы/ЗЕТ/контроль/кафедра/row payload", "CUR-007;CUR-005;CUR-006;CUR-008;CUR-009", "Экземпляр, дисциплина, содержание, формы контроля, выбор", "SPLIT", "Разделить экземпляр и множество форм контроля; нагрузки — типизированный workload; дубликаты marked ambiguous.", "Одна assessment_type; смешение строк-заголовков; duplicate discipline/semester", "Строка-заголовок не является экземпляром", "Filter is_data_row; duplicate detection", "EV-004;EV-005", "REQ-CUR-03;REQ-CUR-05"),
    ("subject_taxonomies", "table", "Таксономия + версия + название", "CLS-001;CLS-002", "Таксономия и версия", "PRESERVE", "Сохранить ключ/версию, добавить период/статус/назначение.", "Версия не отделена в модели", "Версия может быть архивной/неопубликованной", "Результаты ссылаются на версию", "EV-023", "REQ-CLS-01"),
    ("subject_taxonomy_categories", "table", "Код/ordinal/имя/определение категории", "CLS-003", "Категория версии", "PRESERVE", "Сохранить ordinal/имя, добавить parent/версию.", "16 категорий vs 22 области в коде", "Иерархия может отсутствовать", "Не смешивать версии", "EV-023", "REQ-CLS-01"),
    ("subject_classification_runs", "table", "Запуск метода/провайдера/ digest/ counts/cost", "CLS-004", "Запуск/способ", "TRANSFORM", "Добавить status/частичность, связь с версией таксономии и входом.", "Complete-only check теряет частичные запуски", "Частичный/неудачный запуск — состояние", "Не выдавать частичный за complete", "EV-023;EV-001", "REQ-CLS-02"),
    ("subject_classifications", "table", "Результат на item/course + category/confidence/probabilities/review", "CLS-005;GOV-007", "Результат, статус проверки, решение", "TRANSFORM", "Добавить decision_ref, несколько результатов, версию таксономии; needs_review явный.", "review_status скрыт/один результат", "Несколько категорий/результатов допустимы", "Не выдавать needs_review как approved", "EV-023;EV-001", "REQ-CLS-02;REQ-CLS-03"),
    ("admission_campaigns", "table", "Кампания + год + вид + уровень", "ADM-001", "Кампания", "PRESERVE", "Сохранить год/вид/уровень, добавить статус/период.", "Одна кампания 2026", "Несколько кампаний по уровням/видам", "Идентичность по организации/году/виду/уровню", "EV-007", "REQ-ADM-01"),
    ("campaign_calendar_events", "table", "Событие/срок + date/time/text", "ADM-002", "Этап/срок", "TRANSFORM", "Добавить stage_kind и явное unknown/date_text.", "Даты могут быть NULL", "Неизвестный срок не «всегда»", "date_interval/unknown", "EV-007", "REQ-ADM-01;REQ-UNC-01"),
    ("funding_types", "table", "Форма финансирования", "ADM-004", "Справочное значение", "PRESERVE", "Сохранить код/название в области кампании.", "Одна ось", "Не смешивать с квотой", "Код+справочник", "EV-007", "REQ-ADM-03"),
    ("quota_types", "table", "Вид квоты", "ADM-005", "Справочное значение", "PRESERVE", "Сохранить код/название, добавить scope_kind.", "Квота как количество", "Отдельная/особая/целевая", "Количество — ADM-008", "EV-007", "REQ-ADM-03"),
    ("program_offerings", "table", "Предложение + direction/program/department + формы/кампус + budget/paid/quota places", "ADM-003;ADM-008;PRG-007", "Предложение, реализация, распределения мест", "SPLIT", "Поля мест вынести в ADM-008 с областью; предложение отделить от программы/реализации.", "Смешение offering и places; 127 unresolved", "Часть ссылок unresolved", "Unresolved → очередь, не фиктивный FK", "EV-009;EV-001", "REQ-ADM-02;REQ-ADM-06"),
    ("competition_pools", "table", "Пул + places + scope_level + target/funding/quota", "ADM-007;ADM-008", "Пул и распределение", "SPLIT", "Пул — условия конкурса; places — отдельное утверждение с областью/семантикой.", "places как свойство пула", "Общий пул на несколько предложений", "Один пул учитывается один раз", "EV-007;EV-026", "REQ-ADM-06;REQ-ADM-07"),
    ("competition_pool_offerings", "table", "Связь пул-предложение", "ADM-020;REL-040;REL-041", "Участие предложения в пуле; пересечение", "TRANSFORM", "Сохранить связь как ADM-020; не выводить места из числа связей; пересечения — ADM-009.", "2571 связей; naive 10758", "Одно предложение в нескольких пулах", "Связь не умножает места", "EV-007;EV-026", "REQ-ADM-02;REQ-ADM-07"),
    ("place_quota_assertions", "table", "Утверждение мест/квоты (сейчас пусто)", "ADM-008;ADM-009", "Распределение/пересечение", "PRESERVE", "Сохранить assertion-семантику, добавить scope/kind/validity.", "Таблица пуста, исторических данных нет", "Неизвестное пересечение", "Отсутствие строк — не 0", "EV-005;EV-007", "REQ-ADM-06;REQ-ADM-07"),
    ("admission_exams", "table", "Экзамен code/name", "ADM-011", "Определение испытания", "PRESERVE", "Name может быть кодом; добавить exam_kind/subject_area.", "Название = код", "Внутренние/творческие испытания", "Отделить от узла требования", "EV-008", "REQ-ADM-04"),
    ("admission_requirement_sets", "table", "Набор требований + category + raw tree + validity", "ADM-012", "Версия правила", "TRANSFORM", "Выделить версию/статус/область/root; raw tree — наблюдение, не единственная модель.", "Нет отдельных исключений/версий", "Разные категории/кампании", "Исключения — ADM-014", "EV-008;EV-018", "REQ-ADM-04"),
    ("admission_requirement_nodes", "table", "Узлы AND/OR/AT_LEAST/exam/min_score", "ADM-013", "Узел дерева", "PRESERVE", "Сохранить семантику операторов; добавить version/root constraints.", "min_count/ordinal/nodes", "Цикл/несколько корней", "Валидировать дерево", "EV-008", "REQ-ADM-04"),
    ("offering_requirement_links", "table", "Связь offering-requirement set", "ADM-012;REL-051", "Область применения правила", "TRANSFORM", "Сделать scope/version явными; не дублировать дерево.", "Relation type строка", "Одно правило на несколько предложений", "Scope refs", "EV-008;EV-005", "REQ-ADM-04"),
    ("tuition_assertions", "table", "Стоимость + direction + amount/currency + year/campus/raw", "ADM-018", "Утверждение о стоимости", "TRANSFORM", "Сохранить сумму/валюту, добавить subject_scope/validity/evidence/status; конфликты сохранять.", "NULL периоды; direction без формы/кампуса", "Разные цены по формам/кампусам/годам", "Конфликт → PRV-009/010", "EV-007;EV-001", "REQ-ADM-08;REQ-PRV-03"),
    ("historical_admission_statistics", "table", "Историческая статистика + баллы/зачисленные + snapshot", "ADM-019", "Наблюдение статистики", "TRANSFORM", "Добавить score_kind/stage/scope/evidence; не смешивать годы.", "NULL minimum/score", "Разные этапы/конкурсы", "Unknown явный", "EV-001;EV-025", "REQ-ADM-09;REQ-UNC-01"),
    ("admission_statistics", "table", "Текущая статистика + score/admitted/status", "ADM-019", "Наблюдение статистики", "TRANSFORM", "То же, что historical; статус/снимок/этап явные.", "NULL score 93/318", "Предварительные/итоговые", "Не выдавать NULL за 0", "EV-001;EV-025", "REQ-ADM-09;REQ-UNC-01"),
    ("individual_achievement_policies", "table", "Правило ИД + баллы/документ", "ADM-015", "Правило достижения", "PRESERVE", "Добавить версию/условия/категории; факт наличия — отдельно.", "Правило и факт смешаны", "Разные баллы в кампаниях", "Не выводить факт из правила", "EV-008", "REQ-ADM-05"),
    ("admission_documents", "table", "Документ + group/scope/captured", "PRV-003;PRV-004", "Документ и редакция", "SPLIT", "Разделить документ/редакцию/артефакт; captured — состояние.", "document_id integer/локальный", "Копии/редакции", "Номер не глобальный ID", "EV-007;EV-001", "REQ-PRV-01;REQ-PRV-02"),
    ("admission_document_pages", "table", "Страница/текст документа", "PRV-005", "Фрагмент", "TRANSFORM", "Страница → фрагмент с локатором/доступностью; текст не заменяет цитату.", "page_text как доказательство", "Отсутствующий текст", "availability_status", "EV-007;EV-001", "REQ-PRV-01;REQ-PRV-04"),
    ("admission_result_sources", "table", "Результат/источник + URL/sha/stored", "PRV-002;PRV-008", "Артефакт/свидетельство", "TRANSFORM", "Выделить артефакт и evidence-link; stored/omission причины.", "Источник не документ", "Копии/отсутствие", "Не путать с фактом", "EV-007;EV-006", "REQ-PRV-01;REQ-PRV-02"),
    ("source_artifacts", "table", "Захват источника + storage status", "PRV-002", "Артефакт", "PRESERVE", "Сохранить URL/хэш/размер/статус; добавить semantic availability.", "0 сохранённых, 523 omitted", "Приватность/не захвачен", "Отсутствие — явное", "EV-006;EV-001", "REQ-PRV-01;REQ-PRV-04"),
    ("source_observations", "table", "Сырой payload неформализованной таблицы", "PRV-006", "Наблюдение", "TRANSFORM", "Добавить dataset/method/fragment/observed_at; payload — исходное значение.", "Payload без локатора", "Повторный импорт", "Дедупликация по ключу/времени", "EV-006;EV-005", "REQ-PRV-02;REQ-TMP-01"),
    ("source_relationships", "table", "Verbативные source/target/relation", "REL-...;PRV-007", "Типизированная связь/утверждение", "TRANSFORM", "Сопоставить с типизированными связями; не хранить как универсальный граф.", "Смешение relation types", "Неизвестный тип", "Неизвестное → registry/review", "EV-006;EV-005", "REQ-ORG-04;REQ-EXT-01"),
    ("source_evidence", "table", "Мост запись↔источник/локатор", "PRV-008", "Свидетельство", "TRANSFORM", "Добавить evidence_role/availability/claim ref; наличие не истина.", "quoted_fragment NULL", "104 пула без bridge", "missing — явный статус", "EV-006;EV-001", "REQ-PRV-02;REQ-PRV-04"),
    ("manual_review_items", "table", "Очередь проблем + issue/candidates/status", "PRV-012;GOV-007", "Задача разрешения и решение", "TRANSFORM", "Добавить resolved_by/at/reason/decision; сохранить audit.", "Нет аудита решения", "560 open", "Open не удаляет данные", "EV-006;EV-001", "REQ-PRV-03;REQ-GOV-02"),
    ("data_releases", "table", "Выпуск + release_key/digest/manifest", "PUB-001", "Выпуск", "PRESERVE", "Сохранить release_key/digest/status; добавить immutable/manifest semantics.", "Release-scoped копии", "Архив/retraction", "Active release immutable", "EV-001;EV-024", "REQ-PUB-01;REQ-PUB-02"),
    ("active_data_release", "table", "Указатель активного выпуска", "PUB-002", "Активация", "TRANSFORM", "Смоделировать событие/период активации, один active на область.", "Один глобальный указатель", "Несколько организаций", "Scope + период", "EV-024;EV-001", "REQ-PUB-02"),
    ("data_release_bundle_artifacts", "table", "Состав/артефакт выпуска", "PUB-001;PRV-002", "Манифест/артефакт", "SPLIT", "Разделить манифест выпуска и артефакт источника.", "Digest/состав", "Stale validation report", "Манифест версионируется", "EV-003;EV-001", "REQ-PUB-01;REQ-PRV-01"),
    ("release_activation_events", "table", "Событие активации/архива", "PUB-002", "Активация", "PRESERVE", "Сохранить актора/время/причину; добавить scope.", "История активаций", "Rollback", "Событие, не мутация", "EV-024;EV-001", "REQ-PUB-02"),
    ("proposals", "table", "Редакционное предложение", "GOV-004", "Предложение", "PRESERVE", "Добавить target/status/author/evidence; не канонический факт.", "Workflow в схеме", "Proposal/review/decision", "Статусная модель", "EV-024", "REQ-GOV-02"),
    ("proposal_revisions", "table", "Ревизия предложения/diff", "GOV-005", "Ревизия", "PRESERVE", "Сохранить base/diff/author; добавить audit.", "Diff payload", "Несколько ревизий", "Не перезаписывать", "EV-024", "REQ-GOV-02"),
    ("proposal_evidence_refs", "table", "Ссылки на свидетельства", "PRV-008;GOV-004", "Evidence links", "TRANSFORM", "Связать с типизированными свидетельствами/фрагментами.", "Ссылки без роли", "Отсутствие evidence", "Явная доступность", "EV-024;EV-006", "REQ-PRV-02;REQ-GOV-02"),
    ("proposal_events", "table", "События предложения", "GOV-006;GOV-007", "Проверка/решение", "SPLIT", "Разделить review и decision; decision — отдельный акт.", "Смешение проверки/решения", "Несколько проверок", "Аудит", "EV-024;EV-001", "REQ-GOV-02;REQ-GOV-03"),
    ("prof_test_saved_results", "table", "Opaque-token snapshot + schema/release/payload", "CAR-009;GOV-010", "Сохранённый результат + политика", "TRANSFORM", "Добавить release/algorithm refs, retention/revoke/delete, минимизацию; payload digest проверять.", "Нет FK/retention; payload до 64KB", "Произвольный release/устаревший снимок", "Stale/revoked явные", "EV-012;EV-001", "REQ-CAR-04;REQ-GOV-04"),
    ("prof_test_saved_results.token_sha256", "column", "Хэш opaque-токена", "CAR-009.token_hash", "Хэш токена", "PRESERVE", "Не хранить открытый токен; проверять формат sha256.", "Открытый токен вне БД", "Утечка токена", "Только хэш", "EV-012", "REQ-CAR-04"),
    ("prof_test_saved_results.release_key", "column", "Строковый release без FK", "CAR-009.release_ref;PUB-001", "Ссылка на выпуск", "TRANSFORM", "Сделать обязательную ссылку на выпуск/проверку.", "P-27", "Произвольный release", "Неизвестный release → отказ", "EV-012;EV-001", "REQ-CAR-04;REQ-PUB-01"),
    ("prof-test client state", "frontend", "Клиентский тест/сессия/рекомендации", "CAR-001..008;CAR-009", "Версионируемый тест/результат/рекомендация", "TRANSFORM", "Сохранить версии теста/алгоритма/данных; клиентский результат не канонический.", "Результат только в браузере", "Нет аккаунта/истории", "Saved result отдельно", "EV-013;EV-012", "REQ-CAR-01;REQ-CAR-03"),
    ("prof-test-profile-snapshot.json", "artifact", "Производный snapshot профилей/программ", "CAR-006;CAR-008;PUB-001", "Производный результат с версиями", "DERIVE", "Снимок должен ссылаться на digest/release/algorithm; не источник фактов.", "P-21 mismatch 8431e244 vs 296d966d", "Stale snapshot", "Fail-closed/stale", "EV-013;EV-025", "REQ-CAR-03;REQ-PUB-01"),
    ("site-editor/defaults.json", "service", "Контент/дефолты сайта", "PUB-003;GOV-004", "Внешний контент/публикация", "EXTERNAL", "Внешний контентный контур; модель хранит только ссылку/публикацию.", "P-31/defaults отсутствует", "Контент не академический факт", "Не включать в ядро", "EV-001;EV-002", "REQ-SCOPE-01;REQ-PUB-03"),
    ("sqladmin", "service", "Single-admin SQL-интерфейс", "GOV-001;GOV-002;GOV-003", "Внешний административный интерфейс/права", "EXTERNAL", "Не предметная роль; окончательная RBAC — Stage 03.", "P-14", "Админ не редактор", "Не включать в ядро", "EV-001;EV-024", "REQ-GOV-01"),
    ("analytics_events (/insights/track)", "external_service", "Внешние события/аналитика", "GOV-008;GOV-009", "События/показатели", "EXTERNAL", "Внешний сборщик; в модели — контракт события/метрики.", "P-13", "Событие ≠ факт", "Минимизация/consent", "EV-001;EV-002", "REQ-GOV-05;REQ-GOV-04"),
    ("rule_packs/rule_scopes/rule_pack_versions", "tables", "Версионируемые политики решений", "ADM-012;PRV-011;GOV-003", "Правила/политики/права", "TRANSFORM", "Разделить admission requirements и общие policy/priority; не смешивать с деревьями.", "Таблицы пусты, семантика общая", "Tie по scope", "Специфичность/tie", "EV-005;EV-001", "REQ-ADM-04;REQ-PRV-06;REQ-GOV-01"),
    ("read-model views/directus_read", "views", "57+57 проекций", "DERIVE", "Производные представления", "DERIVE", "Не входят в каноническую модель; версия/доступ/источник выпуска.", "Проекции могут отставать", "Права/видимость", "Fail-closed/stale", "EV-001;EV-024", "REQ-PUB-02;REQ-GOV-02"),
    ("import_batches/migration_audit/service_metadata", "tables", "Операционные метаданные импорта/миграций", "EXTERNAL", "Эксплуатационный контур", "EXTERNAL", "Не предметные сущности; аудит выпуска/импорта остаётся эксплуатационным.", "Не смешивать с академическими фактами", "Retention/ops", "Не включать в ядро", "EV-005;EV-001", "REQ-SCOPE-01"),
    ("database roles/grants", "roles", "4 технические роли/права", "GOV-001;GOV-002;GOV-003", "Субъекты/роли/права", "TRANSFORM", "Концептуальные права; окончательная RBAC/RLS — Stage 03.", "P-14", "Runtime не проверялся", "Stage 03", "EV-001;EV-024", "REQ-GOV-01"),
]


def build_asis():
    fields = ["mapping_id", "as_is_object", "as_is_object_type", "as_is_semantics", "to_be_object", "to_be_semantics", "transformation", "normalization", "potential_loss", "ambiguity", "resolution", "evidence", "requirement_ids"]
    rows = []
    for i, row in enumerate(ASIS, start=1):
        rows.append(dict({"mapping_id": f"ASIS-{i:03d}"}, **dict(zip(fields[1:], row))))
    write_csv("as-is-to-to-be.csv", rows, fields)


CLASS_MAP = {
    "К01": (["ORG-001", "ORG-003", "ORG-008", "PRG-004", "PRG-005", "IDN-001", "IDN-002"], ["INV-ORG-002", "INV-PRG-001", "INV-IDN-001", "INV-IDN-003"], "test_temporal_identity.py", "Stage 03/04"),
    "К02": (["ORG-003", "ORG-004", "ORG-005", "ORG-006"], ["INV-ORG-001", "INV-ORG-003", "INV-ORG-005"], "test_instances.py", "Stage 03"),
    "К03": (["ORG-005", "ORG-006", "PRG-007", "ADM-008", "ADM-018"], ["INV-TMP-001", "INV-ORG-001", "INV-ADM-001"], "test_temporal_identity.py", "Stage 03/04"),
    "К04": (["PRV-006", "PRV-007", "PRV-010", "GOV-007", "PUB-003"], ["INV-TMP-001", "INV-TMP-002", "INV-TMP-003"], "test_temporal_identity.py", "Stage 03"),
    "К05": (["PRV-002", "PRV-005", "PRV-007", "PRV-008"], ["INV-PRV-001", "INV-PRV-003", "INV-PRV-005"], "test_provenance.py", "Stage 03/04"),
    "К06": (["PRV-009", "PRV-011", "GOV-007"], ["INV-PRV-004", "INV-PRV-006"], "test_provenance.py", "Stage 03"),
    "К07": (["ADM-008", "ADM-009", "ADM-010"], ["INV-ADM-001", "INV-ADM-002", "INV-ADM-006", "INV-ADM-007"], "test_place_aggregation.py", "Stage 03/04"),
    "К08": (["PUB-001", "PUB-002", "PRV-007", "GOV-007"], ["INV-PUB-001", "INV-TMP-002"], "test_publication.py", "Stage 03"),
    "К09": (["PUB-001", "PUB-002", "PUB-003", "GOV-009"], ["INV-PUB-001", "INV-PUB-002", "INV-GOV-003"], "test_publication.py", "Stage 03"),
    "К10": (["GOV-001", "GOV-002", "GOV-003"], ["INV-GOV-002"], "test_governance.py", "Stage 03"),
    "К11": (["PUB-001", "PUB-002", "PRV-002"], ["INV-PUB-001"], "audit/Stage05", "Stage 03/05"),
    "К12": (["EXT-001", "EXT-002", "EXT-003"], ["INV-EXT-001", "INV-EXT-002"], "test_extensibility.py", "Stage 03"),
    "К13": (["ORG-007", "ORG-008", "PRG-004", "PRG-005"], ["INV-PRG-001", "INV-IDN-001"], "test_temporal_identity.py", "Stage 03"),
    "К14": (["PRV-003", "PRV-004", "PRV-005", "PRV-006"], ["INV-PRV-002", "INV-PRV-005"], "test_provenance.py", "Stage 03/04"),
    "К15": (["CLS-004", "CLS-005", "PRV-007"], ["INV-CLS-001", "INV-CLS-003"], "test_instances.py", "Stage 04"),
    "К16": (["CUR-011", "PRG-005", "PRG-007"], [], "external/Stage05", "Stage 03/05"),
    "К17": (["CUR-001", "CUR-002", "CUR-007"], ["INV-CUR-001", "INV-CUR-002", "INV-CUR-003"], "test_instances.py", "Stage 03"),
    "К18": (["EXT-003", "PUB-001"], ["INV-EXT-001", "INV-PUB-001"], "test_extensibility.py", "Stage 03"),
    "К19": (["PRV-006", "PRV-008", "CLS-005"], ["INV-PRV-001", "INV-CLS-003"], "test_provenance.py", "Stage 03/04"),
    "К20": (["ORG-003", "ORG-005", "IDN-001"], ["INV-ORG-001", "INV-ORG-003"], "test_instances.py", "Stage 03"),
    "К21": (["GOV-004", "GOV-005", "GOV-007", "PRV-012"], ["INV-GOV-001", "INV-PRV-004"], "test_governance.py", "Stage 03"),
}

SCENARIO_OVERRIDES = {
    "T01": "ITMO: AI360: ML Native и Компьютерные технологии имеют один код 01.03.02; модель должна дать разные ID и не слиять.",
    "T02": "BMSTU и ITMO используют 01.03.02; направление belongs_to organization, ID различаются.",
    "T06": "Два пула с пересечением: ADM-009 + ADM-010 indeterminate.",
    "T07": "Один пул на несколько предложений: ADM-008 shared_pool, считать один раз.",
    "S01": "01.03.02 в МГТУ/ИТМО/др.: разные OrganizationDirection.",
    "S02": "Одинаковый код без организации не является идентичностью.",
    "S03": "Код изменился: IdentityChange(recode)/ExternalIdentifier, ID сохранён.",
    "S04": "Название изменилось: Designation/IdentityChange(rename), ID сохранён.",
    "S05": "Слияние/разделение: IdentityChange с решением и историей.",
    "S06": "Ошибочное объединение: unmerge/IdentityChange, до/после.",
    "S07": "Два источника конфликтуют: PRV-009 + PRV-011 + GOV-007.",
    "S08": "Одинаковые номера документов разных издателей: scope issuer/series.",
    "S09": "Несколько копий документа: PRV-002 copy → PRV-004 edition.",
    "S10": "Отмена/замена документа: PRV-004 supersedes/replaced_by + PUB-003 retraction.",
    "S11": "Ретроспективное исправление: новая версия + INV-TMP-002.",
    "S12": "Неизвестный период: explicit unknown, не NULL-как-всегда.",
    "S13": "Цена меняется в будущем: ADM-018 valid_period.",
    "S14": "Публикация после начала действия: publication_time/valid_time разделены.",
    "S15": "Ошибка обнаружена позже: recorded_at/decision_time + история.",
    "S16": "Кафедра переименована: Designation/IdentityChange.",
    "S17": "Программа перешла в подразделение: OrgRelation/ProgramRelation + период.",
    "S18": "Источник сообщает новую редакцию: PRV-004 edition + supersedes.",
    "S19": "Опубликованный факт отменён: PRV-010 retracted/PUB-003 retracted + причина.",
    "S20": "Неизвестное время действия: явный unknown.",
    "T21": "Четыре временных вопроса: value_at/known_at/published_at/history.",
    "T22": "Одинаковые названия дисциплин/разное содержание: CUR-005/006 разные ID.",
    "T23": "Разные названия/близкое содержание: relation/equivalence без слияния.",
    "T24": "Дисциплина в нескольких семестрах: CUR-007 occurrences.",
    "T25": "Несколько форм контроля: CUR-007.assessment_forms set.",
    "T26": "Вариативные блоки/выбор: CUR-009/CUR-010.",
    "T27": "Смена редакции плана: CUR-002 новая версия, прошлое сохраняется.",
    "T28": "Отсутствующий документ плана: CUR-001 unavailable ≠ нет плана.",
    "T29": "Пулы/места: ADM-008/009/010.",
    "T30": "Стоимость/конфликт: ADM-018 + PRV.",
    "T31": "Статистика/баллы: ADM-019 + unknown.",
    "T32": "Требования/исключения: ADM-012/013/014/016/017.",
    "T33": "Классификация/needs_review: CLS-004/005.",
    "T34": "Сохранённый результат профтеста: CAR-009 с версиями/retention.",
    "T35": "Устаревшая рекомендация: CAR-008 stale при изменении версии.",
    "T36": "Изменение алгоритма: CAR-007 новая версия.",
    "T37": "Повторное прохождение: CAR-005 новый run, старый результат сохраняется.",
    "T38": "Отзыв доступа: CAR-009 revoked/retention.",
    "T39": "Удаление результата: CAR-009 deleted + audit.",
    "T40": "Неизвестная версия данных: CAR-008/009 invalid/stale, не выдумывать.",
    "T41": "Изменение правил продвижения: CAR-011 version/period.",
    "T42": "Продвижение отделено: CAR-008.promotion_ref/CAR-011 disclosure.",
    "T43": "Редакционное предложение: GOV-004/005/006/007.",
    "T44": "Анонимное чтение/тест: GOV-002/003 + REQ-GOV.",
    "T45": "Новый вуз: модель проверена на ИТМО/УрФУ, но независимая разметка T45 остаётся открытой.",
    "T46": "Новый тип подразделения: EXT-003/ORG-004.",
    "T47": "Новая категория мест: ADM-004/005/008.",
    "T48": "Новое свойство плана: EXT-003/Vocabulary.",
    "T49": "Новый тип отношения программ: EXT-003/PRG-005 relation.",
    "T50": "Новый тип источника: PRV-001/EXT-003.",
    "T51": "Новый вид ресурса: CUR-011/EXT-002.",
    "T52": "Собственная терминология вуза: Designation/ExtensionDefinition.",
    "T53": "Новый тип испытания: ADM-011/EXT-003.",
    "T54": "Новая классификация: CLS-001/002/005.",
}


def build_research():
    path = os.path.join(STAGE01, "research-mapping.csv")
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        cls = r.get("class_code", "")
        entities, invs, test, stage = CLASS_MAP.get(cls, ([], [], "manual review", "Stage 03/04"))
        cap = f"{r.get('topic','')}: {r.get('action','')}"
        note = SCENARIO_OVERRIDES.get(r.get("scenario_id"), "Концептуальная возможность проверена на уровне модели; это не PASS приёмочного испытания.")
        out.append({
            "mapping_type": "scenario",
            "mapping_id": r.get("scenario_id", ""),
            "class_code": cls,
            "priority": r.get("priority", ""),
            "topic": r.get("topic", ""),
            "action": r.get("action", ""),
            "acceptance_criterion": r.get("acceptance_criterion", ""),
            "research_status": r.get("research_status", ""),
            "current_system_status": r.get("current_system_status", ""),
            "current_system_assessment_type": "analytical_code_review_not_acceptance_test",
            "applicability_to_model": "direct" if entities else "not_semantic",
            "required_semantic_capability": cap,
            "model_entities": ";".join(entities),
            "invariant_ids": ";".join(invs),
            "conceptual_check": test,
            "further_check_stage": stage,
            "notes": note,
            "problem_ids": r.get("related_problem_ids", ""),
            "evidence": "EV-019;EV-001",
        })
    fields = ["mapping_type", "mapping_id", "class_code", "priority", "topic", "action", "acceptance_criterion", "research_status", "current_system_status", "current_system_assessment_type", "applicability_to_model", "required_semantic_capability", "model_entities", "invariant_ids", "conceptual_check", "further_check_stage", "notes", "problem_ids", "evidence"]
    write_csv("research-scenario-mapping.csv", out, fields)

    # hypotheses
    hp = os.path.join(STAGE01, "hypotheses-mapping.csv")
    with open(hp, encoding="utf-8-sig") as f:
        hrows = list(csv.DictReader(f))
    hout = []
    for r in hrows:
        cls = r.get("class_code", "")
        entities, invs, test, stage = CLASS_MAP.get(cls, ([], [], "manual review", "Stage 03/04"))
        status = r.get("research_status", "")
        treatment = "constraint" if status in {"Опровергнута на наборе", "Недостаточно данных"} else "requirement"
        special = {
            "H01.2": "Опровергнуто: модель не использует ранжирование как доказательство идентичности.",
            "H05.1": "Опровергнуто: адресуемые фрагменты не гарантируют истинность; EvidenceLink сохраняет missing/availability.",
            "H05.2": "Опровергнуто: граф provenance не является достаточным доказательством; нужен decision.",
            "H06.1": "Опровергнуто: объединение по корню не является универсальным правилом.",
            "H06.2": "Подтверждено: SourcePriorityPolicy с tie-breaker.",
            "H12.1": "Недостаточно данных: JSONB-расширения не выбираются как окончательная реализация.",
            "H12.2": "Подтверждено: реестр типов/свойств/отношений.",
            "H12.3": "Подтверждено: общие интерфейсы + специализированные модули.",
            "H15.1": "Опровергнуто: рекомендация не заменяет проверку.",
            "H15.2": "Опровергнуто: двойное извлечение не гарантирует истину.",
            "H15.3": "Опровергнуто: последовательное извлечение с отказом не универсально.",
            "H16.1": "Опровергнуто: лексический поиск — не ядро модели.",
            "H16.2": "Подтверждено: семантический поиск с контекстом — производный слой.",
            "H16.3": "Опровергнуто: объединённый поиск/reranking не обязателен.",
        }.get(r.get("hypothesis_id"), "Итог исследования учтён как ограничение/требование; PASS сценария не заявляется.")
        hout.append({
            "mapping_type": "hypothesis",
            "mapping_id": r.get("hypothesis_id", ""),
            "class_code": cls,
            "priority": "",
            "topic": r.get("title", ""),
            "action": r.get("title", ""),
            "acceptance_criterion": "",
            "research_status": status,
            "current_system_status": r.get("current_system_fit", ""),
            "current_system_assessment_type": "analytical_code_review_not_acceptance_test",
            "applicability_to_model": "direct" if entities else "not_semantic",
            "required_semantic_capability": special,
            "model_entities": ";".join(entities),
            "invariant_ids": ";".join(invs),
            "conceptual_check": test,
            "further_check_stage": stage,
            "notes": special,
            "problem_ids": r.get("related_problem_ids", ""),
            "evidence": "EV-019;EV-001",
        })
    write_csv("research-hypotheses-mapping.csv", hout, fields)
    print("mappings written", len(out), len(hout))


def main():
    build_problem_traceability()
    build_asis()
    build_research()


if __name__ == "__main__":
    main()
