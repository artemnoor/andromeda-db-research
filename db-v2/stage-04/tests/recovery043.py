"""Exercise logical and physical recovery of the expanded academic release."""
import re
import shutil
import time

from core043 import (ORG, CHANNEL, STAGE, activate, config, deploy_runtime, inputs, isolated,
                     json, load, PARTNER, project, read, seal, Sessions, success)
from recovery import await_promotion, cli, restore_copy


def state(conn):
    sql = {
        "release": "SELECT version,digest FROM r041.release ORDER BY version",
        "head": "SELECT version FROM r041.release_head",
        "projection": "SELECT version,components FROM r041.projection",
        "receipts": "SELECT revision,digest FROM r042.receipt ORDER BY revision",
        "evidence": "SELECT id,digest FROM r041.evidence ORDER BY id",
        "plan_items": "SELECT revision,count(*),sum(hours),sum(credits) FROM r043.plan_item GROUP BY 1 ORDER BY 1",
        "classification": "SELECT revision,category FROM r043.classification_decision ORDER BY 1",
        "relationships": "SELECT revision,relation_kind,target_key FROM r043.org_edge ORDER BY 1",
    }
    return {key:conn.execute(query).fetchall() for key,query in sql.items()}


def run(cluster):
    packet,oracle,_=inputs()
    with cluster.connect(autocommit=True) as control:
        deploy_runtime(control)
        sessions=Sessions(cluster,control,[ORG,PARTNER])
        config(control,packet)
        release=load(sessions,control,packet,"recovery",oracle)
        seal(sessions,"recovery-core",release.components.values())
        backup=cluster.base/"expanded-backup"
        cli(cluster,"pg_basebackup","-D",backup,"-X","stream","-c","fast")
        cluster.command("pg_verifybackup",backup)
        control.execute("SELECT pg_switch_wal()")
        activate(sessions,"recovery-core","activate")
        project(sessions,"activate")
        expected=state(control)
        before=read(sessions,"recovery-core")
        dump=cluster.base/"expanded.dump"
        cli(cluster,"pg_dump","-Fc","-f",dump,"postgres")
        control.execute("CREATE DATABASE expanded_recovery")
        begin=time.perf_counter()
        cli(cluster,"pg_restore","--exit-on-error","-d","expanded_recovery",dump)
        with cluster.connect(db="expanded_recovery") as check:
            assert state(check)==expected
        logical=time.perf_counter()-begin
        lsn,segment=success(control,"""WITH mark AS MATERIALIZED(SELECT pg_create_restore_point('stage04_target') AS p)
             SELECT p::text,pg_walfile_name(p) FROM mark""")
        with sessions.connect("reviewer") as reviewer:
            reviewer.execute("SELECT a041.revoke_release(%s,%s,'recovery-core')",(ORG,CHANNEL))
        assert read(sessions,"recovery-core")=={"status":"stale"}
        control.execute("SELECT pg_switch_wal()")
        archive=cluster.base/"expanded-archive"
        archive.mkdir()
        for file in (cluster.data/"pg_wal").iterdir():
            if file.is_file() and re.fullmatch(r"[0-9A-F]{24}",file.name):
                shutil.copyfile(file,archive/file.name)
        assert not (backup/"pg_wal"/segment).exists()
        recovered=restore_copy(cluster,backup,archive,"expanded-recovered")
        begin=time.perf_counter()
        try:
            recovered.start()
            await_promotion(recovered,expected,state)
            pitr=time.perf_counter()-begin
            sessions.cluster=recovered
            assert read(sessions,"recovery-core")==before
            with recovered.connect(autocommit=True) as connection:
                connection.execute("DELETE FROM r041.projection")
            assert read(sessions,"recovery-core")=={"status":"not_ready"}
            with sessions.connect("projector") as projector:
                assert success(projector,"SELECT a041.rebuild_projection(%s,%s)",(ORG,CHANNEL))[0]=="recovery-core"
            assert read(sessions,"recovery-core")==before
        finally:
            if (recovered.data/"postmaster.pid").exists():
                recovered.stop()
        return dict(logical_dump_bytes=dump.stat().st_size,logical_restore_seconds=logical,pitr_seconds=pitr,
                    target_lsn=lsn,excluded_later_revocations=1,canonical_rows=len(before["items"]),
                    source_manifest_receipt_parity=True,projection_rebuild_parity=True)


if __name__=="__main__":
    with isolated() as fresh:
        result=run(fresh)
    (STAGE/"raw-results/recovery043.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(result,indent=2))
