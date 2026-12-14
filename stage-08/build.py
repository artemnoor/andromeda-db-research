"""Generate the compatibility matrix from stage 7.2 and the reviewed pair rules."""
import csv
import io
import itertools
from collections import Counter
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STAGE7 = HERE.parent / "stage-07"
CHECK = "--check" in sys.argv


def read(path, separator):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, delimiter=separator))


def write(path, content, encoding="utf-8"):
    data = content.encode(encoding)
    if CHECK:
        assert path.read_bytes() == data, path
    else:
        path.write_bytes(data)


def csv_text(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream, delimiter=";", lineterminator="\n").writerows(rows)
    return stream.getvalue()


def table(headers, rows):
    def line(values):
        return "| " + " | ".join(str(value).replace("|", "&#124;") for value in values) + " |\n"
    return line(headers) + line(["---"] * len(headers)) + "".join(line(row) for row in rows)


register = read(STAGE7 / "current.csv", ";")
assert len(register) == len({row["Гипотеза"] for row in register}) == 48
counts = Counter(row["Статус"] for row in register)
assert counts == {"Подтверждена на наборе": 25, "Опровергнута на наборе": 13, "Недостаточно данных": 10}
corrections = {
    "H02.1": ("F02", "Обязательные поля и составные ключи опубликованных связей", "raw/retest/edges.json"),
    "H06.1": ("F06", "Ключ происхождения с издателем", "raw/retest/namespaces.json"),
    "H15.1": ("F15", "Разбор полного заголовка с передачей исключений редактору", "raw/retest/exceptions.json"),
    "H17.1": ("F17", "Проекция с синхронизацией и проверкой версии", "raw/retest/sync.json"),
}
nodes = {}
decisions = []
for row in register:
    code, status = row["Гипотеза"], row["Статус"]
    evidence = row["Доказательство"].split(" / ", 1)[0]
    assert (STAGE7 / evidence).is_file(), evidence
    if status == "Подтверждена на наборе":
        nodes[code] = (row["Название"], evidence)
        decision = "Включена в матрицу"
    elif code in corrections:
        key, title, source = corrections[code]
        assert (STAGE7 / source).is_file()
        nodes[key] = (title, source)
        decision = "Исходный вариант отклонён. В матрице исправление " + key
    elif status == "Недостаточно данных":
        decision = "Открыта. Условия дополнительных опытов приведены в реестре этапа 7.2"
    else:
        decision = "Исключена из текущего отбора"
    decisions.append([code, row["Название"], status, decision])

rules = read(HERE / "relations.tsv", "\t")
rules_by_pair = {}
status_symbols = {
    "совместимы по контракту": "С",
    "условно": "У",
    "зависимость": "З",
    "конфликт реализаций": "К",
}
for rule in rules:
    left, right = rule["left"], rule["right"]
    key = frozenset((left, right))
    assert left in nodes and right in nodes and left != right
    assert key not in rules_by_pair, key
    assert rule["status"] in status_symbols and rule["condition"] and rule["check"]
    rules_by_pair[key] = rule

pairs = []
symbols_by_pair = {}
for left, right in itertools.combinations(nodes, 2):
    key = frozenset((left, right))
    rule = rules_by_pair.get(key)
    status = rule["status"] if rule else "не оценена"
    symbols_by_pair[key] = status_symbols.get(status, "?")
    pairs.append([left, right, status, rule["condition"] if rule else "",
                  rule["check"] if rule else "", nodes[left][1], nodes[right][1]])
assert len(nodes) == 29 and len(pairs) == 406
assert len(rules_by_pair) == sum(row[2] != "не оценена" for row in pairs)

write(HERE / "pairs.csv", csv_text([["Решение А", "Решение Б", "Статус", "Условие", "Опыт", "Свидетельство А в stage-07", "Свидетельство Б в stage-07"], *pairs]), "utf-8-sig")
write(HERE / "selection.csv", csv_text([["Гипотеза", "Решение", "Статус этапа 7.2", "Отбор"], *decisions]), "utf-8-sig")
matrix = "# Матрица совместимости\n\n"
matrix += "С — совместимы по описанному контракту, У — совместимы при условии, З — зависимость, К — конфликт реализаций, ? — пара не оценивалась. Знак в матрице отражает проектную оценку.\n\n"
matrix += "[Обоснования и проверки](pairs.md) · [Отчёт](README.md)\n"
# Split the square matrix by columns for readable rendering in Markdown.
ordered = list(nodes)
for start in range(0, len(ordered), 10):
    cols = ordered[start:start + 10]
    matrix += "\n## " + cols[0] + " — " + cols[-1] + "\n"
    matrix += table(["Решение", *cols], [[left, *[symbols_by_pair[frozenset((left, right))] if left != right else "·" for right in cols]] for left in ordered])
matrix += "\n## Решения\n"
matrix += table(["ID", "Механизм", "Свидетельство"], [[code, title, "[Этап 7](../stage-07/" + source + ")"] for code, (title, source) in nodes.items()])
write(HERE / "matrix.md", matrix)
detail = "# Условия совместимости и интеграционные проверки\n\n"
detail += "[Матрица](matrix.md) · [Отчёт](README.md)\n\n"
detail += "В колонке «Опыт» приведена проверка для этапа 9. Ссылки ведут к отдельным опытам этапа 7.\n"
detail += table(["Пара и свидетельства", "Оценка", "Условие", "Опыт"], [
    [" + ".join(f"[{code}](../stage-07/{nodes[code][1]})" for code in (row["left"], row["right"])),
     row["status"], row["condition"], row["check"]] for row in rules
])
write(HERE / "pairs.md", detail)
print(f"OK: {len(decisions)} hypotheses, {len(nodes)} mechanisms, {len(pairs)} pairs")
print(dict(Counter(row[2] for row in pairs)))
