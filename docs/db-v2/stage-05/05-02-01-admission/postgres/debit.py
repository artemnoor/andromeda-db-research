"""Exclusive basis choices, scoped aliases and field patches in the disposable ADM lab."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import time

import numpy as np
import psycopg
from psycopg.types.json import Jsonb
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix, csr_matrix

import constraints as prior
import shared
import run

ROOT=Path(__file__).resolve().parent
ENGINE="scipy-"+scipy.__version__+"-milp-v1"
REPORT={"benchmarks":[], "races":[], "checks":{}, "cases":{}}
scalar=run.scalar


def copy(db,table,rows):
    with db.cursor().copy("COPY "+table+" FROM STDIN") as stream:
        for row in rows:
            stream.write_row(row)


def fixture(db,c,people,offers,bases,tracks,funds,groups=()):
    db.execute("insert into batch(c) values(%s)",(c,))
    copy(db,"applicant",((c,p,True,v,0,0) for p,v in people.items()))
    copy(db,"fund",((c,f,n) for f,n in funds.items()))
    copy(db,"course",((c,t,f,n) for t,(f,n) in tracks.items()))
    copy(db,"basis",((c,b,n) for b,n in bases.items()))
    copy(db,"offer",((c,*o) for o in offers))
    for q,(low,high,members) in enumerate(groups,1):
        db.execute("insert into bound values(%s,%s,%s,%s)",(c,q,low,high))
        copy(db,"member",((c,q,p,t,b) for p,t,b in sorted(members)))


def snapshot(db,k):
    with db.transaction():
        db.execute("set transaction isolation level repeatable read, read only")
        rev=scalar(db,"select rev from batch where c=%s",(k,))
        def rows(query):
            return db.execute(query,(k,)).fetchall()
        limits={}
        for name,query in [("t","select t,cap from course"),("f","select f,cap from fund"),
                           ("b","select b,cap from basis")]:
            for key,cap in rows(query+" where c=%s"):
                limits[name,key]=(0,cap)
        tags=defaultdict(list)
        for q,lo,hi in rows("select q,lo,hi from bound where c=%s order by q"):
            limits["q",q]=(lo,hi)
        for q,p,t,b in rows("select q,p,t,b from member where c=%s"):
            tags[p,t,b].append(("q",q))
        data=rows("select p,t,b,f,score,first_choice,cost from eligible where c=%s order by p,t,b")
    return rev,data,limits,tags


def solve(snap,seconds=25):
    # A variable is a complete (person, course, basis) debit. The first three
    # goals preserve count_score_first_v1. The last is an explicit basis policy.
    rev,data,caps,tags=snap
    limits=dict(caps)
    edges=[]
    for j,(p,t,b,f,*_) in enumerate(data):
        limits["p",p]=(0,1)
        for label in [("p",p),("t",t),("f",f),("b",b),*tags.get((p,t,b),[])]:
            edges.append((label,j))
    n=len(data)
    if n==0:
        return ("infeasible",[],[]) if any(lo for lo,_ in limits.values()) else ("unique",[],[0]*4)
    indices={key:i for i,key in enumerate(limits)}
    matrix=coo_matrix((np.ones(len(edges)),([indices[key] for key,_ in edges],
                                             [j for _,j in edges])),shape=(len(limits),n)).tocsc()
    low,high=map(np.array,zip(*limits.values()))
    constraints=[LinearConstraint(matrix,low,high)]
    goals=[np.ones(n,dtype=int),*(np.array([row[i] for row in data]) for i in (4,5,6))]
    deadline=time.monotonic()+seconds

    def optimize(obj):
        remaining=deadline-time.monotonic()
        if remaining<=0:
            return "limit",None
        res=milp(obj,integrality=1,bounds=Bounds(0,1),constraints=constraints,
                 options={"mip_rel_gap":0.0,"time_limit":remaining})
        if res.status==2:
            return "infeasible",None
        if res.status!=0 or res.x is None:
            return "limit",None
        x=np.rint(res.x).astype(int)
        assert np.max(np.abs(res.x-x))<1e-6 and np.all((x>=0)&(x<=1))
        assert np.all(matrix@x>=low) and np.all(matrix@x<=high)
        return "optimal",x

    values=[]
    for i,goal in enumerate(goals):
        if i and np.all(goal==goal[0]):
            values.append(int(goal[0])*values[0])
            continue
        result,x=optimize(goal if i==3 else -goal)
        if result!="optimal":
            return ("limit" if values else result),[],[]
        assert [int(g@x) for g in goals[:i]]==values
        values.append(int(goal@x))
        constraints.append(LinearConstraint(csr_matrix(goal[None,:]),values[-1],values[-1]))
    winner=[data[i][:3] for i in np.flatnonzero(x)]
    if not winner:
        return "unique",[],values
    # With cardinality fixed, any different solution must drop a selected triple.
    constraints.append(LinearConstraint(csr_matrix(x[None,:]),-np.inf,values[0]-1))
    result,other=optimize(np.zeros(n))
    if result=="limit":
        return "limit",[],values
    if result=="optimal":
        assert not np.array_equal(other,x) and [int(g@other) for g in goals]==values
        return "ambiguous",[],values
    return "unique",winner,values


def publish(db,k,rev,solution):
    status,plan,goal=solution
    if status!="unique":
        return status
    body=Jsonb([dict(p=int(p),t=int(t),b=int(b)) for p,t,b in plan])
    return scalar(db,"select allocation.publish(%s,%s,%s,%s::bigint[],%s)",
                  (k,rev,body,goal,ENGINE))


def reference(snap):
    # Tiny test fixtures only. No optimizer or SQL used for this enumeration.
    _,data,limits,tags=snap
    by_person=defaultdict(list)
    for row in data:
        by_person[row[0]].append(row)
    best=None
    winners=[]
    for selection in product(*([None]+v for v in by_person.values())):
        used=Counter()
        plan=[]
        points=first=cost=0
        for row in selection:
            if row:
                p,t,b,f,s,a,d=row
                plan.append((p,t,b))
                points+=s
                first+=a
                cost+=d
                used.update([("t",t),("f",f),("b",b),*tags.get((p,t,b),[])])
        if not all(lo<=used[key]<=hi for key,(lo,hi) in limits.items()):
            continue
        key=(len(plan),points,first,-cost)
        if best is None or key>best:
            best=key
            winners=[plan]
        elif key==best:
            winners.append(plan)
    if not winners:
        return "infeasible",[],[]
    goal=[*best[:3],-best[3]]
    return ("unique",winners[0],goal) if len(winners)==1 else ("ambiguous",[],goal)


def old_cases(db):
    db.execute("set search_path=adm,pg_catalog")
    prior.quota_tests(db)
    db.execute("set search_path=allocation,pg_catalog")
    for k in sorted(prior.report["quota_cases"]):
        db.execute("insert into batch(c) values(%s)",(k,))
        for stmt in [
           "insert into applicant select c,p,consent,prefs,0,0 from adm.latest where c=%s",
           "insert into fund select %s,pool,seats from adm.capacity",
           "insert into course select %s,id,pool,ceiling from adm.track",
           "insert into basis values(%s,1,100)",
           "insert into offer select c,p,id,1,merit[1],0 from adm.scored where c=%s and status='eligible'",
           "insert into bound select * from adm.quota5 where c=%s",
           "insert into member select c,q,p,t,1 from adm.counts5 where c=%s"]:
            db.execute(stmt,(k,))
        snap=snapshot(db,k)
        sol=solve(snap)
        prev=prior.expected[k]
        assert sol[0]==prev["status"] and sol==reference(snap),(k,sol,prev)
        if sol[0]=="unique":
            assert {str(p):t for p,t,_ in sol[1]}==prev["plan"]
        record(db,k,snap,sol)
    REPORT["legacy_cases"]=len(prior.report["quota_cases"])


def record(db,k,snap,sol):
    assert publish(db,k,snap[0],sol)==("published" if sol[0]=="unique" else sol[0])
    REPORT["cases"][k]=sol


def small(db):
    base={1:[1],2:[1]}
    both=[(1,1,1,100,0),(1,1,2,100,0),(2,1,1,90,0)]
    for k,offers in [
        (200,both),(201,both[:2]),(202,[both[0],(1,1,2,100,1)]),
        (203,both+[(2,1,2,90,0)]),(204,[])]:
        fixture(db,k,base,offers,{1:1,2:1},{1:(1,2)},{1:2})
    rng=random.Random(5216)
    for k in range(210,250):
        prefs={p:rng.sample([1,2],2) for p in range(1,5)}
        offers=[(p,t,b,100+p+t,rng.randrange(2)) for p in prefs for t in (1,2)
                for b in (1,2) if rng.random()<.8]
        universe=[o[:3] for o in offers]
        x,y,z=rng.sample(universe,3)
        fixture(db,k,prefs,offers,{1:2,2:2},{1:(1,2),2:(1,2)},{1:3},
                [(rng.randrange(2),1,{x,y}),(rng.randrange(2),2,{y,z})])
    for k in [*range(200,205),*range(210,250)]:
        snap=snapshot(db,k)
        sol=solve(snap)
        assert sol==reference(snap),(k,sol,reference(snap))
        record(db,k,snap,sol)
    cases=REPORT["cases"]
    assert cases[200][1]==[(1,1,2),(2,1,1)]
    assert cases[201][0]==cases[203][0]=="ambiguous"
    assert cases[202][1]==[(1,1,1)] and cases[204][1]==[]
    assert solve(snapshot(db,201),seconds=0)[0]=="limit"


def bench(db,k,n):
    # Equal-sized high/low score cohorts. First-choice capacity fits only the
    # high cohort. Every person can use two bases there and one on fallback.
    start=time.perf_counter()
    with db.transaction():
        fixture(db,k,{p:[1,2] for p in range(1,n+1)},
                ((p,t,b,300 if p<=n//2 else 200,cost) for p in range(1,n+1)
                 for t,b,cost in ((1,1,0),(1,2,1),(2,2,0))),
                {1:n//2,2:n//2},{1:(1,n//2),2:(1,n//2)},{1:n//2})
    loaded=time.perf_counter()
    snap=snapshot(db,k)
    read=time.perf_counter()
    sol=solve(snap)
    resolved=time.perf_counter()
    assert sol[0]=="unique" and sol[1]==[(p,1,1) for p in range(1,n//2+1)],(k,sol[0],sol[2])
    assert publish(db,k,snap[0],sol)=="published"
    written=time.perf_counter()
    REPORT["benchmarks"].append(dict(cycle=k,people=n,variables=len(snap[1]),goal=sol[2],
        elapsed_ms=dict(zip(("load","read","solve","publish"),
                       [round(1000*(b-a),2) for a,b in zip([start,loaded,read,resolved],
                                                           [loaded,read,resolved,written])]))))


def crossed(db):
    # 300 independent triangles under common physical and basis limits.
    # Picking the middle person blocks both neighbors regardless of debit basis.
    groups=[]
    for i in range(300):
        for j in (1,2):
            groups.append((0,1,{(3*i+d,1,b) for d in (j,j+1) for b in (1,2)}))
    start=time.perf_counter()
    with db.transaction():
        fixture(db,303,{p:[1] for p in range(1,901)},
            ((p,1,b,300 if p%3==2 else 200,int(b!=(1 if p%3==1 else 2)))
             for p in range(1,901) for b in (1,2)),
            {1:300,2:300},{1:(1,900)},{1:900},groups)
    loaded=time.perf_counter()
    snap=snapshot(db,303)
    read=time.perf_counter()
    sol=solve(snap)
    resolved=time.perf_counter()
    assert sol[0]=="unique" and sol[1]==[(p,1,1 if p%3==1 else 2)
                                        for p in range(1,901) if p%3!=2]
    assert publish(db,303,0,sol)=="published"
    written=time.perf_counter()
    REPORT["benchmarks"].append(dict(cycle=303,people=900,variables=1800,overlaps=600,goal=sol[2],
        elapsed_ms=dict(zip(("load","read","solve","publish"),
                       [round(1000*(b-a),2) for a,b in zip([start,loaded,read,resolved],
                                                           [loaded,read,resolved,written])]))))


def alias(db,k,ch,kind,key,target,lo=0,hi=24):
    db.execute("""insert into binding values(%s,%s,%s,%s,
        tstzrange('2026-08-01 00:00Z'::timestamptz+%s*interval '1 hour',
                  '2026-08-01 00:00Z'::timestamptz+%s*interval '1 hour','[)'),%s,'fixture')""",
               (k,ch,kind,key,lo,hi,target))


def packet(k,ch,seq,app,event,body,tm="10:00"):
    return k,ch,seq,app,event,"2026-08-01 "+tm+"Z",Jsonb(body)


def send(db,args,status):
    actual=scalar(db,"select allocation.patch(%s,%s,%s,%s,%s,%s,%s)",args)
    assert actual==status,(actual,status,args)
    return actual


def fail(fn,code):
    try:
        fn()
    except psycopg.Error as error:
        assert error.sqlstate==code,(error,code)
    else:
        raise AssertionError(code)


def race(db,a,b,name,first,second,expected,abort=False):
    with ThreadPoolExecutor(1) as pool:
        a.execute("begin")
        try:
            first()
            task=pool.submit(second)
            deadline=time.monotonic()+6
            while not scalar(db,"select %s=any(pg_blocking_pids(%s))",
                             (a.info.backend_pid,b.info.backend_pid)):
                assert not task.done() and time.monotonic()<deadline,name
                time.sleep(.01)
        finally:
            a.execute("rollback" if abort else "commit")
        assert task.result()==expected
    REPORT["races"].append([name,expected,abort])


def patch_tests(db,a,b):
    with db.transaction():
        for k in range(400,419):
            fixture(db,k,{1:[1,2],2:[1,2]},[(p,t,1,200-p,0) for p in (1,2) for t in (1,2)],
                    {1:2},{1:(1,2),2:(1,2)},{1:2})
            for ch,app in [("portal","001"),("office","A")]:
                alias(db,k,ch,"application",app,1)
                for eid,key in enumerate(["001","change","next","last"],1):
                    alias(db,k,ch,"event",key,eid if ch=="portal" or eid==1 else eid+10)
    def state(k):
        return db.execute("select p,consent,prefs,vc,vp from applicant where c=%s order by p",(k,)).fetchall()
    def ready(k):
        return scalar(db,"select readiness(%s)",(k,))
    def post(k,result):
        snap=snapshot(b,k)
        sol=solve(snap)
        assert sol==reference(snap)
        assert publish(b,k,snap[0],sol)==result
    a.execute("set role intake6")
    b.execute("set role intake6")
    revoke={"consent":False,"vc":0}
    reorder={"prefs":[2,1],"vp":0}
    for k in [400,401]:
        x=packet(k,"portal",1,"001","001",revoke)
        y=packet(k,"office",1,"A","change",reorder)
        if k==401:
            x,y=y,x
        race(db,a,b,"disjoint_"+str(k),lambda:send(a,x,"applied"),
             lambda:send(b,y,"applied"),"applied")
        assert state(k)[0]==(1,False,[2,1],1,1)
    assert state(400)==state(401)
    send(a,packet(402,"portal",1,"001","001",revoke),"applied")
    collision=packet(402,"office",1,"A","change",dict(reorder,consent=True,vc=0))
    send(a,collision,"field_conflict")
    assert state(402)[0]==(1,False,[1,2],1,0) and ready(402)=="pending"
    future=packet(403,"office",2,"A","change",{"vc":1,"consent":True})
    send(a,future,"waiting_parent")
    send(a,packet(403,"portal",1,"001","001",revoke),"applied")
    send(a,future,"applied")
    assert state(403)[0]==(1,True,[1,2],2,0)
    original=packet(404,"portal",1,"001","001",reorder)
    send(a,original,"applied")
    send(a,original,"duplicate")
    send(b,packet(404,"office",91,"A","001",reorder),"mirror")
    assert state(404)[0][-1]==1 and scalar(db,"select count(*) from ack where c=404")==2
    send(b,packet(405,"portal",1,"001","001",revoke),"applied")
    send(a,packet(405,"office",1,"A","001",reorder),"event_conflict")
    assert ready(405)=="dispute"
    # Exact lexical IDs, source, namespace and half-open validity.
    alias(db,406,"portal","application","1",2,0,12)
    alias(db,406,"portal","application","1",1,12,24)
    fail(lambda:alias(db,406,"portal","application","1",1,11,13),"23P01")
    send(a,packet(406,"portal",1,"1","001",revoke,"11:59:59"),"applied")
    send(a,packet(406,"portal",2,"1","change",reorder,"12:00"),"applied")
    assert state(406)==[(1,True,[2,1],0,1),(2,False,[1,2],1,0)]
    alias(db,407,"office","application","001",2)
    send(a,packet(407,"office",1,"001","change",reorder),"applied")
    send(a,packet(407,"portal",1,"001","change",reorder),"applied")
    assert [r[-1] for r in state(407)]==[1,1]
    unknown=packet(408,"portal",1,"1","001",revoke)
    send(a,unknown,"unmapped")
    assert ready(408)=="pending" and state(408)[0][1]
    alias(db,408,"portal","application","1",1)
    send(a,unknown,"applied")
    assert ready(408)=="ready" and not state(408)[0][1]
    send(a,packet(409,"office",1,"A","lost",reorder),"unmapped")
    for n,body in enumerate([{"vc":0},{"prefs":[1,1],"vp":0},{"prefs":[],"vp":0},
                             {"consent":"false","vc":0},{"prefs":[3],"vp":0},
                             {"unexpected":1,"vc":0,"consent":False}],1):
        send(a,packet(410,"portal",n,"001","001",body),"invalid")
    assert state(410)[0]==(1,True,[1,2],0,0)
    send(a,packet(411,"portal",1,"001","001",{"consent":None,"vc":0}),"applied")
    assert ready(411)=="incomplete" and state(411)[0][1] is None
    race(db,a,b,"rollback_patch",lambda:send(a,packet(412,"portal",1,"001","001",reorder),"applied"),
         lambda:send(b,packet(412,"office",1,"A","change",reorder),"applied"),"applied",True)
    assert state(412)[0][-1]==1
    b.execute("reset role")
    b.execute("set role planner6")
    fail(lambda:a.execute("update allocation.applicant set consent=true"),"42501")
    fail(lambda:b.execute("delete from allocation.debit"),"42501")
    for k in (400,401,403,404,406,407,408,412):
        post(k,"published")
    for k,reason in [(402,"pending"),(405,"dispute"),(409,"pending"),(410,"pending"),(411,"incomplete")]:
        post(k,reason)
    # Solver runs outside the publish transaction. The gate must detect both
    # a new revision and a new unresolved event that has not changed revision.
    for k,reason in [(413,"stale"),(414,"pending"),(415,"published")]:
        snap=snapshot(b,k)
        sol=solve(snap)
        inbound=packet(k,"portal",1,"unresolved" if k==414 else "001","001",revoke)
        race(db,a,b,"publish_"+str(k),lambda:send(a,inbound,"unmapped" if k==414 else "applied"),
             lambda:publish(b,k,snap[0],sol),reason,k==415)
        if k==413:
            post(k,"published")
            assert scalar(db,"select count(*) from debit where c=413")==1
        if k==415:
            send(a,inbound,"review_after_close")
            assert scalar(db,"select count(*) from debit where c=415")==2
    period='[2026-08-01 00:00Z,2026-08-02 00:00Z)'
    def link(conn,k,kind,external):
        return scalar(conn,"select allocation.reconcile(%s,'office',%s,%s,%s::tstzrange)",
                      (k,kind,external,period))
    for k in (416,417):
        for external,kind,dest,ref,verified in [
                ('X','application',1,'ref1',True),('X','application',1,'ref2',True),
                ('X','application',2,'ref3',k==417),('X','event',700,'ref4',True),
                ('bad','application',99,'ref5',True),('none','application',2,'ref6',False)]:
            db.execute("insert into claim values(%s,'office',%s,%s,%s::tstzrange,%s,%s,%s)",
                       (k,kind,external,period,dest,ref,verified))
    fail(lambda:link(a,416,"application","X"),"42501")
    b.execute("reset role")
    b.execute("set role resolver6")
    for k in (416,417):
        patch=packet(k,"office",1,"X","X",reorder)
        send(a,patch,"unmapped")
        assert link(b,k,"event","X")=="linked"
        result=link(b,k,"application","X")
        assert result==("linked" if k==416 else "ambiguous")
        send(a,patch,"applied" if k==416 else "unmapped")
    assert link(b,416,"application","X")=="duplicate"
    assert link(b,416,"application","bad")=="missing_target"
    assert link(b,416,"application","none")=="no_evidence"
    assert state(416)[0][2]==[2,1] and state(417)[0][2]==[1,2]
    b.execute("reset role")
    b.execute("set role intake6")
    race(db,a,b,"same_field",lambda:send(a,packet(418,"portal",1,"001","001",revoke),"applied"),
         lambda:send(b,packet(418,"office",1,"A","change",{"consent":True,"vc":0}),
                     "field_conflict"),"field_conflict")
    assert state(418)[0][1] is False and ready(418)=="pending"
    b.execute("reset role")
    b.execute("set role planner6")
    post(416,"published")
    post(417,"pending")
    post(418,"pending")
    REPORT["checks"]["reconciliation"]={"416":"linked","417":"ambiguous","418":"field_conflict"}
    REPORT["checks"]["field_states"]={k:state(k) for k in range(400,419)}
    REPORT["checks"]["pending_count"]=scalar(db,"""select count(*) from packet
        left join ack using(c,src,seq) where e is null""")


def negatives(db):
    def bad(k,plan,goal,code="P0001"):
        fail(lambda:publish(db,k,0,("unique",plan,goal)),code)
        assert not scalar(db,"select count(*) from debit where c=%s",(k,))
    fixture(db,500,{1:[1],2:[1]},[(1,1,1,80,0),(1,1,2,80,0),(2,1,1,90,0)],
            {1:1,2:1},{1:(1,2)},{1:2})
    bad(500,[(1,1,1),(1,1,2)],[2,160,2,0],"23505")
    bad(500,[(1,1,1),(2,1,1)],[2,170,2,0])
    bad(500,[(2,1,2)],[1,90,1,0],"23503")
    bad(500,[(1,1,2)],[1,81,1,0])
    fixture(db,501,{1:[1],2:[1]},[(1,1,1,80,0),(2,1,2,90,0)],
            {1:1,2:1},{1:(1,2)},{1:1})
    bad(501,[(1,1,1),(2,1,2)],[2,170,2,0])
    fixture(db,502,{1:[1]},[(1,1,1,80,0)],{1:1},{1:(1,1)},{1:1},[(1,1,{(1,1,1)})])
    bad(502,[],[0]*4)
    REPORT["checks"]["rejected_debits"]=6


def verify(db):
    db.execute("set search_path=allocation,pg_catalog")
    db.execute("set jit=off")
    stored=defaultdict(list)
    for k,p,t,b in db.execute("select * from debit order by c,p"):
        stored[k].append((p,t,b))
    receipts={c:(v,g) for c,v,g in db.execute("select c,rev,objective from receipt")}
    hashed=hashlib.sha256()
    for table in ("batch","applicant","fund","course","basis","offer","member","bound",
                  "claim","binding","packet","applied","ack","dispute","debit","receipt"):
        cols="c,rev,objective,engine" if table=="receipt" else "*"
        for row in db.execute(f"select {cols} from {table} t order by to_jsonb(t)"):
            hashed.update(str((table,row)).encode())
    for k,rev,closed in db.execute("select * from batch order by c").fetchall():
        assert closed==(k in receipts)
        if not closed:
            assert not stored[k]
        if k in REPORT["cases"] or closed:
            snap=snapshot(db,k)
            sol=solve(snap)
            if k in REPORT["cases"]:
                assert sol==REPORT["cases"][k]
            assert closed==(sol[0]=="unique")
            if closed:
                assert stored[k]==sol[1] and receipts[k]==(rev,sol[2])
    return dict(sha256=hashed.hexdigest(),published=len(receipts),seats=sum(map(len,stored.values())))


def main():
    with run.laboratory() as (cid,connect):
        with connect() as db,connect() as a,connect() as b:
            for conn in (db,a,b):
                conn.execute("set jit=off")
                conn.execute("set search_path=allocation,pg_catalog")
            shared.setup(db)
            for name in ("constraints.sql","debit.sql"):
                db.execute((ROOT/name).read_text(encoding="utf8"))
            old_cases(db)
            small(db)
            patch_tests(db,a,b)
            negatives(db)
            crossed(db)
            for k,n in enumerate([100,1000,10000],300):
                bench(db,k,n)
            before=verify(db)
            db.execute("create database restored template template0")
        run.docker("exec",cid,"sh","-ec",
            "pg_dump -U postgres -Fc -f /tmp/debit.dump postgres && "
            "pg_restore -U postgres -e -d restored /tmp/debit.dump")
        with connect("restored") as restored:
            assert verify(restored)==before
    REPORT.update(engine=ENGINE,numpy=np.__version__,driver=psycopg.__version__,
                  postgres=run.REPORT["postgres"],restored=True,snapshot=before,
                  counts=dict(Counter(x[0] for x in REPORT["cases"].values())),
                  files={f.name:hashlib.sha256(f.read_bytes()).hexdigest()
                     for f in [*(ROOT/name for name in ("run.py","schema.sql","shared.py","shared.sql",
                                "constraints.py","constraints.sql","debit.py","debit.sql")),
                                *(run.DATA/name for name in ("profiles.csv","options.csv","sources.csv"))]})
    print(json.dumps(REPORT,sort_keys=True,indent=2))


if __name__=="__main__":
    main()

