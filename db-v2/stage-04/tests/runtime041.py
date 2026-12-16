"""Exercise four original FAILs through authenticated SCRAM runtime connections."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import threading
import time

from psycopg.types.json import Jsonb

P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P/"validation"))
from cluster import isolated
from lab import SCOPE, rejected, success
from runtime041 import deploy_runtime, Sessions

ORG="university-a"
OTHER="university-b"
DAY=date(2026,6,6)
SCOPE_ARGS=("campaign",["A","B"],"[2026-01-01,2027-01-01)",ORG,"main","bachelor",
            "full-time","budget","general","exam","corpus-v1","alloc-v1")
KINDS=("pool_capacity","accessible_competition_capacity","dedicated_allocation","sum_dedicated_allocations",
       "aggregate_capacity","observed_enrollment","single_allocation")


def expect(conn, statement, params=(), state=None):
    observed=rejected(conn,statement,params)
    if state:
        assert observed["sqlstate"]==state, observed
    return observed["sqlstate"]


def evidence(conn, edition, payload):
    digest=hashlib.sha256(payload).hexdigest()
    assert success(conn,"SELECT a041.ingest_evidence(%s,%s,%s,%s,%s,%s)",
                   (ORG,edition,edition,"https://example.test/record",payload,digest))[0]==digest
    return digest


def race(sessions, role, statement, param_sets, accounts=None):
    barrier=threading.Barrier(len(param_sets))

    def apply(request):
        import psycopg
        actor,params=request
        with sessions.connect(actor) as conn:
            barrier.wait(timeout=10)
            try:
                reply=success(conn,statement,params)
                conn.commit()
                return {"value": reply[0]}
            except psycopg.Error as error:
                return {"error": error.sqlstate,"message":error.diag.message_primary}

    with ThreadPoolExecutor(max_workers=len(param_sets)) as pool:
        return list(pool.map(apply,zip(accounts or [role]*len(param_sets),param_sets,strict=True)))


def facts(admin, sessions):
    admin.execute("INSERT INTO r041.subject VALUES (%s,'program'),(%s,'program')",(ORG,OTHER))
    admin.execute("INSERT INTO r041.predicate VALUES ('capacity','number'),('label','text')")
    admin.commit()
    with sessions.connect("importer") as conn:
        evidence(conn,"facts-source",b"fixture official edition surrogate")
        write="SELECT a041.import_fact(%s,%s,%s,%s,%s,%s,%s)"
        args=(ORG,"program","capacity","v1","[2026-01-01,2027-01-01)",Jsonb(12),"facts-source")
        q=expect(conn,"INSERT INTO r041.receipt DEFAULT VALUES",state="42501")
        expect(conn,write,(ORG,"program","capacity","bad","[2026-01-01,2027-01-01)",Jsonb("12"),"facts-source"),"23514")
        conn.execute(write,args)
        conn.execute(write,args)
        expect(conn,write,(OTHER,*args[1:]),"42501")
    receipt="SELECT a041.accept_fact(%s,%s,%s,%s,%s)"
    digest=hashlib.sha256(b"12").hexdigest()
    args=(ORG,"program","capacity","v1",digest)
    with sessions.connect("editor") as conn:
        expect(conn,receipt,(*args[:-1],"0"*64),"23514")
        expect(conn,receipt,(ORG,"program","label","v1",digest),"P0002")
        expect(conn,receipt,(ORG,"missing","capacity","v1",digest),"P0002")
        expect(conn,receipt,(OTHER,*args[1:]),"42501")
        expect(conn,"UPDATE r041.receipt SET digest='changed'",state="42501")
        expect(conn,"INSERT INTO proto.accepted_fact_receipt DEFAULT VALUES",state="42501")
        assert success(conn,receipt,args)[0]==digest
        conn.rollback()
    assert success(admin,"SELECT count(*) FROM r041.receipt")[0]==0
    history=race(sessions,"editor",receipt,[args,args])
    assert history==[{"value":digest}]*2,history
    first=success(admin,"SELECT accepted_at FROM r041.receipt")[0]
    with sessions.connect("importer") as conn:
        conn.execute(write,(ORG,"program","capacity","v2","[2026-05-01,2027-01-01)",Jsonb(13),"facts-source"))
        conn.execute(write,(ORG,"program","capacity","unknown",None,Jsonb(90),"facts-source"))
    with sessions.connect("editor") as conn:
        successor=(ORG,"program","capacity","v2",hashlib.sha256(b"13").hexdigest())
        expect(conn,receipt,successor,"23514")
        assert success(conn,"SELECT a041.accept_fact(%s,%s,%s,%s,%s,'v1')",successor)[0]==successor[-1]
        assert success(conn,receipt,(ORG,"program","capacity","unknown",hashlib.sha256(b"90").hexdigest()))[0]
    with sessions.connect("reader") as conn:
        old=success(conn,"SELECT a041.fact_at(%s,'program','capacity',%s,%s)",(ORG,DAY,first))[0]
        latest=success(conn,"SELECT a041.latest_fact(%s,'program','capacity',%s)",(ORG,DAY))[0]
        expect(conn,"SELECT a041.fact_at(%s,'program','capacity',%s,NULL)",(ORG,DAY),"P0001")
        expect(conn,"SELECT a041.latest_fact(%s,'program','capacity',%s)",(OTHER,DAY),"42501")
    assert (old,latest)==(12,13)
    assert success(admin,"SELECT count(*) FROM r041.receipt WHERE version='v1'")[0]==1
    return {"direct_receipt":q,"rollback_deleted_receipt":True,"concurrent_receipts":1,
            "historical":old,"latest":latest,"unknown_period_excluded":True,"test_versions":3}


def extensions(admin,sessions):
    admin.execute("INSERT INTO r041.extension_definition VALUES (%s,'hours','ctx-1'),(%s,'hours','ctx-2')",(ORG,ORG))
    admin.commit()
    call="SELECT a041.replace_extension(%s,'program','hours',%s,%s,%s,%s,%s)"
    with sessions.connect("editor") as conn:
        success(conn,call,(ORG,"ctx-1","v1",None,"2026-01-01",10))
        missing=expect(conn,call,(ORG,"ctx-1","bad",None,"2026-02-01",99),"23P01")
        expect(conn,call,(ORG,"ctx-2","bad","v1","2026-02-01",99),"23514")
        expect(conn,"UPDATE r041.extension_value SET effective=daterange('2026-01-01',NULL)",state="42501")
        expect(conn,"UPDATE r041.extension_definition SET context_version='forged'",state="42501")
    race_result=race(sessions,"editor",call,[(ORG,"ctx-1",rev,"v1","2026-02-01",hours)
                                          for rev,hours in (("v2a",11),("v2b",12))])
    winners=[r["value"] for r in race_result if "value" in r]
    assert len(winners)==1,race_result
    winner=winners[0]
    with sessions.connect("editor") as conn:
        success(conn,call,(ORG,"ctx-1","v3",winner,"2026-03-01",10))
        success(conn,call,(ORG,"ctx-1","v3",winner,"2026-03-01",10))
        expect(conn,call,(ORG,"ctx-1","v3",winner,"2026-03-01",31),"23514")
    rows=admin.execute("""SELECT revision,lower(effective)::text,upper(effective)::text,value::int
                         FROM r041.extension_value ORDER BY lower(effective)""").fetchall()
    assert len(rows)==3 and rows[0][2]==rows[1][1] and rows[1][2]==rows[2][1] and rows[2][3]==10
    return {"without_predecessor":missing,"race":race_result,"history":rows,"status_model":"effective period"}


def seats(admin,sessions):
    scope_json=success(admin,f"SELECT to_jsonb({SCOPE})",SCOPE_ARGS)[0]
    dedicated_scope_args=(*SCOPE_ARGS[:1],["A"],*SCOPE_ARGS[2:])
    dedicated_scope_json=success(admin,f"SELECT to_jsonb({SCOPE})",dedicated_scope_args)[0]
    new_scope_args=(*SCOPE_ARGS[:-2],"corpus-v2","alloc-v2")
    new_scope_json=success(admin,f"SELECT to_jsonb({SCOPE})",new_scope_args)[0]
    rows=[dict(id=id,target=target,quantity=qty,kind=kind,beneficiaries=["A","B"] if id=="P1" else [target])
          for id,target,qty,kind in (
        ("P1","A",10,"pool"),("P2","B",20,"pool"),
        ("D1","A",3,"dedicated"),("D2","B",5,"dedicated"),("O1","A",2,"observed"),("O2","B",4,"observed"))]
    pairs=[dict(l=l,r=r,relation="disjoint") for l,r in (("P1","P2"),("D1","D2"),("O1","O2"))]
    doc=json.dumps(dict(scope=scope_json,distributions=rows,relations=pairs,coverage={"A":3,"B":4}),
                   sort_keys=True).encode()
    with sessions.connect("importer") as conn:
        digest=evidence(conn,"seat-source",doc)
        expect(conn,"SELECT a041.confirm_corpus(%s,'C',%s)",(ORG,digest),"42501")
        conn.execute(f"SELECT a041.load_corpus(%s,'C','seat-source',{SCOPE})",(ORG,*SCOPE_ARGS))
        expect(conn,f"SELECT a041.load_corpus(%s,'C2','seat-source',{SCOPE})",(ORG,*SCOPE_ARGS[:7],"paid",*SCOPE_ARGS[8:]),"P0001")
        equal_pools=[dict(row,quantity=10) if row["id"]=="P2" else row for row in rows]
        conflict=json.dumps(dict(scope=scope_json,distributions=equal_pools,coverage={"A":3,"B":4},
                relations=[*pairs,dict(l="P2",r="P1",relation="equal")])).encode()
        evidence(conn,"seat-conflict",conflict)
        expect(conn,f"SELECT a041.load_corpus(%s,'bad','seat-conflict',{SCOPE})",(ORG,*SCOPE_ARGS),"P0001")
        parent=dict(id="P3",target="A",quantity=15,kind="pool")
        overfull=json.dumps(dict(scope=scope_json,distributions=[*equal_pools,parent],coverage={"A":4,"B":4},
                relations=[*pairs,dict(l="P1",r="P3",relation="subset"),dict(l="P2",r="P3",relation="subset")])).encode()
        evidence(conn,"seat-overfull",overfull)
        expect(conn,f"SELECT a041.load_corpus(%s,'overfull','seat-overfull',{SCOPE})",(ORG,*SCOPE_ARGS),"P0001")
        # Every pair of children fits in 25, but the three together require 30.
        complex_rows=[*equal_pools,dict(id="P3",target="A",quantity=10,kind="pool",beneficiaries=["A"]),
                      dict(id="P4",target="B",quantity=25,kind="pool",beneficiaries=["B"])]
        complex_relations=[*pairs,dict(l="P1",r="P3",relation="disjoint"),dict(l="P2",r="P3",relation="disjoint"),
                           *(dict(l=child,r="P4",relation="subset") for child in ("P1","P2","P3"))]
        complex_body=json.dumps(dict(scope=new_scope_json,distributions=complex_rows,
                              coverage={"A":4,"B":5},relations=complex_relations)).encode()
        complex_digest=evidence(conn,"seat-complex",complex_body)
        conn.execute(f"SELECT a041.load_corpus(%s,'complex','seat-complex',{SCOPE})",(ORG,*new_scope_args))
        dedicated_body=json.dumps(dict(scope=dedicated_scope_json,distributions=[rows[2]],
                                       coverage={"A":1},relations=[])).encode()
        dedicated_digest=evidence(conn,"seat-dedicated",dedicated_body)
        conn.execute(f"SELECT a041.load_corpus(%s,'D','seat-dedicated',{SCOPE})",(ORG,*dedicated_scope_args))
    with sessions.connect("reviewer") as conn:
        expect(conn,"SELECT a041.confirm_corpus(%s,'C',%s)",(ORG,digest),"P0001")
    admin.execute("INSERT INTO r041.proof_anchor VALUES (%s,'seat-source',%s),(%s,'seat-complex',%s)",
                  (ORG,digest,ORG,complex_digest))
    admin.execute("INSERT INTO r041.proof_anchor VALUES (%s,'seat-dedicated',%s)",(ORG,dedicated_digest))
    admin.commit()
    with sessions.connect("reviewer") as conn:
        expect(conn,"SELECT a041.confirm_corpus(%s,'C',%s)",(ORG,"0"*64),"P0001")
        conn.execute("SELECT a041.confirm_corpus(%s,'C',%s)",(ORG,digest))
        conn.execute("SELECT a041.confirm_corpus(%s,'D',%s)",(ORG,dedicated_digest))
    call=f"SELECT a041.calculate_seats(%s,'C',{SCOPE},%s,%s,%s,%s)"
    observations={}
    cases=[(["P1"],10),(["A","B"],30),(["A","B"],None),(["A","B"],8),(["A","B"],None),(["A","B"],6),(["D1"],3)]
    with sessions.connect("reader") as conn:
        for kind,(targets,oracle) in zip(KINDS,cases,strict=True):
            result=success(conn,call,(ORG,*SCOPE_ARGS,kind,targets,DAY,"seat-aggregation-v3"))[0]
            assert result["value"]==oracle,(kind,result)
            observations[kind]=result
        expect(conn,call,(ORG,*SCOPE_ARGS,"pool_capacity",["P1"],DAY,"seat-aggregation-v2"),"P0001")
        expect(conn,"UPDATE r041.distribution SET quantity=700",state="42501")
        multi_pool=success(conn,call,(ORG,*SCOPE_ARGS,"pool_capacity",["P1","P2"],DAY,"seat-aggregation-v3"))[0]
        assert multi_pool["value"]==30
        single_dedicated=success(conn,call.replace("'C'","'D'"),
            (ORG,*dedicated_scope_args,"dedicated_allocation",["A"],DAY,"seat-aggregation-v3"))[0]
        assert single_dedicated["value"]==3
        conn.execute("SET LOCAL DateStyle TO 'SQL, DMY'")
        conn.execute("SET LOCAL TimeZone TO 'Pacific/Honolulu'")
        assert success(conn,call,(ORG,*SCOPE_ARGS,"pool_capacity",["P1","P2"],DAY,"seat-aggregation-v3"))[0]==multi_pool
    with sessions.connect("reviewer") as conn:
        conn.execute("SELECT a041.confirm_corpus(%s,'complex',%s)",(ORG,complex_digest))
        expect(conn,"SELECT a041.confirm_corpus(%s,'C',%s)",(ORG,digest),"P0001")
    with sessions.connect("reader") as conn:
        triple=success(conn,call.replace("'C'","'complex'"),
            (ORG,*new_scope_args,"accessible_competition_capacity",["A","B"],DAY,"seat-aggregation-v3"))[0]
        assert triple=={"status":"indeterminate","value":None,"reason":"subset_consistency_unproven"}
        old_after_activation=success(conn,call,(ORG,*SCOPE_ARGS,"pool_capacity",["P1"],DAY,"seat-aggregation-v3"))[0]
        assert old_after_activation["value"] is None
    with sessions.connect("reviewer") as conn:
        conn.execute("SELECT a041.revoke_corpus(%s,'C')",(ORG,))
    with sessions.connect("reader") as conn:
        after=success(conn,call,(ORG,*SCOPE_ARGS,"pool_capacity",["P1"],DAY,"seat-aggregation-v3"))[0]
        assert after["status"]=="indeterminate"
    return {"cases":observations,"after_revocation":after,"source_digest":digest,
            "reverse_equal_disjoint_rejected":True,"overfull_disjoint_children_rejected":True,
            "unanchored_checksum_rejected":True,"three_child_fixture":triple,
            "old_corpus_no_exact_after_new_activation":True,"multi_pool_exact":multi_pool["value"],
            "single_dedicated_exact":single_dedicated["value"],"session_settings_do_not_change_digest":True}


def publication(admin,sessions):
    kinds=("organization","reference-data","program","offering","admission-policy","curriculum")
    admin.execute("INSERT INTO r041.policy VALUES (%s,'catalog','policy-1',%s)",(ORG,list(kinds)))
    expect(admin,"INSERT INTO r041.policy_head VALUES (%s,'catalog','policy-1')",(ORG,),"23514")
    with admin.cursor() as cur:
        cur.executemany("INSERT INTO r041.policy_requirement VALUES (%s,'catalog','policy-1',%s,'v1',%s)",
            [(ORG,k,list(kinds[:i])) for i,k in enumerate(kinds)])
        cur.executemany("INSERT INTO r041.publication_component VALUES (%s,%s,%s,'v1','facts-source',%s)",
            [(ORG,k,k,list(kinds[:i])) for i,k in enumerate(kinds)])
    admin.execute("SELECT r041.seal_policy(%s,'catalog','policy-1')",(ORG,))
    admin.execute("INSERT INTO r041.policy_head VALUES (%s,'catalog','policy-1')",(ORG,))
    expect(admin,"INSERT INTO r041.policy_requirement VALUES (%s,'catalog','policy-1','late','v1','{}')",(ORG,),"55000")
    admin.execute("""INSERT INTO r041.publication_component
                  VALUES (%s,'reference-outdated','reference-data','old','facts-source',ARRAY['organization'])""",(ORG,))
    admin.commit()
    prepare="SELECT a041.prepare_release(%s,'catalog',%s,%s)"
    with sessions.connect("editor") as conn:
        expect(conn,prepare,(ORG,"small",["organization"]),"23514")
        expect(conn,prepare,(ORG,"bad-policy",["organization","reference-outdated",*kinds[2:]]),"23514")
        expect(conn,prepare,(ORG,"mixed-versions",[*kinds,"reference-outdated"]),"23514")
        expect(conn,"SELECT a041.prepare_release(%s,'missing','v1',ARRAY['organization'])",(ORG,),"P0001")
        d1=success(conn,prepare,(ORG,"v1",list(kinds)))[0]
        d2=success(conn,prepare,(ORG,"v2",list(reversed(kinds))))[0]
        assert d1==d2
    review="SELECT a041.review_release(%s,'catalog',%s,%s)"
    assert race(sessions,"reviewer",review,[(ORG,"v1",d1)]*2)==[{"value":""}]*2
    with sessions.connect("publisher") as conn:
        expect(conn,"UPDATE r041.release_head SET version='v2'",state="42501")
        expect(conn,"SELECT a041.activate(%s,'catalog','v2','x')",(ORG,),"P0001")
        assert success(conn,"SELECT a041.activate(%s,'catalog','v1','activate-1')",(ORG,))[0]=="v1"
    with sessions.connect("reader") as conn:
        assert success(conn,"SELECT a041.deliver(%s,'catalog','v1','cache')",(ORG,))[0]["status"]=="not_ready"
    apply="SELECT a041.apply_projection(%s,'catalog',%s)"
    with sessions.connect("projector") as conn:
        assert success(conn,apply,(ORG,"activate-1"))[0]=="applied"
        conn.rollback()
    assert success(admin,"SELECT count(*) FROM r041.projected_event")[0]==0
    with sessions.connect("projector") as conn:
        assert success(conn,apply,(ORG,"activate-1"))[0]=="applied"
    with sessions.connect("reviewer") as conn:
        success(conn,review,(ORG,"v2",d2))
    with sessions.connect("publisher") as conn:
        for version,key in (("v2","activate-2"),("v1","rollback"),("v1","rollback")):
            assert success(conn,"SELECT a041.activate(%s,'catalog',%s,%s)",(ORG,version,key))[0]==version
    with sessions.connect("reader") as conn:
        before=success(conn,"SELECT a041.emit_release(%s,'catalog')",(ORG,))[0]
        assert before=="v1"
        assert success(conn,"SELECT a041.deliver(%s,'catalog','v2','cache')",(ORG,))[0]["status"]=="stale"
        assert success(conn,"SELECT a041.deliver(%s,'catalog','v1','search','curric')",(ORG,))[0]["items"]==["curriculum"]
        assert len(success(conn,"SELECT a041.deliver(%s,'catalog','v1','export','',0,2)",(ORG,))[0]["items"])==2
        expect(conn,"SELECT a041.deliver(%s,'catalog','v1','cache')",(OTHER,),"42501")
        expect(conn,"SET ROLE s041_owner",state="42501")
    with sessions.connect("projector") as conn:
        assert success(conn,apply,(ORG,"activate-2"))[0]=="stale"
        assert success(conn,apply,(ORG,"rollback"))[0]=="applied"
        assert success(conn,apply,(ORG,"rollback"))[0]=="applied"
    with sessions.connect("reviewer") as conn:
        conn.execute("SELECT a041.revoke_release(%s,'catalog','v1')",(ORG,))
    with sessions.connect("reader") as conn:
        assert success(conn,"SELECT a041.emit_release(%s,'catalog')",(ORG,))[0] is None
        assert success(conn,"SELECT a041.deliver(%s,'catalog','v1','export','',2,2)",(ORG,))[0]["status"]=="stale"
        conn.rollback()
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        assert expect(conn,"SELECT a041.emit_release(%s,'catalog')",(ORG,),"25001")
    assert success(admin,"SELECT count(*) FROM r041.release_event")[0]==3
    assert success(admin,"SELECT count(*) FROM r041.projected_event")[0]==3
    return {"required_kinds":list(kinds),"deduplicated_activation_events":3,"rollback":before,
            "revoked_read":None,"projection_event_counts":{"applied":2,"stale":1},
            "projector_rollback_zero_effect":True,"fresh_search_and_export":True,"old_export_chunk_denied":True,
            "unsealed_policy_refused":True,"sealed_policy_late_insert_refused":True}


def revoke_during_read(admin, sessions):
    with sessions.connect("reader") as reader, ThreadPoolExecutor(max_workers=1) as pool:
        admin.execute("""UPDATE r041.access SET validity=tstzrange(clock_timestamp()-interval '2 hours',
                       clock_timestamp()-interval '1 hour') WHERE actor='test041_reader'""")
        admin.commit()
        expect(reader,"SELECT a041.latest_fact(%s,'program','capacity',%s)",(ORG,DAY),"42501")
        admin.execute("UPDATE r041.access SET validity=tstzrange(NULL,NULL) WHERE actor='test041_reader'")
        admin.commit()
        pid=success(reader,"SELECT pg_backend_pid()")[0]
        assert success(reader,"SELECT a041.latest_fact(%s,'program','capacity',%s)",(ORG,DAY))[0]==13
        reader.commit()
        admin.execute("DELETE FROM r041.access WHERE actor='test041_reader' AND organization=%s",(ORG,))
        task=pool.submit(expect,reader,"SELECT a041.latest_fact(%s,'program','capacity',%s)",(ORG,DAY),"42501")
        deadline=time.monotonic()+3
        waiting=False
        while time.monotonic()<deadline:
            if success(admin,"SELECT cardinality(pg_blocking_pids(%s))",(pid,))[0]>0:
                waiting=True
                break
            time.sleep(.025)
        admin.commit()
        assert waiting and task.result(timeout=5)=="42501"
    return {"read_waited_for_concurrent_revoke":True,"post_commit":"42501","expired_grant":"42501"}


def editorial(admin,sessions):
    digest=hashlib.sha256(b'"fixture"').hexdigest()
    with sessions.connect("importer") as conn:
        conn.execute("""SELECT a041.import_fact(%s,'program','label','proposal-v1',
                      '[2026-01-01,2027-01-01)',%s,'facts-source')""",(ORG,Jsonb("fixture")))
    with sessions.connect("editor") as conn:
        expect(conn,"SELECT a041.apply_proposal(%s,'q')",(ORG,),"P0002")
        for _ in range(2):
            assert success(conn,"SELECT a041.propose_fact(%s,'q','program','label','proposal-v1',%s)",(ORG,digest))[0]==digest
        expect(conn,"SELECT a041.decide_proposal(%s,'q','approve')",(ORG,),"42501")
    with sessions.connect("reviewer") as conn:
        assert success(conn,"SELECT a041.decide_proposal(%s,'q','approve')",(ORG,))[0]=="approve"
        expect(conn,"SELECT a041.decide_proposal(%s,'q','reject')",(ORG,),"23514")
    with sessions.connect("editor") as conn:
        for _ in range(2):
            assert success(conn,"SELECT a041.apply_proposal(%s,'q')",(ORG,))[0]==digest
    with sessions.connect("reader") as conn:
        assert success(conn,"SELECT a041.latest_fact(%s,'program','label',%s)",(ORG,DAY))[0]=="fixture"
    assert success(admin,"SELECT count(*) FROM r041.proposal_application")[0]==1
    return {"sole_application":True,"reviewer_separate":True,"conflicting_approval_rejected":True,
            "receipt_read_matches":True}


def simulate_editors(admin,sessions):
    accounts=[f"editor_{n}" for n in range(5)]
    for account in accounts:
        sessions.grant_actor(admin,account,"editor","edit",ORG)
    admin.execute("INSERT INTO r041.extension_definition VALUES (%s,'hours','editor-race')",(ORG,))
    admin.commit()
    call="SELECT a041.replace_extension(%s,'program','hours','editor-race',%s,%s,%s,%s)"
    with sessions.connect("editor") as conn:
        success(conn,call,(ORG,"baseline",None,"2026-01-01",10))
    result=race(sessions,None,call,
                [(ORG,f"candidate-{i}","baseline","2026-04-01",20+i) for i in range(len(accounts))],accounts)
    assert sum("value" in item for item in result)==1 and sum(item.get("error")=="23514" for item in result)==4
    revision,actor=success(admin,"""SELECT revision,actor FROM r041.extension_value
                                  WHERE context_version='editor-race' AND upper_inf(effective)""")
    assert actor==f"test041_editor_{revision[-1]}"
    return {"independent_authenticated_editors":len(accounts),"committed":1,"stale":4,"real_participants":0}


def main():
    with isolated() as cluster, cluster.connect() as admin:
        deploy_runtime(admin)
        sessions=Sessions(cluster,admin,[ORG,OTHER])
        result={"EX-20":facts(admin,sessions),"EX-26":extensions(admin,sessions),
                "EX-21":seats(admin,sessions),"EX-22":publication(admin,sessions)}
        result["editorial"]=editorial(admin,sessions)
        result["S19"]=simulate_editors(admin,sessions)
        result["D04-10"]=revoke_during_read(admin,sessions)
    (P/"raw-results/runtime041.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
