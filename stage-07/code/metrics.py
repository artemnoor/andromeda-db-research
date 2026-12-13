from common7 import *
def raw(n):return get(R/(n+'.json'))
def numbers(rows):return [round(float(x),4) for x in rows]
def pct(a,b):return 100*(1-b/a) if a else None
def compare(rows):return numbers(pct(r['control'],r['variant']) for r in rows)
def trio(nums):
 vals=list(nums)
 return '%.3g [%.3g … %.3g]'%(median(vals),min(vals),max(vals))
def change():return [pct(median([a for a,b in raw('updates'+str(i))['timing']['1']]),median([b for a,b in raw('updates'+str(i))['timing']['1']])) for i in range(3)]
def calc():
 p=raw('paths')
 result={'links_cost':[100*(r['guarded']/r['control']-1) for r in raw('links')['ms']],
 'history_bytes':raw('history')['bytes'],'proof_gain':compare(raw('proof')['results']),
 'queue':[100*(r['distinct']['optimistic']['throughput']/r['distinct']['queue']['throughput']-1) for r in raw('tx')['runs']],
 'delta':change(),'cache':[v for i in range(3) for v in compare(raw('rights'+str(i))['runs'])],
 'wal_read':compare([r['read'] for r in raw('wal')['runs']]),
 'key_read':compare(raw('indices')['runs']),
 'migrate':[pct(x['stop']['ms'],x['expand']['ms']) for x in raw('evolve')],
 'legacy':compare([r['expand']['read'] for r in raw('evolve')]),
 'bfs':compare(p['timing']['100']),'path_cache':compare(p['cache']),
 'actions':[x['actions'] for x in raw('editor') if not x['revoked']]}
 for m in ['flat','skew']:
  for count in (1,8,32):
   result[m+str(count)]=[pct(*[raw(f'{m}/{s}_{count}_{i}')['op']['3plans']['95'] for s in 'AP']) for i in range(1,7)]
 return result
if __name__=='__main__':
 for k,v in calc().items():print(k,*[round(x,2) for x in v][:12])
 for f in (R/'pilot').glob('*.json'):
  x=get(f);print(x['name'],[(v['p95'],v['errors']) for v in x['stats'].values()])