from common7 import *
logs=[]
for n in [2,10,50]:
 for seed in range(100):
  rng=random.Random(seed)
  members=[dict(id=i,links=[1000+i],price=10) for i in range(n)]
  before=copy.deepcopy(members)
  ops=[(rng.randrange(n),rng.randint(11,99)) for _ in range(100)]
  common=[('shared',i) for i in range(10)]
  grouped=list(range(n));rng.shuffle(grouped)
  for i,val in ops:members[i]['price']=val
  grouped.clear()
  queue=[x for x in common if x[0]=='shared']
  assert len(queue)==10 and not grouped
  for i,m in enumerate(members):
   assert m['links']==before[i]['links'] and m['price']==next((v for idx,v in reversed(ops) if idx==i),10) and before[i]['price']==10
  logs.append([n,seed,digest(enc(before)),digest(enc(members)),len(queue)])
dump('raw/retest/undo.json',logs)
