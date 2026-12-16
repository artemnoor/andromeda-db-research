"""Prepared E5 versus text controls on a fixed Russian question set and SQL ACL."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
import time

STAGE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(STAGE/"validation"),str(STAGE.parents[1]/"stage-09")]
from cluster import isolated
from ingest import SemanticSearch
from lab import rejected,success
from runtime041 import deploy_runtime,Sessions

ORG="search-org"


def tokens(value):
    return set(re.findall(r"[а-яёa-z0-9]+",value.casefold()))


def search_docs(reader):
    return success(reader,"SELECT a041.deliver(%s,'catalog','active','export')",(ORG,))[0]


def run(model):
    source=json.loads((STAGE/"fixtures/search041.json").read_text(encoding="utf-8"))
    documents,questions=source["passages"],source["queries"]
    gold=[expected for _,expected in questions]
    with isolated() as cluster, cluster.connect() as control:
        deploy_runtime(control)
        sessions=Sessions(cluster,control,[ORG])
        control.execute("""INSERT INTO r041.evidence(id,organization,edition,source_uri,payload)
              VALUES ('search',%s,'042','https://example.test/fixture',convert_to('fixture','UTF8'))""",(ORG,))
        control.execute("INSERT INTO r041.policy VALUES (%s,'catalog','p',ARRAY['search'])",(ORG,))
        control.execute("INSERT INTO r041.policy_requirement VALUES (%s,'catalog','p','search','1','{}')",(ORG,))
        control.execute("SELECT r041.seal_policy(%s,'catalog','p')",(ORG,))
        control.execute("INSERT INTO r041.policy_head VALUES (%s,'catalog','p')",(ORG,))
        control.execute("""CREATE TEMP TABLE documents(id text PRIMARY KEY, body text)""")
        with control.cursor() as cur:
            cur.executemany("INSERT INTO r041.publication_component VALUES (%s,%s,'search','1','search','{}')",
                            [(ORG,k) for k in documents])
            cur.executemany("INSERT INTO documents VALUES (%s,%s)",list(documents.items()))
        control.commit()
        with sessions.connect("editor") as conn:
            digest=success(conn,"SELECT a041.prepare_release(%s,'catalog','active',%s)",(ORG,list(documents)))[0]
        with sessions.connect("reviewer") as conn:
            success(conn,"SELECT a041.review_release(%s,'catalog','active',%s)",(ORG,digest))
        with sessions.connect("publisher") as conn:
            success(conn,"SELECT a041.activate(%s,'catalog','active','start')",(ORG,))
        with sessions.connect("projector") as conn:
            success(conn,"SELECT a041.apply_projection(%s,'catalog','start')",(ORG,))
        with sessions.connect("reader") as reader:
            allowed=search_docs(reader)["items"]
            assert set(allowed)==set(documents)
        model_start=time.perf_counter()
        embedder=SemanticSearch(model)
        load_time=time.perf_counter()-model_start
        before=time.perf_counter()
        vectors=embedder.embed([f"passage: {documents[id]}" for id in allowed])
        prep=time.perf_counter()-before
        sample=[]
        for i,((query,answer),requested_property) in enumerate(zip(questions,source["query_properties"],strict=True)):
            # The request planner supplies the evidence contract. Vector proximity is not a truth test.
            query_has_known_scope=requested_property in source["published_properties"]
            before=time.perf_counter()
            embedding=embedder.embed(["query: "+query])
            scores=(vectors@embedding[0]).tolist()
            e5_ms=(time.perf_counter()-before)*1000
            rank=sorted(zip(allowed,scores),key=lambda p:(-p[1],p[0]))
            target_tokens=tokens(query)
            overlap=max(allowed,key=lambda p:len(target_tokens & tokens(documents[p])))
            fts=control.execute("""SELECT id FROM documents WHERE id=ANY(%s) AND
                            to_tsvector('russian',body) @@ plainto_tsquery('russian',%s)
                            ORDER BY ts_rank(to_tsvector('russian',body),plainto_tsquery('russian',%s)) DESC,id
                            LIMIT 1""",(allowed,query,query)).fetchone()
            sample.append({"id":i+1,"expected":answer,"ungated_e5":rank[0][0],"ungated_score":round(rank[0][1],6),
                           "scored_e5":rank[0][0] if query_has_known_scope else None,
                           "fts_top":fts[0] if fts else None,"token_top":overlap,"query_embed_ms":e5_ms})
        with sessions.connect("reader") as reader:
            assert search_docs(reader)["status"]=="ok"
            reader.commit()
            control.execute("DELETE FROM r041.access WHERE actor='test041_reader'")
            control.commit()
            assert rejected(reader,"SELECT a041.deliver(%s,'catalog','active','search','места')",(ORG,))["sqlstate"]=="42501"
        hits={field:sum(r["expected"]==r[field] for r in sample if r["expected"] is not None)
              for field in ("scored_e5","fts_top","token_top")}
    return {"tool":"Stage 09 SemanticSearch pinned E5","passages":len(documents),"queries":len(questions),
            "known_reference_queries":sum(x is not None for x in gold),"matched_top1":hits,
            "unknown_reference_queries":gold.count(None),"unknown_abstention_policy":"explicit caller-supplied scope in fixture",
            "model_load_seconds":load_time,"prepare_passages_seconds":prep,
            "prepared_vectors_bytes":vectors.numel()*vectors.element_size(),
            "revoked_reader_excluded_before_model":True,"samples":sample}


if __name__=="__main__":
    result=run(Path(os.environ["ANDROMEDA_E5_LOCAL"]))
    (STAGE/"raw-results/search041.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print({k:v for k,v in result.items() if k!="samples"})
