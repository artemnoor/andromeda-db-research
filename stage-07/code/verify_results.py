"""Run from the stage 7 directory. Only the Python standard library is needed."""
import json, csv, gzip, hashlib, math, collections,statistics
from pathlib import Path
def j(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def rows(p):
 with open(p,encoding="utf-8-sig",newline='') as f:return list(csv.DictReader(f,delimiter=';'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def pct(v):return sorted(v)[math.ceil(.95*len(v))-1]
exp=rows('experiments.csv');checks=rows('checks7.csv')
assert len(exp)==48 and len(checks)==87
assert {x['Гипотеза'] for x in exp}=={x['Гипотеза'] for x in rows('input/hypotheses.csv')}
assert {x['ID'] for x in checks}=={x['ID'] for x in rows('input/checks.csv')}
index=j('inputs.json')
for k,h in index.items():assert sha(k)==h,k
sign=hashlib.sha256(json.dumps(index,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
for row in exp:
 path,hashed=row['Доказательство'].split(' / ')
 assert sha(path)==hashed and row['Вход и SHA-256'].endswith(sign)
 assert Path(row['Стенд и ревизия'].split(' / ')[1]).is_file()
for r in checks:assert Path(r['Основной файл']).exists()
assert len({r['Класс'] for r in exp})==21
for directory,expected in [('flat',36),('skew',36),('pilot',9),('recheck',1)]:
 data=sorted((Path('raw')/directory).glob('*.json'))
 assert len(data)==expected
 total=0
 for p in data:
  obj=j(p);times=collections.defaultdict(list);errors=0
  with gzip.open(p.with_suffix('.csv.gz'),'rt') as f:
   for idx,r in enumerate(csv.DictReader(f)):
    assert int(r['request'])==idx
    times[int(r['operation'])].append(float(r['ms']));errors+=r['status']!='ok'
  assert not errors,p
  if 'op' in obj:
   assert obj['n']==idx+1==6000
   for op,name in enumerate(('lines','3plans','source','write')):assert pct(times[op])==obj['op'][name]['95']
  else:
   assert obj['seconds']==300 and obj['warmup']==60
   assert idx+1==300*int(obj['name'].split('_')[2])
   for op,name in enumerate(('card','search','compare')):assert pct(times[op])==obj['stats'][name]['p95']
  total+=idx+1
 print(directory,len(data),total)
def raw(name):return j('raw/'+name+'.json')
for r in range(3):
 assert len(raw(f'rights{r}')['requests'])==100
 events=raw(f'updates{r}')['events']
 assert len(events)==30 and all(t['applied']==[True,False,False] and t['seconds']<=60 for t in events)
assert len(raw('tx')['attempts'])==100
assert len(raw('restore')['results'])==9
assert all(x['correct']==(x['kind']!='control') for x in raw('restore')['results'])
assert sum(t['rejected'] for t in raw('parse')['pages'])==2491
assert len(raw('llm')['examples'])==300
assert len(raw('search')['examples'])==116
for t,n in [('single',123),('dual',21),('sequential',91)]:assert sum(r[t]!=None and r[t]!=r['gold'] for r in raw('llm')['examples'])==n
for t,n in [('substring',20),('lex',33),('e5',43),('mixed',42)]:assert sum(r['target'] in r[t][:3] for r in raw('search')['examples'] if r['group'] in ('shared','free'))==n
print('OK',collections.Counter(x['Статус'] for x in exp),collections.Counter(x['Статус'] for x in checks))