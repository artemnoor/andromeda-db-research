from pathlib import Path
import sys,json,hashlib
rc=Path(sys.argv[1]).resolve()
sys.path[:0]=[str(rc/'data'),str(rc.parent/'05-03-01-curriculum-careers')]
root=Path(sys.argv[2]).resolve()
import prepare,lab,product_adapter
cards=[c for c in prepare.prepare(root/'raw',root/'holdout')['programs'] if c['program']=='nn-rpis']
plans=lab.load(root/'raw',True,include={c['source']['id'] for c in cards},new_raw=root/'holdout')
blind=Path(__file__).with_name('blind.json').read_bytes()
sha=lambda data:hashlib.sha256(data).hexdigest()
assert sha(blind)=='daac63c1541cee76dc062f84487eb01e5dce95151659bdd5de94b1e91bc9c351'
ref=json.loads(blind)
result={}
def check(k, ok):
    assert k not in result
    result[k]='PASS' if ok else 'FAIL'

check('scope',len(cards)==len(plans)==2 and {c['cohort'] for c in cards}=={2024,2025})
loc=lambda i:f'План!A{i}:CY{i}'
for c in cards:
    y=c['cohort']
    key=str(y)+' '
    f=f'nn-rpis-plan-{y}.xlsx'
    doc=ref[f]
    t=doc['Титул']
    rows=doc['План']
    e,o=next((e,o) for e,o in plans if e['cohort']==y)
    # No database calls. Academic ID is opaque to this transformation.
    n=product_adapter.normalize(e,o,None)
    check(key+'identity',c['source']['sha256']==doc['sha256']==sha((root/'raw'/f).read_bytes())
          and c['source']['id']==e['document']==f[:-5] and int(t['W40'])==n['cohort']==y
          and c['code']==t['D27'] and c['direction'] in t['D29'] and c['name']==t['D30']
          and c['level']=='bachelor' and 'бакалавр' in t['C40'] and c['organization']=='nn'
          and n['plan']=='nn-rpis:plan' and n['coverage']==c['coverage']=='parsed')
    check(key+'groups',len(n['groups'])==3)
    for r,(semester,*options) in doc['groups'].items():
        group=rows[r]['B'+r]
        check(key+'group '+r,any(g['key']==group and g['locator']==loc(r) and g['minimum']==g['maximum']==1 for g in n['groups'])
              and sorted(x['locator'] for x in n['elements'] if x['choice']==group and x['selectable'])==[loc(i) for i in options])
        for i in options:
            x,=[x for x in n['elements'] if x['locator']==loc(i)]
            term,=x['terms']
            values={q['measure']:q['value'] for q in term['quantities'] if q['state']=='known'}
            a=rows[str(i)]
            check(key+'option '+str(i),x['scope']=='choice' and x['title']==a[f'C{i}'] and x['code']==a[f'B{i}']
                  and term['semester']==semester and values['credits']==int(a[f'H{i}']) and values['hours']==int(a[f'K{i}'])
                  and x['observation']['competencies']==a[f'CY{i}'].split('; ') and term['controls'][0]['locator']==f'E{i}')
    check(key+'FTD05',any(x['code']=='ФТД.05' for x in n['elements'])==doc['has_FTD05'])
    for i,semester in [(6,1),(16,3),(50,2),(88,4)]+([(89,3)] if y==2025 else []):
        x,=[x for x in n['elements'] if x['locator']==loc(i)]
        a=rows[str(i)]
        match=x['title']==a[f'C{i}'] and x['code']==a[f'B{i}'] and x['observation']['competencies']==a[f'CY{i}'].split('; ')
        if i>=88: match &= x['scope']=='optional'
        if i==6: match &= [v['semester'] for v in x['terms']]==[1,2]
        for term in x['terms']:
            values={q['measure']:q['value'] for q in term['quantities'] if q['state']=='known'}
            if i!=6: match &= term['semester']==semester and values['hours']==int(a[f'K{i}']) and values['credits']==int(a[f'H{i}'])
            else: match &= values['hours']==72 and values['credits']==2
            if i==16: match &= values['Лек']==int(a['AM16']) and values['Пр']==int(a['AO16'])
            if i==50: match &= term['controls'][0]['locator']==('D50' if y==2024 else 'E50') and values['СР']==int(a['AI50'])
        check(key+'row '+str(i),match)
    if y==2024:
        check('2024 no carryover',not c['admission'])
        continue
    a,=c['admission']
    f='adm-unn25.pdf'
    check('campaign',a['year']==2025 and a['source']['sha256']==ref[f]['sha256']==sha((root/'campaigns'/f).read_bytes())
          and 'с. 4, 09.03.04, СОО' in a['source']['locator'] and len(a['exams'])==4)
    for slot,title,value in [(1,'Профильная математика',40),(2,'Информатика',44),(2,'Физика',39),(3,'Русский язык',40)]:
        check(title,any(x['basis']=='СОО' and x['slot']==slot and x['subject']==title and x['minimum']==value
              and x['applicability']=='limited' and x['minimum_state']=='known' for x in a['exams']))
    demo=json.loads((rc/'excerpt.json').read_bytes())['plan']
    check('demo',demo['groups']==n['groups'] and len(demo['elements'])==8 and
          all(any(all(z[k]==x[k] for k in ['locator','title','code','choice','selectable']) and not z['terms']
              for z in demo['elements']) for x in n['elements'] if x['selectable']))
print(json.dumps(result,ensure_ascii=False,indent=2))
assert all(x=='PASS' for x in result.values())
