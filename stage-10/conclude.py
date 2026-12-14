"""Assemble the comparison and record the boundary of each acceptance claim."""
import csv
import gzip
import json
from pathlib import Path
from statistics import median

from analyze import HERE, LIMITS, PROFILE, VARS, fmt, p95, table


main = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
auxiliary = json.loads((HERE / "supplement.json").read_text(encoding="utf-8"))
with (HERE / "profiles.csv").open(encoding="utf-8-sig", newline="") as stream:
    profiles = list(csv.DictReader(stream, delimiter=";"))
assert len(profiles) == 27
mixed = auxiliary["mixed"]
assert len(mixed) == 9 and all(len(r["editions"]) == 20 for r in mixed)
for trial in mixed:
    assert not any(row["after_revoke"] and row["visible"] for row in trial["reads"])
    assert trial["after_revoke"] > 0
    assert {row["worker"] for row in trial["reads"]} == {0, 1, 2, 3}
assert len(auxiliary["maintenance"]) == 3 and len(auxiliary["model"]["queries"]) == 48
durations = {}
passed = {}
for variant in VARS:
    for profile in PROFILE:
        runs = [r for r in main["loads"] if r["variant"] == variant and r["profile"] == profile]
        assert len(runs) == 3
        durations[variant, profile] = {key: median(r[key]["p95"] for r in runs) for key in LIMITS}
        subset = [r for r in profiles if r["Вариант"] == variant and r["Профиль"] == profile]
        passed[variant, profile] = sum(not r["Нарушения по операциям"] and float(r["Обслужено"]) >= .99 for r in subset)
totals = {}
search = {}
for variant in VARS:
    totals[variant] = {key: sum(r[key]["errors"] for r in main["loads"] if r["variant"] == variant) for key in LIMITS}
    source = main["search"][variant]
    search[variant] = (sum(not r["paraphrase"] and r["returned"][:1] == [r["key"]] for r in source),
                       sum(r["paraphrase"] and r["key"] in r["returned"] for r in source))
assert all(sum(r[key]["mismatches"] for key in LIMITS) == 0 for r in main["loads"])

aux = auxiliary["model"]
rows = aux["queries"]
prepared = [fmt(median(r[key]["ms"] for r in rows)) for key in ("substring", "inline", "prepared")]
cpu = [fmt(median(r[key]["cpu_ms"] for r in rows)) for key in ("substring", "inline", "prepared")]
rank_parity = sum(r["rank_parity"] for r in rows)
volume = sum(sum(r[key]["n"] for key in LIMITS) for r in main["loads"])
mixed_reads = sum(len(r["reads"]) for r in mixed)
mixed_after = sum(r["after_revoke"] for r in mixed)
latency_scores = [[variant, *[f"{passed[variant, p]}/3" for p in PROFILE],
                  f"{search[variant][0]}/12 · {search[variant][1]}/4", sum(totals[variant].values())] for variant in VARS]

prepared_load = auxiliary["prepared_load"]
prepared_runs = prepared_load["repeats"]
assert {(r["rate"], r["repeat"]) for r in prepared_runs} == {
    (rate, rep) for rate in (20, 100) for rep in (1, 2, 3)}
for run in prepared_runs:
    path = HERE / "prepared-samples" / f"prepared_100-{run['rate']}-{run['repeat']}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as file:
        observed = [json.loads(line) for line in file]
    assert len(observed) == run["rate"] * prepared_load["duration"]
    assert [row[0] for row in observed] == list(range(len(observed)))
    for operation in LIMITS:
        group = [row for row in observed if row[1] == operation]
        assert run[operation]["p95"] == p95([row[2] for row in group])
        assert run[operation]["errors"] == sum(row[3] != "ok" for row in group)
        assert not run[operation]["mismatches"]
warm_scores = prepared_load["oracle"]
assert len(warm_scores) == 16
prepared_s14 = [
    sum(not row["paraphrase"] and row["returned"][:1] == [row["key"]] for row in warm_scores),
    sum(row["paraphrase"] and row["key"] in row["returned"] for row in warm_scores)
]
prepared_profiles = []
for rate, profile in [(20, "S15"), (100, "S16b")]:
    runs = [r for r in prepared_runs if r["rate"] == rate]
    prepared_profiles.append([rate, fmt(durations["intake", profile]["search"]),
                              fmt(median(r["search"]["p95"] for r in runs)),
                              fmt(median(r["card"]["p95"] for r in runs)),
                              fmt(median(r["compare"]["p95"] for r in runs)),
                              sum(r[k]["errors"] for r in runs for k in LIMITS),
                              sum(r[k]["n"] for r in runs for k in LIMITS)])

