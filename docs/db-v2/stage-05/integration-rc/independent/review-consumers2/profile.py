from pathlib import Path
from collections import defaultdict
from andromeda_api.application.compat_import import project_bundle,project
from andromeda_api.application.compat_profiles import CATEGORY
source=Path('../p/backend/data/bmstu-2026')
mapped=project_bundle(source)
print('bundle',mapped.input_digest)
data=project(mapped)
plans=defaultdict(list)
for item in data:
    r=item['body']
    if item['kind']=='profiles': profiles=r
    if item['kind']=='items': plans[r['study_plan_key']].append(r)
totals=[]
for p in profiles['profiles']:
    rows=[r for r in plans[p['plan_key']] if not r['general_education_category'] and r['workload_scope'] not in {'optional','non_credit'} and (r['hours'] or 0)>0]
    known=sum(r['hours'] for r in rows)
    verified=sum(r['hours'] for r in rows if r['discipline_name'] in CATEGORY)
    assert verified==p['assigned_hours']
    totals.append((p['program_key'],len(rows),p['assigned_rows'],known,p['assigned_hours'],p['total_hours']))
print('total',len(totals),'wrong',sum(a[3]>a[5] for a in totals),'known',sum(a[3] for a in totals),'assigned',sum(a[4] for a in totals))
print(totals[:2])
