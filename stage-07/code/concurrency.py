from common7 import *
c=db()
c.execute('''create schema if not exists tx7; set search_path=tx7;
create table if not exists price(k int primary key,v int,amount int,proof int,auth int);
create table if not exists cmd(id text primary key,body text);
create table if not exists hierarchy(a int,b int,primary key(a,b));
create table if not exists terms(k text primary key,label text,approved boolean);
truncate cmd,price,hierarchy,terms;
insert into price select i,0,0,0,1 from generate_series(0,8)i''')
workers=[db() for _ in range(8)]
for conn in workers:conn.execute('set search_path=tx7')
def state(conn,k=0):return conn.execute('select v,amount,proof,auth from price where k=%s',(k,)).fetchone()
def write(conn,id,old,value,broken=False):
 body=digest(enc([old,value]))
 with conn.transaction():
  if not conn.execute('insert into cmd values(%s,%s) on conflict do nothing returning id',(id,body)).fetchone():
   return 'repeat' if conn.execute('select body from cmd where id=%s',(id,)).fetchone()[0]==body else 'different'
  if not conn.execute('update price set v=v+1,amount=%s where k=0 and v=%s and proof=%s and auth=1 returning v',(value,old[0],old[2])).fetchone():
   conn.execute('delete from cmd where id=%s',(id,))
   return ('conflict',old,value,state(conn))
  if broken:raise InterruptedError
  conn.execute('update price set proof=%s where k=0',(value,))
  return 'ok'
def race(f):
 barrier=threading.Barrier(2)
 def job(j):barrier.wait(timeout=15);return f(workers[j],j)
 return parallel(job,2)
attempts=[]
for i in range(100):
 old=state(c);prefix=str(i)+'/'
 a=race(lambda conn,j:write(conn,prefix+str(j),old,10*i+1+j))
 assert a.count('ok')==1 and any(x[0]=='conflict' for x in a)
 v=state(c);assert v[0]==old[0]+1 and v[1]==v[2]
 b=race(lambda conn,j:write(conn,prefix+'r',v,i+1000))
 assert sorted(b)==['ok','repeat'] and write(c,prefix+'r',v,99999)=='different'
 v=state(c)
 try:write(c,prefix+'fail',v,999,True)
 except InterruptedError:pass
 assert state(c)==v and c.execute('select count(*) from cmd where id=%s',(prefix+'fail',)).fetchone()[0]==0
 attempts.append([i,a,b,v])
assert c.execute('select count(*) from cmd').fetchone()[0]==200
old=state(c);c.execute('update price set proof=proof+1 where k=0')
assert write(c,'proof',old,0)[0]=='conflict'
old=state(c);c.execute('update price set auth=0 where k=0')
assert write(c,'auth',old,0)[0]=='conflict'
def edge(conn,j):
 with conn.transaction():
  conn.execute('select pg_advisory_xact_lock(7761)')
  a,b=j,1-j
  if conn.execute('select * from hierarchy where a=%s and b=%s',(b,a)).fetchone():return [a,b,a]
  conn.execute('insert into hierarchy values(%s,%s)',(a,b));return 'ok'
cycle=race(edge);assert cycle.count('ok')==1
def series(mode,hot):
 c.execute('update price set v=0,amount=0,proof=0,auth=1')
 barrier=threading.Barrier(8)
 def worker(j):
  conn=workers[j];barrier.wait(timeout=15);conflicts=0;ok=0
  for i in range(50):
   k=0 if hot and i%5!=4 else j+1
   with conn.transaction():
    if mode=='queue':conn.execute('select pg_advisory_xact_lock(7733)')
    if mode=='lock':conn.execute('select k from price where k=%s for update',(k,))
    v=state(conn,k)
    done=conn.execute('update price set v=v+1,amount=amount+1 where k=%s and v=%s and auth=1',(k,v[0])).rowcount
    conflicts+=1-done;ok+=done
  return conflicts,ok
 dt,values=ms(parallel,worker,8);ok=sum(v[1] for v in values)
 assert ok==c.execute('select sum(amount) from price').fetchone()[0]
 return dict(ms=dt,accepted=ok,conflicts=400-ok,throughput=ok*1000/dt)
runs=[]
for i in range(6):
 a=['queue','optimistic'];b=['optimistic','lock']
 if i%2:a.reverse();b.reverse()
 runs.append(dict(distinct={k:series(k,False) for k in a},hot={k:series(k,True) for k in b}))
# Two releases from the same base: second must reread the manifest on conflict.
c.execute('create temp table manifest(ver int,contents jsonb);insert into manifest values(0,''{}'')'.replace('0,{}',"0,'{}'"))
def publish(v,k,x):
 return c.execute('update manifest set ver=ver+1,contents=contents||%s where ver=%s',(Jsonb({k:x}),v)).rowcount
assert publish(0,'A',1) and not publish(0,'B',1) and publish(1,'B',1)
assert publish(2,'A',0) and not publish(0,'A',1)
assert c.execute('select contents from manifest').fetchone()[0]=={'A':0,'B':1}
out('tx',dict(attempts=attempts,cycle=cycle,runs=runs))
def propose(conn,j):
 return conn.execute('insert into terms values(%s,%s,false) on conflict do nothing',(f'term{i}',f'alias{j}')).rowcount
terms=[]
for i in range(20):
 counts=race(propose);assert sum(counts)==1
 c.execute('update terms set approved=true where k=%s',(f'term{i}',));terms.append(counts)
for _ in range(20):c.execute("insert into terms values ('new','спорное',false) on conflict do nothing")
assert c.execute('select approved,count(*) from terms group by approved order by approved').fetchall()==[(False,1),(True,20)]
syn={('студсовет','org'):'council',('совет обучающихся','org'):'council',('места','admission'):'seats',('места','exchange'):'vacancies'}
perms=0
for perm in itertools.permutations(syn):
 store={}
 for item in perm*2:store.setdefault(syn[item],set()).add(item[0])
 assert len(store)==3 and len(store['council'])==2
 filters=list(store);labels={a:a for a in store};labels['council']='совет'
 assert all(k in labels for k in filters)
 perms+=1
out('terms',dict(counts=terms,permutations=perms,types=sorted(store),pending=1))
for w in workers:w.close()
c.close()