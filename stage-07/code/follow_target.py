from common7 import *
def save_trial(key,val):dump(Path("raw/retest")/(key+".json"),val)
R=Path('raw/retest')
src=Path('code/links.py').read_text(encoding='utf8')
exec(src[src.index('def build('):src.index('samples={}')])
def precompute():
 g=build(100)
 # 30 distinct visibility policies, prepared before serving queries.
 keys=[{'C2'+str(i+1)} for i in range(30)]
 measurements=[]
 for i in range(12):
  dt,store=ms(lambda:{(j,0):traverse(g,h,True) for j,h in enumerate(keys)})
  def serve(j,ver=0):
   if (j,ver) in store:return [p.copy() for p in store[j,ver]]
   return traverse(g,keys[j],True)
  order=list(range(30))*10;random.Random(i+77).shuffle(order)
  runs=pair(lambda n:traverse(g,keys[order[n]],True),lambda n:serve(order[n]),300,1)[0]
  keys[0].add('C2')
  assert [p for p in serve(0,1) if p[-1] in ('V1','V2')]==[['E','C1','V1']]
  keys[0].remove('C2')
  measurements.append(dict(setup_ms=dt,bytes=len(enc(list(store.values()))),gain=100*(1-runs['variant']/runs['control']),**runs))
 save_trial('precomputed',dict(gains=[round(x['gain'],2) for x in measurements],trials=measurements))
def command_test():
 # Technical retries are automatic. A semantic edit requires a fresh version.
 with db() as c:
  q=c.execute
  q("""create schema if not exists stress7; create table if not exists stress7.counter(k int primary key,n int);
  create table if not exists stress7.applied(id int primary key,k int);""")
  workers=[db() for _ in range(8)]
  def evaluate(ordered):
   q('truncate stress7.counter,stress7.applied;insert into stress7.counter select i,0 from generate_series(0,8)i')
   barrier=threading.Barrier(8)
   def worker(j):
    con=workers[j];events=[]
    barrier.wait(timeout=10)
    for i in range(50):
     k=j+1 if i%5==4 else 0
     for attempt in range(3):
      with con.transaction(force_rollback=False):
       before=con.execute('select n from stress7.counter where k=%s'+(' for update' if ordered else ''),(k,)).fetchone()[0]
       if con.execute('update stress7.counter set n=n+1 where k=%s and n=%s',(k,before)).rowcount:
        con.execute('insert into stress7.applied values(%s,%s)',(j*50+i,k));events.append(attempt);break
     else:events.append(3)
    return events
   results=parallel(worker,8)
   dist=collections.Counter(itertools.chain.from_iterable(results))
   assert q('select sum(n) from stress7.counter').fetchone()[0]==q('select count(*) from stress7.applied').fetchone()[0]==400-dist[3]
   assert not q('update stress7.counter set n=1 where k=0 and n=0').rowcount
   return dict(queue=dist[3],attempts=results)
  runs=[{k:evaluate(k=='ordered') for k in (['ordered','optimistic'] if i%2 else ['optimistic','ordered'])} for i in range(8)]
  for con in workers:con.close()
  save_trial('conflicts',dict(counts=[[r['optimistic']['queue'],r['ordered']['queue']] for r in runs],runs=runs))
def prices():
 # Measured CPU timings on the same fixtures, 20 consecutive batches to reduce timer quantisation.
 src=Path('code/cost7.py').read_text(encoding='utf8')
 ns=dict(json=json,digest=digest,enc=enc,OBS=list(O.values()))
 exec(src[src.index('def parse(doc)'):src.index('runs=[]')],ns)
 cache=ns['cache'];start=ns['initial'];process=ns['materialize']
 rows=[]
 for rate in [1,10,100]:
  batch=[enc(json.loads(b)|{'header':'B'}) if i<rate*10 else b for i,b in enumerate(start)]
  for i in range(6):
   row={'rate':rate}
   for k in (['full','delta'] if i%2==0 else ['delta','full']):
    times=[];cpu=time.process_time()
    for _ in range(20):
     working=cache.copy()
     ms_,(count,output)=ms(process,batch,working,k=='full');times.append(ms_)
    row[k]=dict(cpu_ms=(time.process_time()-cpu)*50,elapsed=times,processed=count,payload_bytes=len(enc(working)),digest=digest(enc(output)))
   assert row['full']['digest']==row['delta']['digest']
   rows.append(row)
 save_trial('cost',rows)
precompute();command_test();prices()