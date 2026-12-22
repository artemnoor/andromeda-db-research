"""End-to-end Stage 05.2.1 acceptance. Only temporary local Docker clusters."""
import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
from pathlib import Path
import sys

from psycopg.types.json import Jsonb
import debit as d
import ledger as l
import run
import shared
import sdk_check

ROOT=Path(__file__).resolve().parent
scalar=run.scalar
report={}


def submit(db,args):
    k,st,plan,goal=args
    body=Jsonb([dict(p=p,t=t,b=b) for p,t,b in plan])
    return scalar(db,"select allocation.activate8(%s,%s,%s,%s::bigint[])",(k,Jsonb(st),body,goal))


def seed(db,k,counts=(0,0,0),floor=True):
    # Two distinct contests draw from one seat. The first is deliberately
    # loaded with a weaker candidate. Every admissible candidate has one basis.
    d.fixture(db,k,{1:[2],2:[1]},[(1,2,1,290,0),(2,1,1,260,0)],{1:1},
              {1:(1,1),2:(1,1)},{1:1},[(1,1,{(1,2,1),(2,1,1)})] if floor else [])
    db.execute("insert into baseline7 select c,p,consent,prefs from applicant where c=%s",(k,))
    db.execute("insert into resource7(id,category,capacity,reusable) values (%s,'seat',1,true)",(k,))
    for p,t in [(1,2),(2,1)]:
        db.execute("insert into identity7 values(%s,%s,%s)",(k,p,p))
        db.execute("insert into need7 values(%s,%s,%s,1,%s)",(k,p,t,k))
    for ch,n in zip(shared.CHANNELS,counts,strict=True):
        db.execute("insert into manifest8 values(%s,%s,%s)",(k,ch,n))
        for kind,key,who in (("application","X",2),("application","Y",1),
                             ("event","E",10),("event","F",11)):
            db.execute("""insert into original_binding7 values (%s,%s,%s,%s,
                '[2026-08-01 00:00Z,2026-08-02 00:00Z)',%s,'fixture')""",(k,ch,kind,key,who))


def move(a,k,z,domain="application",target=None):
    if target is None:
        target=1 if domain=="application" else 12
    return scalar(a,"""select allocation.revise8(%s,%s,%s,'portal',%s,
        '[2026-08-01 09:00Z,2026-08-01 11:00Z)',%s,%s,'approved test case')""",
        (k,z,domain,"X" if domain=="application" else "E",2 if domain=="application" else 10,target))


def active(db,k):
    return db.execute("select p,t from active7 where c=%s order by p",(k,)).fetchall()


