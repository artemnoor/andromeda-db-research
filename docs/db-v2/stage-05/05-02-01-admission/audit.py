"""One fixed edition of BMSTU Appendix 1. No writes to input data."""
import collections as c
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

import fitz

pdf, data = map(Path, sys.argv[1:3])
digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
assert digest == "0d1820ede1e3ceaaab7109f3cb32ac723c9b5e3634d68100d74c87e514ed1afd"
doc = fitz.open(pdf)
hashes = {}


def read(name):
    raw = (data / (name + ".jsonl")).read_bytes()
    hashes[name] = hashlib.sha256(raw).hexdigest()
    return [json.loads(s) for s in raw.splitlines() if s.strip()]


def key(x):
    loc = x["source_locator"]
    return loc["page"], loc["table"], x["direction_code"]


rules = read("admission_exam_requirements")
by_key = {key(x): x for x in rules}
assert len(by_key) == len(rules) and all(x['source_sha256'] == digest for x in rules)
common = "russian_language mathematics physics informatics_and_ict social_studies history "
headers = {
    "head": (226, 33.25, "foreign_language biology chemistry literature creative_exam"),
    "myt": (252, 33.3, "foreign_language biology chemistry creative_exam"),
    "kal": (265, 32.5, "chemistry biology literature creative_exam"),
    "guimc": (235, 32.0, "chemistry biology literature creative_exam"),
}
differences = []
reference = {}
scopes = {}
counts = c.Counter()
for page, sheet in enumerate(doc, 1):
    blue = [d["rect"] for d in sheet.get_drawings() if d["fill"]
            and tuple(round(t*255) for t in d["fill"]) == (199, 217, 241)]
    words = sheet.get_text("words")
    for x, y, _, _, code, *_ in words:
        if not re.fullmatch(r"\d\d\.\d\d\.\d\d", code):
            continue
        if code == "40.05.01":
            assert any(w[4] == "40.05.03/" and abs(w[1]-y)<11 for w in words)
            code = "40.05.03/40.05.01"
            y -= 4.5
        table = 2 if (page == 2 and y > 600) or (page == 3 and y > 470) else 1
        scope = {(2, 2): "myt", (3, 1): "kal", (3, 2): "guimc"}.get((page, table), "head")
        start, step, tail = headers[scope]
        columns = (common + tail).split()
        actual = {}
        for a,b,u,v,t,*_ in words:
            if a < start-12 or abs(b-y+3)>5 or not re.fullmatch(r"\d{2}", t):
                continue
            col = round(((a+u)/2-start)/step)
            assert 0 <= col < len(columns) and abs((a+u)/2-start-step*col)<6
            rank = [w[4][1:-1] for w in words if abs(w[0]-a)<5 and 7<w[1]-b<14
                    and re.fullmatch(r"\(I{1,3}\)", w[4])]
            assert len(rank)==1, (page,code,t,rank)
            selected = any(fitz.Point((a+u)/2,(b+v)/2) in rect for rect in blue)
            assert columns[col] not in actual
            actual[columns[col]] = (int(t), selected, rank[0])
        assert len(actual)>=3, (page,code,actual)
        reference[page,table,code] = actual
        counts["rows"] += 1
        counts["cells"] += len(actual)
        rule = by_key.get((page,table,code))
        exams = {} if not rule else {e["subject_code"]:(e["minimum_score"],e["is_choice"],e["tiebreak_rank"])
                                      for e in rule["exams"]}
        if rule:
            scopes[rule["external_key"]] = scope
        for subject in sorted(actual.keys() | exams.keys()):
            old, new = exams.get(subject), actual.get(subject)
            if old == new:
                counts["identical"] += 1
                continue
            issue = ("missing_row" if not rule else "missing_cell" if not old else "extra_cell" if not new
                     else "+".join(k for k,l,r in zip(["score","choice","rank"],old,new) if l!=r))
            counts[issue] += 1
            differences.append([page,table,scope,code,subject,issue,*(new or ("",)*3),*(old or ("",)*3)])
assert len(scopes)==len(rules)
edges = read("relationships")
offers = {o["external_key"]:o for o in read("program_offerings")}
pools = {p["external_key"]:p for p in read("competition_pools")}
links = [r for r in edges if r["relation_type"]=="offering_has_direction_exam_requirement"]
pool_links = [r for r in edges if r["relation_type"]=="offering_competes_in_pool"]
assert all(offers[r["source_key"]]["campus_scope"]=="head_moscow" for r in links)
target = {k:v for k,v in pools.items() if v["quota_type"]=="targeted"}
assert all(p["source_sha256"]=="bd9fabed7868d9de835af0c75bb050ab987d65dd9932c92bcde64ad3989d66ce"
           for p in target.values())
def campus(p):
    return {"КФ":"kal", "МФ":"myt", "МГТУ":"head"}[p["campus_label_in_document"].split()[0]]
