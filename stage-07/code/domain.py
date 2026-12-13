from common7 import *
def context():
 headers={0:('A',2026,'G1','East'),1:('B',2026,'G1','West')}
 rows=[(i,i//100,60) for i in range(200)]
 updated=headers|{0:('A',2026,'G1','North')}
 def resolve(d,rs):return {i:[d[k],v] for i,k,v in rs}
 before=resolve(headers,rows);after=resolve(updated,rows[::-1])
 assert [i for i in before if before[i]!=after[i]]==list(range(100))
 assert resolve(headers,rows[::-1])==before
 required=['вуз','год','группа','территория','язык','профиль','уровень','кампус','форма','валюта','вид места','срок']
 policy=dict(zip(required,range(1,13)))
 def answer(q,source):
  for key,val in source.items():
   if val is None:return 'source unknown'
   if key not in q:return 'ask '+key
   if q[key]!=val:return 'excluded'
  return 60
 asks=[]
 for key in required:
  q=policy.copy();q.pop(key);v=answer(q,policy)
  assert v=='ask '+key and answer(q|{key:policy[key]},policy)==60
  asks.append(v)
 assert answer(policy,policy|{'кампус':None})=='source unknown'
 assert answer({'территория':'Москва'},{'территория':'КФ'})=='excluded'
 with db() as c:
  c.execute('create temp table fact(id int primary key,n int check(n>=0))')
  for i,val in enumerate(json.loads(enc([0,None]))):c.execute('insert into fact values(%s,%s)',(i,val))
  c.execute('update fact set n=n')
  vals=json.loads(enc([x[0] for x in c.execute('select n from fact order by id')]))
  assert type(vals[0])==int and vals==[0,None]
  try:c.execute('insert into fact values(3,-1)')
  except psycopg.errors.CheckViolation:pass
  else:raise AssertionError
 exam=O['U23']['value']['by_language']
 answers=[exam.get(s,'ask language') for s in ('ru','en','fr',None)]
 assert answers==[['русский','русский для иностранных граждан'],['английский'],['французский'],'ask language']
 assert O['U05']['value']['languages']==['ru','en'] and len({(O['U05']['key'],O['U05']['value']['code']) for lang in O['U05']['value']['languages']})==1
 out('context',dict(asks=asks,updated=100,unchanged=100,values=vals,answers=answers))
def history():
 s=S['S04']
 def price(day,cutoff,mode,year=2026):
  return s['rub_after'] if (year==s['cohort'] and 3<=day<=9 and cutoff>=dict(seen=5,imported=6,published=7)[mode]) else s['rub_before']
 vals=[price(4,10,'seen'),price(4,4,'seen'),price(4,4,'published'),price(4,7,'published')]
 assert vals==list(s['expected'].values())
 limits={k:[price(d,10,'published',k) for d in (2,3,4,9,10)] for k in (2025,2026)}
 assert limits[2025]==[450000]*5 and limits[2026]==[450000]+[460000]*3+[450000]
 campaign=[dict(key=k,year=2027,verified=False) for k in O];assert not any(x['verified'] for x in campaign)
 def evolve(state,ev):return state|{i:(val,rule,ev['seq']) for i,val,rule in ev['items']}
 change=[];full=[{i:(450000,1,0) for i in range(1000)}];snap={0:full[0]}
 rng=random.Random(222)
 for t in range(1,101):
  ev=dict(seq=t,items=[(i,450000+t,1 if t<50 else 2) for i in rng.sample(range(1000),10)])
  change.append(ev);full.append(evolve(full[-1],ev))
  if not t%10:snap[t]=full[t]
 counts=[];hashes=[]
 # Replay with a second implementation, using rule IDs from the events.
 for t in range(1,101):
  start=t//10*10;state=snap[start].copy()
  for e in change[start:t]:
   for i,x,r in e['items']:state[i]=(x,r,e['seq'])
  assert state==full[t];counts.append(t-start);hashes.append(digest(enc(state)))
 with db() as c:
  c.execute('''create temp table snap(t int,k int,value int,rule int,changed int,primary key(t,k));
  create temp table hist(t int,k int,value int,rule int,changed int,primary key(k,t));
  create index on hist(t)''')
  with c.cursor().copy('copy snap from stdin') as cp:
   for t,data in enumerate(full):
    for k,item in data.items():cp.write_row((t,k,*item))
  c.execute('insert into hist select * from snap where t=changed')
  sizes=[c.execute('select pg_total_relation_size(%s::regclass)',(name,)).fetchone()[0] for name in ['snap','hist']]
  for t in range(1,101):
   state={k:tuple(v) for k,*v in c.execute('select distinct on(k) k,value,rule,changed from hist where t<=%s order by k,t desc',(t,))}
   assert state==full[t]
 out('history',dict(S04=vals,limits=limits,bytes=sizes,replay=counts,hashes=hashes,events=change))
def proof():
 with db() as c:
  c.execute('''create temp table flat(k int primary key,h text,loc text,rule text);
  create temp table fragment(id int primary key,h text,loc text,rule text,unique(h,loc));
  create temp table ref(k int primary key,f int references fragment);
  create index on ref(f,k)''')
  for i in range(10):c.execute('insert into fragment values(%s,%s,%s,%s)',(i,digest(enc(['same_url',i//5])),'page 1 / line '+str(i%5),'direct'))
  c.execute('insert into ref select i,i%10 from generate_series(1,1000)i;insert into flat select k,h,loc,rule from ref join fragment on f=id;analyze ref;analyze flat')
  sizes=[c.execute('select pg_total_relation_size(%s::regclass)',(x,)).fetchone()[0] for x in ['flat','fragment','ref']]
  assert c.execute('select * from flat order by k').fetchall()==c.execute('select k,h,loc,rule from ref join fragment on f=id order by k').fetchall()
  def scan(i):return c.execute('select k from flat where h=%s and loc=%s order by k',(digest(enc(['same_url',(i%10)//5])),'page 1 / line '+str(i%5))).fetchall()
  def inv(i):return c.execute('select k from ref join fragment on f=id where h=%s and loc=%s order by k',(digest(enc(['same_url',(i%10)//5])),'page 1 / line '+str(i%5))).fetchall()
  run=pair(scan,inv,200)
 claims=S['S05']['claims'];paths={r['id']:[r['root'],r['id'],'extract','decision','price'] for r in claims}
 assert len(paths)==3 and len(set(v[0] for v in paths.values()))==2
 fields={'campus':('R1','Мирный',2026,'город'),'price':('R2',460000,2026,'руб')}
 assert fields['campus'][0]!=fields['price'][0]
 out('proof',dict(bytes=sizes,results=run,paths=paths,fields=fields))
def credibility():
 def decide(rows):
  byroot={r['root']:r['value'] for r in rows}
  return dict(roots=len(byroot),values=sorted(set(byroot.values())),winner=None if len(set(byroot.values()))!=1 else next(iter(byroot.values())))
 cases=[]
 for n in (2,10,100):
  claims=S['S05']['claims'];batch=claims[:1]*n+claims[2:]
  for order in [batch,batch[::-1]]:
   r=decide(order);assert r==S['S05']['expected'];cases.append(r)
 assert decide(claims+[dict(root='R3',value=450)])['winner'] is None
 def resolve(order):
  matched=[a['id'] for a,b in itertools.permutations(order) if a['replaces']==b['id'] and a['scope']==b['scope'] and a['day']>b['day']]
  return matched[0] if len(matched)==1 else None
 pairs=[]
 for i in range(40):
  a=dict(id=2*i,day=1,scope=2026,replaces=None)
  b=dict(id=2*i+1,day=2,scope=2025 if i>=30 else 2026,replaces=None if 20<=i<30 else 2*i)
  r=resolve([a,b]);assert r==resolve([b,a])==(2*i+1 if i<20 else None)
  pairs.append([a,b,r])
 out('truth',dict(copies=cases,replacements=pairs))
def rules():
 def aggregate(items,offers,disjoint=True):
  groups={key:value for key,value,scope,included in items if not included}
  covered=set().union(*(scope for key,value,scope,included in items))
  total=sum(groups.values()) if disjoint else None
  return dict(covered=len(covered),partial=total,total=total if set(offers)==covered else None)
 records=[]
 for n in [1,5,20]:
  for seed in range(5):
   items=[('G1',60,'ABC',False),('Q',12,'ABC',True)]*n;random.Random(seed).shuffle(items)
   values=[aggregate(items,'ABC'),aggregate([('G1',60,'A',False),('G2',60,'B',False)]*n,'AB'),aggregate([('G1',60,'AB',False)]*n,'ABC'),aggregate([('G1',60,'A',False),('G2',40,'B',False)],'AB',False)]
   assert [v['total'] for v in values]==[60,120,None,None] and values[2]==S['T29']['expected']
   records.append(values)
 def decide(score,olymp,version):
  op,threshold,exception=version
  if exception and olymp is None:return None
  if exception and olymp:return True
  return score>=threshold if op=='ge' else score>threshold
 versions=[('ge',75,True),('gt',75,False)]
 tests=[(74,False),(75,False),(76,False),(70,True),(70,None)]
 results=[[decide(*t,r) for t in tests] for r in versions+versions[:1]]
 assert results==[[False,True,True,True,None],[False,False,True,False,False],[False,True,True,True,None]]
 structured=O['U12']['value']
 assert structured['values']==[18,18] and structured['parent']!=structured['child']
 assert O['U16']['value']['count']==2 and len(O['U16']['value']['label'].split('/'))==3
 assert O['U04']['value']['status']=='possible'
 hours={('course',i):72 for i in range(1,7)}
 assert sum(hours.values())==432
 choices={'a','b','c'}
 assert [p for p in (['b'],['d'],['a','b']) if len(p)==1 and set(p)<=choices]==[['b']]
 out('rules',dict(aggregates=records,decisions=results,hours=sum(hours.values()),tiers=structured))
context();history();proof();credibility();rules()