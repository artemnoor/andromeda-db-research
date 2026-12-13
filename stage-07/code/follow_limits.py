from common7 import *
def store(n,x):dump(Path('raw/retest')/(n+'.json'),x)
# Reuse of source IDs and typed extensions.
def ids():
 data=[]
 for i in range(120):
  original=('site',i,'region','university','title'+str(i))
  for case in range(4):
   new=list(original)
   if case==1:new[2]='other'
   if case==2:new[3]='branch'
   if case==3:new[4]='renamed'+str(i)
   # Two possible true histories have identical observable fields.
   same=original==tuple(new)
   data.append([i,case,same,'unresolved' if same else 'review'])
 store('id_guard',dict(examples=data,ambiguous=sum(x[2] for x in data)))
def terms():
 values=[f'подразделение {n}' for n in range(20000)]
 rng=random.Random(301)
 lookups=rng.sample(values,300)+['предложение '+str(n) for n in range(100)]
 index={v:i for i,v in enumerate(values)}
 def base(n):
  try:return values.index(lookups[n])
  except ValueError:return None
 trials=pair(base,lambda j:index.get(lookups[j]),400,6)
 store('term_lookup',trials)
def doc_gate():
 # Disambiguation: same root ID across issuers versus scoped key.
 src=Path('code/domain.py').read_text(encoding='utf8')
 import textwrap
 scope={}
 exec(textwrap.dedent(src[src.index(' def decide(rows)'):src.index(' cases=[]',src.index(' def decide(rows)'))]),scope)
 tests=[]
 for i in [2,10,100]:
  rows=[dict(root='42',issuer='A',value=450)]*i+[dict(root='42',issuer='B',value=460)]
  for seq in [rows,rows[::-1]]:
   legacy=scope['decide'](seq)
   revised=scope['decide']([r|{'root':(r['issuer'],r['root'])} for r in seq])
   assert revised['winner'] is None and revised['roots']==2
   tests.append([i,legacy,revised])
 store('namespaces',tests)
def layouts():
 import csv,io
 traces=[]
 for i in range(100):
  for mode in ('same','swapped','missing','duplicate'):
   header=['key','value','note']
   values=[str(i),'60','только филиал']
   if mode=='swapped':header.reverse();values.reverse()
   if mode=='missing':header.pop();values.pop()
   if mode=='duplicate':header.append('value');values.append('12')
   s=','.join(header)+'\n'+','.join(values)
   row=next(csv.DictReader(io.StringIO(s)))
   automatic=set(header)=={'key','value','note'} and len(header)==len(set(header))
   assert automatic==(mode in ('same','swapped'))
   if automatic:assert row['value']=='60' and row['note']=='только филиал'
   traces.append([i,mode,row.get('value'),automatic])
 store('layout',traces)
def slots():
 import jsonschema
 spec=get('raw/extension.json')['schema']
 cases=[]
 for i in range(500):
  n=[0,1,-1,None,False][i%5];v=[True,False,None,0,1][i//5%5]
  row={'slots':n,'paid':v}
  expected=(n is None or type(n)==int and n>=0) and (type(v)==bool or v is None)
  valid=jsonschema.Draft202012Validator(spec).is_valid(row)
  assert valid==expected
  cases.append([i,n,v,valid])
 store('types',cases)
def route():
 results=[]
 for k in [1,10]:
  for pct in [0,5,20,50,80,100]:
   n=k*23;hard=round(n*pct/100)
   # Cost in units of one expensive call, assuming quality has already been checked.
   for ratio in [.05,.25,.5]:
    for review in [0,.5,1]:
     relative=ratio+hard/n+review
     results.append([n,hard,ratio,review,relative,relative<=.8])
 store('routing_sensitivity',results)
ids();terms();doc_gate();layouts();slots();route()