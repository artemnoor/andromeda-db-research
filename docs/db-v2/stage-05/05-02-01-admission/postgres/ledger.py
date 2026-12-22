"""Isolated PostgreSQL checks for independent certification and compensations."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

from psycopg.types.json import Jsonb
import debit as d
import run
import shared

ROOT=Path(__file__).resolve().parent
scalar=run.scalar
report={"large":[],"proofs":{},"rights":{},"corrections":{}}


def stamp(db,k):
    return scalar(db,"select allocation.stamp7(%s)",(k,))


def submit(db,k,rev,triples,goal):
    body=Jsonb([dict(p=p,t=t,b=b) for p,t,b in triples])
    return scalar(db,"select allocation.commit7(%s,%s,%s,%s::bigint[])",(k,Jsonb(rev),body,goal))


def prepare(db,k):
    st=stamp(db,k)
    status,plan,goal=d.solve(d.snapshot(db,k))
    assert status=="unique",(k,status)
    return (k,st,plan,goal)


def install(db):
    shared.setup(db)
    for name in ("constraints","debit"):
        db.execute((ROOT/(name+".sql")).read_text(encoding="utf8"))
    # Reuse actual legacy inputs, including both quota and basis alternatives.
    d.old_cases(db)
    d.small(db)
    db.execute((ROOT/"ledger.sql").read_text(encoding="utf8"))
    db.execute("""insert into batch(c) select 1000+c from batch;
        insert into applicant select 1000+c,p,consent,prefs,vc,vp from applicant;
        insert into fund select 1000+c,f,cap from fund;
        insert into course select 1000+c,t,f,cap from course;
        insert into basis select 1000+c,b,cap from basis;
        insert into offer select 1000+c,p,t,b,score,cost from offer;
        insert into bound select 1000+c,q,lo,hi from bound;
        insert into member select 1000+c,q,p,t,b from member""")


def small(db,planner):
    for old,(status,plan,goal) in d.REPORT["cases"].items():
        k=1000+old
        result=submit(planner,k,stamp(planner,k),plan,goal)
        assert result==("published" if status=="unique" else status),(old,result,status)
        report["proofs"][old]=result
    # Deliberately submit physically feasible but inferior or non-unique plans.
    for k in range(600,604):
        d.fixture(db,k,{1:[1],2:[1]},[(1,1,1,100,0),(2,1,1,99,0)],{1:1},{1:(1,1)},{1:1})
    fake=[(2,1,1)]
    d.fail(lambda:d.publish(planner,600,0,("unique",fake,[1,99,1,0])),"42501")
    assert submit(planner,600,stamp(planner,600),fake,[1,99,1,0])=="not_certified"
    assert submit(planner,601,stamp(planner,601),[],[0]*4)=="not_certified"
    assert submit(planner,1201,stamp(planner,1201),[(1,1,1)],[1,100,1,0])=="ambiguous"
    d.fail(lambda:submit(planner,602,stamp(planner,602),[(1,1,1)],[1,101,1,0]),"P0001")
    assert not scalar(db,"select count(*) from debit where c in (600,601,602,1201)")
    assert submit(planner,*prepare(db,603))=="published"
    report["legacy"]=dict(Counter(report["proofs"].values()))


def large(db,planner):
    n=10000
    with db.transaction():
        d.fixture(db,610,{p:[1,2] for p in range(1,n+1)},
            ((p,t,b,300 if p<=n//2 else 200,cost) for p in range(1,n+1)
             for t,b,cost in ((1,1,0),(1,2,1),(2,2,0))),
            {1:n//2,2:n//2},{1:(1,n//2),2:(1,n//2)},{1:n//2})
        groups=[(0,1,{(3*i+d0,1,b) for d0 in (j,j+1) for b in (1,2)})
                for i in range(300) for j in (1,2)]
        d.fixture(db,611,{p:[1] for p in range(1,901)},
            ((p,1,b,300 if p%3==2 else 200,int(b!=(1 if p%3==1 else 2)))
             for p in range(1,901) for b in (1,2)),{1:300,2:300},{1:(1,900)},{1:900},groups)
        d.copy(db,"block7",((611,p,(p-1)//3) for p in range(1,901)))
        d.fixture(db,612,{p:[1] for p in range(1,19)},[(p,1,1,90,0) for p in range(1,19)],
                  {1:9},{1:(1,9)},{1:9})
        # A unique optimum not provable by the relaxed bound: force exactly
        # the first nine through an extra minimum, invisible to that bound.
        d.fixture(db,613,{p:[1] for p in range(1,19)},[(p,1,1,90,0) for p in range(1,19)],
                  {1:9},{1:(1,9)},{1:9},[(9,9,{(p,1,1) for p in range(1,10)})])
    db.execute("analyze")
    for k,size,method in [(610,5000,"fund_bound"),(611,600,"blocks")]:
        t0=time.perf_counter()
        args=prepare(db,k)
        t1=time.perf_counter()
        assert len(args[2])==size
        assert submit(planner,*args)=="published"
        t2=time.perf_counter()
        assert scalar(db,"select method from certificate7 where c=%s",(k,))==method
        report["large"].append(dict(cycle=k,method=method,places=size,
            prepare_ms=round((t1-t0)*1000,2),verify_publish_ms=round((t2-t1)*1000,2)))
    assert submit(planner,612,stamp(planner,612),[(p,1,1) for p in range(1,10)],
                  [9,810,9,0])=="unproven"
    fallback=prepare(db,613)
    assert fallback[2]==[(p,1,1) for p in range(1,10)]
    assert submit(planner,*fallback)=="unproven"
    report["unproven"]=[612,613]


def roles(db,role):
    db.execute("reset role")
    db.execute("set role "+role)


def give_back(db,k,key,why="withdrawal"):
    return scalar(db,"select allocation.return7(%s,1,%s,%s)",(k,key,why))


def rights(db,a,b):
    # Same canonical owner, distinct scopes. Different physical seats for the
    # first pair isolate the effect of the shared entitlement.
    db.execute("""insert into resource7(id,category,owner_id,capacity,reusable) values
        (1,'right',42,1,true),(2,'right',42,1,false),(3,'right',77,1,true),
        (4,'right',42,1,true),(5,'right',42,1,true),(6,'right',42,1,true);
        insert into resource7(id,category,capacity,reusable)
        select i,'seat',1,true from generate_series(10,18)i""")
    resources={700:[1,10],701:[1,11],702:[2,12],703:[2,13],704:[3,14],
               705:[4,15],706:[4,15],707:[16],708:[16],709:[5,6,17],710:[6,5,18]}
    for k,ids in resources.items():
        d.fixture(db,k,{1:[1]},[(1,1,1,80,0)],{1:1},{1:(1,1)},{1:1})
        db.execute("insert into identity7 values(%s,1,42)",(k,))
        d.copy(db,"need7",((k,1,1,1,r) for r in ids))
    roles(a,"planner6")
    roles(b,"planner6")
    old={k:prepare(db,k) for k in resources}

    def race(k,j,label,rollback=False):
        d.race(db,a,b,label,lambda:require(submit(a,*old[k]),"published"),
               lambda:submit(b,*old[j]),"published" if rollback else "stale",rollback)

    race(700,701,"shared_right")
    assert submit(b,*prepare(db,701))=="resource_busy"
    assert submit(b,*old[704])=="wrong_owner"
    race(705,706,"aborted_reservation",True)
    race(709,710,"reverse_order")
    assert submit(b,*old[702])=="published"
    assert submit(b,*old[707])=="published"
    assert submit(b,*prepare(db,708))=="resource_busy"
    d.fail(lambda:give_back(a,700,"fake"),"42501")
    roles(a,"registrar7")
    roles(b,"registrar7")
    d.race(db,a,b,"same_refund",lambda:require(give_back(a,700,"r1"),"returned"),
           lambda:give_back(b,700,"r1"),"duplicate")
    assert give_back(a,700,"other")=="already_returned"
    assert give_back(a,705,"no")=="no_seat"
    assert give_back(a,702,"r2")=="returned"
    roles(b,"planner6")
    assert submit(b,*old[701])=="stale"  # used returned to zero, epoch advanced
    assert submit(b,*prepare(db,701))=="published"
    assert submit(b,*prepare(db,703))=="resource_busy"
    before=prepare(db,708)
    d.race(db,a,b,"refund_abort",lambda:require(give_back(a,707,"r3"),"returned"),
           lambda:submit(b,*before),"resource_busy",True)
    d.race(db,a,b,"refund_vs_fill",lambda:require(give_back(a,707,"r3"),"returned"),
           lambda:submit(b,*before),"stale")
    assert submit(b,*prepare(db,708))=="published"
    assert db.execute("select id,used,epoch from resource7 where id in (1,2,12,16) order by id").fetchall()==[
        (1,1,3),(2,1,1),(12,0,2),(16,1,3)]
    report["rights"]["resources"]=db.execute("select * from resource7 order by id").fetchall()
    report["rights"]["movements"]=db.execute("select * from movement7 order by r,epoch,c,p").fetchall()
    report["rights"]["active"]=db.execute("select c from active7 where c between 700 and 710 order by c").fetchall()


def require(actual,expected):
    assert actual==expected,(actual,expected)


def corrections(db,a,b):
    # The source reuses ID X at noon. Only the earlier interval was incorrect.
    with db.transaction():
        for k in range(800,809):
            d.fixture(db,k,{1:[1],2:[1]},[(1,1,1,90,0),(2,1,1,80,0)],
                      {1:1},{1:(1,1)},{1:1})
            db.execute("insert into baseline7 select c,p,consent,prefs from applicant where c=%s",(k,))
            for src,key,who,start,end in [("web","X",1,0,12),("web","X",1,12,24),
                                          ("desk","Y",1,0,24),("other","X",2,0,24)]:
                db.execute("""insert into original_binding7 values(%s,%s,'application',%s,
                    tstzrange('2026-08-01 00:00Z'::timestamptz+%s*interval '1 hour',
                              '2026-08-01 00:00Z'::timestamptz+%s*interval '1 hour'),%s,'original')""",
                           (k,src,key,start,end,who))
            for src,key,token in [("web","1",1),("desk","2",2),("desk","1",1),("web","3",3)]:
                db.execute("""insert into original_binding7 values(%s,%s,'event',%s,
                    '[2026-08-01 00:00Z,2026-08-02 00:00Z)',%s,'event')""",(k,src,key,token))
    roles(a,"intake6")
    roles(b,"planner6")
    withdrawal={"vc":0,"consent":False}
    for k in range(800,809):
        d.send(a,d.packet(k,"web",1,"X","1",withdrawal),"applied")
    d.send(a,d.packet(801,"desk",1,"Y","1",withdrawal),"mirror")
    d.send(a,d.packet(802,"desk",2,"Y","2",{"vc":1,"consent":True}),"applied")

    def fix(k,key="case",prev=1,dest=2,rev=1):
        return scalar(a,"""select allocation.fix7(%s,%s,'web','X','2026-08-01 10:00Z',
                       %s,%s,%s,'reviewed evidence')""",(k,key,prev,dest,rev))

    def state(k):
        return db.execute("select p,consent,vc from applicant where c=%s order by p",(k,)).fetchall()

    d.fail(lambda:fix(800),"42501")
    roles(a,"correction7")
    proposal=prepare(b,800)
    assert proposal[2]==[(2,1,1)]
    d.race(db,a,b,"fix_vs_publish",lambda:require(fix(800),"corrected"),
           lambda:submit(b,*proposal),"stale")
    assert fix(800)=="corrected" and fix(800,dest=1)=="request_conflict"
    assert state(800)==[(1,True,0),(2,False,1)]
    assert scalar(db,"select p from original_apply7 where c=800")==1
    assert scalar(db,"select p from applied where c=800")==2
    assert db.execute("""select target from binding where c=800 and src='web' and kind='application'
                         order by lower(valid)""").fetchall()==[(2,),(1,)]
    updated=prepare(b,800)
    assert updated[2]==[(1,1,1)] and submit(b,*updated)=="published"
    for k,reason in [(801,"split_mirror"),(802,"field_dependency")]:
        original=state(k)
        outcome=fix(k,rev=2 if k==802 else 1)
        assert outcome==reason and state(k)==original,(k,outcome,state(k))
        assert not scalar(db,"select count(*) from revision7 where c=%s",(k,))
        assert submit(b,*prepare(b,k))=="review"
    proposal=prepare(b,803)
    d.race(db,b,a,"publish_vs_fix",lambda:require(submit(b,*proposal),"published"),
           lambda:fix(803),"review_after_close")
    assert scalar(db,"select p from active7 where c=803")==2
    assert state(803)==[(1,False,1),(2,True,0)]
    assert fix(804,prev=2,dest=1)=="stale"
    assert fix(804,dest=99)=="invalid_target"
    assert fix(804)=="corrected" and fix(804,"undo",2,1,2)=="corrected"
    assert state(804)==state(803)
    proposal=prepare(b,805)
    d.race(db,a,b,"abort_fix",lambda:require(fix(805),"corrected"),
           lambda:submit(b,*proposal),"published",True)
    assert state(805)==state(803)
    assert fix(806)=="corrected"
    roles(a,"intake6")
    d.send(a,d.packet(806,"web",2,"X","3",{"vc":1,"consent":True},"11:00"),"applied")
    assert state(806)==[(1,True,0),(2,True,2)]
    roles(a,"correction7")
    roles(b,"correction7")
    d.race(db,a,b,"concurrent_fix",lambda:require(fix(807),"corrected"),
           lambda:scalar(b,"""select allocation.fix7(807,'another','web','X',
                         '2026-08-01 10:00Z',1,2,1,'other evidence')"""),"stale")
    assert fix(808)=="corrected"
    roles(a,"intake6")
    d.send(a,d.packet(808,"web",2,"X","3",withdrawal,"12:00"),"applied")
    assert state(808)==[(1,False,1),(2,False,1)]
    report["corrections"]["states"]={k:state(k) for k in range(800,809)}
    report["corrections"]["reviews"]=db.execute(
        "select c,request,outcome,impacted,pending from review7 order by c,request").fetchall()


def verify(db):
    db.execute("set search_path=allocation,pg_catalog")
    db.execute("set jit=off")
    db.execute("analyze")
    # Rebuild balances from receipts, independently of mutable counters.
    totals=Counter()
    for c,p,r,reusable in db.execute("""select d.c,d.p,m.r,s.reusable from debit d
          join need7 m using(c,p,t,b) join resource7 s on s.id=m.r"""):
        totals[r]+=1
        if reusable and scalar(db,"select exists(select from refund7 where c=%s and p=%s)",(c,p)):
            totals[r]-=1
    for rid,used,epoch in db.execute("select id,used,epoch from resource7"):
        history=db.execute("select epoch,sum(delta) from movement7 where r=%s group by epoch order by epoch",
                           (rid,)).fetchall()
        assert used==totals[rid]==sum(x[1] for x in history)
        assert [x[0] for x in history]==list(range(1,epoch+1))
    count=0
    for k,plan in db.execute("select c,plan from certificate7 order by c").fetchall():
        proof=scalar(db,"select proof7(%s)",(k,))
        actual={str(p):[t,b] for p,t,b in db.execute("select p,t,b from debit where c=%s",(k,))}
        assert proof["status"]=="candidate" and proof["plan"]==plan==actual,k
        count+=1
    assert count==67+1+2+7+3,count
    assert scalar(db,"select count(*) from refund7")==3
    assert scalar(db,"select count(*) from movement7 where delta=-1")==4
    assert not scalar(db,"""select count(*) from debit where c>=600 and
                         c not in (select c from certificate7)""")
    data=hashlib.sha256()
    tables=("block7","identity7","need7","resource7","movement7","refund7","baseline7",
            "review7","revision7","certificate7","original_apply7","applied","original_binding7",
            "binding","packet","ack","applicant","debit","active7","batch","offer","dispute",
            "member","bound","course","fund","basis")
    for t in tables:
        data.update(t.encode())
        for row in db.execute(f"select to_jsonb(x)::text from {t} x order by to_jsonb(x)"):
            data.update((row[0]+"\n").encode())
    return {"certificates":count,"sha256":data.hexdigest()}


def main():
    with run.laboratory() as (cid,connect):
        with connect() as db,connect() as a,connect() as b:
            for conn in (db,a,b):
                conn.execute("set jit=off")
                conn.execute("set search_path=allocation,pg_catalog")
            install(db)
            roles(b,"planner6")
            small(db,b)
            rights(db,a,b)
            large(db,b)
            corrections(db,a,b)
            before=verify(db)
            db.execute("create database restored template template0")
        run.docker("exec",cid,"sh","-ec",
            "pg_dump -U postgres -Fc -f /tmp/ledger.dump postgres && "
            "pg_restore -U postgres -e -d restored /tmp/ledger.dump")
        with connect("restored") as restored:
            assert verify(restored)==before
    report.update(postgres=run.REPORT["postgres"],driver=d.psycopg.__version__,
                  engine=d.ENGINE,snapshot=before,restored=True,races=d.REPORT["races"],
                  files={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in
                         [*(ROOT/name for name in ("run.py","schema.sql","shared.py","shared.sql",
                           "constraints.py","constraints.sql","debit.py","debit.sql","ledger.py","ledger.sql")),
                          *(run.DATA/name for name in ("profiles.csv","options.csv","sources.csv"))]})
    print(json.dumps(report,indent=2,sort_keys=True))


if __name__=="__main__":
    main()


