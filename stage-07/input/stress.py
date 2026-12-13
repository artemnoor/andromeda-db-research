from heavy import *
import asyncio,asyncpg,random,gzip,math,statistics
from time import perf_counter as clock
def workload(s):
 if s=='A':
  core=""" from study_plans p
  join active_data_release a on a.release_id=p.release_id
  join educational_programs e on (e.release_id,e.id)=(a.release_id,p.program_id)
  join directions d on (d.release_id,d.id)=(a.release_id,e.direction_id)
  join curriculum_items i on (i.release_id,i.study_plan_id)=(a.release_id,p.id) """
  source="""select u.name,e.field_path,e.claim,d.requested_url,e.locator->>'locator'
  from active_data_release a join universities u on a.release_id=u.release_id
  join university_evidence b on (u.release_id,u.id)=(b.release_id,b.university_id)
  join source_evidence e on (b.release_id,b.evidence_id)=(e.release_id,e.id)
  join source_artifacts d on (e.release_id,e.source_artifact_id)=(d.release_id,d.id)
  where u.external_key='lab/'||$1::int||'/'||$2::text"""
  edit="""update source_evidence set locator=jsonb_set(locator,'{locator}',to_jsonb($2::text))
  where release_id=(select release_id from active_data_release) and external_key='lab/9000/'||$1::text returning locator->>'locator'"""
 else:
  core=""" from catalog.plan p join catalog.program e on e.id=p.program_id
  join catalog.direction d on d.id=e.direction_id join catalog.line i on i.plan_id=p.id """
  source="select name,kind,observation,url,locator from classic.card where namespace=$1 and code=$2"
  edit="""update classic.observation o set locator=$2 from classic.university u
  where u.id=o.university_id and u.namespace=9000 and u.code=$1 returning locator"""
 return ['select d.code,e.code,e.name,p.external_key,i.ordinal,i.discipline_name,i.semester,i.hours,i.credits'+core+'where p.external_key=$1 order by i.ordinal',
 'select p.external_key,i.semester,count(*),sum(i.hours)'+core+'where p.external_key=any($1::text[]) group by 1,2 order by 1,2',
 source,edit,'select d.code,count(*),sum(i.hours)'+core+'group by 1 order by 1']
def prepare(db):
 with link(db) as c:
  stage(c)
  for s in 'AB':
   if not c.execute("select count(*) from classic.university where namespace=9000").fetchone()[0]:load(c,s,9000,1,'first')
   load(c,s,9000,1,'repeat')
  keys=[x[0] for x in c.execute('select external_key from catalog.plan order by 1')]
  assert len(keys)==15200 or db=='isolated'
  for s in 'AB':
   q=workload(s)
   for op,args in [(0,[keys[0]]),(1,[keys[:3]]),(2,[4000,'W50']),(4,[])]:
    sql=q[op]
    for j in [1,2]:sql=sql.replace('$'+str(j),'%s')
    plan=c.execute('explain (analyze,buffers,format json) '+sql,args).fetchone()[0]
    Path(f'plans/{db}_{s}_{op}.json').write_text(json.dumps(plan,indent=2))
    print(s,op,plan[0]['Execution Time'],flush=True)
  return keys
async def stress(db,keys):
 out=Path('stress_'+db);out.mkdir(exist_ok=True)
 ranges=list(extra())
 # Expected results for every real source card; curriculum answers derived independently from the original release.
 with link() as c:
  gold={r[0]:[] for r in c.execute('select external_key from study_plans')}
  for row in c.execute(workload('A')[0].replace('where p.external_key=$1','')):
   gold[row[3]].append(row)
  assert len(gold)==152 and sum(map(len,gold.values()))==14165
 def ref(k):
  real=k.split('/',2)[-1] if k.startswith('syn/') else k
  return [(*r[:3],k,*r[4:]) for r in gold[real]]
 def make(n,seed):
  rng=random.Random(seed)
  jobs=[]
  for j in range(n):
   op=[0,0,0,0,1,1,1,2,2,3][j%10]
   if op==0:
    k=rng.choice(keys);args=(k,);exp=ref(k)
   if op==1:
    subset=sorted(rng.sample(keys,3));args=(subset,);exp=[]
    for k in subset:
     by={}
     for row in ref(k):by.setdefault(row[6],[]).append(row[7])
     for sem in sorted(by,key=lambda v:v if v!=None else 999):exp.append((k,sem,len(by[sem]),sum(by[sem])))
   if op==2:
    ns,k,name,url,kind,obs,loc,*_=rng.choice(ranges)
    args=(ns,k);exp=[(name,kind,obs,url,loc)]
   if op==3:
    v=f'{seed}:{j}';args=(rng.choice(OBS)['key'],v);exp=[(v,)]
   jobs.append((op,args,exp))
  return jobs
 async def worker(con,idx,clients,jobs,side,rows):
  sql=workload(side)
  for j in range(idx,len(jobs),clients):
   op,args,exp=jobs[j];start=clock()
   try:
    got=await con.fetch(sql[op],*args,timeout=10)
    dur=1000*(clock()-start)
    status='ok' if got==exp else 'mismatch'
    if status!='ok' and not any(r[-1]!='ok' for r in rows):print('mismatch',side,op,str(args)[:150],str(got)[:180],str(exp)[:180],flush=True)
   except Exception as e:
    dur=1000*(clock()-start);status=type(e).__name__
    if not any(r[-1]!='ok' for r in rows):print(str(e)[:190],flush=True)
   rows.append((j,op,round(dur,4),status))
 async def run(clients,jobs,side,rep):
  name=f'{side}_{clients}_{rep}'
  if (out/(name+'.json')).exists():return
  conns=await asyncio.gather(*(asyncpg.connect(database=db) for _ in range(clients)))
  assert await conns[0].fetchval('show cluster_name')=='andromeda_stage4'
  async def batch(items):
   rows=[];t=clock()
   await asyncio.gather(*(worker(c,i,clients,items,side,rows) for i,c in enumerate(conns)))
   return rows,clock()-t
  warm,_=await batch(jobs[:max(clients*10,100)])
  assert all(r[-1]=='ok' for r in warm)
  rows,t=await batch(jobs)
  await asyncio.gather(*(c.close() for c in conns))
  assert len(rows)==len(jobs)
  data=dict(side=side,clients=clients,rep=rep,n=len(rows),seconds=t,throughput=len(rows)/t,errors=sum(r[-1]!='ok' for r in rows),op={})
  for j,op in enumerate(('lines','3plans','source','write','all')):
   ls=sorted(r[2] for r in rows if r[1]==j or j==4)
   data['op'][op]={str(p):ls[math.ceil(p*len(ls)/100)-1] for p in (50,95,99,100)}
  print(name,round(data['throughput']),data['errors'],data['op']['all'],flush=True)
  with gzip.open(out/(name+'.csv.gz'),'wt') as f:
   f.write('request,operation,ms,status\n')
   for row in sorted(rows):f.write(','.join(map(str,row))+'\n')
  (out/(name+'.json')).write_text(json.dumps(data,indent=2))
 for rep in range(1,4 if db=='heavy' else 2):
  for clients in ([1,8,32] if db=='heavy' else [4]):
   jobs=make(6000 if db=='heavy' else 120,clients*100+rep)
   for side in ('AB' if rep%2 else 'BA'):await run(clients,jobs,side,rep)
if __name__=='__main__':
 db=sys.argv[1] if len(sys.argv)>1 else 'heavy'
 assert db in ['heavy','isolated']
 asyncio.run(stress(db,prepare(db)))