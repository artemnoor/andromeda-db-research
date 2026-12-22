"""Rebuild the candidate exam projection from pinned sources and test it in PostgreSQL."""
import contextlib
import csv
import hashlib
import io
import itertools
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

import run
import debit

ROOT=Path(__file__).resolve().parents[1]
CROSS=ROOT/"cross-check"


def extract(cache,product,work):
    data=product/"backend/data/bmstu-2026/data"
    with contextlib.chdir(work):
        subprocess.run([sys.executable,"-B",CROSS/"corpus.py",cache],check=True,stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable,"-B",CROSS/"verify.py",cache,data,work/"result"],
                       check=True,stdout=subprocess.DEVNULL)
        for name in ("checks.json","profiles.csv","options.csv","schedule.csv","master-reconciliation.csv"):
            assert (work/"result"/name).read_bytes()==(CROSS/name).read_bytes(),name
        output=io.StringIO()
        with contextlib.redirect_stdout(output):
            old=sys.argv
            try:
                sys.argv=[str(ROOT/"audit.py"),str(cache/"b1.pdf"),str(data)]
                source=runpy.run_path(sys.argv[0])
            finally:
                sys.argv=old
        audit=json.loads(output.getvalue())
        assert audit==json.loads((ROOT/"audit.json").read_text(encoding="utf8"))
        assert Path("diff.csv").read_bytes()==(ROOT/"diff.csv").read_bytes()
    return source


def projection(src):
    rows=[]
    for (page,table,code),values in src["reference"].items():
        scope={(2,2):"myt",(3,1):"kal",(3,2):"guimc"}.get((page,table),"head")
        for subject,(minimum,choice,rank) in sorted(values.items()):
            rows.append((page,table,scope,code,subject,minimum,int(choice),len(rank),
                         "review" if "/" in code else "candidate"))
    assert len(set(r[:2]+r[3:5] for r in rows))==len(rows)==291
    return rows


def checks(db,src,rows):
    db.execute("""create temp table cell8(page int,ordinal int,scope text,code text,subject text,
        minimum int check(minimum between 1 and 100),opt int check(opt in (0,1)),
        priority int check(priority between 1 and 3),state text,primary key(page,ordinal,code,subject));
        create temp table trial8(id int primary key,page int,ordinal int,code text,scores jsonb,answer text);
        create temp table pools8(id text primary key,n int);
        create temp table links8(id text references pools8,scope text);""")
    debit.copy(db,"cell8",rows)
    assert db.execute("""select count(distinct(page,ordinal,code)),count(*) filter(where state='review'),
            count(*) filter(where code in ('12.05.01','24.05.01','24.05.04') and subject='physics'
            and minimum=46 and priority=1 and opt=0) from cell8""").fetchone()==(82,4,3)
    trials=[]
    for key,source in src["reference"].items():
        if "/" in key[2]:
            continue
        required,optional=[],[]
        for s,(minimum,choice,_) in source.items():
            (optional if choice else required).append({"exam":{"subject_code":s,"minimum_score":minimum}})
        if optional:
            required.append({"operator":"OR","children":optional})
        tree=list(src["flatten"]({"operator":"AND","children":required}))
        for scores in itertools.product(*[(None,v-1,v) for v,_,_ in source.values()]):
            facts={k:v for k,v in zip(source,scores) if v is not None}
            trials.append((len(trials),*key,json.dumps(facts),src["probe"](tree,facts)))
    debit.copy(db,"trial8",trials)
    bad=run.scalar(db,"""with grouped as (
        select id,answer, bool_and(coalesce((scores->>subject)::int>=minimum,true))
          filter(where opt=0) as possible,
          bool_and(coalesce((scores->>subject)::int>=minimum,false)) filter(where opt=0) as passed,
          bool_or(coalesce((scores->>subject)::int>=minimum,true)) filter(where opt=1) as maybe,
          bool_or(coalesce((scores->>subject)::int>=minimum,false)) filter(where opt=1) as any_pass
        from trial8 join cell8 using(page,ordinal,code) group by id,answer)
        select count(*) from grouped where answer is distinct from
        case when possible=false or maybe=false then 'not_eligible'
             when passed is not false and any_pass is not false then 'eligible'
             else 'indeterminate' end""")
    assert len(trials)==4995 and bad==0,(len(trials),bad)
    debit.copy(db,"pools8",((key,row["places"]) for key,row in src["pools"].items()))
    debit.copy(db,"links8",((e["target_key"],src["campus"](src["target"][e["target_key"]])
            if e["target_key"] in src["target"] else "other") for e in src["pool_links"]))
    sums=db.execute("""select count(*),sum(n),count(*) filter(where n is null),
        count(*) filter(where n=0),case when count(n)=count(*) then sum(n) end,
        (select sum(n) from pools8 join links8 using(id)),
        (select count(*) from links8 where scope='kal') from pools8""").fetchone()
    assert sums==(940,7356,50,32,None,10758,128)
    holds=[src["scopes"][e["target_key"]] for e in src["links"]
           if src["scopes"][e["target_key"]]!="head"]
    assert len(holds)==79 and all(x["time"] is None for x in src["dates"])
    return dict(rows=82,cells=len(rows),review=4,synthetic_boundaries=len(trials),mismatches=bad,
                cross_scope_links_held=len(holds),target_links_held=sums[-1],
                total=sums[4],unknown=sums[2],zero=sums[3],dates_held=len(src["dates"]))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    cache,product,target=[Path(x).resolve() for x in sys.argv[1:]]
    target.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as work:
        source=extract(cache,product,Path(work))
        rows=projection(source)
        with run.laboratory() as (_,connect),connect() as db:
            report=checks(db,source,rows)
        output=target/"candidate-exams.csv"
        with output.open("x",encoding="utf8",newline="") as stream:
            writer=csv.writer(stream,lineterminator="\n")
            writer.writerow("page ordinal scope code subject minimum optional priority state".split())
            writer.writerows(rows)
        report.update(pdf=source["digest"],projection=hashlib.sha256(output.read_bytes()).hexdigest())
        print(json.dumps(report,indent=2,sort_keys=True))
