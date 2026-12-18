"""Shared publication, two channels, two organizations, synthetic data only."""
import json
import os
from pathlib import Path
from uuid import uuid4

import psycopg
import reaudit_helpers as H
import reauditlib as L
from andromeda_db2 import operations_publication as pub


def experiment(db):
    result = {}
    a, b = [H.make_org(db, name) for name in ('host', 'speaker')]
    oid = a['org_id']
    roles = a['roles']
    tokens = {name: roles[name]['token'] for name in ('editor', 'reviewer', 'reader')}
    material = H.add_full_dataset(db, a, label='academic')
    site = material['campus']['version_id']
    club, venue, vv, m1, m2, event, other, v1, v2, v3 = [uuid4() for _ in range(10)]

    def grant(role, permission):
        H.grant_all(db, b['org_id'], roles[role]['actor_id'], permission)
        for key in tokens:
            tokens[key] = db.issue_token_for(key, roles[key]['actor_id'], [key], oid)

    def rejected(label, fn, code='42501'):
        try:
            fn()
        except psycopg.Error as error:
            assert error.sqlstate == code, error.sqlstate
            result[label] = code
        else:
            raise AssertionError(label)

    with db.admin(autocommit=True) as c, db.connect('editor', autocommit=True) as e, \
            db.connect('reader', autocommit=True) as r, db.connect('reviewer', autocommit=True) as rv:
        result['postgres'] = c.execute('show server_version').fetchone()[0]
        assert result['postgres'] == '16.12'
        c.execute(Path(__file__).with_name('adapter.sql').read_text(encoding='utf8'))
        c.execute("insert into campus_lab.club values(%s,%s,'Science')", (club, oid))
        c.execute('insert into campus_lab.member values(%s,%s),(%s,%s)', (m1, oid, m2, b['org_id']))
        c.execute('insert into campus_lab.event values(%s,%s),(%s,%s)', (event, club, other, club))

        def evidence(label, bad=False):
            return db.seed_provenance(oid, roles, label=label,
                                      extraction_status='failed' if bad else 'ok',
                                      epistemic_status='extraction_failed' if bad else 'known')

        room = evidence('room-101')
        c.execute("""insert into campus_lab.venue(id,version_id,site_version,room,obs,decision)
                     values(%s,%s,%s,'101',%s,%s)""", (venue, vv, site, room['observation_id'], room['decision_id']))

        def edition(v, rev, prev, hour, bad=False):
            proof = evidence(f'forum-{rev}-{hour}', bad)
            c.execute("""insert into campus_lab.edition
                       (id,event,rev,title,venue,slot,organizer,speaker,obs,decision,previous)
                       values(%s,%s,%s,%s,%s,tstzrange(%s,%s,'[)'),%s,%s,%s,%s,%s)""",
                      (v, event, rev, f'Forum {rev}', venue, f'2027-01-10 {hour}:00+00',
                       f'2027-01-10 {hour+1}:00+00', m1, m2, proof['observation_id'], proof['decision_id'], prev))
            if not bad:
                c.execute("""insert into campus_lab.booking select event,venue,slot from campus_lab.edition
                             where id=%s on conflict(event) do update set slot=excluded.slot""", (v,))

        def release(key):
            return pub.create_release(e, tokens['editor'], oid, 'campus', key)

        def add(rid, kind, ref):
            return pub.add_manifest_entries(e, tokens['editor'], rid, [(kind, str(ref))])

        def validate(rid):
            dec = pub.create_decision(rv, tokens['reviewer'], oid, 'publish', 'issue', [rid])
            return pub.validate_release(rv, tokens['reviewer'], rid, dec, policy_key='campus-lab')

        def activate(rid):
            return pub.activate_release(e, tokens['editor'], rid, 'publish')

        def active(channel='campus'):
            return pub.read_active_release(r, tokens['reader'], oid, channel)

        def fields(issue):
            return next(x['canonical']['fields'] for x in issue['entries'] if x['component_kind'] == 'ext_event')

        edition(v1, 1, None, 9)
        academic = H.publish_release(db, a, material['components'], key='university')
        assert academic['validation']['status'] == 'passed'
        first = release('first')
        rejected('editor_a', lambda: add(first, 'ext_event', v1))
        grant('editor', 'edit')
        add(first, 'ext_event', v1)
        rejected('reviewer_a', lambda: validate(first))
        grant('reviewer', 'decide')
        incomplete = validate(first)
        assert incomplete['status'] == 'failed' and any(
            x.startswith('manifest_reference_not_closed:ext_event') for x in incomplete['errors'])
        result['missing_venue'] = 'rejected'
        add(first, 'ext_venue', vv)
        proof1 = validate(first)
        assert proof1['status'] == 'passed', proof1['errors'][:3]
        rejected('publisher_a', lambda: activate(first))
        grant('editor', 'publish')
        at1 = activate(first)['activated_at']
        rejected('reader_a', active)
        rejected('verify_a', lambda: pub.verify_release(r, tokens['reader'], first))
        grant('reader', 'read')
        original = active()
        assert len(original['entries']) == 2 and fields(original)['title'] == 'Forum 1'
        assert original['id'] == first
        rejected('direct_table_read', lambda: r.execute('select * from campus_lab.edition'))

        edition(v2, 2, v1, 11)
        rejected('double_booking', lambda: c.execute("""insert into campus_lab.booking
            select %s,venue,slot from campus_lab.edition where id=%s""", (other, v2)), '23P01')
        second = release('second')
        add(second, 'ext_venue', vv)
        add(second, 'ext_event', v2)
        proof2 = validate(second)
        assert proof2['status'] == 'passed' and proof2['manifest_digest'] != proof1['manifest_digest']
        activate(second)
        assert active()['id'] == second and fields(active())['start'] != fields(original)['start']

        edition(v3, 3, v2, 13, bad=True)
        invalid = release('unavailable')
        add(invalid, 'ext_venue', vv)
        add(invalid, 'ext_event', v3)
        broken = validate(invalid)
        assert broken['status'] == 'failed' and any(
            x.startswith('entry_provenance_chain_broken:ext_event') for x in broken['errors']), broken['errors'][:3]
        result['failed_source'] = 'rejected'
        assert active()['id'] == second
        assert active('academic')['id'] == academic['release_id']
        historic = pub.read_release_at(r, tokens['reader'], oid, 'campus', at1)
        assert historic['id'] == first and historic['entries'] == original['entries']
        for rid in (first, second, academic['release_id']):
            proof = pub.verify_release(r, tokens['reader'], rid)
            assert proof['valid'] and proof['coverage_verified'] and proof['integrity_verified']
        result.update(academic_active=1, campus_activated=2, verified=3, historical_entries=len(historic['entries']))
        decision = pub.create_decision(rv, tokens['reviewer'], oid, 'retract', 'withdraw', [second])
        assert pub.retract_release(e, tokens['editor'], second, 'withdraw', decision)['status'] == 'retracted'
        assert active('academic')['id'] == academic['release_id']
        assert pub.read_release_at(r, tokens['reader'], oid, 'campus', at1)['entries'] == original['entries']
        result['topics'] = dict(c.execute("""select topic,count(*) from pub.outbox_event
                                             group by topic order by topic""").fetchall())
        assert result['topics'] == {'academic.release.activated': 1, 'campus.release.activated': 2,
                                    'campus.release.retracted': 1}, result['topics']
        return result


if __name__ == '__main__':
    if not __debug__ or os.getenv('AUDIT_ADMIN_DSN') or os.getenv('AUDIT_TEMPLATE_DB'):
        raise RuntimeError('Assertions and disposable cluster required')
    env = L.AuditEnv()
    try:
        print(json.dumps(experiment(env.new_db()), indent=2))
    finally:
        env.close()
