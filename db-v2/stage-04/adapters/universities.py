"""Scoped checks of official ITMO, UrFU and ETU public documents."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import fitz
import openpyxl

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "validation"))
from cluster import isolated
from lab import deploy, success

FILES = Path(os.environ["ANDROMEDA_UNIVERSITY_DOCS"])
FIX = STAGE.parent / "stage-02/fixtures"
ETU = "https://digital.etu.ru/trajectories/api/integrations/data-access/programs/01-03-02-prikladnaya-matematika-i-informatika-matematicheskie-metody-v-informatsionnyh-tehnologiyah"
ETU_TUITION = ("https://new.etu.ru/assets/files/studentam/platnoe-obuchenie/"
                "prikaz_nood_0361_ot_02.06.2026_ob_utverghdenii_stoimosti_okazaniya_pou_dlya_studentov_1go_kursa_v_2026-2027_uch._g.pdf")


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read_itmo():
    file = FILES / "itmo_ai360_plan.xlsx"
    workbook = openpyxl.load_workbook(file, data_only=True)
    sheet = workbook.worksheets[0]
    assert [str(sheet.cell(1,i).value).strip() for i in range(1,9)] == [f"{i} семестр" for i in range(1,9)]
    cells = [[semester,row,str(sheet.cell(row,semester).value).replace("\n"," ").strip()]
             for semester in range(1,9) for row in range(2,sheet.max_row+1)
             if sheet.cell(row,semester).value is not None and str(sheet.cell(row,semester).value).strip()]
    fixture = json.loads((FIX / "real_itmo_slice.json").read_text(encoding="utf-8"))
    titles = {e["instance_id"]:e["properties"]["canonical_name"]
              for e in fixture["entities"] if e["entity_id"] == "CUR-005"}
    items = [(p["semester"],titles[p["discipline_ref"]]) for e in fixture["entities"]
             if e["entity_id"] == "CUR-007" for p in (e["properties"],)]
    found = {(s,v) for s,_,v in cells}
    checks = [item in found for item in items]
    workbook.close()
    return digest(file), cells, checks


def read_pdfs():
    urfu = FILES / "urfu_biology_plan_00113713.pdf"
    with fitz.open(urfu) as source:
        corpus = " ".join(page.get_text() for page in source)
        pages = len(source)
    compact = re.sub(r"\s+", " ", corpus)
    assert all(v in compact for v in ("Номер учебного плана: 9285", "Номер версии учебного плана: 1",
                                      "Общая трудоемкость основной образовательной программы 11104"))
    etu = FILES / "etu_tuition.pdf"
    with fitz.open(etu) as source:
        tuition = re.sub(r"\s+", " ", source[2].get_text())
    matches = re.search(r"01\.03\.02\s+Прикладная\s+математика\s+и\s+информатика\s+(180[\s\u00a0]*000,0)", tuition)
    assert matches, "ETU tuition target row not detected"
    return {"urfu_sha256": digest(urfu), "urfu_pages": pages, "urfu_plan": "9285/v1",
            "urfu_workload_hours": 11104, "etu_tariff_source_sha256": digest(etu),
            "etu_tuition_per_semester_rub": 180000}


def test_etu(conn, record, results):
    assert (record["cipher"],record["studyForm"]["title"],record["studyLevel"]["title"],record["studyPeriod"]) == (
        "01.03.02", "Очная форма", "Бакалавриат", "4 года")
    programs = ("etu-p", "urfu-p", "itmo-p")
    for identifier, university in zip(programs, ("etu","urfu","itmo"), strict=True):
        conn.execute("INSERT INTO lab.organization VALUES (%s,%s)", (university,university))
        conn.execute("INSERT INTO lab.program VALUES (%s,%s,NULL,%s,%s)",
                     (identifier, university, record["cipher"] if university=="etu" else None,
                      record["specialty"] if university=="etu" else university))
    etu_plans = [(str(plan["id"]), year["enrollYear"]) for year in record["years"] for plan in year["plans"]]
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO lab.plan VALUES (%s,'etu-p',NULL,'listed',%s,NULL)", etu_plans)
    assert conn.execute("SELECT id,source_version FROM lab.plan WHERE program='etu-p' ORDER BY id").fetchall() == sorted(etu_plans)
    results["etu_typed_roundtrip_plans"] = etu_plans
    results["etu_missing_or_unmapped_in_current_ddl"] = [
        "results of admission and limits of competition pools",
        "duration and level in lab.program, profile identity, study year vs document version",
        "tuition amount and money period in canonical admissions schema",
        "plan details absent from the source card",
    ]


def main():
    itmo_sha, cells, matched = read_itmo()
    result = read_pdfs()
    record_file = FILES / "etu_program.json"
    record = json.loads(record_file.read_bytes())
    result.update({"etu_card_sha256": digest(record_file), "etu_public_source": ETU,
                   "etu_tuition_source": ETU_TUITION, "itmo_xlsx_sha256": itmo_sha,
                   "itmo_fixture_matches": sum(matched), "itmo_fixture_count": len(matched),
                   "itmo_nonempty_cells": len(cells)})
    with isolated() as cluster, cluster.connect() as conn:
        deploy(conn)
        test_etu(conn,record,result)
        conn.execute("INSERT INTO lab.plan VALUES ('itmo-plan','itmo-p',8,'observed',NULL,NULL)")
        rows = [(f"{s}-{i}",s,v) for s,i,v in cells]
        with conn.cursor() as cur:
            cur.executemany("""INSERT INTO lab.plan_item VALUES (%s,'itmo-plan',%s,%s,NULL,NULL,NULL,NULL)""",
                            [(key,value,semester) for key,semester,value in rows])
        actual = conn.execute("""SELECT id,semester,title FROM lab.plan_item WHERE plan='itmo-plan'
                                  AND credits IS NULL AND assessment IS NULL ORDER BY id""").fetchall()
        assert actual == sorted(rows)
        conn.execute("INSERT INTO lab.plan VALUES ('9285','urfu-p',NULL,'observed','1',NULL)")
        assert success(conn,"SELECT source_version FROM lab.plan WHERE id='9285'") == ("1",)
    result["source_mapping_note"] = "ITMO nonempty cells remain source-observed titles; only fixture matches are validated disciplines"
    (STAGE / "raw-results/universities.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",
                                                        encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
