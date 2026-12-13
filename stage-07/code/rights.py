from common7 import *
roles=['z7_guest','z7_a','z7_b']
channels=['card','search','suggest','count','graph','export','history','cache']
def install(c):
 for r in roles:
  if not c.execute('select 1 from pg_roles where rolname=%s',(r,)).fetchone():c.execute('create role '+r+' nologin')
 c.execute("""create schema if not exists r7;set search_path=r7;
 create table if not exists grants7(who name primary key,valid boolean);
 create table if not exists evidence(id text primary key,secret boolean,doc text);
 create table if not exists edge(id text,doc text,primary key(id,doc));
 truncate grants7,evidence,edge;
 insert into grants7 values('z7_a',true);
 insert into evidence values ('open',false,'public'),('fee',true,'private'),('derived',true,'private'),('total',true,'private'),('mixed',false,'public'),('mixed2',true,'private');
 insert into edge values ('V1','open'),('V2','fee'),('V3','mixed'),('V3','mixed2');
 alter table evidence enable row level security;
 alter table edge enable row level security;
 alter table grants7 enable row level security;
 drop policy if exists g on grants7;create policy g on grants7 for select using(who=current_user);
 drop policy if exists e on evidence;create policy e on evidence for select using(not secret or exists(select from grants7 where valid));
 drop policy if exists l on edge;create policy l on edge for select using(exists(select from evidence e where e.id=edge.doc));
 create or replace view visible with (security_invoker=true,security_barrier=true) as select id,doc from evidence;
 grant usage on schema r7 to z7_guest,z7_a,z7_b;
 grant select on all tables in schema r7 to z7_guest,z7_a,z7_b;reset search_path""")
queries=["select id from r7.visible order by id","select id from r7.visible where id like 'f%' order by id","select distinct doc from r7.visible order by doc","select count(*) from r7.visible","select distinct id from r7.edge order by id","select id,doc from r7.visible order by id","select id from r7.visible where id in ('derived','total') order by id","select id from r7.visible order by id"]
def oracle(full):
 ids=['derived','fee','mixed','mixed2','open','total'] if full else ['mixed','open']
 return [ids,['fee'] if full else [],['private','public'] if full else ['public'],[len(ids)],['V1','V2','V3'] if full else ['V1','V3'],[[i,'public' if i in ['open','mixed'] else 'private'] for i in ids],['derived','total'] if full else [],ids]
def take(c,j):return [list(r) if len(r)>1 else r[0] for r in c.execute(queries[j])]
def check(c,revoked):
 result={}
 for role in roles:
  c.execute('set role '+role)
  expected=oracle(role=='z7_a' and not revoked)
  got=[take(c,j) for j in range(8)]
  assert expected==got,(expected,got)
  result[role]=dict(zip(channels,got))
  try:
   with c.transaction():c.execute("insert into r7.edge values ('bad','fee')")
  except psycopg.errors.InsufficientPrivilege:pass
  else:raise AssertionError
  c.execute('reset role')
 return result
def trial(c):
 install(c)
 before=check(c,False)
 cache={};version=1
 c.execute('set role z7_a')
 def read(i):
  j=i%8
  if (version,j) not in cache:cache[version,j]=take(c,j)
  return cache[version,j]
 compare=pair(lambda i:take(c,i%8),read,160)
 c.execute('reset role')
 c.execute('update r7.grants7 set valid=false')
 version+=1
 after=check(c,True)
 c.execute('set role z7_a')
 assert cache[1,0]!=oracle(False)[0]
 rows=[];t=clock()
 for i in range(100):
  while (left:=t+i*.6-clock())>0:time.sleep(left)
  a=read(i);assert a==oracle(False)[i%8]
  rows.append([i,clock()-t,a])
 time.sleep(max(0,60+t-clock()))
 c.execute('reset role')
 # Compare the redacted projection against a physically pruned copy.
 with c.transaction():
  c.execute('delete from r7.edge where doc in (select id from r7.evidence where secret);delete from r7.evidence where secret')
  assert after==check(c,True)
 return dict(before=before,after=after,delay=clock()-t,requests=rows,runs=compare)
if __name__=='__main__':
 with db() as c:
  for i in range(3):out('rights'+str(i),trial(c))
