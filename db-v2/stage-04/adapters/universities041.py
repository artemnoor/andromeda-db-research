"""Round-trip official ETU cohort identities and explicit unknowns within Stage 04.1."""
import hashlib
import json
from pathlib import Path
import sys

from universities import ETU, FILES, read_itmo, read_pdfs

STAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE/"validation"))
from cluster import isolated
from lab import success
from runtime041 import deploy_runtime,Sessions

ORG="etu"
SOURCE_ID="etu-program-card"


def test_sources(cluster):
    source=(FILES/"etu_program.json").read_bytes()
    record=json.loads(source)
    hash_actual=hashlib.sha256(source).hexdigest()
    assert record["studyLevel"]["title"]=="Бакалавриат"
    assert record["studyForm"]["title"]=="Очная форма"
    assert record["studyPeriod"]=="4 года"
    pairs=[(str(plan["id"]),int(semester["enrollYear"].split("-")[0]))
           for semester in record["years"] for plan in semester["plans"]]
    with cluster.connect() as control:
        deploy_runtime(control)
        actors=Sessions(cluster,control,[ORG])
        with actors.connect("importer") as importer:
            assert success(importer,"SELECT a041.ingest_evidence(%s,%s,%s,%s,%s,%s)",
                            (ORG,SOURCE_ID,"official-public-card",ETU,source,hash_actual))[0]==hash_actual
        control.execute("INSERT INTO r041.academic_program VALUES (%s,%s,%s,%s,%s)",(ORG,record["id"],
            record["cipher"],record["specialty"],"bachelor"))
        control.execute("INSERT INTO r041.program_variant VALUES (%s,%s,'full-time','full-time',48)",(ORG,record["id"]))
        with control.cursor() as cur:
            cur.executemany("INSERT INTO r041.curriculum_version VALUES (%s,%s,'full-time',%s,%s,%s)",
                             [(ORG,record["id"],plan,cohort,SOURCE_ID) for plan,cohort in pairs])
        control.commit()
        with actors.connect("reader") as reader:
            for plan,cohort in pairs:
                derived=success(reader,"SELECT a041.academic_plan(%s,%s,'full-time',%s)",(ORG,record["id"],cohort))[0]
                assert derived==[{"plan":plan,"evidence":SOURCE_ID,"items":None}]
            assert success(reader,"SELECT a041.academic_plan(%s,%s,'full-time',2090)",(ORG,record["id"]))[0] is None
        values=success(control,"""SELECT p.level,v.form,v.duration_months FROM r041.academic_program p JOIN
                                 r041.program_variant v ON (v.organization,v.program)=(p.organization,p.id)
                                 WHERE p.organization=%s""",(ORG,))
        assert values==("bachelor","full-time",48)
    return {"etu_source_sha256":hash_actual,"etu_plan_and_intake_round_trip":pairs,
            "etu_duration_months":48,"etu_plan_items_unknown":True}


def main():
    itmo_sha,cells,checks=read_itmo()
    checked=read_pdfs()
    with isolated() as cluster:
        result=test_sources(cluster)
    result.update(itmo_current_sha256=itmo_sha,itmo_cells=len(cells),itmo_fixture_matches=sum(checks),
                  urfu_document_sha256=checked["urfu_sha256"],urfu_hours=checked["urfu_workload_hours"])
    (STAGE/"raw-results/universities041.json").write_text(json.dumps(result,indent=2)+"\n",
                                                         encoding="utf-8",newline="\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
