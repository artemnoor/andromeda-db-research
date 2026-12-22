"""Shared admission lab. Uses only the disposable container from run.py."""
import hashlib
import itertools
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import run

ROOT = Path(__file__).resolve().parent
LIMIT = {2: 1, 3: 2, 4: 1, 5: 1}
POOL = {2: 1, 3: 1, 4: 2, 5: 2}
SEATS = {1: 2, 2: 1}
CHANNELS = ("desk", "portal", "mail")
CUTOFF = "2026-08-01 12:00Z"
REPORT = {"races": [], "controls": {}, "generated": []}
scalar = run.scalar


def setup(db):
    run.load(db)
    db.execute((ROOT/"shared.sql").read_text(encoding="utf8"))
    db.execute("""insert into capacity values(1,2),(2,1);
        insert into track values(2,1,1),(3,1,2),(4,2,1),(5,2,1);
        insert into enabled select profile,route,priority,subject,channel
        from alternative where profile between 2 and 5 and route=1 and channel='ЕГЭ'""")
    assert db.execute("""select count(*),count(distinct(profile,priority)),min(lo),max(hi)
        from enabled join alternative using(profile,route,priority,subject,channel)
        where lo=60 and hi=100""").fetchone()==(16,12,60,100)
    assert scalar(db,"select count(*) from enabled")==16


def seed(db,k,people):
    db.execute("insert into cycle(id,cutoff) values(%s,%s)",(k,CUTOFF))
    cur=db.cursor()
    cur.executemany("insert into stream(c,src) values(%s,%s)",[(k,ch) for ch in CHANNELS])
    for p,(m,i,r,physics,bonus,adv) in people.items():
        db.execute("insert into entrant values(%s,%s,%s,%s)",(k,p,bonus,adv))
        cur.executemany("insert into mark values(%s,%s,%s,'ЕГЭ',%s)",
            [(k,p,s,v) for s,v in zip(("математика","информатика","русскийязык","физика"),
                                       (m,i,r,physics)) if v is not None])


def points(m,i=None,r=60,physics=None,bonus=0,adv=False):
    return m,60 if i is None else i,r,physics,bonus,adv


def packet(k,ch,n,p,prefs,version=1,agree=True,at="11:00"):
    return ("ingest",(k,ch,n,p,version,"2026-08-01 "+at+"Z",agree,prefs))


def seal(k,ch,n):
    return ("seal",(k,ch,n))


def close(k):
    return ("finish",(k,CUTOFF))


def call(db,msg):
    name,args=msg
    assert name in ("seal","finish","ingest")
    return scalar(db,"select adm."+name+"("+",".join(["%s"]*len(args))+")",args)


def expect(db,msg,result="accepted"):
    actual=call(db,msg)
    assert actual==result,(msg,actual,result)


def barrier(db,k,counts):
    for ch,n in zip(CHANNELS,counts,strict=True):
        expect(db,seal(k,ch,n),"sealed")


def selected(db,k):
    return dict(db.execute("select p,track_id from adm.placement where c=%s order by p",(k,)).fetchall())


def oracle(people,orders):
    # Enumerate feasible matchings. A blocking pair exists if a preferred track
    # would keep the applicant when its pool greedily chooses by common merit.
    def key(p,t):
        m,i,r,f,bonus,adv=people[p]
        best=max(i,f or 0)
        return (m+best+r+bonus,m+best+r,*((m,best) if POOL[t]==1 else (best,m)),r,adv)

    def preferred(p,t,assignment):
        rivals=[(q,u) for q,u in assignment.items() if u and q!=p and POOL[u]==POOL[t]]
        used=[]
        for q,u in sorted(rivals+[(p,t)],key=lambda x:key(*x),reverse=True):
            if used.count(u)<LIMIT[u] and len(used)<SEATS[POOL[t]]:
                if q==p:
                    return True
                used.append(u)
        return False

    count=0
    stable=[]
    for values in itertools.product(*(o+[None] for o in orders.values())):
        if any(values.count(t)>cap for t,cap in LIMIT.items()):
            continue
        if any(sum(POOL.get(t)==g for t in values)>cap for g,cap in SEATS.items()):
            continue
        count+=1
        assignment=dict(zip(orders,values))
        if not any(preferred(p,t,assignment) for p,o in orders.items()
                   for t in o[:(o+[None]).index(assignment[p])]):
            stable.append(assignment)
    assert stable
    best={p:min((s[p] for s in stable),key=(o+[None]).index) for p,o in orders.items()}
    assert best in stable
    return {p:t for p,t in best.items() if t},count,len(stable)


