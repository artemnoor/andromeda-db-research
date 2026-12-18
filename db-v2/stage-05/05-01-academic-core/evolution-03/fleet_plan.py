"""Private selectors diagnostic, same public writes as fleet without receipts for bulk data."""
import json
import time
import re
from fleet import H, local, populate


def collect(node):
    yield [node['Node Type'], node.get('Relation Name','-'), node.get('CTE Name','-'),
           node.get('Actual Loops',0),node.get('Actual Rows',0),node.get('Rows Removed by Join Filter',0),
           node.get('Temp Read Blocks',0),node.get('Temp Written Blocks',0),node.get('Actual Total Time',0)]
    for child in node.get('Plans',[]):
        yield from collect(child)


def benchmark(c,oid,body):
    for settings in ('','jit=off',"work_mem='64MB'",'enable_mergejoin=off','enable_nestloop=off','enable_hashjoin=off'):
        with c.transaction():
            if settings:
                c.execute('set local '+settings)
            start = time.perf_counter()
            c.execute('select * from pub._selection(%s,\'academic\',current_date,now())',(oid,)).fetchall()
            cold = time.perf_counter()-start
            start = time.perf_counter()
            result = c.execute('select * from pub._selection(%s,\'academic\',current_date,now())',(oid,)).fetchall()
            elapsed = time.perf_counter()-start
            assert len(result)==85
            trace = c.execute("explain (analyze,buffers,format json) "+body).fetchone()[0][0]
            nodes = list(collect(trace["Plan"]))
            print(json.dumps(dict(settings=settings,cold=round(1000*cold,2),warm=round(elapsed*1000,2),
                                  sql=trace["Execution Time"],jit=trace.get("JIT",{}).get("Timing",{}),
                                  top=sorted(nodes,key=lambda x:x[8]*x[3],reverse=True)[:12],
                                  filtered=sorted(nodes,key=lambda x:x[5]*x[3],reverse=True)[:3])),flush=True)


def run(db):
    H.record_receipts_for_refs = lambda *a,**kw:0
    orgs = []
    with db.admin(autocommit=True) as c:
        assert c.execute("show server_version_num").fetchone()[0]=='160012'
        for i in range(1,31):
            o,_ = populate(db,i,151 if i==2 else 10*((i-1)%5+1))
            orgs.append(o)
            if i%5==0:
                print(json.dumps(dict(progress=i)),flush=True)
        c.execute('analyze')
        oid = orgs[0]['org_id']
        def body():
            src = c.execute("select prosrc from pg_proc where oid='pub._selection(uuid,text,date,timestamptz)'::regprocedure").fetchone()[0]
            for k,v in [('ch',"'academic'::text"),('org',f"'{oid}'::uuid"),('v','current_date'),('k','now()')]:
                src = re.sub(r'\b'+k+r'\b',v,src)
            return src
        benchmark(c,oid,body())
        c.execute('ALTER FUNCTION pub.entry_references(text,uuid) ROWS 4; DISCARD PLANS;')
        benchmark(c,oid,body())
        c.execute("""DO $$ BEGIN EXECUTE replace(pg_get_functiondef('pub._selection(uuid,text,date,timestamptz)'::regprocedure),'WHERE s.kind=x.kind','WHERE s.supersedes_version_id IS NOT NULL AND s.kind=x.kind'); END $$; DISCARD PLANS;""")
        benchmark(c,oid,body())


if __name__=='__main__':
    env=local()
    try:
        run(env.new_db())
    finally:
        env.close()
