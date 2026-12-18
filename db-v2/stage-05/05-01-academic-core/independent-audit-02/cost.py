"""Function attribution, isolated DB-level counters. Single editor transaction."""
import json
from time import perf_counter
from psycopg import sql
from scale import H, local
from andromeda_db2 import operations_publication as pub


def run(db):
    org = H.make_org(db,'cost')
    oid = org['org_id']
    t = org['roles']['editor']['token']
    p = org['prov']
    H.add_full_dataset(db,org,label='full')
    with db.admin(autocommit=True) as c:
        with db.connect('editor') as e:
            for j in range(1500):
                e.execute("""select core.add_designation(%s,%s,'organization',%s,%s,'official','en',
                  null,null,false,false,'active',null,%s,%s,%s)""",
                  (t,oid,oid,f'name-{j}',p['observation_id'],p['decision_id'],f'name-{j}'))
        c.execute('analyze')
        refs = [(k,str(v)) for k,v in c.execute('select * from pub._required_full_snapshot(%s,now()) order by 1,2',(oid,))]
        name = c.execute('select current_database()').fetchone()[0]
        assert name.startswith('andromeda_db2_test_')
        c.execute(sql.SQL("alter database {} set track_functions='all'").format(sql.Identifier(name)))
        with db.connect('editor') as e:
            rid = pub.create_release(e,t,oid,'academic','measure')
            start = perf_counter()
            pub.add_manifest_entries(e,t,rid,refs)
            elapsed = perf_counter()-start
            rows = e.execute("""select schemaname||'.'||funcname, calls, round(total_time::numeric,2)::float,
                 round(self_time::numeric,2)::float from pg_stat_xact_user_functions
                 where calls>0 order by self_time desc limit 25""").fetchall()
            assert rows
            print(json.dumps(dict(entries=len(refs),seconds=elapsed,functions=rows),indent=2))


if __name__ == '__main__':
    env = local()
    try:
        run(env.new_db())
    finally:
        env.close()
