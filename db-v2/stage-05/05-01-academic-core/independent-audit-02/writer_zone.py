"""Distinguish session timezone at write from a later reader timezone."""
import hashlib
from conftest import pg_cluster, template_cluster
from test_0512_legacy import legacy, create_org_with_provenance, pub, _upgrade


def test_two_writers_one_version(legacy):
    org = create_org_with_provenance(legacy, label='clock')
    ref = org['organization']['version_id']
    editor = org['roles']['editor']['token']
    saved = []
    with legacy.admin() as c:
        offset = c.execute("select extract(timezone from now())").fetchone()[0]
    other = 'Pacific/Honolulu' if offset != -36000 else 'UTC'
    for i, zone in enumerate([None, other]):
        with legacy.connect('editor') as e:
            if zone:
                e.execute("select set_config('TimeZone',%s,true)",(zone,))
            rid = pub.create_release(e,editor,org['org_id'],'academic',f'writer-{i}')
            pub.add_manifest_entries(e,editor,rid,[('organization',ref)])
        with legacy.admin() as c:
            if zone:
                c.execute("select set_config('TimeZone',%s,true)",(zone,))
            digest, content = c.execute("""select content_digest,
                 pub.canonical_entry(component_kind,row_version_ref)::text
                 from pub.release_manifest_entry where release_id=%s""",(rid,)).fetchone()
            assert hashlib.sha256(content.encode('utf8')).hexdigest() == digest
            saved.append((rid,digest))
    assert saved[0][1] != saved[1][1]
    _upgrade(legacy.migrator_dsn,legacy.database,'head')
    with legacy.admin() as c:
        for i,(rid,digest) in enumerate(saved):
            version, stored, payload = c.execute("""select canonicalization_version,
                content_digest,pub._entry_content(e)::text from pub.release_manifest_entry e
                where release_id=%s""",(rid,)).fetchone()
            assert version==1 and stored==digest
            assert (hashlib.sha256(payload.encode('utf8')).hexdigest()==digest) == (i==0)
