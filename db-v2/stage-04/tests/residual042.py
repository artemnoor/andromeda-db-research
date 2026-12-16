"""Classify the full residual corpus and round-trip all tuition observations in PostgreSQL."""
import csv
import os
from pathlib import Path
import subprocess

from integrated042 import (ORG, SOURCE_REVISION, STAGE, Sessions, deploy_runtime, extract,
                           isolated, json, put, success)


GROUPS = {
    "admission_document_pages": ("archive", "Редакция и локатор", "Полная навигация по доказательствам"),
    "admission_documents": ("archive", "Версия документа и владелец", "Нормативный каталог документов"),
    "admission_exam_source_rows": ("raw_derivation", "Сопоставление дополнительных условий", "Проверка всех правил"),
    "admission_information_page_facts": ("candidate", "Разметка утверждения", "Расширенная справка о приёме"),
    "admission_information_source_tables": ("archive", "Связь таблицы и редакции документа", "Навигация по доказательствам"),
    "admission_plan_source_rows": ("raw_derivation", "Область строки и связи множеств", "Точный агрегат мест"),
    "admission_result_sources": ("archive", "Итоговый статус и период", "Сверка результатов"),
    "admission_statistics": ("candidate", "Единица, область, стадия и полнота", "Сопоставимые показатели"),
    "campaign_dates": ("candidate", "Зона, тип и стадия срока", "Календарь кампании"),
    "funding_types": ("vocabulary", "Версия и стабильная ссылка", "Полная матрица финансирования"),
    "historical_admission_statistics": ("candidate", "Редакция, единица, область и итоговый статус", "Сопоставимый исторический ряд"),
    "quota_types": ("vocabulary", "Период действия и основание", "Полное сопоставление квот"),
    "tuition": ("typed_observation", "Валюта, год, направление и категория сохранены. Область применения и оригинальные редакции отдельно", "Миграция всех тарифов и публикация"),
    "tuition_source_tables": ("archive", "Связь страницы, таблицы и редакции", "Документальная проверка всех тарифов"),
}
TYPED_RELATIONS = {"offering_competes_in_pool", "offering_has_direction_exam_requirement"}


def main():
    product = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=product, text=True).strip() == SOURCE_REVISION
    src = product / "backend/data/bmstu-2026/data"
    residual = []
    for family, (classification, missing, effect) in GROUPS.items():
        lines = (src / f"{family}.jsonl").read_bytes().splitlines()
        residual.append((family, len(lines), classification, missing, effect))
    relations = [json.loads(line)["relation_type"] for line in (src / "relationships.jsonl").read_bytes().splitlines()]
    for kind in sorted(set(relations) - TYPED_RELATIONS):
        residual.append((f"relationships/{kind}", relations.count(kind), "candidate",
                         "Проверка двух идентификаторов и предметной области связи",
                         "Организационные и учебные связи выпуска"))
    assert sum(row[1] for row in residual) == 2706
    tuition = (src / "tuition.jsonl").read_bytes()
    raw = [json.loads(line) for line in tuition.splitlines()]
    fields = ("external_key", "direction_key", "annual_amount_rub", "currency",
              "study_year_label", "study_level_or_table_category")
    expected = [tuple(row[k] for k in fields) for row in raw]
    assert len(set(row[0] for row in expected)) == len(expected) == 340
    with isolated() as cluster, cluster.connect() as admin:
        deploy_runtime(admin)
        sessions = Sessions(cluster, admin, [ORG])
        with sessions.connect("importer") as conn:
            put(conn, "tariff-corpus", "https://github.com/artemnoor/andromeda/blob/" +
                SOURCE_REVISION + "/backend/data/bmstu-2026/data/tuition.jsonl", tuition)
            with conn.transaction():
                for index, row in enumerate(raw, 1):
                    assert extract(conn, "tuition", f"tariff-{index}", "tariff-corpus", index, None,
                                   "bundle") == row["external_key"]
        observed = admin.execute("""SELECT r.subject,t.direction,t.amount,t.currency,t.academic_year,t.category
              FROM r042.tuition t JOIN r042.revision r ON (t.organization,t.revision)=(r.organization,r.id)
              ORDER BY r.line_number""").fetchall()
        assert observed == expected
        missing_directions = sorted(set(row[1] for row in expected) - {
            json.loads(line)["external_key"] for line in (src / "directions.jsonl").read_bytes().splitlines()})
        assert success(admin, "SELECT count(*) FROM r042.receipt")[0] == 0
    with (STAGE / "source-residual042.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(("source_family", "rows", "disposition", "prerequisite", "function_affected"))
        writer.writerows(residual)
    result = {"source_revision": SOURCE_REVISION, "original_residual": 2706, "typed_tuition_observations": 340,
              "archive_or_needs_domain_mapping": 2366, "typed_tuition_fields": list(fields),
              "tuition_distinct_direction_keys_absent_in_reference": len(missing_directions),
              "promoted_to_canonical_release": 0}
    (STAGE / "raw-results/residual042.json").write_text(json.dumps(result, indent=2) + "\n",
                                                        encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