def cases(db,a,b):
    for k in (900,910,920,930,940,950,960):
        seed(db,k,(0,1,0) if k!=950 else (0,1,1))
    l.roles(a,"intake6")
    l.roles(b,"release8")
    msg={"consent":False,"vc":0}
    assert submit(b,l.prepare(db,900))=="input_gap"
    for k in (900,910,920,930,940,950,960):
        d.send(a,d.packet(k,"portal",1,"X","E",msg),"applied")
        if k==950:
            d.send(a,d.packet(k,"mail",1,"X","E",msg),"mirror")
        assert submit(b,l.prepare(db,k))=="published"
        assert active(db,k)==[(1,2)]
    d.fail(lambda:move(a,900,901),"42501")
    l.roles(a,"correction7")
    assert move(a,900,901)=="prepared"
    assert move(a,900,901)=="duplicate"
    assert move(a,900,902)=="conflict"
    assert scalar(db,"select count(*) from binding where c=901 and src='portal' and external_id='X'")==3
    assert [r[0] for r in db.execute("""select target from binding where c=901 and src='portal'
        and external_id='X' order by lower(valid)""")]==[2,1,2]
    args=l.prepare(db,901)
    assert args[2]==[(2,1,1)]
    assert submit(b,(901,args[1],[],[0]*4))=="not_certified"
    assert active(db,900)==[(1,2)] and not active(db,901)
    assert not scalar(db,"select count(*) from refund7 where c=900")
    assert not scalar(db,"select count(*) from outcome8 where c=901")
    l.roles(a,"release8")
    d.race(db,a,b,"concurrent_successor",lambda:l.require(submit(a,args),"published"),
           lambda:submit(b,args),"closed")
    assert active(db,901)==[(2,1)] and not active(db,900)
    assert scalar(db,"select p from debit where c=900")==1
    assert scalar(db,"select used from resource7 where id=900")==1
    assert scalar(db,"select count(*) from movement7 where r=900")==3
    l.roles(a,"correction7")
    assert move(a,910,911,"event")=="prepared"
    assert scalar(db,"select e from applied where c=911")==12
    assert scalar(db,"select e from applied where c=910")==10
    assert submit(b,l.prepare(db,911))=="published"
    assert move(a,920,921)=="prepared"
    # A closed parent's late dispute must invalidate an approved successor.
    l.roles(a,"intake6")
    d.send(a,d.packet(920,"portal",2,"X","F",msg),"review_after_close")
    assert submit(b,l.prepare(db,921))=="source_changed"
    assert active(db,920)==[(1,2)]
    l.roles(a,"correction7")
    assert move(a,930,931)=="prepared"
    args=l.prepare(db,931)
    l.roles(a,"release8")
    d.race(db,a,b,"rollback_successor",lambda:l.require(submit(a,args),"published"),
           lambda:submit(b,args),"published",True)
    assert scalar(db,"select count(*) from outcome8 where previous=930")==1
    l.roles(a,"correction7")
    assert move(a,940,941,target=99)=="invalid_correction"
    d.fail(lambda:move(a,950,951),"P0001")
    assert not scalar(db,"select count(*) from batch where c=951")
    assert active(db,950)==[(1,2)]
    # Reversing the approved correction creates a third release.
    assert move(a,960,961)=="prepared"
    assert submit(b,l.prepare(db,961))=="published"
    assert scalar(a,"""select allocation.revise8(961,962,'application','portal','X',
        '[2026-08-01 09:00Z,2026-08-01 11:00Z)',1,2,'second decision')""")=="prepared"
    assert submit(b,l.prepare(db,962))=="published"
    assert active(db,962)==[(1,2)] and not active(db,961)
    assert scalar(db,"select count(*) from current8")==7
    report["current"]=[r[0] for r in db.execute("select c from current8 order by c")]


def returns(db,a,b):
    seed(db,970)
    seed(db,980,(0,1,0))
    l.roles(a,"intake6")
    d.send(a,d.packet(980,"portal",1,"X","E",{"consent":False,"vc":0}),"applied")
    for k in (970,980):
        assert submit(b,l.prepare(db,k))=="published"
        assert active(db,k)==[(1,2)]
    l.roles(a,"registrar7")
    for k in (970,980):
        def withdraw():
            return scalar(a,"select allocation.withdraw8(%s,%s,1,'2026-08-01 11:00Z','signed test')",
                          (k,k+1))
        assert withdraw()=="prepared" and withdraw()=="duplicate"
        assert not active(db,k)
        assert scalar(db,"select deficit from quota_gap8 where c=%s",(k,))==1
    assert submit(b,l.prepare(db,971))=="published"
    assert active(db,971)==[(2,1)]
    assert submit(b,(981,l.stamp(db,981),[],[0]*4))=="infeasible"
    assert db.execute("select * from quota_gap8").fetchall()==[(980,1,1)]
    assert scalar(db,"select used from resource7 where id=980")==0
    report["returns"]={"refilled":971,"vacancy":980,"infeasible":981}


def difficult(db,b):
    for k in (612,613,614,615):
        bounds=[] if k==612 else [(9,9,{(p,1,1) for p in range(1,10 if k==613 else 11)})]
        if k==615:
            bounds.append((1,2,{(1,1,1),(2,1,1)}))
        d.fixture(db,k,{p:[1] for p in range(1,19)},[(p,1,1,90,0) for p in range(1,19)],
            {1:9},{1:(1,9)},{1:9},bounds)
        db.execute("insert into manifest8 select %s,src,0 from adm.required_source",(k,))
    for k,expected in [(612,"ambiguous"),(613,"published"),(614,"ambiguous"),(615,"ambiguous")]:
        args=(k,l.stamp(db,k),[(p,1,1) for p in range(1,10)],[9,810,9,0])
        assert submit(b,args)==expected
        report[str(k)]=expected
    assert scalar(db,"select method from certificate7 where c=613")=="mandatory"
    assert not scalar(db,"select count(*) from debit where c in (612,614,615)")


