"""Replay the preserved stress test. Substitute only the line source in operations 0 and 1."""
from pilot7 import *
import inspect
def compile_part(fn,a,b):
 t=(S/fn).read_text(encoding='utf8')
 return t[t.index(a):t.index(b,t.index(a))]
exec(compile_part('heavy.py','def parse_rows','def ingest').replace("Path(file+'.jsonl')","Path('../Andromeda-Stage4',file+'.jsonl')"))
exec(compile_part('stress.py','import asyncio','def prepare'))
original=workload
def workload(s):
 q=original('A')
 if s=='P':
  for i in (0,1):q[i]=q[i].replace('join curriculum_items i','join z7.lines i')
 return q
t=compile_part('stress.py','async def stress','if __name__')
t=t.replace('andromeda_stage4','andromeda_stage7').replace("Path('stress_'+db)","Path('raw')/mode").replace("('AB' if rep%2 else 'BA')","('AP' if rep%2 else 'PA')").replace('rng.choice(keys)','rng.choice(pop())').replace('rng.sample(keys,3)','rng.sample(pop(),3)').replace('jobs=[]','jobs=[]\n  def pop():return keys if mode=="flat" else keys[:3040] if rng.random()<.8 else keys[3040:]').replace('range(1,4 if','range(1,7 if')
# Preplan a second three-run series for threshold disagreement.
exec(compile(t,'modified_stress.py','exec'))
assert os.environ['PGPORT']=='56247'
with link('heavy') as c:
 keys=[x[0] for x in c.execute('select external_key from catalog.plan order by 1')]
 assert len(keys)==15200
 c.execute('create schema if not exists z7')
 if not c.execute("select to_regclass('z7.lines')").fetchone()[0]:
  with c.transaction():
   c.execute('create table z7.lines as select release_id,study_plan_id,ordinal,discipline_name,semester,hours,credits from curriculum_items')
   c.execute('create unique index on z7.lines(release_id,study_plan_id,ordinal)')
   c.execute('analyze z7.lines')
 q='select count(*),pg_total_relation_size(%s::regclass) from '
 print([c.execute(q+x,(x,)).fetchone() for x in ['curriculum_items','z7.lines']])
 assert c.execute('select count(*) from z7.lines').fetchone()[0]==1416500
for mode in ['flat','skew']:
 print(mode,flush=True)
 asyncio.run(stress('heavy',keys))
