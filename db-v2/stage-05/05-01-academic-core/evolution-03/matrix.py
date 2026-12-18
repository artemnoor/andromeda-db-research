"""Keep historical criteria and independent scores immutable when adding this self-review."""

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "independent-audit-02"


def previous(file):
    with (AUDIT / file).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write(file, rows):
    with (HERE / file).open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    scores = [
        (
            "PASS",
            "b66b6b6 поверх ebcd50f, 27 файлов только в backend/db_v2. Сохранены 20 Git-объектов 0001–0008",
            "results/schema.json",
        ),
        (
            "PASS",
            "Чистая установка 10 миграций на PostgreSQL 16.12. Три неверные цели отклонены",
            "results/schema.json",
        ),
        (
            "PASS",
            "Голова 0010_snapshot. Повтор успешен, отпечатки чистых схем совпали",
            "results/schema.json",
        ),
        (
            "PASS",
            "80 таблиц с RLS, 6 представлений, 206 функций, 107 SECURITY DEFINER. У прикладных ролей нет прямых прав. Владелец доверенный",
            "results/schema.json",
        ),
        (
            "PARTIAL",
            "Проверены колонки и барьер autogenerate. SQL остаётся источником ограничений и индексов. Три предупреждения интроспекции",
            "test_f13",
        ),
        (
            "PASS",
            "Циклы, партнёры, независимость старых связей после отзыва и поздней регистрации роли",
            "test_administrative_cycles test_late_role test_retraction_preserves",
        ),
        (
            "PASS",
            "Типизированные связи, две таксономии, неизвестные поля и отсутствие ложной связи с чужим направлением",
            "test_taxonomy test_nf02_partner test_unrelated_direction",
        ),
        (
            "PASS",
            "1459 квитанций и цепочек. Отдельно 897 структурных строк. Утрата поддержки выявляется",
            "test_f07 test_no_receipt results/import.json results/performance.json",
        ),
        (
            "PARTIAL",
            "Вход МГТУ привязан к файлам. Для общего API без bind проверена организация. Не все поля имеют скалярный предикат",
            "test_artifact_scope test_nf06 results/import.json",
        ),
        (
            "PARTIAL",
            "История и конкурентный split работают. Резервирование ID само по себе не создаёт предметную запись",
            "test_f15 test_nf07 test_match_merge",
        ),
        (
            "PARTIAL",
            "Смежные периоды, неизвестность и новое доказательство видимости проверены. Для истории старых составов и времени commit остаётся KL-01",
            "test_adjacent_validity test_late_commit test_0008_taxonomy",
        ),
        (
            "PASS",
            "Границы грантов, отзыв, epoch, запрет прямых обращений и выдачи ID партнёра",
            "test_f06 test_f16 test_missing_partner",
        ),
        (
            "PARTIAL",
            "87 функций и 133 пары с ролями, один P0002. Перебор не доказывает все комбинации смешанных действительных ID",
            "results/scope.json test_nf06 test_missing_partner",
        ),
        (
            "PASS",
            "Полный срез на V, независимый точный набор и замыкание. Проверены две границы и два вида объектов",
            "test_adjacent_validity test_nf01 test_nf02",
        ),
        (
            "PASS",
            "Проверены пути A+B, диагностика и предварительный просмотр. Права учитывают историческую принадлежность консервативно",
            "test_f02 test_f04 test_nf03 test_missing_partner",
        ),
        (
            "PASS",
            "Повторная проверка замороженного состава, отзыв, преемник, история, изменение роли и повреждение отчёта",
            "test_nf04 test_late_commit test_late_role test_retraction_preserves",
        ),
        (
            "PASS",
            "Оба порядка блокировок finish и карантина, устаревший снимок, откат, четыре терминальных статуса, identity и release",
            "test_f08 test_nf07_concurrent test_terminal_replay test_finish_lock test_repeatable_read",
        ),
        (
            "PASS",
            "Все контрольные количества совпали, изменение UTC ограничено двумя полями published_at",
            "results/import.json test_f11 test_real_import compatibility.json",
        ),
        (
            "PASS",
            "Проверены pg_dump и pg_restore, активный выпуск, digest, повтор миграции. PITR остаётся открытым",
            "test_pg_dump results/schema.json",
        ),
        (
            "PASS",
            "Получены планы, проверки эквивалентности, задержки до 10479 записей и 30 синтетических вузов. Без обещания SLA",
            "results/performance.json fleet.md",
        ),
        (
            "PARTIAL",
            "Пакет подготовлен к независимой проверке. Для перехода остаются согласование временной области партнёров и границы доказательств будущих доменов",
            "results/suites.json architecture.md README.md",
        ),
    ]
    rows = []
    for old, (score, reason, evidence) in zip(
        previous("acceptance.csv"), scores, strict=True
    ):
        rows.append(
            dict(
                id=old["id"],
                original_criterion=old["criterion"],
                category=old["category"],
                prior_independent=old["independent"],
                self_0513=score,
                reason=reason,
                evidence=evidence,
            )
        )
    write("acceptance.csv", rows)
    findings = []
    changes = {
        "F-03": (
            "Проверены смежные версии и точный состав",
            "test_adjacent_validity test_nf01 test_f03",
        ),
        "F-11": (
            "Повторные импорты и обе версии сериализации подтверждены",
            "test_f11 compatibility.json",
        ),
        "F-12": (
            "Проверены все 1459 цепочек и 897 структурных оснований",
            "results/import.json results/performance.json",
        ),
        "F-14": (
            "Бюджет full и сравнение двух порядков bounded",
            "test_remediation_f14 results/performance.json",
        ),
        "KL-01": (
            "Новые выпуски имеют доказательство состава, прежнее время видимости остаётся неизвестным",
            "test_late_commit test_0008_taxonomy",
        ),
        "KL-02": (
            "Проверки заканчиваются в БД. Сеть и полномочия DBA остаются за границей",
            "test_f16 results/schema.json",
        ),
        "KL-03": (
            "T45 и исторический перенос остаются открытыми",
            "results/import.json",
        ),
        "REFUTED-01": (
            "Универсальная оценка времени по-прежнему не подтверждена",
            "results/performance.json",
        ),
    }
    for old in previous("findings.csv"):
        key = old["id"]
        reason, evidence = changes.get(key, (old["reason"], old["evidence"]))
        status = "LOCAL" if key == "F-03" else old["independent"]
        findings.append(
            dict(
                id=key,
                severity=old["severity"],
                prior_independent=old["independent"],
                self_0513=status,
                reason=reason,
                evidence=evidence,
            )
        )
    for key, level, status, reason, evidence in [
        (
            "IA-01",
            "P1",
            "LOCAL",
            "Полный выпуск на дату и соседние версии двух типов",
            "test_adjacent_validity",
        ),
        (
            "IA-02",
            "P1",
            "LOCAL",
            "Терминальный запуск неизменяем, старое расхождение обнаружено",
            "test_terminal_replay test_finish_lock test_repeatable_read test_legacy_receipt",
        ),
        (
            "IA-03",
            "P2",
            "LOCAL",
            "Изолированные роли и четыре порядка запуска",
            "results/suites.json",
        ),
        (
            "IA-04",
            "",
            "LIMIT",
            "Новые составы воспроизводимы, исходная видимость старых данных недоказуема",
            "test_late_commit test_0008_taxonomy compatibility.md",
        ),
    ]:
        findings.append(
            dict(
                id=key,
                severity=level,
                prior_independent="OPEN",
                self_0513=status,
                reason=reason,
                evidence=evidence,
            )
        )
    write("findings.csv", findings)


if __name__ == "__main__":
    main()
