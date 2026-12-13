from pilot import *
import asyncpg,asyncio,math,datetime,collections,gzip
from time import perf_counter as clock
def stats(rows):
 out={}
 for op in range(3):
  part=[r for r in rows if r[1]==op]
  lat=sorted(r[2] for r in part)
  out[OPS[op]]={'n':len(lat),'errors':sum(r[3]!='ok' for r in part),
    **{f'p{p}':lat[math.ceil(p/100*len(lat))-1] for p in (50,95,99)},'max':max(lat)}
 return out
async def checkpool(d):
 pool=await asyncpg.create_pool(database=d,min_size=10,max_size=10)
 async with pool.acquire() as c:
  assert await c.fetchval('show cluster_name')=='andromeda_stage4'
  await c.set_type_codec('jsonb',schema='pg_catalog',encoder=json.dumps,decoder=json.loads)
 return pool
def material(i):
 op,args=item(i)
 return op,args,expected(op,args)
def clean(rows,op):
 return [tuple(r) if op==1 or isinstance(r[-1],dict) else (*r[:-1],json.loads(r[-1])) for r in rows]
async def preflight():
 result={}
 for s in (100,1000):
  async with asyncpg.create_pool(database=f'pilot{s}',min_size=1,max_size=1) as pool:
   async with pool.acquire() as c:
    assert await c.fetchval('show cluster_name')=='andromeda_stage4'
    for side in 'AB':
     q=queries(side)
     times=[]
     for i in range(60):
      op,args,exp=material(i)
      t=clock()
      got=clean(await c.fetch(q[op],s,*args),op)
      times.append(clock()-t)
      assert got==exp,(side,s,i,str(got)[:180],str(exp)[:180])
      if op==1:result[side+'_'+str(s)+'_'+str(args[1])]=[r[0] for r in got]
     print('check',side,s,round(sum(times)*1000/len(times),2),'ms',flush=True)
     for op,j in enumerate((0,5,8)):
      args=material(j)[1]
      plan=await c.fetchval('explain (analyze,buffers,format json) '+q[op],s,*args)
      Path(f'plans/{side}_{s}_{op}.json').write_text(plan)
 Path('s14.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
async def run(side,size,rate,rep,warm,secs,out):
 name=f'{side}_{size}_{rate}_{rep}'
 if (out/(name+'.json')).exists():return
 sql=queries(side)
 cycle=[material(i) for i in range(3680)]
 pool=await checkpool('pilot'+str(size))
 rows=[]
 async def one(i,target):
  op,args,exp=cycle[i%3680]
  assert clock()>=target
  status='ok'
  try:
   rem=5-(clock()-target)
   if rem<=0:raise asyncio.TimeoutError()
   async with asyncio.timeout(rem):
    async with pool.acquire() as c:
     answer=await c.fetch(sql[op],1+(i//10)%size,*args)
     elapsed=clock()-target
     if clean(answer,op)!=exp:status='mismatch'
  except asyncio.TimeoutError:elapsed=5;status='timeout'
  except Exception as e:elapsed=clock()-target;status=type(e).__name__
  rows.append((i,op,round(elapsed*1000,4),status))
 start=datetime.datetime.now().isoformat()
 await one(0,clock());first=rows.pop()
 print(name,start,first,flush=True)
 assert first[3]=='ok'
 for nsec in [warm,secs]:
  rows.clear();startclock=clock()+0.1
  pending=set()
  for i in range(rate*nsec):
   when=startclock+i/rate
   while (delay:=when-clock())>0:
    await asyncio.to_thread(time.sleep,delay)
   task=asyncio.create_task(one(i,when))
   pending.add(task);task.add_done_callback(pending.discard)
  if pending:await asyncio.gather(*pending)
  assert len(rows)==nsec*rate and min(r[2] for r in rows)>=0
  if nsec==warm:print('warm',stats(rows),flush=True)
 await pool.close()
 info=dict(name=name,start=start,end=datetime.datetime.now().isoformat(),first=first,seconds=secs,warmup=warm,stats=stats(rows))
 with gzip.open(out/(name+'.csv.gz'),'wt') as f:
  f.write('request,operation,ms,status\n')
  for row in sorted(rows):f.write(','.join(map(str,row))+'\n')
 (out/(name+'.json')).write_text(json.dumps(info,indent=2))
 print(info,flush=True)
async def main():
 Path('plans').mkdir(exist_ok=True)
 await preflight()
 if '--check' in sys.argv:return
 out=Path('runs');out.mkdir(exist_ok=True)
 for rep in range(1,4):
  for j,(s,r) in enumerate([(100,20),(1000,20),(100,100)]):
   for side in ('AB' if (j+rep)%2 else 'BA'):
    await run(side,s,r,rep,60,300,out)
asyncio.run(main())