def normal(db,k,people,orders,consent=None):
    seed(db,k,people)
    for n,(p,prefs) in enumerate(orders.items(),1):
        expect(db,packet(k,"desk",n,p,prefs,agree=p!=consent))
    barrier(db,k,[len(orders),0,0])


def deterministic(db):
    people={1:points(80),2:points(90),3:points(70),4:points(65),5:points(60)}
    orders={1:[2,4],2:[2,3],3:[4,3],4:[3,5],5:[3]}
    normal(db,1,people,orders)
    expect(db,close(1),"closed")
    assert selected(db,1)==oracle(people,orders)[0]=={1:4,2:2,3:3}
    steps=scalar(db,"select max(iterations) from placement where c=1")
    assert steps==5,steps  # four rejection rounds and a final fixed point
    REPORT["cascade_rounds"]=steps
    # Sum, exam sum, subject precedence, advantage, threshold and missing evidence.
    cases=[
        ({1:points(70,80,bonus=1),2:points(80,70)},2,1),
        ({1:points(70,80,bonus=1),2:points(81,70)},2,2),
        ({1:points(70,80),2:points(80,70)},2,2),
        ({1:points(70,80),2:points(80,70)},4,1),
        ({1:points(70,80),2:points(70,80,adv=True)},2,2),
        ({1:points(59,100,100,bonus=10),2:points(60)},2,2),
        ({1:points(100,100,None),2:points(60)},2,2),
        ({1:points(60,59,physics=91),2:points(90)},2,1),
        ({1:points(60,80,physics=80),2:points(85)},2,2)]
    for k,(people,t,winner) in enumerate(cases,2):
        normal(db,k,people,{1:[t],2:[t]})
        if k==8:
            db.execute("insert into mark values (8,1,'русскийязык','ВВИ',100)")
            assert dict(db.execute("select person,chosen from allocate(8,true)").fetchall())=={2:2}
            expect(db,close(k),"incomplete_scores")
            assert not selected(db,k)
            continue
        expect(db,close(k),"closed")
        assert selected(db,k)=={winner:t},k
    assert db.execute("""select status from scored where c in (7,8)
                         and p=1 order by c""").fetchall()==[("below",),("missing",)]
    normal(db,11,{1:points(90),2:points(80)},{1:[2],2:[2,3]},consent=1)
    assert dict(db.execute("select person,chosen from allocate(11,false)").fetchall())=={1:2,2:3}
    expect(db,close(11),"closed")
    assert selected(db,11)=={2:2}
    for k,t in [(12,2),(13,5)]:
        normal(db,k,{1:points(80),2:points(80)},{1:[2 if k==12 else 4],2:[t]})
        try:
            with db.transaction():
                call(db,close(k))
        except psycopg.errors.RaiseException as ex:
            assert ex.diag.message_primary=="unresolved_tie"
        else:
            raise AssertionError("tie")
        assert not selected(db,k) and not scalar(db,"select closed from cycle where id=%s",(k,))
    # Competition between equal totals: best stable choice for both, not the pool-optimal one.
    pair={1:points(70,80),2:points(80,70)}
    orders={1:[2,4],2:[4,2]}
    normal(db,14,pair,orders)
    expect(db,close(14),"closed")
    best,_,solutions=oracle(pair,orders)
    assert solutions==2 and selected(db,14)==best=={1:2,2:4}
    REPORT["stable_pair_solutions"]=solutions
    # A local tie that would be irrelevant after a stronger fallback application.
    # The conservative implementation still blocks at the first round.
    normal(db,15,{1:points(60),2:points(60),3:points(90),4:points(100)},
           {1:[4],2:[4],3:[2,4],4:[2]})


def generated(db):
    rng=random.Random(521)
    for k in range(100,140):
        people={p:points(m,160-m,rng.randrange(60,63),bonus=rng.randrange(3))
                for p,m in enumerate(rng.sample(range(60,101),4),1)}
        orders={p:rng.sample(list(LIMIT),rng.randrange(1,5)) for p in people}
        normal(db,k,people,orders)
        expect(db,close(k),"closed")
        best,count,solutions=oracle(people,orders)
        assert selected(db,k)==best,(k,best,selected(db,k))
        REPORT["generated"].append([k,count,solutions])

