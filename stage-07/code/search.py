from common7 import *
import numpy as np
from nltk.stem.snowball import RussianStemmer
import torch
from transformers import AutoModel,AutoTokenizer
torch.set_num_threads(2)
path='lab/multilingual-e5-small'
tok=AutoTokenizer.from_pretrained(path,local_files_only=True)
model=AutoModel.from_pretrained(path,local_files_only=True).eval()
def embed(ts):
 batch=tok(ts,padding=True,truncation=True,max_length=512,return_tensors='pt')
 with torch.inference_mode():
  x=model(**batch).last_hidden_state; mask=batch['attention_mask'].unsqueeze(-1)
  return torch.nn.functional.normalize((x*mask).sum(1)/mask.sum(1),dim=1).numpy()
stem=RussianStemmer().stem
syn=[['факультатив','факультативы','желанию','необязательный'],['исследований','научные','науки'],['квалификация','переподготовке','профессия'],['стипендий','отличникам','поддержка'],['стоимость','цена','тариф'],['кампус','филиал'],['испытания','экзамен'],['апелляция','обжалование'],['общежитие','проживание']]
alias={stem(w):stem(g[0]) for g in syn for w in g}
def tokens(q):
 return [alias.get(stem(t),stem(t)) for t in re.findall(r'\d+\.\d+\.\d+|[а-яёa-z0-9]+',q.lower()) if t not in 'а и на в у по где о как из с для ли что'.split()]
text=[' '.join(x[k] for k in ('name','locator','observation')) for x in O.values()]
docs=[tokens(t) for t in text];df=collections.Counter(w for d in docs for w in set(d))
avg=statistics.mean(map(len,docs));n=len(text)
vec=embed(['passage: '+t for t in text])
qs=[('paraphrase' if k in F['paraphrase_targets'] else 'direct',k,v) for k,v in F['queries_by_target'].items()]
for key,line in zip(list(O)+['U19','U16'],(I/'questions.txt').read_text(encoding='utf8').splitlines(),strict=True):
 for g,q in zip(('exact','shared','free','unknown'),line.split('|'),strict=True):qs.append((g,key if g!='unknown' else None,q))
assert len(qs)==116
vectors=np.vstack([embed(['query: '+q for g,k,q in qs[i:i+20]]) for i in range(0,len(qs),20)])
def bm(q):
 terms=tokens(q)
 return [sum(math.log(1+(n-df[w]+.5)/(df[w]+.5))*d.count(w)*2.2/(d.count(w)+1.2*(.25+.75*len(d)/avg)) for w in terms if w in d) for d in docs]
def rank(scores,keep,limit=20):return sorted(keep,key=lambda i:(-scores[i],i))[:limit]
def eligible(q):
 # Only restrict by attributes explicitly present in text of the request. No target ID supplied.
 codes=re.findall(r'\b\d{2}\.\d{2}\.\d{2}\b|\b20\d{2}\b',q)
 schools=[r['name'] for r in O.values() if r['name'].lower() in q.lower()]
 return [i for i,t in enumerate(text) if all(x in t for x in codes) and (not schools or list(O.values())[i]['name'] in schools)]
def hybrid(l,v,keep):
 a=rank(l,[i for i in keep if l[i]>0]);b=rank(v,keep)
 ids=set(a+b)
 # Rerank using the rank sum with a bonus for exact terms.
 score={i:(1/(10+a.index(i)) if i in a else 0)+1/(10+b.index(i))*(i in b) if i in b else 1/(10+a.index(i)) for i in ids}
 return rank(score,ids)
rows=[]
for j,(g,k,q) in enumerate(qs):
 base=[sum(w in t.lower() for w in q.lower().split()) for t in text]
 lex=bm(q);vs=vec@vectors[j];keep=eligible(q)
 b=rank(base,[i for i in range(n) if base[i]])
 a=rank(lex,[i for i in range(n) if lex[i]])
 v=rank(vs,keep)
 rows.append(dict(group=g,target=k,query=q,overlap=sorted(set(tokens(q))&set(docs[list(O).index(k)])) if k else [],**{name:[list(O)[i] for i in order[:3]] for name,order in zip(['substring','lex','e5','mixed'],[b,a,v,hybrid(lex,vs,keep)])}))
assert not eligible('31.05.01 2099') and not eligible('ВолгГМУ 2039')
def search(q):return hybrid(bm(q),vec@embed(['query: '+q])[0],eligible(q))
rt=[[ms(search,q)[0] for _,_,q in qs[:16]] for i in range(3)]
scores={}
for g in set(x['group'] for x in rows):
 group=[r for r in rows if r['group']==g]
 scores[g]={m:sum(bool(r[m]) if g=='unknown' else r['target'] in r[m][:1 if g in ('direct','exact') else 3] for r in group) for m in ['substring','lex','e5','mixed']}
out('search',dict(scores=scores,timing_ms=rt,examples=rows))
