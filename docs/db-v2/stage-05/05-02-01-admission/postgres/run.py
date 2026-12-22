"""Run against a disposable local PostgreSQL only. No external DSN."""
import csv
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import psycopg

if not __debug__:
    raise RuntimeError("Assertions required")
ROOT = Path(__file__).resolve().parent
DATA = ROOT.parent / "cross-check"
IMAGE = "postgres:16.15"
REPORT = {"races": [], "rejections": []}


def docker(*args, **kw):
    return subprocess.check_output(["docker", *args], timeout=60, **kw)


@contextmanager
def laboratory():
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").decode().strip()
    if not os.getenv("DOCKER_HOST", endpoint).startswith(("npipe://", "unix://")):
        raise RuntimeError("Local Docker only")
    password = secrets.token_hex(32)
    cid = docker("run", "--pull=never", "--rm", "-d", "--tmpfs", "/var/lib/postgresql/data",
                 "-p", "127.0.0.1::5432", "-e", "POSTGRES_PASSWORD", IMAGE,
                 env=dict(os.environ, POSTGRES_PASSWORD=password)).decode().strip()
    try:
        port = int(docker("port", cid, "5432/tcp").decode().strip().split(":")[-1])

        def connect(db="postgres"):
            return psycopg.connect(host="127.0.0.1", hostaddr="127.0.0.1", port=port,
                                   dbname=db, user="postgres", password=password,
                                   connect_timeout=3, autocommit=True,
                                   options="-c statement_timeout=12000 -c timezone=UTC")
        for _ in range(60):
            try:
                with connect() as db:
                    REPORT["postgres"] = scalar(db, "show server_version")
                break
            except psycopg.OperationalError:
                time.sleep(.35)
        else:
            raise RuntimeError("Container unavailable")
        assert REPORT["postgres"].startswith("16.15")
        yield cid, connect
    finally:
        docker("rm", "-f", cid)


def scalar(db, sql, args=()):
    return db.execute(sql, args).fetchone()[0]


