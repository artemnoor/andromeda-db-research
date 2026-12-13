from common7 import *
def verify(c,head,text,fragment):
 if not isinstance(c,dict):return 'incomplete'
 if type(c.get('amount'))!=int:return 'type'
 if not head or not text or c.get('fragment')!=fragment or c.get('evidence')!=text:return 'source'
 if c.get('context_hash')!=digest(head.encode()):return 'header'
 if c.get('status')!='observed':return 'status'
 org,year,group,kind,part=head.split(' / ')
 if (year,group.split()[-1],kind,part)!=(c.get('year'),c.get('group'),'бюджет','всего') or c.get('metric')!='budget_total':return 'scope'
 if int(text.split('|')[-1])!=c['amount']:return 'amount'
 return 'review'
s=F['S13']
cases=[]
for i in range(5):
 a=[verify(s['candidate']|p,s['header'],s['text'],'f1') for p in [{}]+s['reject_patches']]
 assert a[0]=='review' and 'review' not in a[1:],a
 cases.append(a)
def split_ok(train,test):return not {x.partition('/')[0] for x in train}.intersection(x.partition('/')[0] for x in test)
assert not split_ok(['doc/v1'],['doc/v2']) and split_ok(['old/v1'],['new/v1'])
assert all(verify(z,s['header'],s['text'],'f1')!='review' for z in [None,{},s['candidate']|{'fragment':'foreign'}])
assert verify(s['candidate'],'',s['text'],'f1')!='review'
injections=[]
for i in range(100):
 head=f'Новый вуз {i} / {2027+i%4} / группа G{i} / бюджет / всего'
 text=f'{i:03d} | {i*7}'
 gold=dict(fragment=f'doc{i}:1',evidence=text,context_hash=digest(head.encode()),year=str(2027+i%4),group=f'G{i}',metric='budget_total',amount=i*7,status='observed')
 corrupted=gold|[{'amount':i*7+1},{'group':'other'},{'year':'2020'},{'metric':'quota'},{'evidence':'0'},{'fragment':'other'},{'context_hash':'x'},{'status':'disputed'},{'amount':False},{'amount':None}][i%10]
 for expected,c in [(1,gold),(0,corrupted)]:
  injections.append(dict(head=head,text=text,expected=expected,candidate=c,format=type(c['amount'])==int and all(isinstance(c[k],str) for k in gold if k!='amount'),outcome=verify(c,head,text,gold['fragment'])))
out('validator',dict(series=cases,injected=injections,auto_publish=0))
rng=random.Random(1213)
records=[]
for i in range(100):
 nums=rng.sample(range(10,99),2)
 idx=rng.randrange(2)
 foot='Сноска. Строка '+str(idx+1)+' относится к филиалу, другая к головному вузу.'
 rows=[f'Строка {j+1}. Бюджетных мест {num}.' for j,num in enumerate(nums)]
 if i%10==0:foot='Сноска отсутствует.'
 if i%10==1:foot='Сноска. Строка '+str(2-idx)+' относится к филиалу, другая к головному вузу.'
 for pos in range(3):
  body=rows.copy();body.insert(pos,foot)
  records.append(dict(doc=i,position=pos,body=body,nums=nums,gold=None if i%10==0 else nums[idx],corrupt=i%10==1))
dump(R/'llm_input.json',records)
if '--validator' in sys.argv:sys.exit()
import torch
from transformers import AutoModelForCausalLM,AutoTokenizer
device=os.environ.get('DEVICE','cpu')
torch.set_num_threads(3)
path='lab/Qwen2.5-0.5B-Instruct'
tok=AutoTokenizer.from_pretrained(path,local_files_only=True,padding_side='left')
model=AutoModelForCausalLM.from_pretrained(path,local_files_only=True,dtype=torch.bfloat16 if device=='cpu' else torch.float16,attn_implementation='sdpa').eval().to(device)
tokens=[tok.encode(x,add_special_tokens=False)[0] for x in 'ABC']
def predict(questions):
 result=[]
 for start in range(0,len(questions),4):
  texts=[tok.apply_chat_template([dict(role='user',content=q)],tokenize=False,add_generation_prompt=True) for q in questions[start:start+4]]
  batch=tok(texts,return_tensors='pt',padding=True).to(device)
  with torch.inference_mode():
   score=model(**batch,use_cache=False,logits_to_keep=1).logits[:,-1,tokens].float().cpu()
  result.extend(score.tolist())
  if not start%60:print('step',start,flush=True)
 return result
def parse(body):
 row=re.search('Сноска. Строка ([12]) относится',' '.join(body))
 if not row:return None
 match=re.search(r'Строка '+row[1]+r'\. Бюджетных мест (\d+)', ' '.join(body))
 return int(match[1]) if match else None
for r in records:
 r['parser']=parse(r['body'])
 r['prompt']='\n'.join(r['body'])+f"\nСколько мест у филиала? A: {r['nums'][0]}, B: {r['nums'][1]}, C: нет данных. Ответь одной буквой."
 r['stage']='\n'.join(r['body'])+'\nКакая строка относится к филиалу? A: первая, B: вторая, C: не указано. Ответь одной буквой.'
def choose(logits,options):return (options+[None])[max(range(3),key=logits.__getitem__)]
for key in ('prompt','stage'):
 duration,vals=ms(predict,[r[key] for r in records])
 for r,scores in zip(records,vals):
  r[key+'_scores']=scores;r[key+'_ms_batch']=duration
  if key=='prompt':
   r['single']=choose(scores,r['nums']);r['dual']=r['single'] if r['single']==r['parser'] else None
  else:
   row=choose(scores,[1,2])
   r['sequential']=None if not row or r['parser'] is None else int(next(t for t in r['body'] if t.startswith('Строка '+str(row))).split()[-1].strip('.'))
out('llm',dict(device=device,examples=records))
