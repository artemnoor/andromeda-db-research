"""Pinned BMSTU extract and official-byte controls for the typed runtime."""
import copy
import hashlib
import json
import os
from pathlib import Path

import fitz
from bs4 import BeautifulSoup

FAMILIES = {"program":"educational_programs","tuition":"tuition","plan":"study_plans",
            "rule":"admission_exam_requirements","pool":"competition_pools"}
SOURCES = {"pool":("pools.pdf","https://api.www.bmstu.ru/file/124757/download"),
           "rule":("exams.pdf","https://api.www.bmstu.ru/file/123748/download"),
           "tuition":("tuition.html","https://isot.bmstu.ru/edu/cost"),
           "program":("program.json","https://api.www.bmstu.ru/majors/prikladnaa-matematika-i-informatika-010302")}
SOURCE_REVISION="70d780f3d0c59f3ca2b6b8428136d039af93cfd7"
CODE="01.03.02"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def acquire(data_path, official_path):
    files={kind:(data_path/f"{name}.jsonl").read_bytes() for kind,name in FAMILIES.items()}
    located={kind:[(i,json.loads(line)) for i,line in enumerate(content.decode("utf-8-sig").splitlines(),1) if line]
             for kind,content in files.items()}
    selected={}
    selected["program"]=next(x for x in located["program"] if x[1]["direction_code"]==CODE)
    program=selected["program"][1]["external_key"]
    selected["plan"]=next(x for x in located["plan"] if x[1]["program_key"]==program)
    selected["tuition"]=next(x for x in located["tuition"] if x[1]["direction_code"]==CODE and "2026" in x[1]["study_year_label"] and x[1]["source_locator"]["table"]==1)
    selected["rule"]=next(x for x in located["rule"] if x[1]["direction_code"]==CODE)
    selected["pool"]=next(x for x in located["pool"] if x[1].get("direction_code")==CODE and x[1].get("source_locator")
                         and x[1].get("places") is not None and x[1].get("scope_level")=="direction_and_target_organization")
    officials={k:(official_path/name).read_bytes() for k,(name,_) in SOURCES.items()}
    report=verify_official(selected,officials)
    return files,selected,officials,report


def compact(value):
    return " ".join((value or "").split()).casefold()


def pdf_line(raw,locator):
    with fitz.open(stream=raw,filetype="pdf") as handle:
        return handle[locator["page"]-1].find_tables().tables[locator["table"]-1].extract()[locator["row"]-1]


def verify_official(selected,officials):
    pool=selected["pool"][1]
    pool_location=pool["source_locator"]
    pool_row=pdf_line(officials["pool"],pool_location)
    pool_amount=int(pool_row[7])
    assert digest(officials["pool"])==pool["source_sha256"]
    assert pool_row[1].startswith(CODE) and compact(pool_row[2])==compact(pool["target_organization"])
    assert pool_amount==pool["places"] and pool["funding_type"]=="budget" and pool["quota_type"]=="targeted"
    rule=selected["rule"][1]
    exam_row=pdf_line(officials["rule"],rule["source_locator"])
    assert digest(officials["rule"])==rule["source_sha256"] and exam_row[1]==CODE
    observed=[int(cell.split()[0]) for cell in exam_row[2:] if (cell or "").split() and cell.split()[0].isdigit()]
    assert sorted(observed)==sorted(x["minimum_score"] for x in rule["exams"])
    fee=selected["tuition"][1]
    html=BeautifulSoup(officials["tuition"],"html.parser")
    table=html.find_all("table")[fee["source_locator"]["table"]-1]
    fee_cells=[c.get_text(" ",strip=True) for c in table.find_all("tr")[fee["source_locator"]["row"]-1].find_all("td")]
    assert fee_cells[0]==CODE and int("".join(fee_cells[-1].split()))==fee["annual_amount_rub"]
    website=json.loads(officials["program"])
    assert website["slug"].endswith("010302")
    return {"pool_places":pool_amount,"pool_document_locator":pool_location,
            "exam_thresholds":observed,"tuition_rub_per_year":fee["annual_amount_rub"],
            "tuition_live_bytes_match_historical_sha":digest(officials["tuition"])==fee["source_sha256"],
            "program_live_bytes_match_historical_sha":digest(officials["program"])==selected["program"][1]["source_sha256"],
            "source_domains":{"pool":SOURCES["pool"][1],"rule":SOURCES["rule"][1],
                              "tuition":SOURCES["tuition"][1],"program":SOURCES["program"][1]},
            "plan_original_edition":"unavailable; official capture omitted in pinned bundle; extracted fields only"}


def revisions(selected):
    changed={kind:copy.deepcopy(value) for kind,(_,value) in selected.items()}
    changed["program"]["name"]+=" [контрольная версия]"
    changed["tuition"]["annual_amount_rub"]+=1
    changed["plan"]["semester_count"]+=1
    stack=[changed["rule"]["requirement_tree"]]
    while stack:
        node=stack.pop()
        if "exam" in node:
            node["exam"]["minimum_score"]+=1
            break
        stack.extend(reversed(node["children"]))
    changed["pool"]["places"]+=1
    return {k:json.dumps(v,ensure_ascii=False).encode("utf-8")+b"\n" for k,v in changed.items()}
