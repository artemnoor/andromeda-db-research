"""Synthetic organization cohorts. Run via the environment in REPRODUCE.md."""
import json
import os
import statistics
import time
import reaudit_helpers as H
import reauditlib as L


def local():
    if os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new disposable cluster")
    return L.AuditEnv()


def sample(c, query, args=(), repeats=7):
    results = []
    for _ in range(repeats + 1):
        start = time.perf_counter_ns()
        value = c.execute(query, args).fetchone()[0]
        results.append((time.perf_counter_ns() - start) / 1e6)
        assert value is not None
    return round(statistics.median(results[1:]), 3)


def revise(c, org, prev, name):
    return c.execute("""select core.add_organization_version(%s,%s,%s,%s,'university',null,
        'https://example.test','active',null,null,false,false,%s,%s,%s,null)""",
        (org['roles']['editor']['token'], org['org_id'], org['org_id'], name, prev,
         org['prov']['observation_id'], org['prov']['decision_id'])).fetchone()[0]['version_id']


def run(db):
    orgs = []
    with db.admin(autocommit=True) as c, db.connect('editor', autocommit=True) as e:
        assert c.execute("show server_version_num").fetchone()[0] == '160012'
        for i in range(1, 31):
            x = H.make_org(db, f'u{i}')
            H.add_full_dataset(db, x, label=f'd{i}', with_extra_program=True)
            orgs.append(x)
            first = orgs[0]
            oid = first['org_id']
            user = first['roles']['reader']['actor_id']
            if i > 1:
                H.grant_all(db, x['org_id'], user, 'read')
            if i not in (1, 5, 10, 20, 30):
                continue
            token = db.issue_token_for('reader', user, ['reader'], oid)
            ids = [o['org_id'] for o in orgs]

            def measure(depth):
                c.execute('analyze')
                snap = 'select count(*) from pub._required_full_snapshot(%s,now())'
                fleet = """select count(*) from unnest(%s::uuid[]) x
                     cross join lateral pub._required_full_snapshot(x,now())"""
                with db.connect('reader', autocommit=True) as r:
                    result = dict(orgs=i, extra_versions_each=depth,
                        catalog=c.execute('select count(*) from prv.version_catalog').fetchone()[0],
                        entries=c.execute(fleet, (ids,)).fetchone()[0],
                        first_entries=c.execute(snap, (oid,)).fetchone()[0],
                        first_ms=sample(c, snap, (oid,)),
                        fleet_ms=sample(c, fleet, (ids,), 3),
                        bytes=c.execute('select pg_database_size(current_database())').fetchone()[0],
                        history_ms=sample(r, "select prv.canonical_history_checked(%s,'organization',%s)",
                                          (token, oid)),
                        auth_ms=sample(r, """select gov.authorize_joint(%s,'read',%s::uuid[],
                             'academic','organization',%s,'not_applicable','canonical')""", (token, ids, oid)))
                print(json.dumps(result), flush=True)
            measure(0)
            if i == 30:
                for o in orgs:
                    prev = o['org_version_id']
                    for j in range(12):
                        prev = revise(e, o, prev, f'revision-{j}')
                measure(12)


if __name__ == '__main__':
    env = local()
    try:
        run(env.new_db())
    finally:
        env.close()