def contention(db,connect):
    seed(db,990)
    args=l.prepare(db,990)
    start=Barrier(16,timeout=20)
    def worker(_):
        with connect() as client:
            client.execute("set jit=off")
            l.roles(client,"release8")
            start.wait()
            return submit(client,args)
    with ThreadPoolExecutor(16) as pool:
        statuses=list(pool.map(worker,range(16)))
    assert statuses.count("published")==1 and statuses.count("closed")==15
    assert active(db,990)==[(1,2)]
    assert scalar(db,"select count(*) from movement7 where r=990")==1
    report["contention"]={"connections":16,"published":1,"closed":15}


def snapshot(db):
    db.execute("set search_path=allocation,pg_catalog")
    db.execute("set jit=off")
    data={}
    for table in ("current8","outcome8","notice8","quota_gap8","sent8","request8","manifest8","certificate7",
                  "movement7","refund7","resource7","original_binding7","applied","active7",
                  "debit","packet","dispute","applicant","member","bound","offer"):
        data[table]=scalar(db,f"""select coalesce(jsonb_agg(to_jsonb(t) order by to_jsonb(t)),
                                '[]'::jsonb) from {table} t""")
    for row in data["certificate7"]:
        proof=scalar(db,"select proof7(%s)",(row["c"],))
        assert proof["plan"]==row["plan"] and proof["status"]=="candidate"
    for resource in data["resource7"]:
        totals=[x["delta"] for x in data["movement7"] if x["r"]==resource["id"]]
        assert sum(totals)==resource["used"]==(0 if resource["id"]==980 else 1)
    return shared.digest(data)


def main(product):
    with run.laboratory() as (cid,connect):
        with connect() as db,connect() as a,connect() as b:
            for conn in (db,a,b):
                conn.execute("set jit=off")
                conn.execute("set search_path=allocation,pg_catalog")
            shared.setup(db)
            for name in ("constraints","debit","ledger","release"):
                db.execute((ROOT/(name+".sql")).read_text(encoding="utf8"))
            cases(db,a,b)
            returns(db,a,b)
            difficult(db,b)
            contention(db,connect)
            report["current"]=[row[0] for row in db.execute("select c from current8 order by c")]
            l.roles(a,"relay8")
            events=a.execute("select code,amount,digest,kind,parent_code from queue8 order by code").fetchall()
            assert len(events)==19
            final={code:n for code,n,h,op,parent in events if code not in {e[4] for e in events}}
            assert sum(final.values())==scalar(db,"select count(*) from active7")==18
            assert final["w981"]==0
            report["terminal_events"]=final
            report["sdk"]=sdk_check.deliver(product,events)
            for k,_,h,_,_ in events:
                for value,result in [("wrong","mismatch"),(h,"ack"),(h,"duplicate")]:
                    assert scalar(a,"select allocation.confirm8(%s,%s)",(k,value))==result
            assert not scalar(a,"select count(*) from queue8")
            before=snapshot(db)
            db.execute("create database restored template template0")
        run.docker("exec",cid,"sh","-ec",
            "pg_dump -U postgres -Fc -f /tmp/r8.dump postgres && "
            "pg_restore -U postgres -e -d restored /tmp/r8.dump")
        with connect("restored") as restored:
            assert snapshot(restored)==before
    report.update(snapshot=before,postgres=run.REPORT["postgres"],restored=True,
                  races=d.REPORT["races"],files={f.name:hashlib.sha256(f.read_bytes()).hexdigest()
                     for f in ROOT.iterdir() if f.suffix in (".sql",".py",".toml")})
    print(json.dumps(report,indent=2,sort_keys=True))


if __name__=="__main__":
    main(sys.argv[1])
