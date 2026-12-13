"""Read the preserved 2024/25 regional snapshots. Write derived files only in stage 5."""
from pathlib import Path
import hashlib, json, csv, unicodedata, sys
from bs4 import BeautifulSoup
from collections import Counter
base=Path(sys.argv[1]) if len(sys.argv)>1 else Path('../Andromeda-Stage4')
dest=Path(__file__).resolve().parent
def read(n):
 return [json.loads(l) for l in (base/(n+'.jsonl')).read_text(encoding='utf8').splitlines()]
def norm(s):
 return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
sets=[]
stats={}
for y in [2024,2025]:
 old=read('monitor'+str(y))
 orgs={r['external_id']:dict(r) for r in old}
 assert len(orgs)==len(old)
 titles={}
 for region in read('regions'+str(y)):
  raw=(base/region['file'].replace('\\','/')).read_bytes()
  assert hashlib.sha256(raw).hexdigest()==region['sha256']
  # Preserve only the linked title, not the nested address and metadata.
  for td in BeautifulSoup(raw.decode('utf8'),'lxml').select('td.inst[id]'):
   a=td.find('a',recursive=False)
   assert a and a.get('href')=='inst.php?id='+td['id'] and td['id'] not in titles
   assert orgs[td['id']]['source']==region['source']
   titles[td['id']]=a.get_text(' ',strip=True)
 assert titles.keys()==orgs.keys() and all(titles.values())
 with (dest/f'monitor{y}_titles.jsonl').open('w',encoding='utf8') as f:
  for k,r in orgs.items():
   r['name']=titles[k]
   f.write(json.dumps(r,ensure_ascii=False)+'\n')
 stats[y]=dict(rows=len(old),field_changed=sum(r['name']!=titles[r['external_id']] for r in old))
 sets.append(({r['external_id']:r for r in old},orgs))
(a,x),(b,y)=sets
keys=sorted(x.keys()&y.keys())
def changes(f,g,func):
 return sum(func(f[i]['name'])!=func(g[i]['name']) for i in keys)
stats.update(shared=len(keys),only2024=len(x)-len(keys),only2025=len(y)-len(keys),old_diff=changes(a,b,str),title_diff=changes(x,y,str),norm_diff=changes(x,y,norm),region_diff=[i for i in keys if x[i]['region_code']!=y[i]['region_code']])
with (dest/'title_review.csv').open('w',encoding='utf-8-sig',newline='') as f:
 w=csv.writer(f,delimiter=';')
 w.writerow(['ID','Название 2024','Название 2025','Регион 2024','Регион 2025','Изменение названия после нормализации','URL 2024','URL 2025'])
 for i in keys:
  if norm(x[i]['name'])!=norm(y[i]['name']) or x[i]['region_code']!=y[i]['region_code']:
   w.writerow([i,x[i]['name'],y[i]['name'],x[i]['region'],y[i]['region'],'Да' if norm(x[i]['name'])!=norm(y[i]['name']) else 'Нет',x[i]['source'],y[i]['source']])
cat=read('open_bmstu')
codes=Counter(i['profile'] for i in cat)
stats['catalog']=dict(rows=len(cat),profiles=len(codes),repeated=sum(c>1 for c in codes.values()),urls=len(set(i['url'] for i in cat)),example=[r['url'] for r in cat if r['profile']=='24.05.06_22'])
(dest/'audit.json').write_text(json.dumps(stats,ensure_ascii=False,indent=2),encoding='utf8')
print(stats)