from common7 import *
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from sklearn.feature_extraction.text import TfidfVectorizer
import unicodedata
base=Path('../Andromeda-Stage4')
def jl(p):return [json.loads(t) for t in p.read_text(encoding='utf8').splitlines()]
def parse(td,source):
 a=td.find('a',recursive=False)
 if a is None or a.get('href')!='inst.php?id='+td.get('id'):return None
 return dict(external_id=td['id'],name=a.get_text(' ',strip=True),city=td.get('city'),url=urljoin(source,a['href']),values=[x.get_text(strip=True) or None for x in td.parent.select('td.dkont')])
def norm(s):return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
sets=[];logs=[]
for y in (2024,2025):
 ref={x['external_id']:x for x in jl(I/f'monitor{y}_titles.jsonl')};sets.append(ref)
 parsed=set()
 for r in jl(base/f'regions{y}.jsonl'):
  data=(base/r['file'].replace('\\','/')).read_bytes()
  assert digest(data)==r['sha256']
  tree=BeautifulSoup(data.decode('utf8'),'lxml')
  rows=tree.select('td.inst[id]');rejects=0
  for cell in rows:
   item=parse(cell,r['source']);k=item['external_id'];assert k not in parsed;parsed.add(k)
   assert all(item[key]==ref[k][key] for key in item),(y,k,[key for key in item if item[key]!=ref[k][key]])
   cell.find('a',recursive=False).unwrap()
   if parse(cell,r['source']) is None:rejects+=1
  assert rejects==len(rows)
  logs.append(dict(file=r['file'],sha256=r['sha256'],rows=len(rows),rejected=rejects))
 assert parsed==ref.keys()
assert sum(map(len,sets))==2491
out('parse',dict(pages=logs,n=sum(r['rows'] for r in logs)))
a,b=sets;keys=sorted(a.keys()&b.keys());ids=sorted(b)
diff=[k for k in keys if norm(a[k]['name'])!=norm(b[k]['name']) or a[k]['region_code']!=b[k]['region_code']]
assert set(diff)=={x['ID'] for x in csvread(I/'title_review.csv')} and len(diff)==91
# Fit without the external ID. It serves only as a weak cross-year label.
v=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True,dtype='float64' if False else float)
docs=lambda d,x:[norm(d[k]['name']) for k in x]
matrix=v.fit_transform(docs(b,ids))
ranked=[]
for i in range(0,len(keys),80):
 scores=(v.transform(docs(a,keys[i:i+80]))@matrix.T).toarray()
 for k,score in zip(keys[i:i+80],scores):
  order=sorted(range(len(ids)),key=lambda j:(-float(score[j])-.05*(b[ids[j]]['region_code']==a[k]['region_code']),ids[j]))
  top=[ids[j] for j in order[:5]]
  ranked.append(dict(key=k,flag=k in diff,found=k in top,top=top))
assert len(ranked)==1207
def undo(size):
 members={i:dict(id=i,links=[i+1000],price=10) for i in range(size)}
 frozen=copy.deepcopy(members);group=list(members);general=[]
 members[1]['price']=30;general.append(('group','name','new'))
 group.clear();review=[x for x in general if x[0]=='group']
 assert members[1]['price']==30 and frozen[1]['price']==10 and len(review)==1
 assert all(r['links']==[i+1000] for i,r in members.items())
 return [size,len(group),len(review),digest(enc(frozen))]
entries=[('МГТУ','ресурсы'),('МФТИ','план'),('ВШЭ СПб','программа'),('Мирный','филиал')]
records=[(a,b,'01.03.02',i) for i,(a,b) in enumerate(entries)]
assert len({r[-1] for r in records if r[2]==O['U10']['value']['code']})==4
councils={(school,'Институт','Совет'):school for school,_ in entries}
assert len(councils)==4
def match(name,address):
 hits=[i for i,n,a in [(1,'А','Садовая'),(2,'А','Лесная')] if n==name and (not address or a==address)]
 return hits[0] if len(hits)==1 else None
