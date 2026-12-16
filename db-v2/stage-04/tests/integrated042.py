"""Deploy and reproduce the real typed release, independent official controls and rollback."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Barrier
import time

STAGE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(STAGE/"validation"),str(STAGE/"adapters")]
from academic042 import FAMILIES,SOURCES,SOURCE_REVISION,acquire,digest,revisions
from cluster import isolated
from lab import rejected,success
from runtime041 import deploy_runtime,Sessions

ORG="bmstu"
CHANNEL="academic"
DEPS={"program":[], "tuition":["program"],"plan":["program"],"rule":["program"],"pool":[]}


def put(conn,eid,uri,payload):
    actual=digest(payload)
    assert success(conn,"SELECT a041.ingest_evidence(%s,%s,%s,%s,%s,%s)",(ORG,eid,eid,uri,payload,actual))[0]==actual


def policy(admin):
    admin.execute("INSERT INTO r041.policy VALUES (%s,%s,'042',%s)",(ORG,CHANNEL,list(FAMILIES)))
    with admin.cursor() as cur:
        cur.executemany("INSERT INTO r041.policy_requirement VALUES (%s,%s,'042',%s,'typed-042',%s)",
                        [(ORG,CHANNEL,kind,DEPS[kind]) for kind in FAMILIES])
    admin.execute("SELECT r041.seal_policy(%s,%s,'042')",(ORG,CHANNEL))
    admin.execute("INSERT INTO r041.policy_head VALUES (%s,%s,'042')",(ORG,CHANNEL))
    admin.commit()


def extract(conn,kind,rev,doc,line,official,provenance):
    return success(conn,"SELECT a041.extract_typed(%s,%s,%s,%s,%s,%s,%s)",
                   (ORG,rev,kind,doc,line,official,provenance))[0]


def prepare(sessions,revision,version):
    inspected={}
    with sessions.connect("reviewer") as conn:
        for kind in FAMILIES:
            rev=f"{kind}-{revision}"
            item=success(conn,"SELECT a041.inspect_typed(%s,%s)",(ORG,rev))[0]
            inspected[kind]=item
            assert success(conn,"SELECT a041.review_typed(%s,%s,%s,'source checked in experiment')",
                           (ORG,rev,item["digest"]))[0]==item["digest"]
    with sessions.connect("editor") as conn:
        components=[]
        for kind,item in inspected.items():
            checksum=item["digest"]
            rev=item["id"]
            wrong=rejected(conn,"SELECT a041.accept_typed(%s,%s,%s)",(ORG,rev,"0"*64))
            assert wrong["sqlstate"]=="23514"
            assert success(conn,"SELECT a041.accept_typed(%s,%s,%s)",(ORG,rev,checksum))[0]==checksum
            assert success(conn,"SELECT a041.accept_typed(%s,%s,%s)",(ORG,rev,checksum))[0]==checksum
            component=success(conn,"SELECT a041.stage_typed(%s,%s,%s)",
                              (ORG,rev,[f"typed/{x}-{revision}" for x in DEPS[kind]]))[0]
            components.append(component)
        assert rejected(conn,"SELECT a041.prepare_release(%s,%s,'incomplete',%s)",
                        (ORG,CHANNEL,components[:-1]))["sqlstate"]=="23514"
        manifest=success(conn,"SELECT a041.prepare_release(%s,%s,%s,%s)",(ORG,CHANNEL,version,components))[0]
    with sessions.connect("reviewer") as conn:
        conn.execute("SELECT a041.review_release(%s,%s,%s,%s)",(ORG,CHANNEL,version,manifest))
    return manifest


def activate(sessions,version,command):
    with sessions.connect("publisher") as conn:
        assert success(conn,"SELECT a041.activate(%s,%s,%s,%s)",(ORG,CHANNEL,version,command))[0]==version


def project(sessions,command):
    with sessions.connect("projector") as conn:
        applied=success(conn,"SELECT a041.apply_projection(%s,%s,%s)",(ORG,CHANNEL,command))[0]
        assert applied=="applied"
        assert success(conn,"SELECT a041.apply_projection(%s,%s,%s)",(ORG,CHANNEL,command))[0]==applied


def read(sessions,version):
    with sessions.connect("reader") as conn:
        return success(conn,"SELECT a041.read_typed(%s,%s)",(ORG,version))[0]


def setup(cluster,admin):
    deploy_runtime(admin)
    sessions=Sessions(cluster,admin,[ORG,"other-tenant"])
    policy(admin)
    root=Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()==SOURCE_REVISION
    path=root/"backend/data/bmstu-2026/data"
    source,rows,officials,oracle=acquire(path,Path(os.environ["ANDROMEDA_OFFICIAL_042"]))
    changed=revisions(rows)
    with sessions.connect("importer") as conn:
        for kind,payload in officials.items():
            put(conn,f"official-{kind}",SOURCES[kind][1],payload)
        for kind,body in source.items():
            public_uri=f"https://github.com/artemnoor/andromeda/blob/{SOURCE_REVISION}/backend/data/bmstu-2026/data/{FAMILIES[kind]}.jsonl"
            put(conn,f"bundle-{kind}",public_uri,body)
            put(conn,f"control-{kind}","https://example.test/experimental-change",changed[kind])
            line,record=rows[kind]
            assert extract(conn,kind,f"{kind}-real",f"bundle-{kind}",line,f"official-{kind}" if kind in officials else None,"bundle")==record["external_key"]
            assert extract(conn,kind,f"{kind}-control",f"control-{kind}",1,None,"experimental")==record["external_key"]
        assert rejected(conn,"UPDATE r042.tuition SET amount=1")["sqlstate"]=="42501"
    admin.execute("INSERT INTO r041.proof_anchor(organization,edition,checksum) VALUES (%s,'official-pool',%s)",
                  (ORG,digest(officials["pool"])))
    location="page {page} / table {table} / row {row}".format(**oracle["pool_document_locator"])
    admin.execute("""INSERT INTO r042.pool_row_anchor
        SELECT organization,'official-pool',official_digest,subject,digest,%s,%s
        FROM r042.canonical WHERE (organization,id)=(%s,'pool-real')""",
        (oracle["pool_places"],location,ORG))
    admin.commit()
    with sessions.connect("reviewer") as conn:
        assert rejected(conn,"SELECT a041.attest_pool(%s,'pool-real',%s,'page 3 / table 1 / row 7')",
                        (ORG,oracle["pool_places"]))["sqlstate"]=="23514"
        conn.execute("SELECT a041.attest_pool(%s,'pool-real',%s,%s)",(ORG,oracle["pool_places"],location))
    real=prepare(sessions,"real","official-slice")
    other=prepare(sessions,"control","changed-fixture")
    assert real!=other
    return sessions,rows,oracle,[real,other]


def concurrent_activation(sessions, admin):
    barrier=Barrier(2)
    versions=("changed-fixture","official-slice")

    def activate_at_once(job):
        version,key=job
        barrier.wait(timeout=8)
        activate(sessions,version,key)
        return version

    with ThreadPoolExecutor(max_workers=2) as pool:
        committed=list(pool.map(activate_at_once,zip(versions,("race-a","race-b"),strict=True)))
    assert committed==list(versions)
    heads=admin.execute("SELECT version FROM r041.release_head WHERE organization=%s AND channel=%s",
                        (ORG,CHANNEL)).fetchall()
    assert len(heads)==1 and heads[0][0] in versions
    history=admin.execute("SELECT previous,version FROM r041.release_event WHERE organization=%s AND channel=%s",
                          (ORG,CHANNEL)).fetchall()
    assert len(history)==2
    first=next(version for previous,version in history if previous is None)
    assert (first,heads[0][0]) in history
    return {"concurrent_activations_committed":2,"active_heads":1,"head_matches_activation_history":True}


def main():
    start=time.perf_counter()
    with isolated() as cluster,cluster.connect() as admin:
        sessions,rows,oracle,manifests=setup(cluster,admin)
        race=concurrent_activation(sessions,admin)
        activate(sessions,"official-slice","real-first")
        assert read(sessions,"official-slice")=={"status":"not_ready"}
        project(sessions,"real-first")
        initial=read(sessions,"official-slice")
        actual={x["kind"]:x["canonical"] for x in initial["items"]}
        assert set(actual)==set(FAMILIES)
        assert actual["tuition"]["amount"]==oracle["tuition_rub_per_year"]
        assert actual["pool"]["quantity"]==oracle["pool_places"]
        with sessions.connect("reader") as reader:
            answer=success(reader,"SELECT a041.narrow_pool(%s,'official-slice',%s)",(ORG,rows["pool"][1]["external_key"]))[0]
            assert answer["value"]==oracle["pool_places"] and answer["status"]=="exact"
            assert success(reader,"SELECT a041.narrow_pool(%s,'official-slice','all-pools')",(ORG,))[0]["status"]=="indeterminate"
        activate(sessions,"changed-fixture","change")
        assert read(sessions,"official-slice")=={"status":"stale"}
        assert read(sessions,"changed-fixture")=={"status":"not_ready"}
        project(sessions,"change")
        revised=read(sessions,"changed-fixture")
        after={x["kind"]:x["canonical"] for x in revised["items"]}
        assert all(actual[k]!=after[k] for k in FAMILIES)
        with sessions.connect("reader") as reader:
            assert success(reader,"SELECT a041.narrow_pool(%s,'changed-fixture',%s)",(ORG,rows["pool"][1]["external_key"]))[0]["status"]=="indeterminate"
        with sessions.connect("reviewer") as conn:
            conn.execute("SELECT a041.revoke_release(%s,%s,'changed-fixture')",(ORG,CHANNEL))
        assert read(sessions,"changed-fixture")=={"status":"stale"}
        activate(sessions,"official-slice","restore")
        project(sessions,"restore")
        assert read(sessions,"official-slice")==initial
        assert success(admin,"SELECT count(*) FROM r041.fact_version")== (0,)
        assert success(admin,"SELECT count(*) FROM r042.receipt")== (10,)
        result={"typed_activation_race":race,"source_revision":SOURCE_REVISION,"official_scope":oracle,
                "typed_facts":list(FAMILIES),"different_payload_after_experimental_revision":len(FAMILIES),
                "typed_receipts":10,"generic_fact_version_rows":0,"manifest_digests":manifests,
                "real_release_restore_parity":True,"release_requires_projection":True,
                "typed_answers_before_and_after":True,"elapsed_seconds":time.perf_counter()-start}
    (STAGE/"raw-results/integrated042.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
