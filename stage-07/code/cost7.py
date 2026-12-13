from pilot7 import *
from common7 import enc,digest,out
from pathlib import Path
import uuid
name='cost7_'+uuid.uuid4().hex[:8]
def clone(_):
 with link('postgres') as c:c.execute('create database '+name+' template academic_data_test')
def setup(c):c.execute(Path('input/pilot.sql').read_text(encoding='utf8'))
src=Path('input/cost.py').read_text(encoding='utf8').replace('from pilot import *','').replace("link('cost')","link(name)").replace("Path('cost.json')","Path('raw/cost.json')")
exec(compile(src,'cost7-replay','exec'))
with link(name) as c:
 for s in 'AB':
  query=queries(s)[0].replace('$1','%s').replace('$2','%s')
  for ns in [100,110,200,210,300,310]:
   rows=c.execute(query,(ns,['U16'])).fetchall()
   assert len(rows)==1 and rows[0][-1]['count']==2 and rows[0][5].endswith(' v2')
print('U16 check OK',flush=True)
# CPU-only measurements of invalidation, no guessed monetary rates.
def parse(doc):
 s=json.loads(doc)
 assert type(s['value'])==dict
 return digest(enc([s['observation'],s['locator'],s['value'],s['header']]))
def materialize(batch,cache,full):
 reads=0;rows=[]
 for doc in batch:
  key=digest(doc+b'/parser1/rules1')
  if full or key not in cache:cache[key]=parse(doc);reads+=1
  rows.append(cache[key])
 return reads,rows
initial=[enc(OBS[i%23]|{'header':'A','id':i}) for i in range(1000)]
cache={};materialize(initial,cache,True)
runs=[]
for rate in (1,10,100):
 batch=[enc(json.loads(b)|{'header':'B'}) if i<rate*10 else b for i,b in enumerate(initial)]
 for rep in range(6):
  row={}
  for k in (['full','delta'] if not rep%2 else ['delta','full']):
   work=cache.copy();t=time.process_time_ns()
   n,result=materialize(batch,work,k=='full')
   dt=time.process_time_ns()-t
   row[k]=dict(cpu_ns=dt,processed=n,sha=digest(enc(result)),stored_keys=len(work))
  assert row['full']['sha']==row['delta']['sha'] and row['delta']['processed']==rate*10
  runs.append(dict(rate=rate,rep=rep,**row))
out('reuse',runs)
# Routing trial: same S13 validator for all candidates. Count requests and manual review separately.
from common7 import get
cases=get('raw/validator.json')['injected']
routes=[]
for packs in (1,10):
 for rep in range(3):
  records=[cases[(i+rep*23)%len(cases)] for i in range(packs*23)]
  def route(all_model):
   selected=0;review=0;accepted=[]
   for i,r in enumerate(records):
    # For five out of every 23 forms headers are unresolved by a template.
    if all_model or i%23<5:selected+=1
    if r['outcome']=='review':accepted.append(i)
    else:review+=1
   return dict(calls=selected,escalate=review,accepted=len(accepted),sha=digest(enc(accepted)))
  a=route(True);b=route(False);assert a['sha']==b['sha']
  routes.append(dict(packs=packs,rep=rep,all=a,routed=b))
out('routes',routes)