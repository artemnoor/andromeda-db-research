"""Run constraints.sql in an isolated PostgreSQL 16 lab, without a product connection."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from itertools import permutations, product
import json
from pathlib import Path
import random
import time

import psycopg
import run
import shared as s

ROOT=Path(__file__).resolve().parent
scalar=run.scalar
report={"races":[],"quota_cases":{},"events":{}}
expected={}


def policy(db,k,q=0,epochs=0):
    db.execute("insert into policy5 values(%s,%s,%s,%s)",
               (k,"count_score_first_v1" if q else "deferred_v1",q,epochs))


def solve(db,k):
    return scalar(db,"select adm.solve5(%s)",(k,))


def close(db,k):
    return scalar(db,"select adm.close5(%s,%s)",(k,s.CUTOFF))


def check(db,k,status,plan=None):
    decision=solve(db,k)
    assert decision["status"]==status,(k,decision,status)
    assert close(db,k)==("closed" if status=="unique" else status)
    assert s.selected(db,k)==(plan or {}),(k,s.selected(db,k),plan)
    expected[k]=decision


def branches(orders,math):
    # Independent asynchronous deferred acceptance. Each pool chooses greedily
    # among all held offers and the next proposal. Orders here have equal other scores.
    pools=[[p for p in orders if any(s.POOL[t]==g for t in orders[p])] for g in (1,2)]
    results=set()
    for left,right in product(*(permutations(group) for group in pools)):
        held={}
        waiting=list(orders)
        pos=dict.fromkeys(orders,0)
        while waiting:
            p=waiting.pop()
            if pos[p]==len(orders[p]):
                continue
            t=orders[p][pos[p]]
            pos[p]+=1
            g=s.POOL[t]
            tie=(left,right)[g-1]
            held[p]=t
            group=[q for q,u in held.items() if s.POOL[u]==g]
            picked=[]
            for q in sorted(group,key=lambda q:(-math[q],tie.index(q))):
                if len(picked)<s.SEATS[g] and picked.count(held[q])<s.LIMIT[held[q]]:
                    picked.append(held[q])
                else:
                    del held[q]
                    waiting.append(q)
        results.add(tuple(sorted(held.items())))
    return results


def ties(db):
    fixtures={
        12:({1:[2],2:[2]},{1:80,2:80}),
        13:({1:[4],2:[5]},{1:80,2:80}),
        15:({1:[4],2:[4],3:[2,4],4:[2]},{1:60,2:60,3:90,4:100}),
        16:({1:[2,4],2:[2,4],3:[2,4]},{1:65,2:65,3:65}),
        17:({1:[3],2:[3]},{1:60,2:60}),
        18:({1:[2,4],2:[2,5],3:[3],4:[2]},{1:75,2:75,3:80,4:90})}
    for k,(prefs,marks) in fixtures.items():
        s.normal(db,k,{p:s.points(m) for p,m in marks.items()},prefs)
        policy(db,k)
        if k==15:
            try:
                with db.transaction():
                    scalar(db,"select count(*) from allocate(15,true)")
            except psycopg.errors.RaiseException as ex:
                assert ex.diag.message_primary=="unresolved_tie"
                report["old_cycle15"]=ex.diag.message_primary
            else:
                raise AssertionError("baseline changed")
        possibilities=branches(prefs,marks)
        assert solve(db,k)["outcomes"]==len(possibilities)
        check(db,k,"unique" if len(possibilities)==1 else "ambiguous",
              dict(next(iter(possibilities))) if len(possibilities)==1 else None)
    assert s.selected(db,15)=={3:4,4:2}
    assert expected[16]["branches"]==36
    s.normal(db,19,{p:s.points(80) for p in range(1,5)},{p:[3] for p in range(1,5)})
    policy(db,19)
    check(db,19,"tie_budget")


def quotas(db,k,groups):
    for q,(lo,hi,members) in enumerate(groups,1):
        db.execute("insert into quota5 values(%s,%s,%s,%s)",(k,q,lo,hi))
        db.cursor().executemany("insert into counts5 values(%s,%s,%s,%s)",
                                [(k,q,p,t) for p,t in sorted(members)])


def oracle(marks,prefs,groups):
    feasible=[]
    for combo in product(*([None]+o for o in prefs.values())):
        picks={(p,t) for p,t in zip(prefs,combo) if t}
        if any(combo.count(t)>cap for t,cap in s.LIMIT.items()):
            continue
        if any(sum(s.POOL[t]==g for p,t in picks)>cap for g,cap in s.SEATS.items()):
            continue
        if any(not lo<=len(picks & members)<=hi for lo,hi,members in groups):
            continue
        key=(len(picks),sum(marks[p]+120 for p,t in picks),
             sum(t==prefs[p][0] for p,t in picks))
        feasible.append((key,dict(picks)))
    if not feasible:
        return 0,[]
    top=max(k for k,_ in feasible)
    return len(feasible),[x for k,x in feasible if k==top]


def quota_case(db,k,marks,prefs,groups):
    s.normal(db,k,{p:s.points(m) for p,m in marks.items()},prefs)
    policy(db,k,len(groups))
    quotas(db,k,groups)
    count,best=oracle(marks,prefs,groups)
    ans=solve(db,k)
    assert (ans["feasible"],ans["optima"])==(count,len(best)),(k,ans,best)
    check(db,k,"infeasible" if not best else "unique" if len(best)==1 else "ambiguous",
          best[0] if len(best)==1 else None)
    report["quota_cases"][k]=[count,len(best)]


def quota_tests(db):
    prefs={1:[2],2:[3],3:[4]}
    marks={1:90,2:100,3:80}
    a={(1,2),(2,3)}
    b={(2,3),(3,4)}
    # Highest individual score consumes both maxima and prevents two awards.
    quota_case(db,20,marks,prefs,[(0,1,a),(0,1,b)])
    assert s.selected(db,20)=={1:2,3:4}
    quota_case(db,21,marks,prefs,[(1,1,a),(1,1,b),(0,1,a|b)])
    assert s.selected(db,21)=={2:3}
    quota_case(db,22,marks,prefs,[(2,2,a),(2,2,b),(0,2,a|b)])
    quota_case(db,23,{1:80,2:80,3:80},prefs,[(1,1,a),(0,1,b),(0,1,a|b)])
    assert expected[22]["status"]=="infeasible" and expected[23]["status"]=="ambiguous"
    quota_case(db,24,marks,{1:[2,3],2:[3,4],3:[4,5]},[(0,1,a),(1,2,b)])
    many={p:s.points(80) for p in range(1,5)}
    s.normal(db,25,many,{p:[2,3,4,5] for p in many})
    policy(db,25,2)
    quotas(db,25,[(0,1,a),(0,1,b)])
    check(db,25,"quota_budget")
    s.normal(db,26,many,{p:[3] for p in many})
    policy(db,26,2)
    quotas(db,26,[(0,1,a)])
    check(db,26,"incomplete_policy")
    rng=random.Random(5215)
    for k in range(100,140):
        marks={p:rng.randrange(60,101) for p in range(1,5)}
        prefs={p:rng.sample(list(s.LIMIT),rng.randrange(1,4)) for p in marks}
        links=[(p,t) for p in prefs for t in prefs[p]]
        x,y,z=rng.sample(links,3)
        groups=[(rng.randrange(2),rng.randrange(1,3),{x,y}),
                (rng.randrange(2),rng.randrange(1,3),{y,z})]
        quota_case(db,k,marks,prefs,groups)


def start(db,k,limits,groups=()):
    s.seed(db,k,{1:s.points(80),2:s.points(70)})
    manifest=[(k,ch,1,n) for ch,n in zip(s.CHANNELS,limits[:3],strict=True)]
    if len(limits)>3:
        manifest.append((k,"portal",2,limits[3]))
    db.cursor().executemany("insert into boundary5 values(%s,%s,%s,%s)",manifest)
    policy(db,k,len(groups),len(manifest))
    quotas(db,k,groups)


def event(k,ch,v,eid,parents=(),*,n=1,ep=1,p=1,t=2,consent=True,tm="11:00"):
    return (k,ch,ep,n,v,eid,p,list(parents),"2026-08-01 "+tm+"Z",consent,[t])


def receive(db,args,status="accepted"):
    result=scalar(db,"select adm.receive5("+",".join(["%s"]*len(args))+")",args)
    assert result==status,(result,status,args)
    return result


def review(db,args):
    return scalar(db,"select adm.merge5("+",".join(["%s"]*len(args))+")",args)


def event_tests(db,a,b):
    a.execute("set role collector5")
    b.execute("set role finalizer5")
    try:
        close(a,30)
    except psycopg.errors.InsufficientPrivilege:
        report["collector_cannot_close"]=True
    else:
        raise AssertionError("role separation")

    def race(name,one,two,first,second,rollback=False):
        with ThreadPoolExecutor(1) as pool:
            a.execute("begin")
            try:
                assert one()==first
                task=pool.submit(two)
                deadline=time.monotonic()+6
                while not scalar(db,"select %s=any(pg_blocking_pids(%s))",
                                 (a.info.backend_pid,b.info.backend_pid)):
                    assert not task.done() and time.monotonic()<deadline,name
                    time.sleep(.01)
            finally:
                a.execute("rollback" if rollback else "commit")
            assert task.result()==second
        report["races"].append([name,first,second,rollback])

    for k in (30,31):
        start(db,k,[1,1,1])
        chain=[event(k,"portal",900,"a"),event(k,"desk",1,"b",["a"],t=4),
               event(k,"mail",1,"c",["b"],t=3)]
        for msg in (chain if k==30 else reversed(chain)):
            receive(a,msg)
        check(db,k,"unique",{1:3})
        receive(a,chain[0],"duplicate")
        receive(a,event(k,"portal",901,"late",["c"],n=2),"review_after_close")
    # Two equal local version numbers on different channels do not identify an event.
    for k in (32,33,34):
        start(db,k,[1 if k==32 else 2,1,1])
        receive(a,event(k,"desk",30,"origin"))
        receive(a,event(k,"portal",1,"left",["origin"],consent=False))
        receive(a,event(k,"mail",1,"right",["origin"],t=5))
        if k==32:
            check(db,k,"fork")
        else:
            assert close(b,k)=="delivery_gap"
            merge=event(k,"desk",31,"review",["right","left"],n=2,t=4,consent=k==33)
            try:
                review(a,merge)
            except psycopg.errors.InsufficientPrivilege:
                report["collector_cannot_merge"]=True
            else:
                raise AssertionError("collector forged approval")
            a.execute("reset role")
            a.execute("set role reviewer5")
            race("merge_"+str(k),lambda:review(a,merge),lambda:close(b,k),
                 "accepted","closed" if k==33 else "delivery_gap",k==34)
            if k==34:
                assert review(a,merge)=="accepted"
                check(db,k,"unique",{})
            else:
                assert s.selected(db,k)=={1:4}
                expected[k]=solve(db,k)
            a.execute("reset role")
            a.execute("set role collector5")
            if k==33:
                receive(a,event(k,"desk",31,"review",["left","right"],n=2,t=4),"duplicate")
    start(db,35,[1,1,0])
    receive(a,event(35,"desk",1,"same"))
    receive(a,event(35,"portal",301,"same"))
    assert scalar(db,"select count(*) from change5 where c=35")==1
    check(db,35,"unique",{1:2})
    start(db,36,[0,1,0,1])
    receive(a,event(36,"portal",1,"new",["old"],ep=2,consent=False))
    receive(a,event(36,"portal",1,"old"))
    check(db,36,"unique",{})
    cases={
      37:("bad_parent",[event(37,"desk",8,"x",["absent"])]),
      38:("bad_parent",[event(38,"desk",8,"x"),event(38,"desk",9,"y",["x"],n=2,p=2)]),
      39:("cycle",[event(39,"desk",8,"x",["y"]),event(39,"desk",9,"y",["x"],n=2)]),
      40:("time_conflict",[event(40,"desk",1,"x"),event(40,"desk",2,"y",["x"],n=2,tm="10:59")]),
      41:("fork",[event(41,"desk",1,"x"),event(41,"desk",2,"y",n=2)])}
    for k,(status,msgs) in cases.items():
        start(db,k,[len(msgs),0,0])
        for msg in msgs:
            receive(a,msg)
        check(db,k,status)
    for k,err,bad in [
        (42,"identity_conflict",event(42,"portal",11,"x",t=3)),
        (43,"source_conflict",event(43,"desk",10,"y",n=2)),
        (44,"outside_manifest",event(44,"portal",11,"y",ep=2)),
        (45,"merge_denied",event(45,"portal",11,"y",["x","z"])),
        (46,"outside_window",event(46,"portal",11,"y",tm="12:00"))]:
        start(db,k,[2,1,0])
        receive(a,event(k,"desk",10,"x"))
        receive(a,bad,err)
        check(db,k,"disputed")
    # Combined graph and quota closure. Two competing finalizers serialize.
    start(db,47,[1,1,1],[(0,1,{(1,2),(2,3)}),(1,1,{(1,2),(2,4)})])
    receive(a,event(47,"portal",800,"before",t=4))
    receive(a,event(47,"mail",20,"other",p=2,t=3))
    receive(a,event(47,"desk",1,"after",["before"]))
    a.execute("reset role")
    a.execute("set role finalizer5")
    race("quota_close",lambda:close(a,47),lambda:close(b,47),"closed","duplicate")
    assert s.selected(db,47)=={1:2}
    expected[47]=solve(db,47)
    a.execute("reset role")
    a.execute("set role collector5")
    start(db,48,[1,0,0])
    check(db,48,"delivery_gap")
    start(db,49,[1,0,0])
    receive(a,event(49,"desk",5,"x"))
    receive(a,event(49,"desk",6,"y"),"source_conflict")
    check(db,49,"disputed")
    start(db,50,[1,1,1])
    receive(a,event(50,"portal",1,"first"))
    receive(a,event(50,"mail",1,"second",consent=False))
    receive(a,event(50,"desk",2,"forge",["first","second"]),"merge_denied")
    check(db,50,"disputed")


def replay(db):
    db.execute("set search_path=adm,pg_catalog")
    db.execute("set jit=off")
    for k,closed in db.execute("select id,closed from cycle order by id"):
        ans=solve(db,k)
        assert ans==expected[k],(k,ans)
        assert closed==(ans["status"]=="unique")
        assert s.selected(db,k)=={int(p):t for p,t in (ans.get("plan") or {}).items()}
        assert db.execute("select result from resolution5 where c=%s",(k,)).fetchall()==(
            [(ans,)] if closed else [])
    data={}
    for table in ("policy5","quota5","counts5","boundary5","change5","envelope5",
                  "head5","resolution5","incident","cycle","placement","scored",
                  "intent","delivery","stream","capacity","track","enabled","mark","entrant"):
        data[table]=scalar(db,f"""select coalesce(jsonb_agg(to_jsonb(t) order by to_jsonb(t)),
                                '[]'::jsonb) from {table} t""")
    assert len(data["cycle"])==len(expected)
    return data


def main():
    with run.laboratory() as (cid,connect):
        with connect() as db,connect() as a,connect() as b:
            for conn in (db,a,b):
                conn.execute("set jit=off")
            with db.transaction():
                s.setup(db)
                db.execute((ROOT/"constraints.sql").read_text(encoding="utf8"))
                ties(db)
                quota_tests(db)
            event_tests(db,a,b)
            original=replay(db)
            db.execute("create database restored template template0")
        run.docker("exec",cid,"sh","-ec",
            "pg_dump -U postgres -Fc -f /tmp/con.dump postgres && "
            "pg_restore -U postgres -e -d restored /tmp/con.dump")
        with connect("restored") as restored:
            assert replay(restored)==original
    report.update(postgres=run.REPORT["postgres"],restored=True,
        decisions=expected,cycles=len(expected),closed=len(original["resolution5"]),
        placements=len(original["placement"]),snapshot_sha256=s.digest(original),
        events={t:original[t] for t in ("head5","envelope5","incident")},
        feasible=sum(x[0] for x in report["quota_cases"].values()),
        files={f.name:hashlib.sha256(f.read_bytes()).hexdigest()
               for f in [*(ROOT/name for name in ("run.py","schema.sql","shared.py","shared.sql",
                           "constraints.py","constraints.sql")),
                         *(run.DATA/name for name in ("profiles.csv","options.csv","sources.csv"))]})
    print(json.dumps(report,indent=2,sort_keys=True))


if __name__=="__main__":
    main()

