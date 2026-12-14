"""Recompute the benchmark from the saved operation journals."""
import argparse
from collections import Counter
import csv
import gzip
import json
import math
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LIMITS = {"card": 300, "search": 500, "compare": 800}
LABEL = {"card": "Карточка", "search": "Поиск", "compare": "Сравнение"}
VARS = ("control", "incremental", "intake")
PROFILE = ("S15", "S16a", "S16b")


def p95(values):
    return sorted(values)[math.ceil(.95 * len(values)) - 1]


def fmt(value):
    return f"{value:.2f}"


def table(head, rows):
    def row(values):
        return "| " + " | ".join(map(str, values)) + " |\n"
    return row(head) + row(["---"] * len(head)) + "".join(map(row, rows))


def verify_samples(data, directory):
    loads = data["loads"]
    assert {(run["variant"], run["profile"], run["repeat"]) for run in loads} == {
        (side, profile, repeat) for side in VARS for profile in PROFILE for repeat in (1, 2, 3)}
    assert len(loads) == 27
    operations = 0
    for run in loads:
        path = directory / "samples" / f"{run['schema']}-{run['rate']}-{run['repeat']}.jsonl.gz"
        with gzip.open(path, "rt", encoding="utf-8") as file:
            rows = [json.loads(line) for line in file]
        assert len(rows) == data["duration"] * run["rate"]
        assert [row[0] for row in rows] == list(range(len(rows)))
        operations += len(rows)
        totals = Counter(row[1] for row in rows)
        assert [totals[op] * 10 // len(rows) for op in LIMITS] == [5, 3, 2]
        for op in LIMITS:
            group = [row for row in rows if row[1] == op]
            count = Counter(row[3] for row in group)
            assert not set(count).difference({"ok", "timeout", "mismatch"})
            assert count["ok"] + count["timeout"] + count["mismatch"] == len(group)
            assert all(row[2] == 5000 for row in group if row[3] == "timeout")
            expected = dict(n=len(group), ok=count["ok"], errors=count["timeout"] + count["mismatch"],
                            timeouts=count["timeout"], mismatches=count["mismatch"], p95=p95([row[2] for row in group]))
            assert run[op] == expected, (path, op)
    return operations


def analyze(data, root):
    volume = verify_samples(data, root)
    assert len(data["cost"]) == 18 and len(data["recovery"]) == 3 and set(data["edits"]) == set(VARS)
    base = {(variant, key): median(r[key]["p95"] for r in data["loads"]
                                    if r["variant"] == variant and r["profile"] == "S15")
            for variant in VARS for key in LIMITS}
    summary = []
    summary_rows = []
    for variant in VARS:
        for profile in PROFILE:
            related = [r for r in data["loads"] if r["variant"] == variant and r["profile"] == profile]
            assert len(related) == 3
            failed = sum(sum(r[k]["errors"] for k in LIMITS) for r in related)
            scheduled = sum(sum(r[k]["n"] for k in LIMITS) for r in related)
            mismatch = sum(sum(r[k]["mismatches"] for k in LIMITS) for r in related)
            threshold = {k: LIMITS[k] if profile == "S15" else 2 * base[(variant, k)] for k in LIMITS}
            tp = []
            for run in related:
                served = 1 - sum(run[k]["errors"] for k in LIMITS) / sum(run[k]["n"] for k in LIMITS)
                violations = [k for k in LIMITS if run[k]["p95"] > threshold[k] or run[k]["errors"]/run[k]["n"] > .001]
                tp.append(served >= .99 and not violations)
                summary_rows.append([
                    variant, profile, run["repeat"], served,
                    *[run[k]["p95"] for k in LIMITS], *[threshold[k] for k in LIMITS],
                    *[run[k]["errors"] for k in LIMITS], ",".join(violations)
                ])
            timings = [f"{fmt(median(r[k]['p95'] for r in related))} / {fmt(max(r[k]['p95'] for r in related))}" for k in LIMITS]
            summary.append([variant, profile, *timings, f"{failed}/{scheduled}", mismatch, f"{sum(tp)}/3"])
    with (root / "profiles.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["Вариант", "Профиль", "Повтор", "Обслужено", "p95 карточки", "p95 поиска", "p95 сравнения",
                         "Порог карточки", "Порог поиска", "Порог сравнения",
                         "Ошибки карточки", "Ошибки поиска", "Ошибки сравнения", "Нарушения по операциям"])
        writer.writerows(summary_rows)

    scores = []
    for variant in VARS:
        rows = data["search"][variant]
        assert len(rows) == 16 and sum(row["paraphrase"] for row in rows) == 4
        scores.append([variant, sum(not row["paraphrase"] and row["returned"][:1] == [row["key"]] for row in rows),
                       sum(row["paraphrase"] and row["key"] in row["returned"] for row in rows)])
    edits = []
    for variant in VARS:
        result = data["edits"][variant]
        changes = result["edits"]
        assert len(changes) == 30 and sum(row["pause"] for row in changes) == 3
        assert result["clean_revocations"] == 100
        assert all(data["recovery"][i]["variants"][variant]["replayed_after_backup"] for i in range(3))
        edits.append([variant, fmt(p95([r["wall_ms"] for r in changes])), fmt(p95(result["graph_ms"])),
                      sum(r["wal_bytes"] for r in changes), result["clean_revocations"], "3/3"])

    costs, scaling = [], []
    for variant in VARS:
        resource = {}
        for n in (1, 10):
            group = [r for r in data["cost"] if (r["variant"], r["packages"]) == (variant, n)]
            assert len(group) == 3 and all(r["first_accepted"] == n * 23 and r["update_accepted"] == n for r in group)
            for phase in ("initial", "update"):
                accepted = group[0]["first_accepted" if phase == "initial" else "update_accepted"]
                phases = (phase, "repeat_load") if phase == "initial" else (phase,)
                totals = [median(sum(r[p][k] for p in phases) for r in group) / accepted
                          for k in ("wall_ms", "cpu_ms", "wal_bytes", "storage_growth")]
                costs.append([variant, n, phase, accepted, *map(fmt, totals)])
                resource[(n, phase)] = totals
        for phase in ("initial", "update"):
            scaling.append([variant, phase, *[fmt(100 * large / small) + "%" if small > 0 else "—"
                                               for small, large in zip(resource[(1, phase)], resource[(10, phase)])]])

    report = "# Измерения этапа 10\n\n"
    report += f"**{volume:,} операций** за 27 прогонов. PostgreSQL {data['postgres']}. На каждый прогон {data['warmup']} с прогрева и {data['duration']} с измерения.\n".replace(",", " ")
    report += "\n## Нагрузка\n\nВ столбцах задержки указаны медиана и худший p95 трёх повторов в мс. «Порог» учитывает ошибки, обслуженную долю и p95. Оценка относится к фактической длительности запуска. [Сырые журналы](samples/) · [Строки по каждому повтору](profiles.csv).\n\n"
    report += table(["Вариант", "Профиль", "Карточка", "Поиск", "Сравнение", "Ошибки / запросы", "Расхождения", "Порог"], summary)
    report += "\n## Точность поиска S14\n\n" + table(["Вариант", "Прямые, первые из 12", "Перефразировки, в тройке из 4"], scores)
    report += "\n## Исправления, доступ и восстановление\n\nПо 30 выпусков на вариант, включая три прерванных публикации. Время выпуска включает проверку команды, запись и публикацию, а сводка и выдача проверяются сразу после. Для физического восстановления использована одна копия PostgreSQL с тремя схемами, поэтому время относится ко всему кластеру. Всего три цикла восстановления.\n\n"
    report += table(["Вариант", "Выпуск p95, мс", "Путь p95, мс", "WAL за 30 выпусков, Б", "После отзыва", "Восстановления"], edits)
    report += "\nВремя трёх восстановлений кластера, мс — " + ", ".join(fmt(r["ms"]) for r in data["recovery"]) + ".\n"
    report += "\n## Расход ресурсов S17\n\nМедианы трёх повторов, разделённые на число принятых записей. Стоимость повтора загрузки входит в первую загрузку. WAL показывает запись журнала на изолированном кластере. Рост таблиц включает индексы и TOAST. Короткий CPU округляется системным счётчиком. Денежная оценка и труд редактора требуют внешних данных.\n\n"
    report += table(["Вариант", "Пакетов", "Операция", "Принято", "Время, мс", "CPU, мс", "WAL, Б", "Хранение, Б"], costs)
    report += "\nРесурс на одно полезное изменение при десяти пакетах в процентах от одного пакета. 120% соответствует пределу роста денежной стоимости S17 при равном качестве. Отдельные ресурсы показываются независимо.\n\n"
    report += table(["Вариант", "Операция", "Время", "CPU", "WAL", "Хранение"], scaling)
    return report, volume


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    report, volume = analyze(json.loads(args.file.read_text(encoding="utf-8")), args.file.parent)
    (args.file.parent / "measurements.md").write_text(report, encoding="utf-8")
    print("PASS", volume, "individual requests, 27 profiles, 18 resource experiments, 3 recoveries")
