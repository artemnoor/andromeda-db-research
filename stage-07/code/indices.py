from common7 import *
with db('heavy') as c:
 def q(sql,*args):return c.execute(sql,args or None).fetchall()
 c.execute('create schema if not exists z7;set search_path=z7,public')
 idx=q("select indexname,indexdef from pg_indexes where tablename='curriculum_items' and schemaname='public' and indexdef like '%study_plan_id, ordinal)%'")
 assert len(idx)==2 and len({s.split('USING ')[1] for n,s in idx})==1
 print(idx,flush=True)
 c.execute('create temp table src7 as select * from public.curriculum_items order by release_id,study_plan_id,ordinal limit 100000')
 assert q('select count(*) from src7')==[(100000,)]
 keys=q('select distinct release_id,study_plan_id from src7 order by 1,2')
 sql='select ordinal,discipline_name,hours,credits from {} where release_id=%s and study_plan_id=%s order by ordinal'
 runs=[]
 for i in range(6):
  wal={}
  for k in ('ab' if i%2==0 else 'ba'):
   name='w7'+k
   c.execute(f'drop table if exists z7.{name};create table {name} (like public.curriculum_items including all)')
   if k=='b':
    ix=q("select indexname from pg_indexes where schemaname='z7' and tablename=%s and indexdef like 'CREATE INDEX%study_plan_id, ordinal)%%'".replace("INDEX%study","INDEX%%study"),name)
    assert len(ix)==1
    c.execute('drop index z7.'+ix[0][0])
   plan=c.execute('explain(analyze,wal,buffers,format json) insert into '+name+' select * from src7').fetchone()[0][0]
   assert q('select count(*) from '+name)==[(100000,)]
   # Use the top ModifyTable node, excluding WAL from unrelated activity on the same host.
   wal[k]=dict(bytes=plan['Plan']['WAL Bytes'],records=plan['Plan']['WAL Records'],fpi=plan['Plan']['WAL FPI'],ms=plan['Execution Time'],indices=q("select indexdef from pg_indexes where schemaname='z7' and tablename=%s",name))
   c.execute('analyze '+name)
   try:c.execute('insert into '+name+" select (jsonb_populate_record(null::"+name+",to_jsonb(s)||jsonb_build_object('id',gen_random_uuid(),'external_key','other'))).* from src7 s limit 1")
   except psycopg.errors.UniqueViolation as e:wal[k]['reject']=e.diag.constraint_name;assert 'ordinal' in e.diag.constraint_name
   else:raise AssertionError
  def read(side,j):return q(sql.format('w7'+side),*keys[(73*j+17*i)%len(keys)])
  runs.append(dict(wal=wal,read=pair(lambda j:read('a',j),lambda j:read('b',j),300,1)[0]))
  print(i,wal['a']['bytes'],wal['b']['bytes'],flush=True)
 out('wal',dict(index=idx,runs=runs))
 # Isolate UUID versus bigint linkage in a compact copy. Keep public IDs also for lines.
 c.execute('''drop table if exists z7.numline,z7.uuidline,z7.numplan,z7.uuidplan,z7.numprog,z7.uuidprog;
 create table uuidprog as select id,name from public.educational_programs;
 alter table uuidprog add primary key(id);
 create table numprog as select row_number() over(order by id) k,id,name from uuidprog;
 alter table numprog add primary key(k),add unique(id);
 create table uuidplan as select id,program_id,external_key from public.study_plans;
 alter table uuidplan add primary key(id);create index on uuidplan(program_id);
 create table numplan as select row_number() over(order by p.id) k,p.id,e.k program_id,p.external_key from uuidplan p join numprog e on e.id=p.program_id;
 alter table numplan add primary key(k),add unique(id);create index on numplan(program_id);
 create table uuidline as select id,study_plan_id,ordinal,discipline_name,semester,hours,credits from public.curriculum_items;
 alter table uuidline add primary key(id),add unique(study_plan_id,ordinal);
 create table numline as select l.id,p.k study_plan_id,l.ordinal,l.discipline_name,l.semester,l.hours,l.credits from uuidline l join numplan p on p.id=l.study_plan_id;
 alter table numline add primary key(id),add unique(study_plan_id,ordinal)''')
 keys=q('select id from uuidplan order by 1')
 sizes={}
 def fetch(side,j):
  k='k' if side=='num' else 'id'
  return q(f'select p.external_key,e.name,l.id,l.ordinal,l.discipline_name,l.semester,l.hours,l.credits from {side}plan p join {side}prog e on e.{k}=p.program_id join {side}line l on l.study_plan_id=p.{k} where p.id=%s order by l.ordinal',*keys[(j*83)%len(keys)])
 for side in ['num','uuid']:
  sizes[side]={}
  for t in ['prog','plan','line']:
   c.execute('analyze '+side+t)
   sizes[side][t]=q('select count(*),pg_indexes_size(%s::regclass) from '+side+t,side+t)[0]
 assert sizes['num']['line'][0]==sizes['uuid']['line'][0]==1416500
 out('indices',dict(sizes=sizes,runs=pair(lambda j:fetch('uuid',j),lambda j:fetch('num',j),400)))