assert match('А',None) is None and match('А','Лесная')==2
out('identity',dict(candidates=ranked,groups=[undo(n) for n in (2,10,50)],S01=entries,review=diff))
# Persist each raw input by digest; headers are part of the evidence.
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from io import BytesIO
import fitz
pdfmetrics.registerFont(TTFont('C','C:/Windows/Fonts/calibri.ttf'))
def pdf(lines):
 buf=BytesIO();p=Canvas(buf,invariant=True)
 for line in lines:
  p.setFont('C',12)
  for j,part in enumerate(re.findall('.{1,72}',line)):p.drawString(40,760-18*j,part)
  p.showPage()
 p.save();return buf.getvalue()
evidence=R/'evidence';evidence.mkdir(exist_ok=True)
raw={'msg.txt':O['U04']['observation'].encode(),'table.csv':('key;name;value\n'+'\n'.join(';'.join([k,O[k]['name'],enc(O[k]['value']).decode()]) for k in ('U12','U16'))).encode(),'doc.pdf':pdf([O['U23']['observation'],O['U23']['locator']])}
hashes={}
for name,body in raw.items():
 p=evidence/name;p.write_bytes(body);hashes[name]=digest(body);assert digest(p.read_bytes())==hashes[name]
def normalize(body,name):
 if name.endswith('.pdf'):return [dict(page=i+1,text=p.get_text().strip()) for i,p in enumerate(fitz.open(stream=body,filetype='pdf'))]
 if name.endswith('.csv'):return [dict(row=i+2,values=x) for i,x in enumerate(csv.DictReader(body.decode().splitlines(),delimiter=';'))]
 return [dict(offset=0,text=body.decode())]
blocks={name:normalize(body,name) for name,body in raw.items()}
assert {r['values']['key'] for r in blocks['table.csv']}=={'U12','U16'} and len(blocks['doc.pdf'])==2
# Raster evidence for failure test. Page 1 requires the footnote on page 2.
for mode,foot in [('full','* Только филиал'),('lost','')]:
 doc=fitz.open(stream=pdf(['A / 60 *',foot,'B / 45']),filetype='pdf')
 for i,p in enumerate(doc):p.get_pixmap().save(str(evidence/f'{mode}{i}.png'))
def gate(mode):
 changed={i for i in range(3) if digest((evidence/f'full{i}.png').read_bytes())!=digest((evidence/f'{mode}{i}.png').read_bytes())}
 return [k for k,dep in {'A':{0,1},'B':{2}}.items() if not dep&changed]
assert gate('lost')==['B'] and gate('full')==['A','B']
original=[{k:x[k] for k in ('key','name','kind','observation','value')} for x in O.values()]
corrected=copy.deepcopy(original);corrected[15]['value']['count']=3
corrected=[dict(reversed(list(r.items()))) for r in corrected]
history=collections.defaultdict(list);version=0;unknown=[];blocked=set()
def ingest(rows,seq):
 global version
 if seq<version:return 'old'
 version=seq
 blocked.update(set(history)-{r['key'] for r in rows})
 for r in rows:
  k=r['key']
  if set(r)-set(original[0]):unknown.append(r);continue
  if not history[k] or enc(history[k][-1])!=enc(r):history[k].append(r)
for rows,seq in [(original,1),(original,1),(corrected,2),(corrected,2)]:ingest(rows,seq)
assert ingest(original,1)=='old'
ingest([x for x in corrected if x['key']!='U04'],3)
ingest([x|{'new':7} if x['key']=='U16' else x for x in corrected],4)
assert blocked=={'U04'} and unknown and len(history)==23 and sum(map(len,history.values()))==24 and history['U16'][0]['value']['count']==2
out('intake',dict(hashes=hashes,blocks=blocks,versions={k:len(v) for k,v in history.items()},pending=unknown,withheld=list(blocked),scan=gate('lost')))