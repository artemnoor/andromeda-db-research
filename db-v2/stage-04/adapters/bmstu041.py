"""Round-trip the pinned BMSTU source and normalize additional typed catalog slices."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys

from psycopg.types.json import Jsonb
from bmstu import EXPECTED, bundle, roundtrip

STAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE/"validation"))
from cluster import isolated
from lab import deploy, success

sys.path.insert(0,str(STAGE.parent/"stage-02/validation"))
from analyze_real_bundle import analyze

RANK={None:None,"I":1,"II":2,"III":3}


def compare_copy(conn, table, rows):
    with conn.cursor().copy(f"COPY bm041.{table} FROM STDIN") as stream:
        for record in rows:
            stream.write_row(record)
    # Compare nested identifiers/locators too, including NULL vs empty and list order.
    expected=[tuple(x.obj if isinstance(x,Jsonb) else x for x in row) for row in rows]
    freeze=lambda obj: json.dumps(obj,ensure_ascii=False,sort_keys=True,default=list)
    actual=conn.execute(f"SELECT * FROM bm041.{table}").fetchall()
    assert Counter(map(freeze,actual))==Counter(map(freeze,expected)),table
    return len(rows)


def archive(conn,data):
    directory=Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])/"backend/data/bmstu-2026/data"
    payloads={p.stem:p.read_bytes() for p in directory.glob("*.jsonl")}
    with conn.cursor().copy("COPY bm041.source_file(family,payload) FROM STDIN") as stream:
        for name,value in payloads.items():
            stream.write_row((name,value))
    assert {name:bytes(raw) for name,raw in conn.execute("SELECT family,payload FROM bm041.source_file")}==payloads
    rows=[(name,index,v["external_key"],Jsonb(v)) for name in sorted(payloads)
          for index,v in enumerate(data[name],1)]
    count=compare_copy(conn,"source_row",rows)
    return {"rows":count,"files":len(payloads),"bytes":sum(map(len,payloads.values())),
            "sha_matches_python":all(sha==hashlib.sha256(payloads[name]).hexdigest()
                                     for name,sha in conn.execute("SELECT family,sha FROM bm041.source_file"))}


def exam_key(exam):
    return tuple(sorted(exam.items()))


def walk(requirement,node,options,ordinal=(),parent=None):
    if not isinstance(node,dict):
        return
    operator=node.get("operator","leaf")
    link=options[exam_key(node["exam"])] if operator=="leaf" else None
    yield requirement,list(ordinal),None if parent is None else list(parent),operator,node.get("min_count"),link
    for i,child in enumerate(node.get("children",[]),1):
        yield from walk(requirement,child,options,(*ordinal,i),ordinal)


def check_trees(conn, source):
    options={(rid,i):dict(exam_key=exam,subject_code=code,minimum_score=score,tiebreak_rank=rank,is_choice=choice)
             for rid,i,exam,code,score,rank,choice in conn.execute(
                 """SELECT requirement,ordinal,exam,subject_code,minimum_score,tiebreak_notation,choice
                    FROM bm041.exam_option""")}
    nodes={}
    for rid,idx,parent,op,minimum,option in conn.execute(
            """SELECT requirement,ordinal,parent,operator,minimum_choices,exam_ordinal
               FROM bm041.requirement_node ORDER BY requirement,cardinality(ordinal),ordinal"""):
        node={"exam":options[rid,option]} if op=="leaf" else {"operator":op,"children":[]}
        if minimum is not None:
            node["min_count"]=minimum
        if parent is not None:
            nodes[rid,tuple(parent)]["children"].append(node)
        nodes[rid,tuple(idx)]=node
    assert all(nodes[row["external_key"],()]==row["requirement_tree"] for row in source)
    return len(source)


def check_exam_thresholds(conn, source):
    observations=Counter()
    with conn.cursor() as cur:
        for row in source:
            requirement=row["external_key"]
            marks={e["exam_key"]:max(f["minimum_score"] for f in row["exams"] if f["exam_key"]==e["exam_key"])
                   for e in row["exams"]}
            all_pass=cur.execute("SELECT bm041.evaluate_requirement(%s,ARRAY[]::int[],%s)",
                                 (requirement,Jsonb(marks))).fetchone()[0]
            unknown=cur.execute("SELECT bm041.evaluate_requirement(%s,ARRAY[]::int[],'{}')",
                                (requirement,)).fetchone()[0]
            all_fail=cur.execute("SELECT bm041.evaluate_requirement(%s,ARRAY[]::int[],%s)",
                                 (requirement,Jsonb(dict.fromkeys(marks,0)))).fetchone()[0]
            assert (all_pass,unknown,all_fail)==("pass","unknown","fail"),requirement
            observations.update((all_pass,unknown,all_fail))
    return dict(observations)


def more_tables(conn,data):
    source=data["admission_exam_requirements"]
    names={r["external_key"] for r in data["educational_programs"]}
    direction_ids={r["external_key"] for r in data["directions"]}
    compare={
        "direction":[(r["external_key"],r.get("code"),r["name"],r.get("duration_months"),
                      r.get("degree_label_catalog"),r.get("qualification_label")) for r in data["directions"]],
        "exam":[(r["external_key"],r.get("code"),r["name"]) for r in data["exams"]],
        "requirement":[(r["external_key"],r.get("campaign_key"),
                        r["direction_key"] if r["direction_key"] in direction_ids else None,r["direction_key"],
                        r.get("applicant_category_text"),Jsonb(r.get("source_locator"))) for r in source],
        "requirement_node":[n for r in source for n in walk(r["external_key"],r["requirement_tree"],
                                    {exam_key(x):i for i,x in enumerate(r["exams"],1)})],
        "exam_option":[(r["external_key"],i,x.get("exam_key"),x.get("subject_code"),
                        x.get("minimum_score"),RANK[x.get("tiebreak_rank")],x.get("tiebreak_rank"),x.get("is_choice"))
                       for r in source for i,x in enumerate(r.get("exams",[]),1)],
        "achievement":[(r["external_key"],r.get("campaign_key"),r.get("achievement_name"),
                        r.get("additional_points"),r.get("required_document"),Jsonb(r.get("source_locator")))
                       for r in data["individual_achievement_policies"]],
        "offer_requirement":[(r["external_key"],r["source_key"],r["target_key"]) for r in data["relationships"]
                             if r["relation_type"]=="offering_has_direction_exam_requirement"],
        "plan_identity_evidence":[(r["external_key"],r.get("education_year"),r.get("start_year"),
                                  r.get("source_version"),r.get("header_code_relation"),r.get("profile_identity_check"))
                                 for r in data["study_plans"]],
        "course":[(r["external_key"],r["name"],r.get("profile_key") if r.get("profile_key") in names else None)
                  for r in data["courses"]],
    }
    sizes={table:compare_copy(conn,table,rows) for table,rows in compare.items()}
    conn.commit()
    assert sizes["offer_requirement"]==206 and sizes["exam_option"]==284
    sizes["verified_requirement_trees"]=check_trees(conn,source)
    sizes["exam_threshold_observations"]=check_exam_thresholds(conn,source)
    return sizes


def examine(conn,data,sizes):
    raw_ids={r["external_key"] for kind,rows in data.items() if kind!="relationships" for r in rows}
    relation_counts={}
    for row in data["relationships"]:
        typ=row["relation_type"]
        bucket=relation_counts.setdefault(typ,{"rows":0,"missing_source":0,"missing_target":0})
        bucket["rows"]+=1
        bucket["missing_source"]+=row["source_key"] not in raw_ids
        bucket["missing_target"]+=row["target_key"] not in raw_ids
    offers=success(conn,"SELECT count(*) FROM lab.offering WHERE program IS NULL")[0]
    pools=success(conn,"SELECT count(*),count(places),sum(places) FROM lab.pool")
    count_relations=success(conn,"SELECT count(*) FROM lab.pool_offering")[0]
    assert (offers,pools,count_relations)==(21,(940,890,7356),2571)
    assert sum(r.get("source_version") is not None for r in data["study_plans"])==0
    oracle=analyze(os.environ["ANDROMEDA_PRODUCT_ROOT"])
    assert oracle["admission"]["sum_pool_places"]==pools[2]
    semantics=oracle["semantic_aggregation"]
    reference=semantics["all_pools_union_query"]
    largest=success(conn,"SELECT max(places) FROM lab.pool")[0]
    assert (reference["status"],reference["value"],reference["lower_bound"],reference["upper_bound"])==(
        "indeterminate",None,largest,None)
    return {
        "offerings_without_confirmed_program":offers,"pool_membership_links":count_relations,
        "unknown_pool_capacities":pools[0]-pools[1],"sum_rows_only":pools[2],
        "pool_set_evidence":{"asserted_equality":0,"asserted_disjointness":0,"asserted_subset":0},
        "real_aggregate":{"value":None,"status":"indeterminate","lower_bound":largest,"upper_bound":None,
                          "reason":"no independent completeness or relationships for union; unlike scopes cannot be combined"},
        "plan_doc_editions":0,"plan_rows":sizes["plan_identity_evidence"],
        "exam_rules_unresolved_direction":success(conn,"SELECT count(*) FROM bm041.requirement WHERE direction IS NULL")[0],
        "pool_scalar_locators":sum(isinstance(r.get("source_locator"),dict) for r in data["competition_pools"]),
        "pool_list_locators":sum(bool(r.get("source_locators")) for r in data["competition_pools"]),
        "relationships":relation_counts,
        "stage02_oracle":{"status_counts":semantics["pool_capacity_status_counts"],
                          "real_union":reference,"offering_counts":semantics["offering_accessible_capacity"]["status_counts"]},
    }


def main():
    data,files=bundle()
    with isolated() as cluster,cluster.connect() as conn:
        deploy(conn)
        roundtrip(conn,data)
        conn.execute((STAGE/"experimental-schema/bmstu-041.sql").read_text(encoding="utf-8"))
        archived=archive(conn,data)
        sizes=more_tables(conn,data)
        analysis=examine(conn,data,sizes)
    new_normalized={name:sizes[name] for name in ("direction","exam","requirement","achievement",
                                                 "offer_requirement","course")}
    previously_unmapped=archived["rows"]-18186
    assert previously_unmapped==3838
    output={"source_revision":EXPECTED,"archive":archived,"baseline_typed_rows":18186,
            "previously_unnormalized_rows":previously_unmapped,"new_typed_input_rows":new_normalized,
            "typed_input_rows_added":sum(new_normalized.values()),
            "additional_child_rows":{k:sizes[k] for k in ("exam_option","requirement_node","plan_identity_evidence")},
            "verified_requirement_tree_round_trips":sizes["verified_requirement_trees"],
            "exam_threshold_sql_results":sizes["exam_threshold_observations"],
            "preserved_only_previous_residual":previously_unmapped-sum(new_normalized.values()),**analysis}
    (STAGE/"raw-results/bmstu041.json").write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(output,indent=2))


if __name__=="__main__":
    main()