def streams(db,a,b):
    people={1:points(90),2:points(80)}
    for k in range(20,37):
        seed(db,k,people)
    for client in (a,b):
        client.execute("set role dispatcher")
    try:
        a.execute("update adm.cycle set closed=true")
    except psycopg.errors.InsufficientPrivilege:
        REPORT["direct_write_denied"]=True
    else:
        raise AssertionError("role bypass")

    def race(name,first,second,expected,rollback=False):
        with ThreadPoolExecutor(1) as pool:
            a.execute("begin")
            try:
                expect(a,first,expected[0])
                job=pool.submit(call,b,second)
                deadline=time.monotonic()+6
                while not scalar(db,"select %s=any(pg_blocking_pids(%s))",
                                 (a.info.backend_pid,b.info.backend_pid)):
                    assert not job.done() and time.monotonic()<deadline,name
                    time.sleep(.01)
            finally:
                a.execute("rollback" if rollback else "commit")
            actual=job.result()
            assert actual==expected[1],(name,actual)
        REPORT["races"].append([name,*expected,rollback])

    def desk(k):
        return packet(k,"desk",1,1,[4])

    def portal(k):
        return packet(k,"portal",1,2,[5])

    # Two distinct contests want the only place. Both channels can seal before transport drains.
    for k in (20,21):
        barrier(db,k,[1,1,0])
        x,y=desk(k),portal(k)
        race("cross_pool_input_"+str(k),*( (x,y) if k==20 else (y,x) ),("accepted","accepted"))
        race("competing_finalizers_"+str(k),close(k),close(k),("closed","duplicate"))
        assert selected(db,k)=={1:4}
        expect(b,desk(k),"duplicate")
    REPORT["controls"]["independent_contests"]=scalar(db,"""select count(distinct id)
        from scored where c=20 and status='eligible'""")
    assert REPORT["controls"]["independent_contests"]==2
    for k in (22,23):
        expect(a,desk(k))
        expect(a,portal(k))
        barrier(db,k,[1,1,1])
        withdrawal=packet(k,"mail",1,1,[4],2,False,"11:59:59")
        if k==22:
            race("gap_before_withdrawal",close(k),withdrawal,("gap","accepted"))
            expect(a,close(k),"closed")
        else:
            race("withdrawal_before_close",withdrawal,close(k),("accepted","closed"))
        assert selected(db,k)=={2:5}
    expect(a,packet(22,"mail",2,2,[4],2),"review_after_close")
    assert selected(db,22)=={2:5}
    # Twice delivered intent across channels counts as two receipts and one action.
    race("mirrored",desk(24),packet(24,"portal",1,1,[4]),("accepted","accepted"))
    assert scalar(db,"select count(*) from intent where c=24")==1
    barrier(db,24,[1,1,0])
    expect(a,close(24),"closed")
    race("abort_receipt",desk(25),desk(25),("accepted","accepted"),True)
    expect(a,seal(25,"desk",1),"sealed")
    expect(a,seal(25,"portal",0),"sealed")
    expect(a,close(25),"unsealed")
    race("last_seal",seal(25,"mail",0),close(25),("sealed","closed"))
    expect(a,seal(25,"mail",0),"duplicate")
    race("conflicting_version",desk(26),packet(26,"mail",1,1,[5]),
         ("accepted","version_conflict"))
    expect(a,close(26),"disputed")
    expect(a,desk(27))
    expect(a,packet(27,"desk",1,2,[4]),"position_conflict")
    expect(a,seal(27,"desk",0),"seal_conflict")
    expect(a,close(27),"disputed")
    expect(a,packet(28,"portal",1,1,[2,2]),"invalid_priorities")
    expect(a,packet(28,"portal",2,1,[99]),"invalid_priorities")
    expect(a,packet(28,"portal",3,1,[2],at="12:00"),"outside_window")
    barrier(db,29,[0,0,0])
    expect(a,desk(29),"outside_seal")
    expect(a,close(29),"disputed")
    expect(a,packet(30,"portal",1,1,[4],2))
    barrier(db,30,[0,1,0])
    expect(a,close(30),"version_gap")
    expect(a,desk(31))
    expect(a,packet(31,"mail",1,1,[5],2,at="10:59"))
    barrier(db,31,[1,0,1])
    expect(a,close(31),"time_conflict")
    # Same application changes its order. Reverse delivery, hole in the middle.
    expect(a,packet(32,"portal",3,1,[5,4],2))
    expect(a,packet(32,"portal",1,1,[4,5]))
    barrier(db,32,[0,3,0])
    expect(a,close(32),"gap")
    expect(a,packet(32,"portal",2,2,[5,4]))
    expect(a,("finish",(32,"2026-08-01 11:59Z")),"early")
    expect(a,close(32),"closed")
    assert selected(db,32)=={1:5}
    # One transaction does not serialize an unrelated component.
    a.execute("begin")
    try:
        expect(a,desk(33))
        expect(b,desk(34))
    finally:
        a.execute("commit")
    REPORT["separate_cycles_progress"]=True
    for k in (33,34):
        barrier(db,k,[1,0,0])
        expect(a,close(k),"closed")
    barrier(db,35,[1,0,0])
    expect(a,desk(35))
    race("aborted_placement",close(35),close(35),("closed","closed"),True)
    assert selected(db,35)=={1:4}
    barrier(db,36,[0,0,0])
    expect(a,close(36),"closed")
    assert not selected(db,36)
    db.execute("insert into cycle(id,cutoff) values(37,%s)",(CUTOFF,))
    db.execute("insert into stream values(37,'desk',0),(37,'portal',0)")
    expect(a,close(37),"missing_source")


