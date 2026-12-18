"""Known laboratory writer zones only. No inference for unattested history."""
from collections import Counter
from datetime import datetime
import hashlib
import json
import os

LEGACY = "64649932adf3960ca9fce137d9bdbef3fff1417da90767047a9f7674cc243fb0"
UTC = "83ac40843228d0be947845de0c183511d1088587e2f49154da4178b0bf099e00"

# Build the envelope independently of pub.compute_manifest_digest. Keep the
# original keys, order, references and schema flags. Only vary the serializer.
ENVELOPE = """
WITH contents AS MATERIALIZED (
 SELECT e.id, e.component_kind, e.row_version_ref, e.scope_org_id,
        e.entry_schema_version, e.required, e.content_digest,
        pub._academic_content(e.component_kind,e.row_version_ref) old,
        pub.manifest_content(e.component_kind,e.row_version_ref) current_value
 FROM pub.release_manifest_entry e WHERE e.release_id=%s
), refs AS (
 SELECT m.entry_id, jsonb_agg(jsonb_build_object('kind',m.referenced_kind,'ref',m.referenced_ref)
           ORDER BY m.referenced_kind,m.referenced_ref) AS edges
 FROM pub.release_manifest_reference m JOIN contents c ON c.id=m.entry_id GROUP BY m.entry_id
)
SELECT jsonb_build_object('entries',jsonb_agg(jsonb_build_object(
   'kind',component_kind,'ref',row_version_ref,'scope',scope_org_id,
   'digest',prv.json_digest(old),'schema',entry_schema_version,'required',required,
   'references',coalesce(edges,'[]'::jsonb)) ORDER BY component_kind,row_version_ref))::text,
   count(*), count(*) FILTER(WHERE content_digest IS DISTINCT FROM prv.json_digest(current_value)),
   count(*) FILTER(WHERE old IS DISTINCT FROM current_value)
FROM contents LEFT JOIN refs ON entry_id=id
"""


def compare(d):
    rid = d['published']['release_id']
    result = {}
    with d['db'].admin() as c:
        result['cluster_zone'] = c.execute('show TimeZone').fetchone()[0]
        for zone in ('Europe/Moscow','UTC'):
            c.execute("select set_config('TimeZone', %s, true)", (zone,))
            content, n, wrong, changed = c.execute(ENVELOPE, (rid,)).fetchone()
            result[zone] = dict(total=n, current_mismatches=wrong, different_entries=changed,
                                digest=hashlib.sha256(content.encode('utf8')).hexdigest())
            assert n == 1479 and wrong == 0
        c.execute("set local time zone 'Europe/Moscow'")
        keys = Counter()
        for kind, prev, now in c.execute("""select component_kind,
                 pub._academic_content(component_kind,row_version_ref),
                 pub.manifest_content(component_kind,row_version_ref)
                 from pub.release_manifest_entry where release_id=%s""", (rid,)):
            if prev != now:
                for k in prev.keys() | now.keys():
                    if prev.get(k) != now.get(k):
                        if k == 'fields':
                            for key in prev[k].keys() | now[k].keys():
                                if prev[k].get(key) != now[k].get(key):
                                    assert (kind,key) == ('taxonomy_version','published_at')
                                    assert datetime.fromisoformat(prev[k][key]) == datetime.fromisoformat(now[k][key])
                                    keys[f'{kind}.{k}.{key}'] += 1
                        else:
                            keys[f'{kind}.{k}'] += 1
        result['different_fields'] = dict(sorted(keys.items()))
    assert keys == {'taxonomy_version.fields.published_at': 2}
    assert result['Europe/Moscow']['digest'] == LEGACY
    assert result['UTC']['digest'] == d['published']['validation']['manifest_digest'] == UTC
    result['timestamps_equal_as_instants'] = True
    return result


if __name__ == '__main__':
    if not __debug__ or os.getenv('AUDIT_ADMIN_DSN') or os.getenv('AUDIT_TEMPLATE_DB'):
        raise RuntimeError('Assertions and disposable cluster required')
    import reauditlib as L
    from test_reaudit_import_orm import _import_bmstu_and_publish
    env = L.AuditEnv()
    try:
        d = _import_bmstu_and_publish(env.new_db(), L.product_root(), 'reaudit-repro-1')
        assert d['published']['validation']['status']=='passed'
        print(json.dumps(compare(d), indent=2))
    finally:
        env.close()
