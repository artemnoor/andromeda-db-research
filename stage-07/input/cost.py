from pilot import *
import statistics
def main():
 clone('cost')
 log=[]
 with link('cost') as c:
  setup(c);stage(c)
  cpu=psutil.Process(c.info.backend_pid)
  def timer():
   t=cpu.cpu_times()
   return time.perf_counter(),time.process_time()+t.user+t.system,c.execute('select pg_current_wal_insert_lsn()').fetchone()[0]
  def storage(s):
   names=['universities','university_evidence','source_evidence','source_artifacts'] if s=='A' else ['classic.university','classic.observation','classic.document']
   return c.execute('select sum(pg_total_relation_size(x::regclass)) from unnest(%s::text[]) x',(names,)).fetchone()[0]
  for rep in range(1,4):
   for j,num in enumerate([1,10]):
    ns=rep*100+10*j
    for side in ('AB' if (j+rep)%2 else 'BA'):
     for action in ['first','repeat','change']:
      before=storage(side)
      start,proc,lsn=timer()
      n=load(c,side,ns,num,action)
      end,cpu_end,endlsn=timer()
      if action=='change':
       assert n==num
       query=("select count(*) from source_evidence where external_key like 'lab/%/U16' and locator->>'locator' like '% v2'" if side=='A' else "select count(*) from classic.observation where locator like '% v2'")
       assert c.execute(query).fetchone()[0]==11*(rep-1)+(1 if j==0 else 11)
      wal=int(c.execute('select pg_wal_lsn_diff(%s,%s)',(endlsn,lsn)).fetchone()[0])
      log.append(dict(side=side,packages=num,action=action,rep=rep,changed=n,ms=round((end-start)*1000,3),cpu_ms=round((cpu_end-proc)*1000,3),wal=wal,physical_growth=int(storage(side)-before)))
 Path('cost.json').write_text(json.dumps(log,indent=2))
 for n in (1,10):
  for side in 'AB':
   for act in ('first','repeat','change'):
    rows=[row for row in log if (row['side'],row['packages'],row['action'])==(side,n,act)]
    print(n,side,act,*(statistics.median(r[k] for r in rows) for k in ('ms','cpu_ms','wal','physical_growth')))
if __name__=='__main__':main()