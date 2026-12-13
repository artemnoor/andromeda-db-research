from pathlib import Path
import csv,os,sys,datetime,hashlib,time,random,statistics,json,math,collections,copy,itertools,re,threading,concurrent.futures,psycopg
from psycopg.types.json import Jsonb
from statistics import median
from time import perf_counter as clock
I=Path('input');R=Path('raw');L=Path('lab')
def get(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def dump(p,v):
 Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=1,default=str),encoding='utf8')
def out(key,v):dump(R/(key+'.json'),v);print(key,str(v)[:190],flush=True)
def digest(b):return hashlib.sha256(b).hexdigest()
def enc(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def csvread(p):return list(csv.DictReader(Path(p).read_text(encoding='utf-8-sig').splitlines(),delimiter=';'))
def csvwrite(p,rows):
 with Path(p).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=rows[0],delimiter=';');w.writeheader();w.writerows(rows)
def p95(a):return sorted(a)[math.ceil(len(a)*.95)-1]
def ms(fn,*args):
 t=clock();val=fn(*args);return (clock()-t)*1000,val
def db(name='postgres'):
 assert os.environ['PGPORT']=='56247' and os.environ['PGHOST']=='127.0.0.1'
 c=psycopg.connect(dbname=name,autocommit=True)
 assert c.execute('show cluster_name').fetchone()[0]=='andromeda_stage7'
 return c
def parallel(fn,n):
 with concurrent.futures.ThreadPoolExecutor(n) as ex:return list(ex.map(fn,range(n)))
F=get(I/'fixture.json');O={x['key']:x for x in F['observations']};S=F['synthetic']
def pair(a,b,n=100,rep=6):
 runs=[]
 for i in range(rep):
  times=[[],[]]
  for j in range(n):
   result=[]
   for ix in ((0,1) if (j+i)%2==0 else (1,0)):
    dt,v=ms([a,b][ix],j);times[ix].append(dt);result.append(v)
   assert result[0]==result[1],(i,j,str(result)[:160])
  runs.append(dict(control=p95(times[0]),variant=p95(times[1]),times_ms=times))
 return runs
