import time,os,json,hashlib,sys,psycopg,psutil
from pathlib import Path
from psycopg.types.json import Jsonb
DATA=json.loads(next(Path('.').glob('*3*.json')).read_text(encoding='utf8'))
OBS=DATA['observations']
Q=list(DATA['queries_by_target'].values())
OPS=('card','search','compare')
def link(name='academic_data_test'):
 c=psycopg.connect(dbname=name,autocommit=True)
 assert c.execute("show cluster_name").fetchone()==('andromeda_stage4',)
 return c
def clone(name):
 with link('postgres') as c:
  assert name in ['pilot100','pilot1000','heavy','cost','isolated']
  c.execute(f'create database {name} template academic_data_test')
def setup(c):
 c.execute(Path('pilot.sql').read_text(encoding='utf8'))
def stage(c):
 c.execute("create temp table inp(k text primary key,name text,url text,digest text,kind text,obs text,loc text,bound text,val jsonb)")
 c.cursor().executemany('insert into inp values(%s,%s,%s,%s,%s,%s,%s,%s,%s)',[(i['key'],i['name'],i['source'],i.get('snapshot_sha256'),i['kind'],i['observation'],i['locator'],i['boundary'],Jsonb(i['value'])) for i in OBS])
def load(c,side,ns,num,action):
 # Inputs remain identical across both architectures. Edited locators are confined to the cost experiment.
 src=f"""select inp.*,g,('lab/'||g||'/'||k) as x,release_id as r from inp cross join generate_series({ns},{ns+num-1}) g cross join active_data_release"""
 with c.transaction():
  c.execute('create temp table tmp on commit drop as '+src)
  if action=='change':
   if side=='A':
    return c.execute("""update source_evidence e set locator=jsonb_set(e.locator,'{locator}',to_jsonb(t.loc||' v2'))
       from tmp t where t.k='U16' and e.release_id=t.r and e.external_key=t.x""").rowcount
   return c.execute("""update classic.observation o set locator=t.loc||' v2'
       from tmp t join classic.university u on (t.g,t.k)=(u.namespace,u.code)
       where t.k='U16' and o.university_id=u.id""").rowcount
  if side=='A':
   sqls=["""insert into universities(id,release_id,external_key,name) select gen_random_uuid(),r,x,name from tmp""",
   """insert into source_artifacts(id,release_id,external_key,requested_url,sha256,storage_status)
      select gen_random_uuid(),r,x,url,digest,'metadata_only' from tmp""",
   """insert into source_evidence(id,release_id,external_key,source_artifact_id,field_path,claim,locator,verification_status)
      select gen_random_uuid(),r,x,d.id,kind,obs,jsonb_build_object('locator',loc,'value',val,'boundary',bound),'unverified'
      from tmp t join source_artifacts d on (d.release_id,d.external_key)=(t.r,t.x)""",
   """insert into university_evidence(id,release_id,external_key,university_id,evidence_id)
      select gen_random_uuid(),r,x,u.id,e.id from tmp t
      join universities u on (u.release_id,u.external_key)=(t.r,t.x)
      join source_evidence e on (e.release_id,e.external_key)=(t.r,t.x)"""]
  else:
   sqls=["insert into classic.university(namespace,code,name) select g,k,name from tmp",
    "insert into classic.document(namespace,code,url,digest) select g,k,url,digest from tmp",
    """insert into classic.observation select u.id,d.id,kind,obs,loc,bound,val from tmp t
      join classic.university u on (u.namespace,u.code)=(g,k)
      join classic.document d on (d.namespace,d.code)=(g,k)"""]
  expected_rows=c.execute('select count(*) from tmp').fetchone()[0]
  for sql in sqls:
   n=c.execute(sql+' on conflict do nothing').rowcount
   assert n==(0 if action=='repeat' else expected_rows),(sql,n)
  return n
def queries(side):
 if side=='A':
  sel="""select right(u.external_key,3) as code,u.name,d.requested_url as url,e.field_path as kind,e.claim as observation,
   e.locator->>'locator' as locator,e.locator->>'boundary' as boundary,e.locator->'value' as typed_value
   from active_data_release a join universities u on u.release_id=a.release_id
   join university_evidence l on (u.release_id,u.id)=(l.release_id,l.university_id)
   join source_evidence e on (l.release_id,l.evidence_id)=(e.release_id,e.id)
   join source_artifacts d on (e.release_id,e.source_artifact_id)=(d.release_id,d.id)
   where u.external_key=any(array(select 'lab/'||$1::int||'/'||x from unnest($2::text[]) x))"""
 else:
  sel="select code,name,url,kind,observation,locator,boundary,typed_value from classic.card where namespace=$1::int and code=any($2::text[])"
 search="""with cards as ("""+sel+"""), scores as (
 select code,name,observation,(select count(*) from unnest($3::text[]) term where
 strpos(lower(translate(name||' '||locator||' '||observation,'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ','абвгдеёжзийклмнопрстуфхцчшщъыьэюя')),term)>0) score from cards)
 select * from scores where score>0 order by score desc,code limit 3"""
 return [sel,search,sel+' order by code']
def item(i):
 b,j=divmod(i,10)
 if j<5:return 0,([OBS[(b*5+j)%23]['key']],)
 if j<8:return 1,([x['key'] for x in OBS],Q[(b*3+j-5)%16].lower().split())
 return 2,(['U05','U21','U22'],)
def expected(op,args):
 if op==1:
  vals=[(x['key'],x['name'],x['observation'],sum(w in (' '.join(x[k] for k in ['name','locator','observation'])).lower() for w in args[1])) for x in OBS]
  return sorted([x for x in vals if x[-1]],key=lambda x:(-x[-1],x[0]))[:3]
 return [tuple(x[k] for k in ('key','name','source','kind','observation','locator','boundary','value')) for x in OBS if x['key'] in args[0]]
def init(size):
 name=f'pilot{size}'
 clone(name)
 with link(name) as c:
  setup(c);stage(c)
  for side in 'AB':
   t=time.perf_counter();print(name,side,load(c,side,1,size,'first'),time.perf_counter()-t,flush=True)
  c.execute('analyze')
if __name__=='__main__':
 for size in (100,1000):init(size)