def rows(name):
    with (DATA/name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load(db):
    db.execute("create role writer nologin")
    db.execute((ROOT/"schema.sql").read_text(encoding="utf8"))
    cur = db.cursor()
    cur.executemany("insert into source values (%s,%s)",
                    [(r["file"], r["sha256"]) for r in rows("sources.csv")
                     if r["file"] in ("i109.docx", "i123.docx")])
    cur.executemany("insert into profile values (%s,%s,%s,%s,'i109.docx')",
                    [(r["roster_row"], r["code"], r["title"],
                      "Управление разработкой компьютерных" if r["roster_row"]=="11"
                      else r["title"]) for r in rows("profiles.csv")])
    options = [tuple(r.values()) for r in rows("options.csv")]
    cur.executemany("insert into slot values (%s,%s,%s)", sorted({r[:3] for r in options}))
    cur.executemany("insert into alternative values (%s,%s,%s,%s,%s,%s,%s,'i123.docx',%s)",
                    [(*r, r[:2]==("15","4")) for r in options])
    counts = db.execute("""select (select count(*) from profile),
        count(distinct (profile,route)),count(distinct (profile,route,priority)),count(*),
        count(*) filter(where approved) from alternative""").fetchone()
    assert counts == (14,38,78,193,1)
    REPORT["catalog"] = dict(zip(("profiles","routes","slots","options","enabled"),counts))
    assert scalar(db, "select count(*) from profile where title<>original") == 1
    db.execute("""insert into edition
        select v.id,a.profile,a.route,a.priority,a.subject,a.channel,
               coalesce(v.threshold,a.lo),v.basis
        from alternative a join (values (1,4,null::int,'i123'),(2,4,70,'synthetic'),
             (3,6,40,'disabled')) v(id,route,threshold,basis) using(route) where a.profile=15""")
    db.execute("""insert into contest select i,1,1,1,'2026-08-01 12:00Z'
                  from generate_series(1,13) i;
                  insert into head(id) select id from contest""")
    assert scalar(db,"select minimum from edition where id=1")==40


def error(fn, expected):
    try:
        fn()
    except psycopg.Error as ex:
        code = ex.diag.message_primary if ex.sqlstate=="P0001" else ex.sqlstate
        assert code==expected, (code, expected)
        REPORT["rejections"].append(code)
        return code
    raise AssertionError(expected)


def event(c,n,key,kind,p=None,v=None,t="11:00"):
    return c,n,key,kind,p,v,"2026-08-01 "+t+"Z"


def send(db, args):
    return scalar(db,"select adm.submit(%s,%s,%s,%s,%s,%s,%s)",args)


def scenario(admin, a, b):
    # Negative control. Both sessions read the last free place before either commits.
    admin.execute("create table public.naive(person int primary key)")
    with a.transaction(), b.transaction():
        for db in (a,b):
            assert scalar(db,"select count(*) from public.naive")==0
        a.execute("insert into public.naive values(1)")
        b.execute("insert into public.naive values(2)")
    REPORT["unsafe_allocations_for_one_seat"]=scalar(admin,"select count(*) from public.naive")
    assert REPORT["unsafe_allocations_for_one_seat"]==2
    admin.execute("drop table public.naive")
    for db in (a,b):
        db.execute("set role writer")
    error(lambda:a.execute("select * from adm.journal"),"42501")
    error(lambda:a.execute("update adm.head set rev=7"),"42501")
    error(lambda:admin.execute("update edition set minimum=20"),"immutable")
    error(lambda:admin.execute("truncate outcome"),"immutable")

    def race(name, first, second, result="stale", rollback=False, register=False):
        with ThreadPoolExecutor(1) as pool:
            try:
                a.execute("begin")
                if register:
                    a.execute("select adm.register_withdrawal(%s,%s,%s,%s)",
                              (first[0],first[2],first[4],first[6]))
                else:
                    assert send(a,first)==first[1]+1
                task = pool.submit(send,b,second)
                deadline = time.monotonic()+6
                while not scalar(admin,"select %s=any(pg_blocking_pids(%s))",
                                 (a.info.backend_pid,b.info.backend_pid)):
                    assert time.monotonic()<deadline and not task.done(), name
                    time.sleep(.01)
            finally:
                a.execute("rollback" if rollback else "commit")
            if isinstance(result,str):
                error(task.result,result)
            else:
                assert task.result()==result
        REPORT["races"].append(dict(name=name,blocked=True,second=result,rollback=rollback))

    def winners(c):
        return [r[0] for r in admin.execute("""select person from outcome join head using(id,rev)
                where id=%s and reason='selected' order by person""",(c,))]

    for c,x,y in [(1,50,80),(2,80,50)]:
        second=event(c,0,"B","score",y,y)
        race("last_seat_"+str(x),event(c,0,"A","score",x,x),second)
        assert send(b,event(c,1,"B","score",y,y))==2
        assert winners(c)==[80]
    dup=event(3,0,"same","move",None,1)
    race("duplicate",dup,dup,1)
    error(lambda:send(b,event(3,1,"same","move",None,-1)),"request_conflict")
    error(lambda:send(b,event(3,1,"empty","move",None,1)),"unavailable")
    race("rollback",event(4,0,"abort","score",1,95),event(4,0,"keep","score",2,41),1,True)
    assert winners(4)==[2]
    race("transfer_vs_score",event(5,0,"win","score",3,40),event(5,0,"move","move",None,-1))
    error(lambda:send(b,event(5,1,"move","move",None,-1)),"unavailable")
    race("two_transfers",event(6,0,"x","move",None,1),event(6,0,"y","move",None,1))
    error(lambda:send(b,event(6,1,"y","move",None,1)),"unavailable")
    send(a,event(7,0,"base","score",1,55))
    race("publish_vs_score",event(7,1,"new","publish",None,2),event(7,1,"s","score",2,65))
    send(b,event(7,2,"s","score",2,65))
    assert winners(7)==[]
    error(lambda:send(a,event(7,3,"disabled","publish",None,3)),"unapproved")
    send(a,event(7,3,"back","publish",None,1))
    assert winners(7)==[2]
    assert send(a,event(7,0,"base","score",1,55))==1
    error(lambda:send(a,event(7,1,"old","refresh")),"stale")
    send(a,event(8,0,"base","score",1,70))
    race("withdraw_vs_close",event(8,1,"w","withdraw",1,t="11:59:59"),
         event(8,1,"close","close",t="12:00"))
    error(lambda:send(b,event(8,2,"late","score",2,80,"11:59")),"late")
    error(lambda:send(b,event(8,2,"boundary","score",2,80,"12:00")),"cutoff")
    send(b,event(8,2,"close","close",t="12:00"))
    assert not winners(8)
    send(a,event(9,0,"base","score",1,70))
    race("close_vs_withdraw",event(9,1,"close","close",t="12:00"),
         event(9,1,"w","withdraw",1,t="11:59:59"))
    error(lambda:send(b,event(9,2,"w","withdraw",1,t="11:59:59")),"closed")
    assert winners(9)==[1]
    send(a,event(10,0,"base","score",1,80))
    race("exclusive_right",event(10,1,"first","use_right",1,1),
         event(10,1,"second","use_right",1,2))
    send(a,event(10,2,"edition","publish",None,2))
    error(lambda:send(b,event(10,3,"second","use_right",1,2)),"23505")
    race("cancel_vs_refresh",event(10,3,"cancel","cancel",1),event(10,3,"r","refresh"))
    assert not winners(10)
    send(b,event(10,4,"appeal","score",1,70))
    assert winners(10)==[1]
    send(a,event(11,0,"x","score",1,60))
    send(a,event(11,1,"y","score",2,60))
    assert winners(11)==[]
    error(lambda:send(b,event(11,2,"freeze","close",t="12:00")),"unresolved_tie")
    send(b,event(11,2,"add","move",None,1))
    assert winners(11)==[1,2]
    error(lambda:send(a,event(12,0,"bad","score",1,101)),"23514")
    send(a,event(12,0,"ok","score",1,39))
    assert not winners(12)
    error(lambda:admin.execute("delete from outcome"),"immutable")
    send(a,event(13,0,"base","score",1,70))
    withdrawal=event(13,1,"w","withdraw",1,t="11:59:59")
    race("receipt_vs_close",withdrawal,event(13,1,"close","close",t="12:00"),
         result="pending_receipt",register=True)
    error(lambda:send(b,event(13,1,"w","refresh")),"pending_receipt")
    assert send(b,withdrawal)==2
    assert send(a,event(13,2,"close","close",t="12:00"))==3
    assert not winners(13)
    error(lambda:a.execute("""select adm.register_withdrawal(13,'later',1,
                              '2026-08-01 11:59:59Z')"""),"receipt_rejected")

def replay(db):
    db.execute("set search_path=adm,pg_catalog")
    assert not scalar(db,"""select count(*) from receipt r where not exists
        (select from journal j where j.id=r.id and j.request=r.request and
        j.op='withdraw' and j.person=r.person and j.instant=r.instant)""")
    assert scalar(db,"select count(*) from receipt")==1
    assert db.execute("select id,minimum from edition order by id").fetchall()==[(1,40),(2,70),(3,40)]
    data = []
    versions = {1:40,2:70}
    for c,rev in db.execute("select id,rev from head order by id"):
        seats = edition = 1
        withdrawn, scores = set(), {}
        history = db.execute("""select rev,op,person,val,edition,main,reserve,request,instant,engine
                                from journal where id=%s order by rev""",(c,)).fetchall()
        assert len(history)==rev
        for n,row in enumerate(history,1):
            seq,op,p,v,actual,main,reserve,*_ = row
            if op=="publish":
                edition=v
            elif op=="move":
                seats+=v
            elif op=="withdraw":
                withdrawn.add(p)
            elif op in ("score","cancel"):
                scores[p]=v
            assert (seq,actual,main,reserve)==(n,edition,seats,2-seats)
            eligible = [s for i,s in scores.items()
                        if i not in withdrawn and s is not None and s>=versions[edition]]
            expected=[]
            for i,s in sorted(scores.items()):
                if i in withdrawn:
                    reason="withdrawn"
                elif s is None:
                    reason="cancelled"
                elif s<versions[edition]:
                    reason="below"
                elif sum(x>s for x in eligible)>=seats:
                    reason="waiting"
                elif sum(x>=s for x in eligible)>seats:
                    reason="tie"
                else:
                    reason="selected"
                expected.append((i,s,reason))
            stored=db.execute("""select person,score,reason from outcome where id=%s and rev=%s
                                 order by person""",(c,n)).fetchall()
            calculated=db.execute("select * from rank_v1(%s,%s) order by person",(c,n)).fetchall()
            assert stored==calculated==expected,(c,n,stored,calculated,expected)
            data.append([c,row,stored])
    assert len(data)==scalar(db,"select count(*) from journal")
    return json.dumps(data,default=str,separators=(",",":")).encode()


def main():
    with laboratory() as (cid,connect):
        with connect() as admin, connect() as a, connect() as b:
            with admin.transaction():
                load(admin)
            scenario(admin,a,b)
            original=replay(admin)
            admin.execute("create database restored template template0")
        docker("exec",cid,"sh","-ec",
               "pg_dump -U postgres -Fc -f /tmp/lab.dump postgres && "
               "pg_restore -U postgres -e -d restored /tmp/lab.dump")
        with connect("restored") as restored:
            assert original==replay(restored)
            # A deliberately changed evaluator in the disposable restored copy must be detected.
            restored.execute("""create or replace function adm.rank_v1(c int,n int)
                returns table(person int,score int,reason text) language sql stable
                as 'select 1,1,''selected''::text where false'""")
            try:
                replay(restored)
            except AssertionError as mismatch:
                assert mismatch.args[0][:2]==(1,1)
                REPORT["engine_drift_detected"]=True
            else:
                raise AssertionError("engine drift missed")
    records=json.loads(original)
    REPORT.update(revisions=len(records), decisions=sum(len(r[2]) for r in records),
                  driver=psycopg.__version__, image=IMAGE,
                  restored_equal=True, trace_sha256=hashlib.sha256(original).hexdigest(),
                  history=records,
                  files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                         (ROOT/"schema.sql",ROOT/"run.py",DATA/"profiles.csv",
                          DATA/"options.csv",DATA/"sources.csv")})
    print(json.dumps(REPORT,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
