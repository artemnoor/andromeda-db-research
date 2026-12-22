from pathlib import Path
import tempfile,sys,time
from concurrent.futures import ThreadPoolExecutor
from helpers import DisposableCluster
import psycopg
import contract
with tempfile.TemporaryDirectory() as td:
 cluster=DisposableCluster(Path(td))
 try:
  cluster.start()
  with psycopg.connect(cluster.admin_dsn(),autocommit=True) as a, psycopg.connect(cluster.admin_dsn(),autocommit=True) as b, ThreadPoolExecutor(1) as pool:
   a.execute(Path(contract.__file__).with_name('review.sql').read_text(encoding="utf-8"))
   b.execute("set search_path=adm_test,pg_catalog")
   b.execute("set statement_timeout='5s'")
   def waiting(f):
    for i in range(100):
     if f.done(): raise AssertionError("parallel command ended before commit")
     if a.execute("SELECT %s=ANY(pg_blocking_pids(%s))",(a.info.backend_pid,b.info.backend_pid)).fetchone()[0]: return
     time.sleep(0.01)
    raise AssertionError("lock wait missing")
   def issue(q):
    try:return b.execute(q).fetchone()[0]
    except psycopg.errors.RaiseException as err:return err.diag.message_primary
   for i in range(1,13):
    a.execute(f"""insert into stream(id,grp,holder,last_release,head) values({i},{i},1,'old{i}','old{i}');insert into event values('old{i}',{i},null,'initial',1);""")
    a.execute(f"select prepare_case({i},{i},'planned')")
    w=f"select withdraw_once('k{i}',{i},1,'old{i}','approved')"
    r=f"select resolve_case({i},'certified','approved')"
    first,second,expected1,expected2=[(w,w,'released','duplicate'),(w,r,'released','blocked'),(r,w,'applied','stale_assignment')][i%3]
    with a.transaction():
     assert a.execute(first).fetchone()[0]==expected1
     f=pool.submit(issue,second)
     waiting(f)
    assert f.result()==expected2
    assert a.execute("select rev,holder,(select count(*) from event where stream_id=%s) from stream where id=%s",(i,i)).fetchone()==(1,i+100 if first==r else None,2)
   print("12 forced concurrent transactions: replay / withdrawal first / review first PASS")
 finally:
  cluster.stop()