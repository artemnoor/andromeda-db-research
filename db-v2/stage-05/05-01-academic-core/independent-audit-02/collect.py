"""Create allowlisted summaries from private logs. No raw tracebacks, paths or source rows."""
import json
import re
import sys
from pathlib import Path
from collections import Counter

root = Path(sys.argv[1])
dest = Path(__file__).resolve().parent / "results"
dest.mkdir(exist_ok=True)


def dump(name, obj):
    (dest / (name+'.json')).write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n', encoding='utf8', newline='\n')


def read(file):
    return (root/file).read_text(encoding="utf-8-sig")


def load(name):
    return json.loads(read(name+'.json'))


def subset(d, keys):
    return {k:d[k] for k in keys.split()}


d = load('provenance_audit')
d['counts'].pop('activation_id', None)
dump('import', subset(d, 'all_receipts_assert_receipt_checked complete_chain_count counts roundtrip unknowns_preserved entries_by_kind receipts_by_kind non_null_canonical_fields_without_predicate_receipt'))
inv = load('inventory')
inv['schema_inventory'] = {k:v for k,v in inv['schema_inventory'].items() if isinstance(v,int)}
sweep = load('scope_sweep')
inv['sweep'] = dict(Counter(x for row in sweep.values() for x in row.values()))
inv['endpoints'] = len(sweep)
dump('schema', subset(inv, 'product postgres schema_inventory deploy fingerprint immutable_0001_0006 sweep endpoints'))
dump('scope', sweep)
for name in ['base','product']:
    diag = load(name+'-probe')
    diag.pop('digest')
    diag['plans'] = {k:{key:v[0]['Plan'][key] for key in
                     ('Shared Hit Blocks','Temp Read Blocks','Temp Written Blocks')} for k,v in diag['plans'].items()}
    dump(name, dict(benchmark=load(name+'-bench'),probe=diag))
for name in ['campus','overlay','base-cost','product-cost']:
    dump(name,load(name))
for name in ['scale','bounded']:
    dump(name,[json.loads(line) for line in read(name+'.jsonl').splitlines()])

tests = {}
for group in ('base','original','red1','red2','product','pair','reverse','positive','zone','reordered'):
    log = read(group+'.log')
    tests[group] = dict(re.findall(r'::(test_[\w\[\].-]+)\s+(PASSED|FAILED|SKIPPED|ERROR)\s+\[',log))
    tail = log.strip().splitlines()[-1]
    if ' in ' in tail:
        for code in ('passed','failed','skipped'):
            n = re.search(r'(\d+) '+code,tail)
            assert list(tests[group].values()).count(code.upper()) == (int(n[1]) if n else 0), group
    print(group,Counter(tests[group].values()))
dump('tests',tests)
