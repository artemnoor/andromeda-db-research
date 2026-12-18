"""Characterization of public operations. SQL reads by admin are diagnostics only."""
import json
from pathlib import Path
import psycopg
from scale import H, local, revise


def run(db):
    org = H.make_org(db, "audit")
    ds = H.add_full_dataset(db, org, label="one")
    oid = org["org_id"]
    it, et, rt = (org["roles"][k]["token"] for k in ("importer", "editor", "reader"))
    out = {}
    with db.connect('editor', autocommit=True) as e, db.connect('importer', autocommit=True) as i, \
            db.admin(autocommit=True) as c:
        def begin(rev):
            return i.execute("select ing.begin_ingestion_run(%s,%s,'one',%s,%s)",
                             (it, oid, rev, 'a'*64)).fetchone()[0]

        rid = begin('revision-1')['run_id']

        def finish(count):
            return e.execute("""select ing.finish_ingestion_run(%s,%s,%s,'partial',
                              jsonb_build_object('quarantine',%s::int))""", (et, oid, rid, count)).fetchone()[0]

        def quarantine(line):
            return i.execute("""select ing.quarantine_row(%s,%s,%s,'fixture',%s,'key',
                 'ambiguous','{}',%s)""", (it, oid, rid, line, org['prov']['observation_id'])).fetchone()[0]

        first = quarantine(1)
        finish(1)
        assert quarantine(1) == first
        quarantine(2)
        out['late_quarantine'] = dict(replay_count=begin('revision-1')['counts']['quarantine'],
            actual=c.execute("select count(*) from ing.quarantine_item where run_id=%s", (rid,)).fetchone()[0])
        finish(3)
        out['second_finish_replay_count'] = begin('revision-1')['counts']['quarantine']
        out['different_revision_same_digest_replayed'] = begin('revision-2')['replayed']

        # One writer pending while an independent connection validates and activates.
        with db.connect('editor') as writer:
            prev = revise(writer, org, org['org_version_id'], 'later')
            sealed = H.publish_release(db, org, ds['components'], key='before-commit')
            assert sealed['activation'] and sealed['validation']['status'] == 'passed'
            rel = sealed['release_id']
            def reconstructed():
                return c.execute("""select pub._collect_coverage_errors(release_id,policy_key,
                    policy_version,evaluated_at) from pub.release_validation where release_id=%s""",
                    (rel,)).fetchone()[0]
            assert not reconstructed()
        with db.connect('reader') as reader:
            proof = reader.execute("select pub.verify_release(%s,%s)", (rt, rel)).fetchone()[0]
            out['late_commit'] = dict(verified=proof['valid'], coverage=proof['coverage_verified'],
                recomputed=sorted(x.split(':')[0] for x in reconstructed()))
        # Non-overlapping business time for two successive names.
        versions = []
        for j in (2025, 2026):
            v = e.execute("""select core.add_organization_version(%s,%s,%s,%s,'university',null,
                null,'active',make_date(%s,1,1),make_date(%s,1,1),false,false,%s,%s,%s,null)""",
                (et, oid, oid, f'name-{j}', j, j+1, prev if not versions else None,
                 org['prov']['observation_id'],org['prov']['decision_id'])).fetchone()[0]['version_id']
            versions.append(v)
        H.record_receipts_for_refs(db, org, [('organization', v) for v in versions])
        snap = [(k,str(v)) for k,v in c.execute('select * from pub._required_full_snapshot(%s,now())',(oid,))]
        assert set(versions) == {v for k,v in snap if k == 'organization'}
        release = e.execute("select pub.create_release(%s,%s,'academic','two-periods')", (et,oid)).fetchone()[0]
        for v in versions:
            try:
                e.execute("select pub.add_release_entry(%s,%s,'organization',%s)", (et,release,v))
            except psycopg.Error as error:
                assert v == versions[-1] and error.sqlstate == '23514'
                out['two_periods'] = dict(required=len(versions), rejected=error.diag.message_primary)
        one = H.publish_release(db, org, [(k,v) for k,v in snap if v != versions[0]],key='only-last')
        out['one_period_full'] = [x.split(':')[0] for x in one['validation']['errors']]
        # Experimental overlay installed only after the control run above.
        c.execute(Path(__file__).with_name('alternatives.sql').read_text(encoding='utf8'))
        assert quarantine(1) == first
        out['overlay'] = {}
        for label, fn in [('new_row', lambda: quarantine(3)), ('new_result', lambda: finish(4))]:
            try:
                fn()
            except psycopg.Error as error:
                assert error.sqlstate == '55000'
                out['overlay'][label] = error.sqlstate
            else:
                raise AssertionError(label)
        assert begin('revision-1')['counts']['quarantine'] == 3
        for day, expected in [('2025-12-31',versions[:1]), ('2026-01-01',versions[1:]), ('2027-01-01',[])]:
            found = c.execute('select * from audit_lab.at_date(%s,%s,now())',(oid,day)).fetchall()
            assert [str(x[0]) for x in found] == expected
            out['overlay'][day] = len(found)
        print(json.dumps(out, indent=2))


if __name__ == '__main__':
    env = local()
    try:
        run(env.new_db())
    finally:
        env.close()