text = f"""# Итог комплексного сравнения

[Замеры](measurements.md) · [График задержек](latency.png) · [Реестр критериев](coverage.csv) · [Протокол](README.md) · [Сводка прогонов](profiles.csv) · [Журнал совместных правок и замеров модели](supplement.json)

Выполнены **27 нагрузочных прогонов и {volume:,} операций**. Ни один обработанный запрос не вернул данные, расходящиеся с эталоном соответствующего варианта. Поиск по смыслу на испытанном движке улучшил качество перефразировок, но снизил обслуженную долю и задержал карточки и сравнения в общей очереди. Поэтому функциональный модуль импорта и исходный способ запуска E5 получают разные оценки.

"""+table(["Сборка", "S15", "S16а", "S16б", "S14 прямые · перефразировки", "Тайм-ауты и ошибки"], latency_scores)+"""
Доли в трёх столбцах нагрузки показывают число повторов, уложившихся в пороги профиля. Окна пилота короче регламента этапа 3, поэтому итог годится для сравнения сборок и поиска узких мест.

## Задержка обновлений и чтения

"""+table(["Сборка", "p95 выпуска, мс", "p95 путей, мс", "Смешанные чтения", "Из них после отзыва"], [
    [variant, fmt(p95([r["wall_ms"] for r in main["edits"][variant]["edits"]])),
     fmt(p95(main["edits"][variant]["graph_ms"])),
     sum(len(t["reads"]) for t in mixed if t["variant"] == variant),
     sum(t["after_revoke"] for t in mixed if t["variant"] == variant)] for variant in VARS]
)+f"""
В смешанной серии четыре читателя работали параллельно с редактором. В девяти прогонах прошло {mixed_reads} чтений, в том числе {mixed_after} после отзыва. Чтения после отзыва не содержали закрытого тарифа. Поля опубликованной версии и число мест соответствовали одному выпуску. Отдельно по 100 обращений к графу в каждой сборке дали корректные пути сразу после смены прав. На общем кластере все три повторных восстановления подтвердили результат для каждой сборки.

Инкрементальная сборка проверяет общий манифест при каждой публикации. Частичный пересчёт поэтому экономит работу на сводках, а объём записи также зависит от копирования ссылок и сохранения агрегатов. Выигрыш чтения путей измерен на небольшом графе из пяти узлов. Сводка даёт ориентир по текущей цене записи, а выбор границы инкрементального обновления для реальных выпусков требует собственного замера.

## Расходы и сопровождение

Подстроки требуют только клиентского ранжирования. Импортная сборка дополнительно держит локальную модель и пересчитывает векторы кандидатов в запросе. Проверка с подготовленными векторами сравнивает вычисление модели без сети и без очереди PostgreSQL.

"""+table(["Способ поиска", "Медиана, мс", "CPU, мс"], zip(["Подстроки", "E5 с пересчётом", "E5 с готовыми векторами"], prepared, cpu))+f"""
В опыте с подготовленным набором занято {aux['vector_bytes']:,} Б векторов на 23 фрагмента. Подготовка заняла {aux['build_ms']:.2f} мс. Порядок тройки совпал в {rank_parity} из 48 сравнений. Файлы текущей модели занимают {aux['model_bytes']:,} Б. Подготовленный вариант дал {prepared_s14[0]}/12 прямых ответов и {prepared_s14[1]}/4 перефразировок в S14. При нагрузке проверен фиксированный корпус из 2 300 наблюдений. SQL заново фильтрует доступные факты в каждом запросе, после чего подготовленные векторы используются только при совпадении ключей, текстов и хешей. Отдельно требуется нагрузочный прогон с меняющимся корпусом и проверкой полной стоимости индекса.

"""+table(["Запросов/с", "p95 исходного E5, мс", "p95 с готовыми векторами, мс", "Карточка, мс", "Сравнение, мс", "Ошибки всех операций", "Всего операций"],
           prepared_profiles)+"""

| Сборка | Что сопровождает оператор | Дополнительные контрольные точки |
| --- | --- | --- |
| Контрольная | PostgreSQL, события публикации и резервное копирование | Готовность выпуска, состав документов, указатель активной версии |
| Инкрементальная | Тот же PostgreSQL, сводки и приготовленные пути | Запаздывание сводок, версия прав, проверка после пересчёта |
| Импортная | PostgreSQL, два формата источников и локальная модель E5 | Журнал разбора, обновление адаптера, ревизия модели и время поиска |

"""+table(["Сборка", "Шагов учебного восстановления публикации", "Время скрипта, мс"],
           [(m["variant"], len(m["actions"]), fmt(sum(a["ms"] for a in m["actions"]))) for m in auxiliary["maintenance"]])+"""
Время шагов показывает операции стенда. Человеко-минуты, тарифы и сопровождение в течение месяца не измерялись. Ресурсы на полезную запись приведены в таблице S17. Стоимость резервных копий зависит от расписания и периода хранения.

## Вход для этапа 11

- Взять контрольную сборку как эталон ответов и резервное чтение. Встраивать инкрементальные сводки и подготовку путей там, где их польза подтверждается на рабочем объёме. Сохранить возможность сравнить результаты с полным расчётом.
- Перенести проверяемый импорт и очередь разбора. Семантический поиск проверять с готовыми векторами, фильтрацией прав и контролем версии источника. В пилоте проверена задержка после подготовки векторов. При переносе потребуется отдельно проверить их обновление и рабочие политики.
- Сохранить ограничения приёмки. Новые реальные выпуски вузов, пять редакторов, стоимость и полный нагрузочный регламент нужны для окончательного выбора. Они перечислены по сценариям в реестре покрытия.
"""
(HERE / "decision.md").write_text(text.replace(f"{volume:,}", f"{volume:,}".replace(",", " "))
                                  .replace(f"{aux['model_bytes']:,}", f"{aux['model_bytes']:,}".replace(",", " "))
                                  .replace(f"{aux['vector_bytes']:,}", f"{aux['vector_bytes']:,}".replace(",", " ")), encoding="utf-8")
print("PASS: verified mixed workloads and model measurement", mixed_reads, mixed_after, rank_parity)
