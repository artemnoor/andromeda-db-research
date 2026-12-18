"""Same intended sets and SQL API. Move declaration inside the same transaction."""
from time import perf_counter
import json
from psycopg.types.json import Jsonb
from scale import local, H
from andromeda_db2 import operations_publication as pub


def run(db):
    org = H.make_org(db, 'bounds')
    oid = org['org_id']
    ds = H.add_full_dataset(db, org, label='bounded')
    tok = org['roles']['editor']['token']
    reviewer = org['roles']['reviewer']['token']
    obs = org['prov']
    with db.connect('editor', autocommit=True) as e, db.connect('reviewer', autocommit=True) as r, db.admin(autocommit=True) as c:
        refs = list(ds['components'])
        for n in (50,250,750,1479):
            with e.transaction():
                for j in range(len(refs),n):
                    e.execute("""select core.add_designation(%s,%s,'organization',%s,%s,
                         'official','en',null,null,false,false,'active',null,%s,%s,%s)""",
                         (tok,oid,oid,f'bounded-{j}',obs['observation_id'],obs['decision_id'],f'name-{j}'))
            refs = [(k,str(v)) for k,v in c.execute("select * from pub._required_full_snapshot(%s,now())",(oid,))]
            assert len(refs)==n
            intended = Jsonb(pub.exact_coverage([oid],refs))
            digests = []
            row = {'entries':n}
            for first in ([True,False] if n in (50,750) else [False,True]):
                key = f'order-{n}-{first}'
                decision = H.create_decision(db,org,'publish',key)
                start = perf_counter()
                with e.transaction():
                    rid = pub.create_release(e,tok,oid,'academic',key)
                    def declare():
                        e.execute("select pub.set_release_coverage(%s,%s,'bounded',%s)",(tok,rid,intended))
                    if first:
                        declare()
                    pub.add_manifest_entries(e,tok,rid,refs)
                    if not first:
                        declare()
                row['before_s' if first else 'after_s'] = round(perf_counter()-start,4)
                validation = pub.validate_release(r,reviewer,rid,decision)
                assert validation['status']=='passed', validation['errors'][:2]
                digests.append(validation['manifest_digest'])
            row['same_digest'] = digests[0]==digests[1]
            print(json.dumps(row),flush=True)


if __name__ == '__main__':
    env = local()
    try:
        run(env.new_db())
    finally:
        env.close()
