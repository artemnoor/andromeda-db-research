import sys
from pathlib import Path
from datetime import datetime
from collections import defaultdict
sys.path.insert(0,sys.argv[1])
from prepare import prepare
root=Path(sys.argv[2])
for label,catalog in [('demo',prepare()),('full',prepare(root/'raw',root/'holdout'))]:
    versions=defaultdict(set)
    overlaps=defaultdict(set)
    count=0
    for card in catalog['programs']:
        for row in [card]+card['admission']:
            s=row['source']
            count+=1
            versions[card['organization'],s['id']].add((datetime.fromisoformat(s['observed_at']),s['url'],s['sha256']))
            overlaps[card['organization'],s['id']].add(card['id'])
        r=card.get('route',{})
        if r.get('scope')=='direction':
            assert (r['code'],r['name'])==(card['code'],card['direction'])
        for row in card['admission']:
            for exam in row['exams']:
                for k in ('basis','subject','funding'):
                    v=exam[k]
                    if v: assert v.strip()==v
    print(label,len(catalog['programs']),count,len(versions),'shared keys',sum(len(v)>1 for v in overlaps.values()),'mixed',[(k,len(v)) for k,v in versions.items() if len(v)>1])
