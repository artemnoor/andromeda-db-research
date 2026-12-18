"""Synthetic multi-campus cohorts, one isolated process per product revision."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

sys.path.append(str(Path(__file__).resolve().parents[1] / 'independent-audit-02'))
from scale import H, local, revise
from andromeda_db2 import operations_publication as pub


def sample(fn, repeats=3):
    previous = fn()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        assert fn() == previous
        samples.append(round(1000 * (time.perf_counter() - start), 2))
    return dict(median_ms=statistics.median(samples), samples_ms=samples)


def populate(db, n, size):
    org = H.make_org(db, f'fleet-{n}')
    ds = H.add_full_dataset(db, org, label=f'd-{n}')
    oid = org['org_id']
    org['prov'] = db.seed_provenance(oid, org['roles'], label=f'programs-{n}')
    common = org['roles']['editor']['token'], oid
    evidence = org['prov']['observation_id'], org['prov']['decision_id']
    refs = []
    with db.connect('editor') as c:
        for i in range(size):
            def add(name, args, values):
                return c.execute(f"select prg.{name}(%s,%s,{args},%s,%s,%s)",
                                 (*common, *values, *evidence, f'{name}-{n}-{i}')).fetchone()[0]
            p = add('create_program', "%s,%s,'main','active',2026,null,null,null,false,false",
                    [ds['direction']['entity_id'], f'Program {i}'])
            profile = add('create_profile', "%s,%s,%s,'known','profile','active',null,null,false,false",
                          [p['entity_id'], f'Profile {i}', f'X-{i}'])
            imp = add('create_implementation', """%s,2026,%s,'очная','known','ru','known',null,
                      null,null,'known',null,'unknown',null,'active',null,null,false,false""",
                      [p['entity_id'], profile['entity_id']])
            for kind, obj in [('program',p),('profile',profile),('implementation',imp)]:
                refs.append((kind,obj['version_id']))
            for name, obj, key in [('add_program_unit',p,'unit'),('add_implementation_unit',imp,'unit'),
                                   ('add_implementation_campus',imp,'campus')]:
                add(name,"%s,%s,'delivery',null,null,false,false",[obj['entity_id'],ds[key]['entity_id']])
    H.record_receipts_for_refs(db, org, refs)
    return org, len(ds['components']) + size * 7


def run(db):
    orgs = []
    releases = []
    expected = []
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=os.environ['ANDROMEDA_PRODUCT_ROOT'], text=True).strip()
    with db.admin(autocommit=True) as c:
        def scalar(sql, *args):
            return c.execute(sql,args).fetchone()[0]

        assert scalar('show server_version_num') == '160012'
        start = time.perf_counter()
        for i in range(1,31):
            size = 151 if i==2 else 10*((i-1)%5+1)
            org, entries = populate(db,i,size)
            expected.append(entries)
            orgs.append(org)
            first = orgs[0]
            owner = first['org_id']
            user = first['roles']['reader']['actor_id']
            if i>1:
                H.grant_all(db,org['org_id'],user,'read')
            if i not in (1,2,5,10,20,30):
                continue
            ids = [o['org_id'] for o in orgs]
            for depth in ([0,12] if i==30 else [0]):
                if depth:
                    with db.connect('editor') as writer:
                        for o in orgs:
                            prev = o['org_version_id']
                            for j in range(depth):
                                prev = revise(writer,o,prev,f'revision-{j}')
                            o['org_version_id'] = prev
                    for o in orgs:
                        H.record_receipts_for_refs(db,o,[('organization',o['org_version_id'])])
                c.execute('analyze')
                def single(oid):
                    return [(k,str(v)) for k,v in c.execute(
                        "select * from pub._required_full_snapshot(%s,now()) order by 1,2",(oid,))]
                def all_counts():
                    return [r[0] for r in c.execute("""select count(*) from unnest(%s::uuid[]) with ordinality x(id,n)
                          cross join lateral pub._required_full_snapshot(x.id,now()) s group by n order by n""",(ids,))]
                assert all_counts()==expected
                refs = single(owner)
                result = dict(sha=sha,orgs=i,depth=depth,entries=sum(expected),first_entries=len(refs),
                              versions=scalar('select count(*) from prv.version_catalog'),
                              sources=scalar('select count(*) from prv.source'),
                              programs=scalar('select count(*) from prg.program'),
                              receipts=scalar('select count(*) from prv.accepted_fact'),
                              first=sample(lambda: single(owner)),fleet=sample(all_counts))
                for role in ('editor','reviewer','reader'):
                    actor = first['roles'][role]
                    actor['token'] = db.issue_token_for(role,actor['actor_id'],[role],owner)
                t = time.perf_counter()
                release = H.publish_release(db,first,refs,key=f'cohort-{i}-{depth}')
                assert release['validation']['status']=='passed' and release['activation']
                result['publish_ms'] = round((time.perf_counter()-t)*1000,2)
                releases.append(release['release_id'])
                result['issues'] = len(releases)
                tok = first['roles']['reader']['token']
                with db.connect('reader',autocommit=True) as rd:
                    def active():
                        data = pub.read_active_release(rd,tok,owner,'academic')
                        assert len(data['entries'])==len(refs)
                        return data['id']
                    assert active()==releases[-1]
                    result['active'] = sample(active)
                    assert pub.read_release(rd,tok,releases[0])['id']==releases[0]
                    assert pub.verify_release(rd,tok,releases[0])['valid']
                    result['auth'] = sample(lambda:rd.execute("""select gov.authorize_joint(%s,'read',%s::uuid[],
                        'academic','organization',%s,'not_applicable','canonical')""",(tok,ids,owner)).fetchone()[0])
                result['bytes'] = scalar('select pg_database_size(current_database())')
                result['elapsed_s'] = round(time.perf_counter()-start,1)
                print(json.dumps(result),flush=True)


if __name__ == '__main__':
    env = local()
    try:
        run(env.new_db())
    finally:
        env.close()
