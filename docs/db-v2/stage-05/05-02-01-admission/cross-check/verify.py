"""Reproduce the two 2026 case studies. No DB server and no personal records."""
from collections import Counter, defaultdict
import csv
from datetime import datetime
import hashlib
import itertools
import json
from pathlib import Path
import re
import sqlite3
import sys

if not __debug__:
    raise RuntimeError("Run without -O")
root = Path(__file__).resolve().parent
cache, bundle, out = map(Path, sys.argv[1:4])
out.mkdir(parents=True, exist_ok=True)
manifest = list(csv.DictReader((root/'sources.csv').open(encoding='utf8')))
layouts = {}
for src in manifest:
    path = cache / src["file"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == src["sha256"]
    if src["scope"] == "excluded_2024":
        continue
    a = json.loads((cache/(path.name+".layout")).read_text(encoding="utf8"))
    assert a["sha256"] == src["sha256"] and all(a["pages"])
    layouts[path.stem] = a
assert len(layouts) == 43
assert {r["file"] for r in manifest if r["scope"]=="excluded_2024"}=={
    "i166.pdf","i167.pdf","i175.pdf","i176.pdf","i177.pdf"}
bm, inn = {}, {}
assert layouts["i126"]["sha256"] == layouts["i127"]["sha256"]
assert "i167" not in layouts and "2026/2027" in layouts["i108"]["pages"][0]
inn["linked_sources"] = sum(x["scope"]=="in_scope" for x in manifest)
inn["distinct_sources"] = len({x["sha256"] for x in manifest if x["scope"]=="in_scope"})
inn["no_explicit_year"] = [n for n in layouts if n.startswith("i") and n!="iedu"
                           and "2026" not in " ".join(layouts[n]["pages"])]
assert "отсутствует необходимость" in layouts["i124"]["pages"][0]
assert "почтовой связи" in layouts["i125"]["pages"][0]
assert "дистанционных" in layouts["i117"]["pages"][0]
assert "1 (один) час" in layouts["i118"]["pages"][0]
assert "75 (семидесяти пяти)" in layouts["i111"]["pages"][0]
bm["appendices"] = sum(x["scope"]=="appendix" for x in manifest)
bm["pages"] = sum(int(x["pages"]) for x in manifest if x["scope"]=="appendix")
assert (bm["appendices"],bm["pages"]) == (19,276)


def rows(name):
    for pg, page in enumerate(layouts[name]["tables"], 1):
        for t, table in enumerate(page, 1):
            for i, row in enumerate(table, 1):
                yield pg,t,i,row


def word(no):
    return layouts["i"+str(no)]["tables"]


def norm(s):
    return re.sub(r"\s+", "", str(s)).casefold()


def legacy(name):
    return [json.loads(s) for s in (bundle/(name+".jsonl")).read_bytes().splitlines() if s]


def save(name, header, data):
    with (out / name).open("w", encoding="utf8", newline="") as f:
        writer=csv.writer(f, lineterminator="\n")
        writer.writerow(header.split())
        writer.writerows(data)


# Test equality on source coordinates and eight fields. Keep organization details private.
target = [x for x in legacy("competition_pools") if x["quota_type"]=="targeted"]
fields = ("campus_label_in_document direction_code target_organization target_organization_inn "
          "target_organization_kpp target_organization_ogrn target_region places").split()
quota = [(p,t,i,r) for p,t,i,r in rows("b8.3") if str(r[7]).isdigit()]
assert len(quota)==len(target)==582
for (p,t,i,r),old in zip(quota,target):
    assert old["source_sha256"]==layouts["b8.3"]["sha256"]
    assert old["source_locator"]==dict(page=p,table=t,row=i)
    assert list(map(norm, [r[0],r[1][:8],*r[2:8]]))==[norm(old[k]) for k in fields]
bm["target"] = dict(matched=len(quota),cell_checks=len(quota)*len(fields),
                    column_sum=sum(int(r[7]) for _,_,_,r in quota))
offers = {x["external_key"]:x for x in legacy("program_offerings")}
law = next(x for x in offers.values() if x["program_name_in_document"]=="Цифровая безопасность")
row = next(r for p,t,i,r in rows("b8.1") if p==6 and r[5]=="Цифровая безопасность")
assert row[1]=="40.05.03/40.05.01" and row[7:9]==["11","30"]
assert law["source_sha256"]!=layouts["b8.1"]["sha256"]
links = [x for x in legacy("relationships") if x["relation_type"]=="offering_has_direction_exam_requirement"]
assert any(x["source_key"]==law["external_key"] and ":38.03.05:" in x["target_key"] for x in links)
bm["law"] = dict(bundle=law["direction_code"],bundle_sha=law["source_sha256"],
                 public=row[1],catalog_status=law["catalog_join_status"])
adapted = {k for k,x in offers.items() if "АПООП" in str(x)}
guimc = [x for x in links if ":p3:t2:" in x["target_key"]]
bm["guimc"] = dict(total=len(guimc),adapted=sum(x["source_key"] in adapted for x in guimc))
assert len(adapted)==6 and len(guimc)==23
for n,lim in [("b6",46),("b7",27)]:
    ids={int(r[0]) for _,_,_,r in rows(n) if str(r[0]).isdigit()}
    assert ids==set(range(1,lim+1))
    bm[n+"_numbered_items"]=len(ids)

# Track both the uncorrected fill-down and three reviewed cross-row boundaries.
masters=[(p,i,r) for p,t,i,r in rows("b8.2") if str(r[7]).isdigit()]
def reconcile(adjust):
    groups=[]
    for j,(p,i,r) in enumerate(masters):
        if r[1]:
            groups.append([p,r[1],int(r[2]),int(r[3]),0,0])
        if adjust and (p,i) in {(1,24),(2,8),(3,38)}:
            assert r[1]=="" and masters[j+1][2][1]
            continue
        for k in range(2):
            groups[-1][4+k]+=int(r[7+k])
            if adjust and r[1] and j and (masters[j-1][:2] in {(1,24),(2,8),(3,38)}):
                groups[-1][4+k]+=int(masters[j-1][2][7+k])
    return groups
raw,reviewed=reconcile(False),reconcile(True)
mismatch=lambda g:[x for x in g if x[2:4]!=x[4:]]
bm["masters"]=dict(rows=len(masters),groups=len(reviewed),naive_differences=len(mismatch(raw)),
                   reviewed_differences=mismatch(reviewed))
assert any("отраслевая" in r[6] and r[7:9]==["0","10"] for pg,idx,r in masters if pg==2)
assert mismatch(reviewed)==[[2,'11.04.04',22,12,22,22]]
save("master-reconciliation.csv","page codes plan_budget plan_paid detail_budget detail_paid",reviewed)

roman={"I","II","III"}
for n in ("b5.1","b5.2","b5.3"):
    rr=[(p,i,r) for p,_,i,r in rows(n) if r[4] in roman]
    assert all(r[2] and r[5] for _,_,r in rr)
    bm[n]=dict(level_rows=len(rr),conditional_prize=sum("на образовательные" in str(r[-1]) for _,_,r in rr),
               missing_last=[[p,i] for p,i,r in rr if not r[-1]])
assert [bm[k]["level_rows"] for k in ("b5.1","b5.2","b5.3")]==[2038,262,526]

# Independent roster, controlled alias for the shortened game-development title.
profiles={}
def match(code,title):
    return code,norm(title)
for i,r in enumerate(word(109)[0][1:],1):
    if r[0]:
        code=r[0]
    title=r[2]
    if title=="Управление разработкой компьютерных":
        title+=" игр"
    key=match(code,title)
    assert key not in profiles
    profiles[key]=dict(code=code,title=title,roster_row=i+1)
assert len(profiles)==14
for no,field in [(120,"budget"),(121,"quota"),(122,"paid")]:
    for table in word(no):
        code=None
        for r in table[1:]:
            if len(r)<3 or not (r[-1].isdigit() or r[-1]=="-"):
                continue
            if r[0]:
                code=norm(r[0])[:8]
            item=profiles[match(code,r[1])]
            assert field not in item
            if field=="quota":
                item[field]=r[2]
                if len(r)==5:
                    item["special"],item["separate"]=map(int,r[3:5])
                    assert item["special"]+item["separate"]<=item["budget"]
            else:
                item[field]=int(r[-1])
for n,pg,field,col in [("i116",3,"additional",2),("i164",2,"tuition",4)]:
    code=None
    for p,t,i,r in rows(n):
        if p!=pg or not r[1] or not norm(r[col]).isdigit():
            continue
        if r[0]:
            code=norm(r[0])[:8]
        if code.startswith("1.2"):
            continue  # PhD, outside the two levels being assessed
        item=profiles[match(code,r[1])]
        assert field not in item
        item[field]=int(norm(r[col]))
roster=list(profiles.values())
assert all("paid" in x and "tuition" in x and (("quota" in x)==("budget" in x)) for x in roster)
assert [x["title"] for x in roster if "additional" not in x]==["AI360: Инженерия данных"]
# The independent government totals distinguish accredited and other master places.
controls=re.findall(r"(\d\d)\.00\.00 (\d+) \2 0 0", " ".join(layouts["i119"]["pages"]))
assert controls==[("09","159"),("15","12"),("09","60"),("15","7")]
assert [sum(x.get("budget",0) for x in roster if x["code"].startswith(c)) for c in
        ["09.03","15.03","09.04","15.04"]]==[int(v) for _,v in controls]
for level in ("03","04"):
    subset=[x for x in roster if x["code"][3:5]==level]
    totals={k:sum(x[k] for x in subset if k in x) for k in
            ("paid","additional","budget","special","separate") if any(k in x for x in subset)}
    assert str(totals["additional"]) in layouts["i116"]["pages"][2]
    inn[level]=dict(profiles=len(subset),totals=totals)
inn["target_dash"]=sum(x.get("quota")=="-" for x in roster)
save("profiles.csv","code title roster_row budget special separate quota paid additional tuition",
     ([x.get(k) for k in "code title roster_row budget special separate quota paid additional tuition".split()] for x in roster))

# Independent extraction of alternatives, route bindings and priority, not a row-as-exam import.
db=sqlite3.connect(":memory:")
db.executescript("""
PRAGMA foreign_keys=ON;
CREATE TABLE profile(id INTEGER PRIMARY KEY, code TEXT NOT NULL, title TEXT NOT NULL, UNIQUE(code,title));
CREATE TABLE slot(id INTEGER REFERENCES profile, route INTEGER CHECK(route BETWEEN 1 AND 6),
 priority INTEGER NOT NULL CHECK(priority>0), PRIMARY KEY(id,route,priority));
CREATE TABLE option_row(id INTEGER, route INTEGER, priority INTEGER, subject TEXT NOT NULL,
 channel TEXT NOT NULL, minimum INTEGER CHECK(minimum BETWEEN 0 AND maximum),
 maximum INTEGER NOT NULL, PRIMARY KEY(id,route,priority,subject,channel),
 FOREIGN KEY(id,route,priority) REFERENCES slot);
""")
for x in roster:
    db.execute("INSERT INTO profile VALUES(?,?,?)",(x["roster_row"],x["code"],x["title"]))
thresholds=defaultdict(set)
threshold_rows=0
for route,table in enumerate(word(123),1):
    for line,r in enumerate(table,1):
        if not r[-1].isdigit():
            continue
        if r[0]:
            key=match(r[0],r[2])
        item=profiles[key]
        pid=item["roster_row"]
        degree=item["code"][3:5]
        assert (degree=="03")== (route in (1,2,3,5,7))
        assert tuple(map(int,r[-2:]))==((60,100) if degree=="03" else (40,100))
        pos=int(r[4][0]) if degree=="03" else 1
        subjects=re.sub(r"^\d\.\s*","",r[4]).split("/")
        for subject in subjects:
            subj=norm(subject)
            thresholds[pid,pos,subj].add((r[-2],r[-1],route>6))
            if route<=6:
                db.execute("INSERT OR IGNORE INTO slot VALUES(?,?,?)",(pid,route,pos))
                for chan in r[5].rstrip("*").split("/"):
                    db.execute("INSERT INTO option_row VALUES(?,?,?,?,?,?,?)",
                               (pid,route,pos,subj,chan,int(r[-2]),int(r[-1])))
        threshold_rows+=1
assert all(len(values)==2 and len({v[:2] for v in values})==1 for values in thresholds.values())
groups=list(db.execute("SELECT id,route,count(*) FROM slot GROUP BY id,route"))
assert len(groups)==38 and sum(n for _,_,n in groups)==78
assert not list(db.execute("PRAGMA foreign_key_check"))
assert all(n==(3 if route in (1,2,3,5) else 1) for _,route,n in groups)
inn["exams"]=dict(rows=threshold_rows,profile_routes=len(groups),slots=sum(n for _,_,n in groups),
                  options=db.execute("SELECT count(*) FROM option_row").fetchone()[0])
# Synthetic checks test slot semantics only after authorization of channels.
def evaluate(options,scores):
    status=[]
    for group in options:
        tests=[None if k not in scores else v<=scores[k]<=100 for k,v in group]
        status.append(True if any(tests) else None if None in tests else False)
    return "fail" if False in status else "unknown" if None in status else "pass"

synthetic=Counter()
for pid,route,size in groups:
    options=[]
    for priority in range(1,size+1):
        data=db.execute("SELECT subject,channel,minimum FROM option_row WHERE id=? AND route=? AND priority=?",
                        (pid,route,priority))
        options.append([((s,c),v)for s,c,v in data])
    assert len(set(k for group in options for k,v in group))==sum(map(len,options))
    for states in itertools.product(("fail","unknown","pass"),repeat=size):
        scores={}
        for state,group in zip(states,options):
            for k,v in group:
                scores[k]=v-1
            k,v=group[-1]
            if state=="pass":
                scores[k]=v
            if state=="unknown":
                scores.pop(k)
        wanted="fail" if "fail" in states else "unknown" if "unknown" in states else "pass"
        assert evaluate(options,scores)==wanted
        synthetic[wanted]+=1
    for group in options:
        for selected,v in group:
            scores={k:m-1 for k,m in group}
            scores[selected]=v
            assert evaluate([group],scores)=="pass"
            synthetic["single_alternative"]+=1

# Cross-check all examination cells with the separate official PDF edition.
import fitz
with fitz.open(cache/"i108.pdf") as main:
    cells=0
    points=[]
    for page in range(49,61):
        table=main[page-1].find_tables().tables[0].extract()
        numeric=[r for r in table if str(r[-1]).isdigit()]
        if page<=56:
            docrows=[r for r in word(123)[page-49] if r[-1].isdigit()]
            assert len(docrows)==len(numeric)
            for x,y in zip(docrows,numeric):
                assert [norm(v or "") for v in x]==[norm(v or "") for v in y]
                cells+=len(x)
        else:
            points.extend(r[-1] for r in numeric)
    assert points==[r[-1] for t in word(115) for r in t[1:]]
    assert cells==1136 and len(points)==30
    inn["exam_cell_pairs"]=cells
    inn["achievement_point_pairs"]=len(points)
save("options.csv","roster_row route priority subject channel minimum maximum",
     db.execute("SELECT * FROM option_row ORDER BY 1,2,3,4,5"))
# Cross-check prerequisites, first-year places, deadlines, achievements, and dated sessions.
spo=Counter()
for p,t,i,r in rows("i108"):
    if p==61 and i>1:
        if r[0]:
            code=r[0][:8]
        assert code in ("09.03.01","15.03.06")
        spo[code,r[1].split()[0]]+=1
inn["spo"]=dict(rows=sum(spo.values()),unique_code_pairs=len(spo),repeated=[list(k) for k,v in spo.items() if v>1])
cal=Counter()
for r in word(110)[0]:
    if len(r)==1:
        category=r[0]
    else:
        assert len(r)==2 and re.search(r"\d",r[0]) and r[1]
        cal[category]+=1
assert len(cal)==4 and sum(cal.values())==27
inn["calendar_rows"]=list(cal.values())
inn["achievement_rows"]=[len(t)-1 for t in word(115)]
assert all(r[-1].isdigit() for t in word(115) for r in t[1:])
assert "не более 8" in layouts["i108"]["pages"][16] and "не более 10" in layouts["i108"]["pages"][16]
assert "2095" in layouts["i127"]["pages"][0]
session_counts={}
session_refs=[]
for name,planned in [("i113",77),("i114",58),("i116",36)]:
    seq=[(p,i,r) for p,t,i,r in rows(name) if len(r)==5]
    count=Counter()
    scope=None
    section={"i113":"budget","i114":"mixed","i116":"paid"}[name]
    for j,(p,i,r) in enumerate(seq):
        if name=="i113" and (r[1] or "").startswith("на места по договорам"):
            section="paid"
        if r[0] and re.search(r"\d\d\.0[34]\.",r[0]):
            titles=re.findall("«([^»]+)»",r[0].replace("⎯",""))
            ids=[x["roster_row"] for x in roster if norm(x["title"]) in set(map(norm,titles))]
            assert len(ids)==len(titles)>0
            scope=" ".join(map(str,ids))
        if r[1] and r[1][0].isupper() and "Наименование" not in r[1]:
            exam=r[1].rstrip("»")
        for col,kind in enumerate(("consult","exam","reserve"),2):
            cell=r[col] or ""
            if "2026" not in cell:
                continue
            end=None
            if ":" not in cell:
                pg,idx,after=seq[j+1]
                assert pg==p+1 and idx==1 and re.fullmatch(r"\d\d:\d\d",after[col])
                cell+=" "+after[col]
                end=pg
            pairs=re.findall(r"(?:(Бюджет|Платно) )?(\d\d\.\d\d\.2026 \d\d:\d\d)",cell)
            assert len(pairs)==cell.count("2026")>0
            for fund,date in pairs:
                stamp=datetime.strptime(date,"%d.%m.%Y %H:%M")
                count[kind]+=1
                assert scope
                session_refs.append([name,p,i,end,kind,exam,fund,stamp.isoformat(timespec="minutes"),scope,section])
    assert sum(count.values())==planned
    session_counts[name]=count
inn["schedule"]=session_counts
assert len(session_refs)==171
assert [(k,sum(r[4]==k for r in session_refs)) for k in ("exam","consult","reserve")]==[
    ("exam",98),("consult",33),("reserve",40)]
inn["split_datetimes"]=sum(bool(x[3]) for x in session_refs)
save("schedule.csv","source page row continued_on kind exam explicit_funding local_time roster_rows section",session_refs)
for names,field in [(("i113","i114"),"paid"),(("i116",),"additional")]:
    covered={int(k) for row in session_refs if row[0] in names and row[4]=="exam" for k in row[8].split()}
    assert covered=={x["roster_row"] for x in roster if field in x}
# Count physical markers, not inferred rights. Preserve uncertainty when the row spans cells.
olys=Counter()
issues=[]
for p,t,i,r in rows("i112"):
    if p<5:
        if i>1:
            olys["international" if p==3 else "national"]+=1
        continue
    levels=[x for x in r if x in roman|{"1"}]
    if levels:
        assert len(levels)==1
        olys[str(2025-(p>=17)-(p>=33)-(p>=48))]+=1
        if "1" in levels or not r[-1]:
            issues.append([p,i,"digit_level" if "1" in levels else "blank_subject"])
assert sum(olys.values())==432
inn["olympiad_markers"]=olys
inn["olympiad_review"]=issues
history=[r for p,t,i,r in rows("iedu") if re.fullmatch(r"\d\d\.0[34]\.\d\d",r[0] or "")]
assert len(history)==15 and "2024 году" in layouts["iedu"]["pages"][0]
inn["history_2024"]=dict(rows=len(history),missing_score=sum(not r[-1] for r in history))
# Cross-document coverage: count codes, never infer an entitlement from a missing row.
degree_code=re.compile(r"\d\d\.0[35]\.\d\d")
with fitz.open(cache/"b2.pdf") as doc:
    sets=[set(),set(),set()]
    for page in doc:
        for t in page.find_tables().tables:
            part={3:0,4:2}.get(t.col_count,1)
            for r in t.extract():
                text=" ".join(x or "" for x in r) if part==2 else r[part] or ""
                sets[part].update(degree_code.findall(text))
difference={s:[i+1 for i,t in enumerate(sets) if s in t]
            for s in sorted(set.union(*sets)-set.intersection(*sets))}
bm["spo_tables"]=dict(unique_codes=list(map(len,sets)),different_coverage=difference)
assert len(difference)==5
bachelor=lambda name:Counter(degree_code.findall(" ".join(layouts[name]["pages"])))
bm["second_degree"]=dict(code_mentions=sum(bachelor("b3").values()),
                         fewer_mentions=bachelor("b1")-bachelor("b3"))
def olympic_tables(name):
    with fitz.open(cache/(name+".pdf")) as doc:
        return [[r[0].replace("\n"," ") for r in t.extract() if r[1] and not r[0].startswith("Профиль")]
                for p in doc for t in p.find_tables().tables]
a,b,c,d=olympic_tables("b5.4")
bm["national"]=dict(subjects=len(a+b),direct_entry=len(c+d),
                    subject_only=sorted(set(a+b)-set(c+d)))
e,f,g=olympic_tables("b5.5")
bm["international"]=dict(subjects=len(e),direct_entry=len(f+g))
assert (len(a+b),len(c+d),len(e),len(f+g))==(26,23,8,8)
assert "Приложения 4.1" in layouts["b4"]["pages"][12] and "b4.1" not in layouts
assert "Приложение А" in layouts["b11"]["pages"][3]
bm["housing_subsections"]=sorted({int(x) for pg in layouts["b12"]["pages"]
                                  for x in re.findall(r"\b9\.(\d+)\b",pg)})
assert bm["housing_subsections"]==list(range(1,14))

# Negative controls. Never commit invalid writes, even in the disposable SQLite memory DB.
def rejects(statement,args):
    db.execute("SAVEPOINT control")
    try:
        db.execute(statement,args)
    except sqlite3.IntegrityError:
        return True
    finally:
        db.execute("ROLLBACK TO control")
        db.execute("RELEASE control")
    return False

existing=db.execute("SELECT * FROM option_row ORDER BY id,route,priority LIMIT 1").fetchone()
for invalid in [existing, (999,)+existing[1:], existing[:3]+("other","exam",101,100),
                existing[:3]+("other","exam",-1,100)]:
    assert rejects("INSERT INTO option_row VALUES(?,?,?,?,?,?,?)",invalid)
assert rejects("INSERT INTO slot VALUES(?,?,?)",(2,7,1))
assert rejects("INSERT INTO slot VALUES(?,?,?)",(2,1,0))
synthetic["sql_rejections"]=6

# Contrast two decision policies with fixed synthetic inputs, separate from the real plan.
def move_priority(special, target, separate, main, demand):
    if any(v is None for v in demand):
        return None
    s,t,q=demand
    to_q=max(special-s,0)+max(target-t,0)
    special,target,separate=min(special,s),min(target,t),separate+to_q
    surplus=max(separate-q,0)
    if surplus and special<s:
        # This prototype leaves the case of excess after filling a shortage open.
        if surplus>s-special:
            return None
        special+=surplus
    else:
        main+=surplus
    return special,target,separate-surplus,main

moves=[((2,1,2,10,(1,0,3)),(1,0,3,11)),
       ((2,1,2,10,(3,1,1)),(3,1,1,10)),
       ((2,1,2,10,(1,0,None)),None)]
for args,expected in moves:
    result=move_priority(*args)
    assert result==expected
    if result:
        assert sum(result)==sum(args[:4])
synthetic["transfers"]=len(moves)
report={"bmstu":bm,"innopolis":inn,"synthetic":synthetic}
(out/"checks.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf8")
print("OK",len(layouts),"source references,",len(roster),"profiles,",sum(synthetic.values()),"synthetic checks")

