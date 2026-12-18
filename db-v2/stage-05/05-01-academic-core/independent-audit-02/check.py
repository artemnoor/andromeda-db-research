"""Offline consistency checks for the published evidence. Run without -O."""
import ast
import csv
import json
import re
from collections import Counter
from pathlib import Path

a = Path(__file__).resolve().parent
assert __debug__
for f in a.glob('*.py'):
    ast.parse(f.read_text(encoding='utf8'))
for f in a.glob('*.md'):
    for path in re.findall(r'\]\(([^)]+)\)', f.read_text(encoding='utf8')):
        if not path.startswith('https://'):
            assert (a / path.split('#')[0]).exists(), path
data = {f.stem:json.loads(f.read_text(encoding='utf8')) for f in (a/'results').glob('*.json')}
tests = data['tests']
for group, passed, failed in [('base',43,0), ('original',19,0), ('red1',0,4), ('red2',1,14),
                              ('product',66,1), ('pair',1,1), ('reverse',2,0), ('zone',1,0),
                              ('positive',21,0), ('reordered',67,0)]:
    assert Counter(tests[group].values()) == Counter(PASSED=passed,FAILED=failed), group
assert tests['product'].keys() == tests['reordered'].keys()
assert tests['pair'].keys() == tests['reverse'].keys()
assert tests['product']['test_migration_repeat_and_guard'] == 'FAILED'


def rows(name):
    with (a/name).open(encoding='utf-8-sig', newline='') as f:
        res = list(csv.DictReader(f))
    assert all(None not in row and None not in row.values() for row in res)
    assert len({r['id'] for r in res}) == len(res)
    return res


ac = rows('acceptance.csv')
findings = rows('findings.csv')
old = rows('../re-audit/acceptance-matrix.csv')
assert [(x['id'],x['criterion']) for x in ac] == [(x['id'],x['criterion']) for x in old]
assert Counter(x['independent'] for x in ac) == Counter(PASS=13,PARTIAL=5,FAIL=3)
assert Counter(x['author'] for x in ac) == Counter(PASS=14,PARTIAL=7)
assert {x['id'] for x in findings} == {x['id'] for x in rows('../re-audit/findings-verification.csv')+rows('../re-audit/new-findings.csv')}
assert len(findings) == 34
for x in ac+findings:
    for key in x['evidence'].split():
        if key.startswith('test_'):
            assert any(n.startswith(key) for g in ('product','positive') for n in tests[g]),key
        else:
            assert (a/'results'/key).is_file()
assert data['schema']['postgres']=='16.12' and len(data['schema']['immutable_0001_0006'])==12
assert len(data['scope'])==85 and sum(map(len,data['scope'].values()))==131
assert data['import']['complete_chain_count']==1459 and data['import']['roundtrip']['checked']==1096
assert data['campus']['issues']==2 and data['campus']['conflict']=='23P01'
assert data['overlay']['late_quarantine']==dict(actual=2,replay_count=1)
assert data['overlay']['one_period_full']==['full_coverage_missing']
assert data['overlay']['overlay']['new_result']=='55000'
assert [x['orgs'] for x in data['scale']]==[1,5,10,20,30,30]
assert len(data['bounded'])==4 and all(x['same_digest'] for x in data['bounded'])
for name in ['base','product']:
    assert data[name+'-cost']['entries']==1515
    assert sum(data[name]['probe']['structural_rows'].values())==897
    values=data[name]['benchmark']['validations']
    assert set(values)=={'1479','3479','10479'} and all(x['status']=='passed' for x in values.values())
print('OK', len(data), 'JSON, 21 criteria, 34 findings, references and test counts')
