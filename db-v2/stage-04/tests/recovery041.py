"""Restore an actual Stage 04.1 guarded release and exercise preserved API grants."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import time

STAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE/"validation"))
from cluster import isolated
from lab import rejected,success
from recovery import await_promotion,cli,restore_copy
from runtime041 import deploy_runtime,Sessions

ORG="restore-org"
EDITION="edition-release-fixture"
PAYLOAD=b"fixture source bytes"
KINDS=["organization","program","dictionary"]


def read_state(conn):
    return {"release":conn.execute("SELECT version,digest FROM r041.release ORDER BY version").fetchall(),
            "head":conn.execute("SELECT version FROM r041.release_head").fetchall(),
            "projection":conn.execute("SELECT version,components FROM r041.projection").fetchall(),
            "effects":conn.execute("SELECT command,effect FROM r041.projected_event ORDER BY command").fetchall(),
            "evidence":conn.execute("SELECT id,digest FROM r041.evidence").fetchall()}


def load(sessions):
    checksum=hashlib.sha256(PAYLOAD).hexdigest()
    with sessions.connect("importer") as conn:
        return success(conn,"SELECT a041.ingest_evidence(%s,%s,%s,%s,%s,%s)",
                       (ORG,EDITION,EDITION,"https://example.test/restore",PAYLOAD,checksum))[0]


def run(source):
    with source.connect(autocommit=True) as conn:
        deploy_runtime(conn)
        sessions=Sessions(source,conn,[ORG])
        assert load(sessions)==hashlib.sha256(PAYLOAD).hexdigest()
        conn.execute("INSERT INTO r041.policy VALUES (%s,'test','p1',%s)",(ORG,KINDS))
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO r041.policy_requirement VALUES (%s,'test','p1',%s,'v1',%s)",
                            [(ORG,k,KINDS[:i]) for i,k in enumerate(KINDS)])
            cur.executemany("INSERT INTO r041.publication_component VALUES (%s,%s,%s,'v1',%s,%s)",
                            [(ORG,k,k,EDITION,KINDS[:i]) for i,k in enumerate(KINDS)])
        conn.execute("SELECT r041.seal_policy(%s,'test','p1')",(ORG,))
        conn.execute("INSERT INTO r041.policy_head VALUES (%s,'test','p1')",(ORG,))
        with sessions.connect("editor") as editor:
            digest=success(editor,"SELECT a041.prepare_release(%s,'test','r1',%s)",(ORG,KINDS))[0]
        with sessions.connect("reviewer") as reviewer:
            success(reviewer,"SELECT a041.review_release(%s,'test','r1',%s)",(ORG,digest))
        logical=source.base/"runtime041.dump"
        base=read_state(conn)
        cli(source,"pg_dump","-Fc","-f",logical,"postgres")
        conn.execute("CREATE DATABASE runtime041_logical")
        started=time.perf_counter()
        cli(source,"pg_restore","--exit-on-error","-d","runtime041_logical",logical)
        with source.connect(db="runtime041_logical") as copy:
            assert read_state(copy)==base
        logical_rto=time.perf_counter()-started
        backup=source.base/"physical041"
        cli(source,"pg_basebackup","-D",backup,"-X","stream","-c","fast")
        source.command("pg_verifybackup",backup)
        conn.execute("SELECT pg_switch_wal()")
        with sessions.connect("publisher") as publisher:
            success(publisher,"SELECT a041.activate(%s,'test','r1','activate')",(ORG,))
        with sessions.connect("projector") as projector:
            success(projector,"SELECT a041.apply_projection(%s,'test','activate')",(ORG,))
        expected=read_state(conn)
        lsn,wal=success(conn,"""WITH t AS MATERIALIZED (SELECT pg_create_restore_point('stage04_target') AS p)
                               SELECT p::text,pg_walfile_name(p) FROM t""")
        with sessions.connect("reviewer") as reviewer:
            reviewer.execute("SELECT a041.revoke_release(%s,'test','r1')",(ORG,))
        assert not read_state(conn)["head"]
        conn.execute("SELECT pg_switch_wal()")
        archive=source.base/"wal041"
        archive.mkdir()
        for item in (source.data/"pg_wal").iterdir():
            if item.is_file() and re.fullmatch(r"[0-9A-F]{24}",item.name):
                shutil.copyfile(item,archive/item.name)
        assert not (backup/"pg_wal"/wal).exists()
        target=restore_copy(source,backup,archive,"restored041")
        start=time.perf_counter()
        try:
            target.start()
            await_promotion(target,expected,read_state)
            pitr_rto=time.perf_counter()-start
            sessions.cluster=target
            with sessions.connect("reader") as reader:
                serve=success(reader,"SELECT a041.deliver(%s,'test','r1','export')",(ORG,))[0]
                assert serve["items"]==sorted(KINDS)
                assert rejected(reader,"DELETE FROM r041.evidence")["sqlstate"]=="42501"
            with target.connect(autocommit=True) as copy:
                copy.execute("DELETE FROM r041.projection")
            with sessions.connect("reader") as reader:
                assert success(reader,"SELECT a041.deliver(%s,'test','r1','export')",(ORG,))[0]["status"]=="not_ready"
            with sessions.connect("projector") as projector:
                assert success(projector,"SELECT a041.rebuild_projection(%s,'test')",(ORG,))[0]=="r1"
            with target.connect() as copy:
                assert read_state(copy)==expected
            assert load(sessions)==hashlib.sha256(PAYLOAD).hexdigest()
            with target.connect() as copy:
                assert read_state(copy)==expected
        finally:
            if (target.data/"postmaster.pid").exists():
                target.stop()
        return {"logical_bytes":logical.stat().st_size,"logical_restore_seconds":logical_rto,
                "pitr_seconds_to_verified_promotion":pitr_rto,"pitr_lsn":lsn,
                "excluded_later_release_revocations":1,"runtime_scram_permissions_restored":True,
                "canonical_manifest_digest_match":True,"projection_rebuilt":True,"evidence_reimport_idempotent":True}


if __name__=="__main__":
    with isolated() as source:
        result=run(source)
    (STAGE/"raw-results/recovery041.json").write_text(json.dumps(result,indent=2)+"\n",
                                                     encoding="utf-8",newline="\n")
    print(json.dumps(result,indent=2))
