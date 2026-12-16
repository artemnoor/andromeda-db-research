"""Check Stage 03.1 single-value replacement and a staged guard correction."""
import json
from pathlib import Path
import sys

STAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE / "validation"))
from cluster import isolated
from lab import deploy, rejected

INSERT = """INSERT INTO proto.typed_extension_value
  (id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer,unit,supersedes_ref)
  VALUES (%s,'definition','cur.plan_component',%s,'DEC',%s,'accepted',%s,'hours',%s)"""


def run():
    with isolated() as cluster, cluster.connect() as conn:
        deploy(conn)
        conn.execute("""INSERT INTO proto.extension_definition
           (id,extension_key,version,extension_kind,definition,conceptual_type,applies_to,owner_scope,cardinality,
            unit,unit_policy,core_conflict,status,canonical_payload_digest)
           VALUES ('definition','test_hours','1','property','hours','integer','cur.plan_component',
                   'global','1','hours','fixed',false,'proposed',repeat('a',64));
           UPDATE proto.extension_definition SET status='approved',approved_by_decision_ref='DEC'
                 WHERE id='definition'""")
        conn.execute(INSERT,("old","owner","2026-01-01",12,None))
        conn.execute(INSERT,("new","owner","2026-02-01",13,"old"))
        conn.commit()
        baseline=conn.execute("""SELECT id,status FROM proto.typed_extension_value
            WHERE owner_row_ref='owner' ORDER BY id""").fetchall()
        assert baseline == [("new","accepted"),("old","accepted")]
        conn.execute((STAGE / "experimental-schema/extension-guard.sql").read_text(encoding="utf-8"))
        conn.execute(INSERT,("v1","fresh","2026-01-01",12,None))
        refused=rejected(conn,INSERT,("v2","fresh","2026-02-01",13,"v1"))
        assert refused["message"]=="extension predecessor must be closed in the same scope"
        conn.execute("""UPDATE proto.typed_extension_value SET status='superseded',valid_to='2026-02-01'
                        WHERE id='v1'""")
        wrong_scope=rejected(conn,INSERT,("other","different","2026-02-01",13,"v1"))
        conn.execute(INSERT,("v2","fresh","2026-02-01",13,"v1"))
        conn.commit()
        final=conn.execute("""SELECT id,status FROM proto.typed_extension_value
            WHERE owner_row_ref='fresh' ORDER BY id""").fetchall()
        assert final == [("v1","superseded"),("v2","accepted")]
    result={"initial_committed":baseline,"after_atomic_close_then_replace":final,"wrong_scope":wrong_scope,
            "old_still_active_rejected":refused}
    (STAGE / "raw-results/extensions.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    run()
