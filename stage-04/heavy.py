from pilot import *
import re
def parse_rows(file):
 return [json.loads(row) for row in Path(file+'.jsonl').read_text(encoding='utf8').splitlines()]
def extra():
 for year in (2024,2025):
  for j,r in enumerate(parse_rows('monitor'+str(year)),1):
   yield year,'M'+str(j),r['name'],r['source'],'monitor',r['city'] or r['region'],r['region']+' · '+r['external_id'],'source year only',r
 for j,r in enumerate(parse_rows('open_bmstu'),1):
  yield 3000,'D'+str(j),'МГТУ',r['url'],'profile',r['direction'],r['profile'],'catalog only',r
 for r in parse_rows('world'):
  yield 4000,'W'+str(r['row']),r['name'],'https://github.com/Hipo/university-domains-list','domain',r['country'],', '.join(r['domains']),'directory record only',r
def ingest(c):
 setup(c);stage(c)
 # Keep source rows separate. A site, branch or profile may repeat in different contexts.
 rows=list(extra())
 c.execute('create temp table intake(ns int,k text,name text,url text,kind text,obs text,loc text,bound text,val jsonb)')
 with c.cursor().copy('copy intake from stdin') as cp:
  for row in rows:cp.write_row((*row[:-1],Jsonb(row[-1])))
 for ns, in c.execute('select distinct ns from intake order by 1').fetchall():
  c.execute('truncate inp')
  count=c.execute('insert into inp select k,name,url,null,kind,obs,loc,bound,val from intake where ns=%s',(ns,)).rowcount
  c.execute('analyze inp')
  for side in 'AB':
   for act in ['first','repeat']:
    t=time.perf_counter()
    n=load(c,side,ns,1,act)
    print(ns,side,act,count,n,round(time.perf_counter()-t,4),flush=True)
 comp="""with left_side as (
 select u.external_key as k,u.name,d.requested_url,e.field_path,e.claim,e.locator->>'locator',e.locator->>'boundary',e.locator->'value'
 from universities u join university_evidence a on u.id=a.university_id join source_evidence e on a.evidence_id=e.id join source_artifacts d on e.source_artifact_id=d.id where u.external_key like 'lab/%'
 ),right_side as (select 'lab/'||namespace||'/'||code,name,url,kind,observation,locator,boundary,typed_value from classic.card)
 select count(*) from ((table left_side except all table right_side) union all (table right_side except all table left_side)) q"""
 assert c.execute(comp).fetchone()[0]==0
 print('matched external',len(rows),flush=True)
def replicate(c,n):
 tables={'universities':None,'directions':'university_id','educational_programs':'direction_id','study_plans':'program_id','curriculum_items':'study_plan_id'}
 for table,fk in tables.items():
  t=time.perf_counter()
  cols=[x[0] for x in c.execute('select * from public.'+table+' limit 0').description]
  expr=[]
  for key in cols:
   if key in ['id',fk]:expr.append("md5(g::text||':'||r."+key+"::text)::uuid")
   elif key=='external_key':expr.append("'syn/'||g||'/'||r.external_key")
   elif key=='official_code':expr.append("null::varchar")
   else:expr.append('r.'+key)
  c.execute('create temp table orig as table public.'+table)
  for start in range(1,n,5):
   c.execute('insert into public.'+table+' select '+','.join(expr)+f' from orig r cross join generate_series({start},{min(n-1,start+4)}) g')
  c.execute('drop table pg_temp.orig')
  print('replicated',table,n,round(time.perf_counter()-t,3),flush=True)
def build(name,n):
 clone(name)
 with link(name) as c:
  replicate(c,n)
  c.execute('analyze')
  t=time.perf_counter()
  c.execute(Path('classic.sql').read_text(encoding='utf8'))
  print('projection',time.perf_counter()-t,flush=True)
  c.execute('analyze')
  sizes={}
  for table in ['universities','directions','educational_programs','study_plans','curriculum_items','catalog.university','catalog.direction','catalog.program','catalog.plan','catalog.line']:
   sizes[table]=c.execute(f"select count(*),pg_total_relation_size('{table}'),pg_indexes_size('{table}') from {table}").fetchone()
  assert sizes['curriculum_items'][0]==sizes['catalog.line'][0]==14165*n
  Path(name+'_sizes.json').write_text(json.dumps(sizes,indent=2))
  ingest(c)
  c.execute('analyze')
  print('size',c.execute('select pg_database_size(current_database())').fetchone()[0])
if __name__=='__main__':build('heavy',100)