def verify(db):
    db.execute("set search_path=adm,pg_catalog")
    db.execute("set jit=off")
    history=[]
    blockers={}
    for k,closed,disputed in db.execute("select id,closed,disputed from cycle order by id"):
        stored=db.execute("""select p,track_id,pref,iterations,merit from placement
                            where c=%s order by p""",(k,)).fetchall()
        if closed:
            assert not disputed
            calculated=db.execute("""select person,chosen,priority,rounds,s.merit
                from allocate(%s,true) join scored s on s.c=%s and s.p=person and s.id=chosen
                order by person""",(k,k)).fetchall()
            assert stored==calculated
        else:
            assert not stored
            try:
                with db.transaction(force_rollback=True):
                    reason=call(db,close(k))
            except psycopg.errors.RaiseException as ex:
                reason=ex.diag.message_primary
            blockers[k]=reason
        history.append([k,closed,disputed,stored])
    inputs={}
    for table in ("capacity","track","enabled","cycle","required_source","stream","intent","delivery",
                  "incident","mark","entrant","scored"):
        inputs[table]=scalar(db,f"""select coalesce(jsonb_agg(to_jsonb(t) order by to_jsonb(t)),
                                '[]'::jsonb) from {table} t""")
    assert blockers=={8:"incomplete_scores",12:"unresolved_tie",13:"unresolved_tie",
                      15:"unresolved_tie",26:"disputed",27:"disputed",28:"disputed",
                      29:"disputed",30:"version_gap",31:"time_conflict",37:"missing_source"}
    return history,inputs,blockers


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def main():
    with run.laboratory() as (cid,connect):
        with connect() as db,connect() as a,connect() as b:
            for connection in (db,a,b):
                connection.execute("set jit=off")
            with db.transaction():
                setup(db)
                deterministic(db)
                generated(db)
            streams(db,a,b)
            history,inputs,blockers=verify(db)
            db.execute("create database restored template template0")
        run.docker("exec",cid,"sh","-ec",
            "pg_dump -U postgres -Fc -f /tmp/group.dump postgres && "
            "pg_restore -U postgres -e -d restored /tmp/group.dump")
        with connect("restored") as restored:
            assert verify(restored)==(history,inputs,blockers)
    REPORT.update(postgres=run.REPORT["postgres"],restore_equal=True,
        feasible_checked=sum(r[1] for r in REPORT["generated"]),
        closed=sum(r[1] for r in history),cycles=len(history),
        placements=sum(len(r[3]) for r in history),history=history,
        inputs_sha256=digest(inputs),history_sha256=digest(history),blocked=blockers,
        rank_examples=[r for r in inputs["scored"] if r["c"]<=15],
        incidents=[r["reason"] for r in inputs["incident"]],
        files={f.name:hashlib.sha256(f.read_bytes()).hexdigest()
               for f in (ROOT/"shared.py",ROOT/"shared.sql",ROOT/"schema.sql",ROOT/"run.py",
                         run.DATA/"options.csv",run.DATA/"profiles.csv",run.DATA/"sources.csv")})
    print(json.dumps(REPORT,sort_keys=True,indent=2))


if __name__=="__main__":
    main()

