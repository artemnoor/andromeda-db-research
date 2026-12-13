from pathlib import Path
import requests,time,json,hashlib,datetime,re,shutil
from bs4 import BeautifulSoup
from urllib.parse import urljoin
Path('raw').mkdir(exist_ok=True)
root='https://monitoring.miccedu.ru/'
session=requests.Session()
def get(file,url):
 p=Path(file)
 if not p.exists():
  time.sleep(2)
  r=session.get(url,timeout=25)
  r.raise_for_status()
  p.write_bytes(r.content)
 return p.read_bytes()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def dump(name,rows):
 with open(name+'.jsonl','w',encoding='utf8') as f:
  for row in rows:f.write(json.dumps(row,ensure_ascii=False)+'\n')
 print(name,len(rows),flush=True)
def parse(year):
 index=get(f'm{year%100}.html',root+'?m=vpo&year='+str(year))
 areas=BeautifulSoup(index,'lxml').select('a[href*="material.php?type=2&"]')
 print(year,len(areas),flush=True)
 rows=[]; log=[]
 for a in areas:
  url=urljoin(root,a['href']);region=a.get_text(' ',strip=True)
  code=re.search(r'id=(\d+)',url)[1]
  assert url.startswith(root+'iam/'+str(year)+'/')
  p=Path(f'raw/{year}_{code}.html')
  if year==2025 and code=='10301' and not p.exists():shutil.copyfile('mos.html',p)
  record=dict(year=year,region=region,source=url,file=str(p))
  try:
   raw=get(p,url)
   record['sha256']=sha(raw)
   record['saved_at']=datetime.datetime.fromtimestamp(p.stat().st_mtime).isoformat()
   soup=BeautifulSoup(raw,'lxml')
   cells=soup.select('td.inst[id]')
   if not cells:raise ValueError('no rows')
   labels=[' '.join(x.stripped_strings).replace('- ','') for x in cells[0].find_parent('table').select('tr')[1].select('td')]
   record['labels']=labels
   parsed=[]
   for cell in cells:
    counts=[x.get_text(strip=True) or None for x in cell.parent.select('td.dkont')]
    assert len(labels)==len(counts)==9
    parsed.append(dict(year=year,region_code=code,region=region,external_id=cell['id'],city=cell.get('city'),name=cell.get_text(' ',strip=True),url=urljoin(url,cell.a['href']) if cell.a else None,values=counts,source=url))
   record['count']=len(parsed);rows.extend(parsed)
  except Exception as e:
   record['error']=str(e)[:160];print('skip',url,repr(e),flush=True)
   if isinstance(e,requests.HTTPError) and e.response.status_code in (403,429):break
  log.append(record)
  if len(log)%10==0:print(year,len(log),len(rows),flush=True)
 dump('regions'+str(year),log);dump('monitor'+str(year),rows)
def catalogs():
 raw=get('bmstu.html','https://open.bmstu.ru/courses/')
 rows=[]
 for tr in BeautifulSoup(raw.decode(),'lxml').select('tr'):
  cells=tr.select('td')
  if not cells:continue
  if len(cells)==4:title,code=[x.get_text(' ',strip=True) for x in cells[:2]]
  dept,profile=cells[-2:]
  rows.append(dict(direction=title,code=code,dept=dept.get_text(strip=True),profile=profile.get_text(strip=True),url=urljoin('https://open.bmstu.ru/courses/',profile.a['href'])))
 dump('open_bmstu',rows)
 world=json.loads(get('hipo.json','https://raw.githubusercontent.com/Hipo/university-domains-list/master/world_universities_and_domains.json'))
 dump('world',[dict(row=i,name=r['name'],country=r['alpha_two_code'],domains=r['domains'],pages=r['web_pages']) for i,r in enumerate(world,1)])
if __name__=='__main__':
 catalogs()
 for y in [2025,2024]:parse(y)