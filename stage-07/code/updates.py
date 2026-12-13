from common7 import *
def material(i,row):
 v,price,docs=row
 return ((i,price,docs,v),(i,price/1000,docs,v),(str(i)+' '+str(price),docs,v),(f'{i};{price};{v}',docs))
def full(rows):return {i:material(i,row) for i,row in rows.items()}
def delta(state,old,ids):
 result=old.copy()
 for i in ids:result[i]=material(i,state[i])
 return result
def trial(rep,c):
 c.execute('create temp table if not exists queue(id int primary key, payload jsonb,applied int default 0);create temp table if not exists facts(id int primary key, payload jsonb);truncate facts,queue')
 initial={i:(0,450000,('a','b')) for i in range(10000)}
 m=full(initial)
 timing={}
 for percent in [1,10,100]:
  ids=random.Random(123+rep).sample(list(initial),percent*100)
  state=initial|{i:(1,460000,('b',)) for i in ids}
  samples=[]
  for j in range(12):
   fn=[lambda:full(state),lambda:delta(state,m,ids)]
   results={k:ms(fn[k]) for k in ([0,1] if (rep+j)%2==0 else [1,0])}
   assert results[0][1]==results[1][1]
   samples.append([results[k][0] for k in [0,1]])
  timing[percent]=samples
 # One shard per university. Manifest and history are immutable after publication.
 bundles={i:{j:m[j] for j in range(i*100,(i+1)*100)} for i in range(100)}
 manifest={0:bundles};last=0;events=[];cache={}
 state=initial.copy()
 def handle(seq):
  nonlocal last,bundles
  record=c.execute('select payload from queue where id=%s and applied=0',(seq,)).fetchone()
  if not record or seq<=last:return False
  assert seq==last+1
  i,price,docs=record[0]
  uid=i//100;row=(seq,price,tuple(docs));state[i]=row
  local=bundles[uid]|{i:material(i,row)}
  updated=bundles|{uid:local}
  assert sum(updated[j] is not bundles[j] for j in bundles)==1
  assert {k:v for sub in updated.values() for k,v in sub.items()}==full(state)
  c.execute('update queue set applied=applied+1 where id=%s',(seq,))
  manifest[seq]=bundles=updated;last=seq
  return True
 for seq in range(1,31):
  i=0;price=450000 if not seq%2 else 460000
  data=[i,price,['a','b'] if seq<15 else ['b']]
  with c.transaction():
   c.execute('insert into facts values(%s,%s) on conflict(id) do update set payload=excluded.payload',(i,Jsonb(data)))
   c.execute('insert into queue(id,payload) values(%s,%s)',(seq,Jsonb(data)))
  t=clock()
  if seq==5:time.sleep(10)
  applied=[handle(seq) for _ in range(3)]
  if seq<=10:assert not handle(seq-1)
  elif seq<=20:cache.clear()
  assert applied==[True,False,False]
  entry=cache.setdefault((seq,i),manifest[seq][0][i])
  assert entry==material(i,(seq,price,tuple(data[2])))
  assert manifest[seq-1][0][i][0][-1]==seq-1
  events.append(dict(id=seq,seconds=clock()-t,value=entry,applied=applied,stale=seq<=10,evicted=10<seq<=20))
 assert c.execute('select count(*) from queue where applied=1').fetchone()==(30,)
 old=manifest[30];preview=old|{0:manifest[0][0]}
 assert preview[0]!=old[0] and manifest[30][0]==old[0]
 def approve(deps):return digest(enc(deps))
 assert approve([1,'A'])!=approve([2,'A']) and approve([1,'A'])!=approve([1,'A','B'])
 state[0]=(31,450000,('b',));revoked=delta(state,m,[0])
 assert revoked[0][0][1]==m[0][0][1] and revoked[0][0][2]!=m[0][0][2]
 blocked={j for j,r in state.items() if 'b' in r[2]}
 def read(i):return None if i in blocked else m[i]
 assert read(0) is None
 out('updates'+str(rep),dict(timing=timing,events=events,rebuilt_other=0,changed_proof=revoked[0],blocked=len(blocked)))
with db() as c:
 for rep in range(3):trial(rep,c)
