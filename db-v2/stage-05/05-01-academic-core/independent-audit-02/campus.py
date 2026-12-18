"""Cross-domain spike. All persons and events are synthetic."""
from pathlib import Path
import json
from uuid import uuid4
import psycopg
from scale import local, H


def run(db):
    a, b = [H.make_org(db, name) for name in ('host', 'partner')]
    at = a['roles']['editor']['token']
    read = a['roles']['reader']['token']
    club, venue, m1, m2, event, other, v1, v2, overlap = [uuid4() for _ in range(9)]
    result = {}
    with db.admin(autocommit=True) as c, db.connect('editor', autocommit=True) as e, \
            db.connect('reader', autocommit=True) as r:
        c.execute(Path(__file__).with_suffix('.sql').read_text(encoding='utf8'))
        site = e.execute("""select core.create_campus(%s,%s,'Main','known','City','City',null,null,
               'active',null,null,false,false,%s,%s,'campus')""",
               (at, a['org_id'], a['prov']['observation_id'], a['prov']['decision_id'])).fetchone()[0]
        c.execute("insert into campus_lab.club values(%s,%s,'Science')", (club,a['org_id']))
        c.execute("insert into campus_lab.venue values(%s,%s,'101')", (venue,site['version_id']))
        c.execute('insert into campus_lab.member values(%s,%s),(%s,%s)', (m1,a['org_id'],m2,b['org_id']))
        c.execute('insert into campus_lab.event values(%s,%s),(%s,%s)', (event,club,other,club))
        for v, ev, num, hour in [(v1,event,1,9),(v2,event,2,11),(overlap,other,1,11)]:
            c.execute("""insert into campus_lab.edition(id,event,rev,title,venue,slot,obs,decision)
                values(%s,%s,%s,%s,%s,tstzrange(%s,%s,'[)'),%s,%s)""",
                (v,ev,num,'Forum '+str(num),venue,f'2027-01-10 {hour}:00+00',f'2027-01-10 {hour+1}:00+00',
                 a['prov']['observation_id'],a['prov']['decision_id']))
            c.execute("""insert into campus_lab.participation values
                         (%s,%s,'organizer'),(%s,%s,'speaker')""", (v,m1,v,m2))

        def expect(label, code, op):
            try:
                op()
            except psycopg.Error as error:
                assert error.sqlstate == code, error.sqlstate
                result[label] = code
            else:
                raise AssertionError(label)

        def seal(v):
            return e.execute('select campus_lab.seal(%s,%s)', (at,v)).fetchone()[0]

        def get(v):
            return r.execute('select campus_lab.get_issue(%s,%s)', (read,v)).fetchone()[0]

        expect('one_publisher', '42501', lambda: seal(v1))
        H.grant_all(db,b['org_id'],a['roles']['editor']['actor_id'],'publish')
        at = db.issue_token_for('editor',a['roles']['editor']['actor_id'],['editor'],a['org_id'])
        first = seal(v1)
        expect('one_reader', '42501', lambda: get(v1))
        H.grant_all(db,b['org_id'],a['roles']['reader']['actor_id'],'read')
        read = db.issue_token_for('reader',a['roles']['reader']['actor_id'],['reader'],a['org_id'])
        old = get(v1)
        assert first != seal(v2)
        assert old == get(v1) and old['start'] != get(v2)['start']
        assert len(old['roles']) == 2
        expect('conflict', '23P01', lambda: seal(overlap))
        expect('direct_table_read', '42501', lambda: r.execute('select * from campus_lab.issue'))
        result['issues'] = c.execute('select count(*) from campus_lab.issue').fetchone()[0]
        assert result['issues'] == 2
        result['frozen_history'] = True
        result['policies'] = c.execute('select channel from pub.publication_policy').fetchall()
        result['catalog_event_count'] = c.execute("select count(*) from prv.version_catalog where version_id=%s",(v1,)).fetchone()[0]
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    env = local()
    try:
        run(env.new_db())
    finally:
        env.close()
