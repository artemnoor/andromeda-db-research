"""Link the previous assessment to scoped 0011 decisions without editing history."""

import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "evolution-03"
criteria = {
    "AC-01": (
        "PASS",
        "Ветка от b66b6b6, только backend/db_v2. Сохранены 30 прежних объектов миграций",
        "results/schema.json",
    ),
    "AC-02": (
        "PASS",
        "11 миграций на 16.12. Три неверные цели отклонены",
        "results/schema.json",
    ),
    "AC-03": (
        "PASS",
        "0011_hardening, повтор и отпечатки чистых схем совпали",
        "results/schema.json",
    ),
    "AC-04": (
        "PASS",
        "80 таблиц с RLS, 6 представлений, 219 функций, 112 SECURITY DEFINER, 0 открытых EXECUTE",
        "results/schema.json",
    ),
    "AC-05": (
        "PASS",
        "Зеркало FK, UNIQUE и индексов, сверка CHECK с каталогом и отрицательный тест дрейфа. SQL остаётся нормативным",
        "contracts.md",
    ),
    "AC-06": (
        "PASS",
        "Окна кампуса и партнёров учитываются при выборе корней. Проверены обе стороны соглашения и сохранение опубликованного договора",
        "test_partner_window test_late_role",
    ),
    "AC-07": (
        "PASS",
        "Две таксономии, уровни УрФУ с совпадающим кодом 06.03.01 остаются различимы",
        "results/slices.json results/import.json",
    ),
    "AC-08": (
        "PASS",
        "1459 квитанций и цепочек. Отдельно 2075 полей с основанием строки и 897 структурных записей",
        "results/import.json",
    ),
    "AC-09": (
        "PARTIAL",
        "Пустая попытка не подтверждает вход. Доказаны карантин, артефакты и основание каждой опубликованной строки. Атрибуция всех побочных записей произвольного адаптера не доказана",
        "ingest.md test_sealed_evidence_contract",
    ),
    "AC-10": (
        "PARTIAL",
        "После split материализуются организации и обычные программы. Для прочих типов сохраняется резервирование",
        "identity.md",
    ),
    "AC-11": (
        "PASS",
        "Срез на дату, регистрация, неизвестные границы и воспроизводимый состав. Принято ограничение commit-time, произвольная старая видимость недоступна",
        "test_partner_window test_0008_taxonomy_original_writer_zone",
    ),
    "AC-13": (
        "PASS",
        "Проверены все 92 экспортированные функции и 138 пар с ролями. Нет P0002. Полнота по сигнатурам не доказывает все комбинации параметров",
        "results/scope.json contracts.md",
    ),
    "AC-17": (
        "PASS",
        "Захват исполнителя, передача блокировки редактору, защита от устаревшего снимка и повтор после обрыва",
        "test_0513_recovery.py upgrade.py",
    ),
    "AC-18": (
        "PASS",
        "Закреплённый набор, прежний digest UTC, 1096 обратных проверок без ошибок",
        "results/import.json",
    ),
    "AC-19": (
        "PASS",
        "Логическое восстановление плюс лабораторная точка WAL. Восстановлены активный выпуск и digest",
        "results/pitr.json test_pg_dump",
    ),
    "AC-20": (
        "PASS",
        "Парные сравнения на 1479, три размера выпуска и 30 синтетических вузов. Без обещания SLA",
        "performance.md",
    ),
    "AC-21": (
        "PARTIAL",
        "Подготовлено к независимой проверке. Нужны внешнее подтверждение контрактов следующего домена и независимая оценка",
        "README.md",
    ),
}
findings = {
    "F-13": (
        "LOCAL",
        "Сверка ORM с ключами, индексами и нормализованным каталогом. Новое развёртывание без SAWarning",
        "contracts.md",
    ),
    "F-15": (
        "LOCAL",
        "Строгое резервирование цели split и типизированная материализация для двух видов",
        "identity.md",
    ),
    "F-16": (
        "LOCAL",
        "Обращение к TCP в транзакции emit_gate. Повтор отвергнут после отзыва",
        "delivery.py",
    ),
    "NF-07": (
        "LOCAL",
        "Права на источник и цель проверяются и при повторной материализации",
        "identity.md",
    ),
    "KL-02": (
        "LIMIT",
        "Отправленное в TCP нельзя отозвать. Кеши, внешние сети, DBA остаются за пределами модели",
        "delivery.py",
    ),
    "BLOCKED-01": (
        "PARTIAL",
        "Физическая копия и PITR подтверждены на loopback. Удалённое хранилище и паритет production не проверены",
        "results/pitr.json",
    ),
    "BLOCKED-02": (
        "PARTIAL",
        "Срезы ИТМО и УрФУ загружены и опубликованы. Нет полного корпуса и реального межвузовского договора",
        "results/slices.json",
    ),
    "IA-01": (
        "LOCAL",
        "Время участия и время документа разделены, обе стороны партнёрства проверены",
        "test_partner_window",
    ),
    "IA-02": (
        "LOCAL",
        "Терминальный ответ сохранён, восстановлен старый running и проверены артефакты",
        "ingest.md",
    ),
    "IA-03": (
        "LOCAL",
        "Повтор, обратный и перемешанный порядок сверены с обычным по именам тестов",
        "results/suites.json",
    ),
    "IA-04": (
        "LIMIT",
        "Проверка известной зоны и воспроизводимый состав новых выпусков. Утраченная видимость старых данных недоказуема",
        "test_0008_taxonomy_original_writer_zone",
    ),
}


def update(name, changes, count):
    with (OLD / name).open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    assert len(rows) == len({r["id"] for r in rows}) == count
    assert changes.keys() <= {r["id"] for r in rows}
    for row in rows:
        status, reason, reference = changes.get(
            row["id"], (row["self_0513"], row["reason"], row["evidence"])
        )
        row.update(assessment_0011=status, reason_0011=reason, evidence_0011=reference)
    with (HERE / name).open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    update("acceptance.csv", criteria, 21)
    update("findings.csv", findings, 38)
