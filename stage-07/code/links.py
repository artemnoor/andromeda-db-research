from common7 import *
def graph(edges):
 errors=[];valid=set();parents={}
 for row in sorted(set(edges)):
  a,b,role,y=row
  if a==b:errors.append([row,'self']);continue
  if a not in nodes or b not in nodes:errors.append([row,'missing']);continue
  if role not in ['teacher','host','parent','peer','cohost','pdf','offer']:errors.append([row,'role']);continue
  if role=='parent':parents.setdefault((a,y),[]).append(b)
  valid.add(row)
 def path(b,a,y,seen):
  if b==a:return [b]
  if b in seen:return []
  for v in parents.get((b,y),[]):
   p=path(v,a,y,seen|{b})
   if p:return [b]+p
  return []
 for (a,y),vs in parents.items():
  for v in vs:
   p=path(v,a,y,set())
   if p:errors.append([[a]+p,'cycle'])
 return sorted(valid) if not errors else [],errors
nodes=set('abcdefgh')
ok=[('a','b','teacher',1),('a','b','host',1),('b','c','parent',1),('c','b','parent',2),('d','e','peer',1),('e','d','peer',1),('a','f','pdf',1),('b','f','pdf',1),('a','g','offer',1),('a','h','cohost',1),('b','h','cohost',1)]
bad=[('c','b','parent',1),('b','x','host',1),('d','d','peer',1),('d','c','BAD',1)]
trials=[]
for i in range(20):
 rng=random.Random(i);batch=ok*2;rng.shuffle(batch);valid,errors=graph(batch)
 assert valid==sorted(ok) and not errors
 after,_=graph([x for x in valid if x!=('a','h','cohost',1)])
 assert ('b','h','cohost',1) in after
 rng.shuffle(batch);blocked,reasons=graph(batch+bad)
 assert not blocked and set(r[1] for r in reasons)=={'cycle','role','self','missing'}
 assert graph(valid)[0]==valid
 trials.append([i,digest(enc(valid)),reasons])
with db() as c:
 c.execute("""create temporary table nd(rel int,period int,id int primary key,unique(rel,period,id));
 insert into nd select 1,1,i from generate_series(1,10001)i;insert into nd values(2,1,10002),(1,2,10003);
 create temporary table control(rel int,period int,a int references nd(id),b int references nd(id),role text,unique(rel,period,a,b,role));
 create temporary table guarded(rel int,period int,a int,b int,role text check(role in ('host','teacher')),check(a<>b),foreign key(rel,period,a) references nd(rel,period,id),foreign key(rel,period,b) references nd(rel,period,id),unique(rel,period,a,b,role))""")
 rejects=[]
 for raw in [False,True]:
  for b,r in [(10002,'host'),(10003,'host'),(20000,'host'),(1,'host'),(2,'other')]:
   try:
    with c.transaction():
     if raw:
      with c.cursor().copy('copy guarded from stdin') as cp:cp.write_row((1,1,1,b,r))
     else:c.execute('insert into guarded values(1,1,1,%s,%s)',(b,r))
   except psycopg.IntegrityError as e:rejects.append([raw,b,r,e.sqlstate])
   else:raise AssertionError
 def load(table):
  c.execute('truncate '+table)
  t=clock()
  c.execute("insert into "+table+" select 1,1,i,i+1,role from generate_series(1,5000)i cross join (values('host'),('teacher'))r(role) on conflict do nothing")
  ms1=(clock()-t)*1000
  c.execute('insert into '+table+' select * from '+table+' on conflict do nothing')
  assert c.execute('select count(*) from '+table).fetchone()[0]==10000
  return ms1
 timing=[{k:load(k) for k in (['guarded','control'] if i%2 else ['control','guarded'])} for i in range(12)]
 out('links',dict(trials=trials,valid=ok,invalid=bad,rejects=rejects,ms=timing))
# S18. Generate connected copies, with collaboration edges between neighbouring councils.
def build(n):
 edges=collections.defaultdict(list)
 for i in range(n):
  f=lambda s:s+(str(i) if i else '')
  for a,b in S['S18']['directed_edges']:edges[f(a)].append(f(b))
  if i:edges['E'].append(f('E'));edges[f('C1')].append('C1')
 return edges
def traverse(g,hide,bfs):
 todo=collections.deque([('E',)]);seen=set();found={}
 while todo:
  p=todo.popleft();x=p[-1]
  if x in hide or (bfs and x in seen):continue
  seen.add(x)
  if x.startswith('V'):found.setdefault(x,list(p))
  if len(p)<7:
   for y in g.get(x,()):
    if y not in p:todo.append(p+(y,))
 return sorted(found.values())
samples={}
for n in [1,10,100]:
 g=build(n)
 assert traverse(g,set(),False)==traverse(g,set(),True)
 if n==1:
  for blocked,k in [(set(),'expected_paths'),({'C2'},'expected_paths_after')]:assert traverse(g,blocked,True)==S['S18'][k]
 samples[n]=pair(lambda _:traverse(g,set(),False),lambda _:traverse(g,set(),True),80)
paths=collections.defaultdict(list)
for p in [('P','A','discipline'),('P','B','discipline')]:paths[p[-1]].append(p)
assert len(paths)==1 and len(paths['discipline'])==2
cache={}
def reach(i):
 group=i//10
 if group not in cache:cache[group]=traverse(g,set(),True)
 # Return fresh results so a caller cannot mutate the cache.
 return [p.copy() for p in cache[group]]
tim=[]
for i in range(6):
 cache.clear();tim+=pair(lambda j:traverse(g,set(),True),reach,100,1)
def secure(cache,epoch,hide):
 return cache[1] if epoch==1 else traverse(build(1),hide,True)
assert secure({1:S['S18']['expected_paths']},2,{'C2'})==S['S18']['expected_paths_after']
out('paths',dict(timing=samples,cache=tim,explanation=paths))