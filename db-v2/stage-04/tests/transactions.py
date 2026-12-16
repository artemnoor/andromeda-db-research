"""Committed-state controls with independent PostgreSQL connections."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading

import psycopg

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "validation"))
from cluster import isolated
from lab import deploy, rejected, success


def concurrent_commands(cluster):
    statement = "SELECT proto.apply_local_command('shared', %s, %s, 'effect')"
    same, different = "a"*64, "b"*64

    def request(key, digest, barrier):
        with cluster.connect() as conn:
            barrier.wait(timeout=10)
            try:
                result = success(conn, statement, (key,digest))[0]
                conn.commit()
                return result
            except psycopg.Error as error:
                assert error.diag.message_primary == "idempotency_conflict"
                return "conflict"

    statement2 = "SELECT proto.apply_local_command('shared', 'retry', %s, 'retry-effect')"
    with cluster.connect() as conn:
        assert success(conn, statement2, (same,)) == ("new",)
        conn.rollback()
    with cluster.connect() as conn:
        assert success(conn, statement2, (same,)) == ("new",)
        conn.commit()
        assert success(conn, statement2, (same,)) == ("replay",)
    with ThreadPoolExecutor(max_workers=6) as pool:
        same_barrier = threading.Barrier(5)
        same_outcomes = list(pool.map(lambda d: request("same",d,same_barrier), [same]*5))
        race_barrier = threading.Barrier(6)
        outcomes = list(pool.map(lambda d: request("once",d,race_barrier), [same]*5 + [different]))
    assert sorted(same_outcomes) == ["new"] + ["replay"]*4
    with cluster.connect() as conn:
        digest, effects = success(conn, """SELECT i.payload_digest,
                  (SELECT count(*) FROM proto.local_effect WHERE scope='shared' AND key='once')
                  FROM proto.idempotency_record i WHERE key='once'""")
        expected = ["new"] + (["replay"]*4+["conflict"] if digest == same else ["conflict"]*5)
        assert sorted(outcomes) == sorted(expected) and effects == 1
    return {"same_payload_outcomes": same_outcomes, "mixed_payload_outcomes": outcomes,
            "winning_group": "same" if digest == same else "different",
            "committed_effects": effects, "pre_commit_failure_retry": "new", "post_commit_retry": "replay"}


def five_editors(cluster):
    with cluster.connect() as conn:
        conn.execute("CREATE TABLE lab.editor_demo(id integer PRIMARY KEY, version integer, value integer)")
        conn.execute("INSERT INTO lab.editor_demo VALUES(1,1,100)")
    ready = threading.Barrier(5)

    def edit(proposed):
        with cluster.connect() as conn:
            version, original = success(conn, "SELECT version,value FROM lab.editor_demo WHERE id=1")
            assert (version, original) == (1, 100)
            ready.wait(timeout=10)
            result = success(conn, """UPDATE lab.editor_demo SET version=version+1,value=%s
                        WHERE id=1 AND version=%s RETURNING version""", (proposed, version))
            return (proposed, result is not None)

    with ThreadPoolExecutor(max_workers=5) as pool:
        decisions = list(pool.map(edit, range(101,106)))
    winners = [value for value, applied in decisions if applied]
    with cluster.connect() as conn:
        final = success(conn, "SELECT version,value FROM lab.editor_demo")
    assert len(winners) == 1 and final == (2,winners[0])
    return {"simulated_editors": decisions, "committed_version_value": final,
            "human_sessions": 0}


def access(cluster):
    def const(value):
        return json.dumps({"kind":"explicit","value":value})

    def add_grant(conn, grant, org, start, end):
        conn.execute("""INSERT INTO proto.permission_grant
            (id,role_name,permission,organization_scope,module_scope,object_scope,release_scope,
             data_status_scope,status,valid_from,valid_to,authorization_version,decision_ref,granted_by_ref)
            VALUES (%s,'proto_reader','read',%s,%s,%s,%s,%s,'active',
                    statement_timestamp()+%s::interval,statement_timestamp()+%s::interval,1,'review','admin')""",
            (grant,const(org),const("admission"),const("p"),const("r"),const("published"),start,end))

    select_docs = "SELECT array_agg(id ORDER BY id) FROM proto.doc"
    emit = """SELECT proto.emit_gate('allowed',1,'read','A','admission','p','r','published',statement_timestamp())"""
    with cluster.connect() as admin:
        admin.execute("""INSERT INTO proto.doc VALUES (1,'A','admission','p','r','published','public A',false),
                (2,'B','admission','p','r','published','public B',false),
                (3,'A','admission','p','r','draft','draft A',false),
                (4,'C','admission','p','r','published','future C',false)""")
        add_grant(admin,"allowed","A","-1 day","1 day")
        add_grant(admin,"expired","B","-2 day","-1 day")
        add_grant(admin,"future","C","1 day","2 day")
        admin.commit()
        with cluster.connect() as old:
            old.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            old.execute("SET LOCAL ROLE proto_reader")
            assert success(old,select_docs) == ([1],)
            assert rejected(old,"SELECT * FROM proto.permission_grant")["sqlstate"] == "42501"
            old.execute("RESET ROLE")
            stale = rejected(old, emit)
            assert stale["message"] == "stale_snapshot_emit_forbidden"
            assert success(admin,"SELECT proto.revoke_grant('allowed','service','fixture','rev1',statement_timestamp())") == (2,)
            admin.commit()
            old.execute("SET LOCAL ROLE proto_reader")
            seen_old = success(old,select_docs)[0]
            assert seen_old == [1]
        with cluster.connect() as fresh:
            for attempt in range(100):
                assert success(fresh,emit) == ("denied:revoked",), attempt
            fresh.execute("SET LOCAL ROLE proto_reader")
            seen_fresh = success(fresh,select_docs)[0]
            assert seen_fresh is None
            assert success(fresh, """SELECT proto.scope_matches('{"kind":"unrestricted"}','{"kind":"unknown"}')""") == (False,)
    return {"old_snapshot_after_revoke": seen_old, "fresh_after_revoke": seen_fresh,
            "fresh_emit": "denied:revoked", "old_emit": stale["message"],
            "cross_org": "denied", "expired": "denied", "future": "denied",
            "unknown_context": "denied", "direct_grant_table": "denied",
            "authorization_version_committed": 2, "fresh_emit_rechecks": 100}


def main():
    with isolated() as cluster:
        with cluster.connect() as conn:
            deploy(conn)
        result = {"concurrency": concurrent_commands(cluster), "five_editors": five_editors(cluster),
                  "access": access(cluster)}
    (STAGE / "raw-results/transactions.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
