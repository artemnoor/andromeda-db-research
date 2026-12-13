from common7 import *
R=Path('raw/retest')
src=Path('code/extract.py').read_text(encoding='utf8')
exec(src[:src.index("s=F['S13']")])
R=Path('raw/retest')
s=F['S13']
test=[]
for i in range(1,101):
 for group in [f'группа Г{i}',f'группа Г{i+1} кроме Г{i}']:
  head='Вуз А / 2026 / '+group+' / бюджет / всего'
  candidate=s['candidate']|dict(group=f'Г{i}',context_hash=digest(head.encode()))
  before=verify(candidate,head,s['text'],'f1')
  after=before if re.fullmatch(r'группа Г\d+',group) else 'manual'
  test.append([group,before,after])
assert sum(x[1]=='review' for x in test)==200 and sum(x[2]=='review' for x in test)==100
dump(R/'exceptions.json',test)
with db('heavy') as c:
 with c.transaction(force_rollback=True):
  q=c.execute
  rows=q('select id,release_id,study_plan_id,ordinal,hours from public.curriculum_items where hours>0 order by id limit 100').fetchall()
  def read():
   return q('select count(*) from public.curriculum_items a join z7.lines b using (release_id,study_plan_id,ordinal) where a.id=any(%s) and a.hours is distinct from b.hours',([x[0] for x in rows],)).fetchone()[0]
  assert read()==0
  q('update public.curriculum_items set hours=hours+1 where id=any(%s)',([x[0] for x in rows],))
  missed=read();assert missed==100
  q('update z7.lines b set hours=a.hours from public.curriculum_items a where (b.release_id,b.study_plan_id,b.ordinal)=(a.release_id,a.study_plan_id,a.ordinal) and a.id=any(%s)',([x[0] for x in rows],))
  assert read()==0
 assert read()==0
 dump(R/'sync.json',dict(tested=len(rows),mismatch=missed,after=0,rollback=0))
