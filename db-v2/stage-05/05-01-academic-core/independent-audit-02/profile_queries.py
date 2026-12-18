"""Run remediation-02 probe and inspect the same disposable database before teardown."""
from pathlib import Path
import os
import sys
import json
from scale import sample
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'remediation-02/scripts'))
import probe


def hot(node):
    # Local work only, buffers in the parent include its children.
    children = node.get('Plans', [])
    key = 'Shared Hit Blocks'
    own = node.get(key, 0) - sum(n.get(key, 0) for n in children)
    yield [own, node['Node Type'], node.get('Relation Name', '-'),
           node.get('Actual Loops'), node.get('Actual Rows')]
    for child in children:
        yield from hot(child)


def detail(c, data, rid, org, refs):
    if data['schema'] != '0008_quarantine':
        return
    body = c.execute("""select prosrc from pg_proc
        where oid='pub._collect_provenance_errors(uuid)'::regprocedure""").fetchone()[0]
    sql = body.replace('p_release_id', '%s::uuid')
    assert sql.count('%s') == 1
    for stage in ['initial', 'analyzed']:
        if stage == 'analyzed':
            c.execute('analyze')
        for label, query in [('original', sql), ('trace_once',
                sql.replace('WITH entries AS', 'WITH traced AS MATERIALIZED (SELECT * FROM prv.traceable_observation), entries AS')
                   .replace('LEFT JOIN prv.traceable_observation o', 'LEFT JOIN traced o'))]:
            assert c.execute(query, (rid,)).fetchone()[0] == []
            result = c.execute('explain (analyze,buffers,format json,timing off) '+query, (rid,)).fetchone()[0][0]
            plan = result['Plan']
            data[stage+'_'+label] = dict(ms=sample(c,query,(rid,),3), hits=plan['Shared Hit Blocks'],
                                       hot=sorted(hot(plan), reverse=True)[:5])
    data['roots_ms'] = sample(c, 'select count(*) from pub._snapshot_roots(%s,now())', (org,))
    data['closure_ms'] = sample(c, 'select count(*) from pub._required_full_snapshot(%s,now())', (org,))
    data['lineage_ms'] = sample(c, "select idn._lineage_orgs('organization',%s,now())", (org,), 31)
    from andromeda_db2.operations_publication import exact_coverage
    from psycopg.types.json import Jsonb
    data['bounded_ms'] = {}
    for size in (50, 250, 750, 1479):
        val = c.execute("select pub._normalize_exact_coverage(%s)", (Jsonb(exact_coverage([org], refs[:size])),)).fetchone()[0]
        c.execute('create temp table if not exists selected(criteria jsonb)')
        c.execute('truncate selected')
        c.execute('insert into selected values(%s)', (Jsonb(val),))
        timing = []
        for expression in ['pub._normalize_exact_coverage(criteria)', 'criteria']:
            q = f"select {expression}->'scope_org_ids' from selected"
            assert c.execute(q).fetchone()[0] == [str(org)]
            timing.append(sample(c, q))
        data['bounded_ms'][size] = timing


if __name__ == '__main__':
    if os.getenv('AUDIT_TEMPLATE_DB') or os.getenv('AUDIT_ADMIN_DSN'):
        raise RuntimeError('Only disposable clusters')
    # Preserve the upstream import, measurement order and assertions verbatim.
    src = Path(probe.__file__).read_text(encoding='utf8')
    anchor = 'assert sum(data["structural_rows"].values()) == 897'
    assert src.count(anchor) == 1
    exec(compile(src.replace(anchor, anchor+'\n            detail(c, data, rid, org, refs)'),
                 probe.__file__, 'exec'), dict(__name__='__main__', __file__=probe.__file__, detail=detail))
