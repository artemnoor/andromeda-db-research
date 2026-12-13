from common7 import *
def extension():
 from jsonschema import validate,ValidationError
 spec={'type':'object','required':['slots','paid'],'properties':{'paid':{'type':['boolean','null']},'slots':{'type':['integer','null'],'minimum':0}},'additionalProperties':False}
 allowed={'Курирует':('Совет','Пункт обмена'),'Принадлежит':('Совет','Подразделение')}
 def link(a,r,b):return allowed.get(r)==(a,b)
 combos=[(a,b,link(a,'Курирует',b)) for a in ('Совет','Пункт обмена','Подразделение') for b in ('Совет','Пункт обмена','Подразделение')]
 assert sum(x[-1] for x in combos)==1
 samples=[dict(slots=0,paid=False),dict(slots=None,paid=None),dict(slots=1,paid=True)]
 rejects=[]
 for bad in [dict(slots=-1,paid=True),dict(slots=False,paid=None),dict(slots=2,paid=0),{}]:
  try:validate(bad,spec)
  except ValidationError:rejects.append(bad)
 assert len(rejects)==4
 with db() as c:
  c.execute('create temp table extra(id text primary key,kind text,body jsonb,ver int)')
  for k,o in O.items():c.execute('insert into extra values(%s,%s,%s,1)',(k,o['kind'],Jsonb(o)))
  for j,fields in enumerate(samples):
   validate(fields,spec);c.execute("insert into extra values(%s,'Пункт обмена',%s,1)",(str(j),Jsonb(fields)))
  old=dict(c.execute("select id,body from extra where id like 'U%'"))
  assert enc(old)==enc(O)
  data=[x[0] for x in c.execute("select body from extra where kind='Пункт обмена' order by id")]
  assert enc(samples)==enc(json.loads(enc(data)))
  assert c.execute("""select id from extra where body->'slots'='0'::jsonb and body->'paid'='false'::jsonb""").fetchall()==[('0',)]
  c.execute("insert into extra values('rel','Курирует',%s,1)",(Jsonb(['council',0]),))
  assert c.execute("select body from extra where kind='Курирует'").fetchone()[0]==['council',0]
 # Adapters share one client and only change how they resolve the parent.
 adapters={'A':lambda obj:obj.get('faculty'),'B':lambda obj:obj.get('institute')}
 def consumer(school,obj):
  parent=adapters[school](obj)
  return [school,parent,obj['name'],bool(parent and link('Совет','Принадлежит','Подразделение'))]
 checks=[consumer('A',{'faculty':'М','name':'Совет'}),consumer('B',{'institute':'М','name':'Совет'}),consumer('B',{'name':'Совет'})]
 assert [r[-1] for r in checks]==[True,True,False]
 out('extension',dict(observations=len(old),sha=digest(enc(old)),schema=spec,types=data,invalid=rejects,edges=combos,adapters=checks))
def migrate():
 c=db();w=db()
 c.execute('create schema if not exists m7;set search_path=m7');w.execute('set search_path=m7')
 def run(online):
  c.execute("""drop view if exists legacy;drop table if exists notes;drop table if exists items;
  create table items(id int primary key,label text,extra jsonb,note text,revision int default 0);
  insert into items(id,label,extra,note) select i,'label'||i,'{"paid":false,"count":0,"unknown":null,"v":7}'::jsonb,'detail'||i from generate_series(1,10000)i""")
  hold=[];probes=[];quit=threading.Event();ready=threading.Event()
  def writer():
   while not quit.is_set():
    dt,r=ms(lambda:w.execute('update items set revision=revision+1 where id=1 returning revision').fetchone()[0])
    probes.append([r,dt]);ready.set();time.sleep(.003)
  def ddl():
   c.execute('alter table items add column title text;create table notes(id int primary key references items,body text)')
  def copyrows():
   c.execute('update items set title=label;insert into notes select id,note from items on conflict(id) do nothing')
  def switch():
   c.execute('''create or replace view legacy as select i.id,title as label,extra,n.body as note,revision from items i join notes n using(id)''')
  def lock(fn):
   with c.transaction():
    c.execute('lock table items in access exclusive mode')
    t=clock();fn()
   hold.append(1000*(clock()-t))
  thread=threading.Thread(target=writer);thread.start()
  try:
   assert ready.wait(10)
   if online:lock(ddl);copyrows();lock(switch)
   else:lock(lambda:(ddl(),copyrows(),switch()))
  finally:quit.set();thread.join()
  assert c.execute('select revision from items where id=1').fetchone()[0]==len(probes)
  assert c.execute('select count(*) from items i join notes n using(id) where i.title is distinct from i.label or i.note is distinct from n.body').fetchone()[0]==0
  # The old read contract must return the same fields even after a second import and edits.
  copyrows();assert c.execute('select count(*) from legacy').fetchone()==(10000,)
  c.execute("update notes set body='revised' where id=700;update items set title='corrected' where id=700")
  def old(i):return c.execute('select * from legacy where id=%s and extra @> %s',(i+1,Jsonb({'paid':False}))).fetchone()
  def new(i):return c.execute('select id,title,extra,n.body,revision from items join notes n using(id) where id=%s and extra @> %s',(i+1,Jsonb({'paid':False}))).fetchone()
  assert old(699)==new(699)
  perf=pair(new,old,200,1)[0] if online else None
  c.execute("update items set label=title,note=notes.body from notes where items.id=notes.id;drop view legacy;drop table notes;alter table items drop column title")
  assert c.execute('select count(*) from items').fetchone()==(10000,)
  assert c.execute('select label,note,extra from items where id=700').fetchone()==('corrected','revised',dict(paid=False,count=0,unknown=None,v=7))
  return dict(ms=sum(hold),locks=hold,probe=probes,read=perf)
 samples=[]
 for i in range(6):samples.append({k:run(k=='expand') for k in (['expand','stop'] if i%2 else ['stop','expand'])})
 c.execute('create temporary table years(id text,yr int,name text,primary key(id,yr))')
 for y,v in [(2024,'old'),(2025,'new'),(2024,'old')]:c.execute("insert into years values('x',%s,%s) on conflict do nothing",(y,v))
 assert c.execute('select name from years order by yr').fetchall()==[('old',),('new',)]
 out('evolve',samples);c.close();w.close()
extension();migrate()