target_links = [r for r in pool_links if r["target_key"] in target]
assert all(offers[r["source_key"]]["campus_scope"]=="head_moscow" for r in target_links)
dates = read("campaign_dates")
raw_rows = read("admission_exam_source_rows")
assert any("40.05.03/" in str(x.get("cells")) and x["row_kind"]=="non_direction_or_continuation" for x in raw_rows)
assert sum(len(re.findall(r"\(I{1,3}\)", sheet.get_text())) for sheet in doc) == counts["cells"]
missing = {r[3] for r in differences if r[5]=="missing_cell"}
assert all(len(by_key[k]["exams"])==2 and len(by_key[k]["requirement_tree"]["children"])==2
           for k in by_key if k[2] in missing)
assert len({r["source_key"] for r in links if scopes[r["target_key"]]=="head"}) == len(offers)
extras = {name:sum(row[field] is None for row in read(name)) for name,field in
          [("individual_achievement_policies","additional_points"),("admission_statistics","score"),("tuition","annual_amount_rub")]}
report = dict(target_pools=c.Counter(map(campus,target.values())),
              target_links=c.Counter(campus(target[r["target_key"]]) for r in target_links),
              target_unlinked=len(target.keys()-{r["target_key"] for r in target_links}),
              null_values=extras, date_without_time=sum(x["time"] is None for x in dates),
              offers_missing_physics=sum(o["direction_code"] in missing for o in offers.values()),
              pool_scopes=c.Counter(p["scope_level"] for p in pools.values()),
              alternative_rows=sum(any(e[1] for e in row.values()) for row in reference.values()),
              pdf=digest, bundle=hashes, pdf_comparison=counts, changed_rows=len({tuple(r[:4]) for r in differences}),
              rules=len(rules), offers=len(offers), links=len(links),
              linked_scope=c.Counter(scopes[r["target_key"]] for r in links),
              offers_with_other_scopes=len({r["source_key"] for r in links if scopes[r["target_key"]]!="head"}),
              pools=len(pools), edges=len(pool_links), nulls=sum(p["places"] is None for p in pools.values()),
              zero=sum(p["places"]==0 for p in pools.values()),
              row_sum=sum(p["places"] or 0 for p in pools.values()),
              join_sum=sum(pools[r["target_key"]]["places"] or 0 for r in pool_links),
              date_candidates=len(dates), treaty_date=sum(x["date"]=="2026-12-08" and "1999" in x["context"] for x in dates),
              pymupdf=fitz.VersionBind)
# Synthetic boundary probes. Evaluate both projections with the same Stage 02 engine.
from itertools import product
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "stage-02" / "validation"))
from requirement_engine import evaluate_rule_set


def flatten(tree, parent=None, index=0):
    uid = f"{parent}/{index}"
    if "exam" in tree:
        e = tree["exam"]
        yield dict(id=uid, parent_node_ref=parent, ordinal=index, node_kind="exam",
                   exam_ref=e["subject_code"], minimum_score=e["minimum_score"])
    else:
        yield dict(id=uid, parent_node_ref=parent, ordinal=index, node_kind="operator",
                   operator=tree["operator"], min_count=tree.get("min_count"))
        for j, node in enumerate(tree["children"]):
            yield from flatten(node, uid, j)


def probe(nodes, facts):
    return evaluate_rule_set({"id":"probe","status":"published"}, nodes,
                             {"exam_scores":facts}, as_of="2026-07-01")["status"]


outcomes = c.Counter()
changed = set()
for k, rule in by_key.items():
    expected = reference[k]
    old = list(flatten(rule["requirement_tree"]))
    groups = [[], []]
    for name, (score, choice, rank) in expected.items():
        groups[int(choice)].append({"exam":{"subject_code":name, "minimum_score":score}})
    required, options = groups
    if options:
        required.append({"operator":"OR", "children":options})
    checked = list(flatten({"operator":"AND","children":required}))
    for values in product(*[(None, v-1, v) for v,_,_ in expected.values()]):
        facts = {n:s for n,s in zip(expected,values) if s is not None}
        before, after = probe(old, facts), probe(checked, facts)
        assert before in ("eligible","not_eligible","indeterminate")
        assert after in ("eligible","not_eligible","indeterminate")
        outcomes[before+" -> "+after] += 1
        if before != after:
            changed.add(k[2])
assert changed == missing
report["synthetic"] = dict(probes=sum(outcomes.values()), transitions=outcomes, codes=sorted(changed))
with open("diff.csv","w",encoding="utf-8",newline="") as out:
    writer=csv.writer(out,lineterminator="\n")
    writer.writerow("page table scope code subject issue pdf_score pdf_choice pdf_rank v1_score v1_choice v1_rank".split())
    writer.writerows(differences)
print(json.dumps(report,indent=2,sort_keys=True))

