from common7 import *
def save_trial(key,val):dump(Path("raw/retest")/(key+".json"),val)
R=Path('raw/retest')
src=Path('code/links.py').read_text(encoding='utf8')
exec(src[src.index('def build('):src.index('samples={}')])
def check_graph():
 g=build(100)
 # Precompute shortest paths and reject a stale snapshot until its rebuild.
 def bfs(node,hide):return traverse(g,hide,True)
 trials=[]
 for i in range(12):
  # Ten views, with 10% new requests. A cold read includes materialisation.
  store={};hits=0;lat=[[],[]]
  def query(key,version,hide):
   nonlocal hits
   if (key,version) not in store:store[key,version]=bfs('E',hide)
   else:hits+=1
   return [p.copy() for p in store[key,version]]
  for j in range(300):
   key=j//10;hide={'C2'+str(key+1)}
   result=[]
   for ix in ((0,1) if (j+i)%2 else (1,0)):
    dt,v=ms(lambda:query(key,0,hide) if ix else bfs('E',hide))
    lat[ix].append(dt);result.append(v)
   assert result[0]==result[1]
  assert hits==270
  revoked=query(0,1,{'C2','C21'})
  assert [p for p in revoked if p[-1] in ('V1','V2')]==[['E','C1','V1']]
  trials.append(dict(hits=hits,latencies=lat,gain=100*(1-p95(lat[1])/p95(lat[0]))))
 save_trial('graph',dict(gains=[round(r['gain'],2) for r in trials],trials=trials))
def check_edges():
 with db() as c:
  q=c.execute
  q("""create temp table node(a int primary key,release int not null,yr int not null,unique(a,release,yr));
  insert into node select n,1,2026 from generate_series(1,50001)n;
  create temp table edges(a int references node,b int references node,release int,yr int,role text,unique(a,b,release,yr,role));
  create temp table typed(a int not null,b int not null,release int not null,yr int not null,role text not null check(role in ('host','teacher')),check(a<>b),foreign key(a,release,yr) references node(a,release,yr),foreign key(b,release,yr) references node(a,release,yr),unique(a,b,release,yr,role))""")
  # Test the original nullable registration constraints with missing mandatory data.
  q("""create temp table legacy(a int,b int,release int,yr int,role text check(role in ('host','teacher')),check(a<>b),foreign key(a,release,yr) references node(a,release,yr),foreign key(b,release,yr) references node(a,release,yr),unique(a,b,release,yr,role))""")
  results=[]
  for k in ['legacy','typed']:
   for via in ['insert','copy']:
    for row in [(1,2,1,2026,None),(1,None,1,2026,'host'),(1,99999,1,None,'teacher'),(1,2,2,2026,'host'),(1,2,1,2025,'host'),(1,1,1,2026,'host')]:
     try:
      with c.transaction(force_rollback=True):
       if via=='copy':
        with c.cursor().copy('copy '+k+' from stdin') as cp:cp.write_row(row)
       else:q('insert into '+k+' values(%s,%s,%s,%s,%s)',row)
      code='accepted'
     except psycopg.IntegrityError as e:code=e.sqlstate
     results.append([k,via,row,code])
  assert not any(x[-1]=='accepted' for x in results if x[0]=='typed')
  times=[]
  for j in range(14):
   sample={}
   for t in (['edges','typed'] if j%2 else ['typed','edges']):
    q('truncate '+t)
    sql="insert into "+t+" select i,i+1,1,2026,r from generate_series(1,5000)i cross join(values('host'),('teacher')) as v(r) on conflict do nothing"
    start=clock();assert q(sql).rowcount==10000
    sample[t]=1000*(clock()-start);assert q(sql).rowcount==0
   if j>=2:times.append(sample)
  save_trial('edges',dict(cost=[round(100*(t['typed']/t['edges']-1),2) for t in times],attempts=results,times=times))
def identity():
 a=get('raw/identity.json')
 # Known target among 7 identical names and regions, 7 alternate true mappings. Five slots.
 import unicodedata
 from sklearn.feature_extraction.text import TfidfVectorizer
 b=[json.loads(line) for line in (I/'monitor2025_titles.jsonl').read_text(encoding='utf8').splitlines()]
 v=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True)
 X=v.fit_transform([unicodedata.normalize('NFKC',r['name']).casefold() for r in b])
 hits=[]
 for j in range(30):
  score=float((X[j]@X[j].T).toarray()[0,0])+.05
  order=sorted(range(7),key=lambda k:(-score,k))[:5]
  for k in range(7):hits.append(dict(family=j,truth=k,top=order,hit=k in order))
 save_trial('identity',dict(hits=sum(r['hit'] for r in hits),cases=hits,weak_id_hits=sum(x['found'] for x in a['candidates'])))
def modules():
 import jsonschema
 configs=[{'nodes':'faculties','parent':'faculty','label':'name'},{'nodes':'institutes','parent':'institute','label':'title'}]
 cases=[]
 def adapt(doc,cfg):
  roots={n['id'] for n in doc[cfg['nodes']]}
  return [(doc['school'],r['id'],r[cfg['label']],r.get(cfg['parent']),r.get(cfg['parent']) in roots,r['extra']) for r in doc['councils']]
 def consumer(modules,source):
  data=adapt(source,modules[source['school']])
  return json.loads(enc(dict(publish=[x for x in data if x[4]],review=[x for x in data if not x[4]])))
 reg={'A':configs[0]}
 for i in range(100):
  doc={'school':'A','faculties':[{'id':i}],'councils':[dict(id=k,faculty=i if k<5 else None,name=f'Совет {k}',extra=[0,False,None]) for k in range(6)]}
  old=consumer(reg,doc)
  new={'school':'B','institutes':[{'id':i}],'councils':[dict(id=k,institute=i if k<5 else None,title=f'Совет {k}',extra=[0,False,None]) for k in range(6)]}
  v2=reg|{'B':configs[1]}
  other=consumer(v2,new)
  assert enc(old)==enc(consumer(v2,doc))
  assert len(other['publish'])==5 and len(other['review'])==1
  assert enc(other)==enc(old).replace(b'"A"',b'"B"')
  cases.append([i,digest(enc(old)),digest(enc(other))])
 save_trial('adapters',dict(configs=configs,tests=cases))
check_edges();check_graph();identity();modules()