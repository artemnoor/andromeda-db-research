from common7 import *
from rights import install,check
import subprocess as sp,tempfile,shutil,secrets,hmac
from reportlab.pdfgen.canvas import Canvas
root=Path(tempfile.mkdtemp(prefix='recover_',dir=L)).resolve()
import socket
with socket.socket() as sock:
 sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
env=dict(os.environ,PGPORT=str(port),PGUSER='lab7',PGDATABASE='postgres',PGPASSWORD=secrets.token_urlsafe(34),PGHOST='127.0.0.1')
pw=root/'key';pw.write_text(env['PGPASSWORD'])
log=root/'actions.log'
def cmd(*args):
 with log.open('ab') as o:sp.run(list(map(str,args)),stdout=o,stderr=sp.STDOUT,env=env,check=True)
def start(d):
 cmd('pg_ctl','-w','-D',d,'-l',root/'server.log','start')
def stop(d):cmd('pg_ctl','-w','-D',d,'-m','fast','stop')
def connect():
 c=psycopg.connect(host='127.0.0.1',user='lab7',dbname='postgres',port=port,password=env['PGPASSWORD'],autocommit=True)
 assert c.execute('show cluster_name').fetchone()[0]=='stage7_recovery'
 return c
def fresh(d):
 cmd('initdb','-D',d,'-U','lab7','--pwfile='+str(pw),'-A','scram-sha-256','-E','UTF8','--locale=C','--data-checksums')
 with (d/'postgresql.conf').open('a') as f:f.write(f"\nport={port}\nlisten_addresses='127.0.0.1'\ncluster_name='stage7_recovery'\nwal_keep_size='128MB'\nshared_buffers='32MB'\n")
def prepare(c):
 install(c)
 c.execute('''create table versions(id int primary key, price int, valid_from int,seen int,published int,decision text,sha text);
 create table catalog(site text primary key,code text,kind text);create index code_ix on catalog(code);
 insert into catalog values ('МГТУ','01.03.02','ресурсы'),('МФТИ','01.03.02','план'),('ВШЭ СПб','01.03.02','программа'),('Мирный','01.03.02','филиал')''')
def replay(c,events):
 with c.transaction():
  for row in events:
   c.execute('insert into versions values(%s,%s,%s,%s,%s,%s,%s) on conflict(id) do nothing',row)
   c.execute('update r7.grants7 set valid=%s',(row[0]==1,))
def snapshot(c,d):
 rows=c.execute('select * from versions order by 1').fetchall()
 assert rows
 for r in rows:assert digest((d/(str(r[0])+'.pdf')).read_bytes())==r[-1]
 s01=c.execute("select site,kind from catalog where code='01.03.02' order by 1").fetchall()
 assert len(set(s01))==4
 s04=[c.execute('select price from versions where valid_from<=4 and '+column+'<=%s order by id desc limit 1',(day,)).fetchone()[0] for column,day in [('seen',10),('seen',4),('published',4),('published',7)]]
 return dict(rows=rows,S01=s01,S04=s04,S08=[check(c,len(rows)>1)],roles=c.execute('select * from r7.grants7 order by 1').fetchall())
d=root/'primary';docs=root/'docs';docs.mkdir()
events=[]
for j,(price,valid,seen,pub) in enumerate([(450000,1,1,1),(460000,3,6,7)],1):
 p=docs/f'{j}.pdf';pdf=Canvas(str(p),invariant=True);pdf.drawString(40,740,f'Andromeda fixture | release {j} | {price} RUB');pdf.save()
 events.append([j,price,valid,seen,pub,'approve-v'+str(j),digest(p.read_bytes())])
manifest=root/'events.json';dump(manifest,events)
print(root,flush=True)
fresh(d);start(d)
try:
 with connect() as c:
  prepare(c);replay(c,events[:1]);old=snapshot(c,docs)
 base=root/'base'
 cmd('pg_basebackup','-D',base,'-X','stream','--checkpoint=fast')
 cmd('pg_verifybackup',base)
 with connect() as c:
  replay(c,events[1:]);gold=snapshot(c,docs);assert gold['S04']==list(S['S04']['expected'].values())
  c.execute('select pg_switch_wal()')
  c.execute('checkpoint')
finally:stop(d)
signkey=secrets.token_bytes(32)
def sign(x):return hmac.digest(signkey,enc(x),'sha256')
signed=sign(gold)
archive=root/'wal';archive.mkdir()
for f in (d/'pg_wal').iterdir():
 if re.fullmatch('[A-F0-9]{24}',f.name):shutil.copyfile(f,archive/f.name)
results=[]
for i in range(3):
 for kind in (['control','wal','events'] if i%2==0 else ['events','wal','control']):
  t=clock();folder=root/f'{kind}{i}';copies=root/f'docs{kind}{i}'
  shutil.copytree(docs,copies)
  if kind=='events':fresh(folder)
  else:
   shutil.copytree(base,folder)
   if kind=='wal':
    # Restore the retained WAL segments into the offline clone.
    shutil.copytree(archive,folder/'pg_wal',dirs_exist_ok=True)
  start(folder)
  try:
   with connect() as c:
    if kind=='events':prepare(c);replay(c,get(manifest));replay(c,get(manifest))
    actual=snapshot(c,copies)
    correct=hmac.compare_digest(sign(actual),signed)
    duration=clock()-t
    assert correct==(kind!='control') and (correct or actual==old)
    missing=False
    if correct:
     partial=root/f'partial{kind}{i}';partial.mkdir();shutil.copyfile(copies/'1.pdf',partial/'1.pdf')
     try:snapshot(c,partial)
     except FileNotFoundError:missing=True
     assert missing
     c.execute('drop index code_ix')
     assert c.execute("select to_regclass('code_ix')").fetchone()[0] is None
     c.execute('create index code_ix on catalog(code)')
     assert snapshot(c,copies)==gold
    results.append(dict(kind=kind,i=i,duration=duration,correct=correct,missing_detected=missing,lost=2-len(actual['rows']),sha=digest(enc(actual))))
    print(results[-1],flush=True)
  finally:stop(folder)
out('restore',dict(results=results,gold=gold,control=old,archive=[p.name for p in archive.iterdir()],base_verified=True))
pw.unlink()
