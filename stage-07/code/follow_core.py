from common7 import *
def save_trial(key,val):dump(Path("raw/retest")/(key+".json"),val)
R=Path('raw/retest');R.mkdir(exist_ok=True)
def time_travel(c):
 hist=get('raw/history.json')['events']
 q=c.execute
 q("""create temp table snapshots7(release int,id int,v int,rule int,changed int,valid daterange,primary key(release,id));
 create temp table versions7(id int,v int,rule int,changed int,valid daterange,known int4range, primary key(id,changed));
 create index on versions7 using gist(valid);create index on versions7 using gist(known);
 create temp table published7(release int primary key,visible int,rule int);
 create temp table edits7(release int,id int,reason text,primary key(release,id))""")
 state={i:(450000,1,0) for i in range(1000)};history=collections.defaultdict(list)
 with c.cursor().copy('copy snapshots7 from stdin') as cp:
  for no in range(101):
   if no:
    for k,x,r in hist[no-1]['items']:state[k]=(x,r,no)
   for k,v in state.items():
    cp.write_row((no,k,*v,'[2026-01-01,2027-01-01)'))
    if v[2]==no:history[k].append(v)
 with c.cursor().copy('copy versions7 from stdin') as cp:
  for k,events in history.items():
   for i,(v,r,t) in enumerate(events):
    end=events[i+1][2] if i+1<len(events) else ''
    cp.write_row((k,v,r,t,'[2026-01-01,2027-01-01)',f'[{t},{end})'))
 q("insert into published7 select t,t+2,case when t<50 then 1 else 2 end from generate_series(0,100)t;insert into edits7 select changed,id,'approved correction' from versions7")
 hashes=[]
 for t in range(101):
  a=q('select id,v,rule,changed from snapshots7 where release=%s order by id',(t,)).fetchall()
  b=q("select id,v,rule,changed from versions7 where valid @> date '2026-06-04' and known @> (select release from published7 where visible=%s) order by id",(t+2,)).fetchall()
  assert a==b
  hashes.append(digest(enc(b)))
 q("""create temp table fee(cohort int,v int,valid int4range,known int4range);
 insert into fee values (2025,450000,'[1,31)','[1,)'),(2026,450000,'[1,31)','[1,5)'),(2026,450000,'[1,3)','[5,)'),(2026,460000,'[3,10)','[5,)'),(2026,450000,'[10,31)','[5,)')""")
 tests=[]
 for cohort,day,seen in itertools.product([2025,2026],range(1,31),range(1,11)):
  ans=q("select v from fee where cohort=%s and valid @> %s::int and known @> %s::int",(cohort,day,seen)).fetchall()
  assert ans==[(460000 if cohort==2026 and 3<=day<=9 and seen>=5 else 450000,)]
  tests.append([cohort,day,seen,ans[0][0]])
 sizes={k:q('select pg_total_relation_size(%s::regclass)',(k,)).fetchone()[0] for k in ['snapshots7','versions7','published7','edits7']}
 save_trial('history',dict(bytes=sizes,release_hashes=hashes,tests=tests))
def shared():
 trials=[]
 for seed in range(5):
  rng=random.Random(310+seed)
  state={k:[rng.randint(0,200) for _ in range(30)] for k in range(100)}
  def build(k):return (sum(state[k]),max(state[k]),digest(enc(state[k])))
  def group(k):return [k%10,10+k%3,13]
  def combine(g,local):return [sum(local[k][0] for k in state if g in group(k)),max(local[k][1] for k in state if g in group(k))]
  local={k:build(k) for k in state};agg={g:combine(g,local) for g in range(14)}
  for k in rng.sample(list(state),100):
   old=local.copy();state[k][0]+=1
   local[k]=build(k)
   for g in group(k):agg[g]=combine(g,local)
   assert local=={j:build(j) for j in state}
   for g in range(14):
    all_values=[n for j,values in state.items() if g in group(j) for n in values]
    assert agg[g]==[sum(all_values),max(all_values)]
   assert len([j for j in old if old[j] is not local[j]])==1
   trials.append([seed,k,group(k),digest(enc(agg))])
 save_trial('aggregate',trials)
def validity():
 src=Path('code/extract.py').read_text(encoding='utf8')
 exec(src[:src.index("s=F['S13']")],globals())
 s=F['S13'];logs=[]
 for n in range(100):
  for suffix in ['',' / филиал',' / кроме квоты']:
   head=f'Вуз {n} / 2026 / группа Г1 / бюджет / всего'+suffix
   candidate=s['candidate']|{'context_hash':digest(head.encode())}
   try:original=verify(candidate,head,s['text'],'f1')
   except ValueError:original='exception'
   logs.append([head,original])
 # Missing header prefix and incorrect campus must not pass validation.
 def guarded(c,h,text,f):
  if len(h.split(' / '))!=5 or not re.fullmatch(r'Вуз \d+ / \d{4} / группа Г\d+ / бюджет / всего',h):return 'manual'
  if not re.fullmatch(r'\d{2}\.\d{2}\.\d{2} \| \d+',text):return 'manual'
  return verify(c,h,text,f)
 stats=collections.Counter()
 for i in range(100):
  for pos in ['clean','wrong','bad type','extra','missing','number','foreign','cut','group','quota']:
   h=f'Вуз {i} / 2026 / группа Г1 / бюджет / всего'
   t=s['text']
   if pos=='extra':h+=' / филиал'
   if pos=='missing':h=h.replace('группа ','')
   if pos=='number':t='01.03.02 | 6O'
   c=s['candidate']|dict(context_hash=digest(h.encode()),evidence=t)
   c.update({'wrong':{'amount':61},'bad type':{'amount':False},'foreign':{'fragment':'f9'},'cut':{'evidence':''},'group':{'group':'Г2'},'quota':{'metric':'quota'}}.get(pos,{}))
   res=guarded(c,h,t,'f1')
   assert (res=='review')==(pos=='clean')
   stats[pos]+=1
 save_trial('validator',dict(original=logs,guarded=stats))
def freshness():
 with db('heavy') as c:
  with c.transaction(force_rollback=True):
   a=c.execute("select id,release_id,study_plan_id,ordinal,hours from public.curriculum_items where hours>0 order by id limit 1").fetchone()
   def read():return c.execute('select hours from z7.lines where release_id=%s and study_plan_id=%s and ordinal=%s',a[1:4]).fetchone()[0]
   old=read();assert a[-1]==old
   after=c.execute('update public.curriculum_items set hours=hours+1 where id=%s returning hours',(a[0],)).fetchone()[0]
   stale=read()
   c.execute('update z7.lines set hours=%s where release_id=%s and study_plan_id=%s and ordinal=%s',(after,*a[1:4]))
   corrected=read()
   assert corrected==after
  assert read()==old
  save_trial('projection',dict(old=old,new=after,projected=stale,patched=corrected,rollback=read()))
with db() as c:time_travel(c)
shared();validity();freshness()