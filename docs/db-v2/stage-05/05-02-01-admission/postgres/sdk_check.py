"""Exercise the pinned academic SDK on a second disposable PostgreSQL cluster."""
from pathlib import Path
import json
from datetime import date
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

import run

ROOT = Path(__file__).resolve().parent
HEAD = "e436fbbfe73434d4b07b6c9a3fbc1d198abf7036"


@contextmanager
def cluster16(cluster):
    endpoint=run.docker("context","inspect","--format","{{.Endpoints.docker.Host}}").decode().strip()
    if not os.getenv("DOCKER_HOST",endpoint).startswith(("npipe://","unix://")):
        raise RuntimeError("local Docker required")
    cid=run.docker("run","--rm","--pull=never","-d","--tmpfs","/var/lib/postgresql/data",
        "-e","POSTGRES_PASSWORD","-p","127.0.0.1::5432","postgres:16.12",
        env=dict(os.environ,POSTGRES_PASSWORD=cluster.password)).decode().strip()
    try:
        cluster.port=int(run.docker("port",cid,"5432/tcp").decode().strip().split(":")[-1])
        for _ in range(60):
            try:
                run.docker("exec",cid,"pg_isready","-h","127.0.0.1","-U","postgres")
                break
            except subprocess.CalledProcessError:
                time.sleep(.25)
        assert cluster.server_version_num=="160012"
        yield cluster
    finally:
        run.docker("rm","-f",cid)


def deliver(product, events):
    product = Path(product).resolve()
    assert subprocess.check_output(["git","-C",str(product),"rev-parse","HEAD"]).decode().strip()==HEAD
    assert not subprocess.check_output(["git","-C",str(product),"status","--porcelain","--","backend/db_v2"])
    sdk=product/"backend/db_v2"
    sys.path[:0]=[str(sdk/"tests"),str(sdk)]
    os.environ["PYTHONDONTWRITEBYTECODE"]="1"
    import conftest
    from helpers import DisposableCluster
    from remediation_helpers import make_org
    from test_0513_extensions import _publish
    from andromeda_db2 import operations_publication as pub
    from andromeda_db2.extensions import Bundle, Writer
    with tempfile.TemporaryDirectory() as tmp, cluster16(DisposableCluster(Path(tmp))) as cluster:
        template=conftest.template_cluster.__wrapped__(cluster)
        db=conftest._make_test_database(template,template["template_db"])
        bundle=Bundle.load(ROOT/"outcome.toml")
        with db.admin() as c:
            c.execute("set role andromeda_db2_owner")
            assert bundle.install(c)==bundle.install(c)
        org=make_org(db,"admission")
        records=[dict(key="release-"+str(k),kind="ext_adm_outcome",version=1,
                      fields=dict(release_code=str(k),seats=seats,checksum=digest,operation=kind,
                                  predecessor=parent or "root",
                                  university=str(org["org_id"])),
                      valid_from="2026-01-01",valid_to_open=True) for k,seats,digest,kind,parent in events]
        path=Path(tmp)/"events.jsonl"
        path.write_text("\n".join(map(json.dumps,records)),encoding="utf8")
        rows=bundle.read(path,observation_id=org["prov"]["observation_id"],
                         decision_id=org["prov"]["decision_id"])
        with db.connect("editor",autocommit=True) as e,db.connect("importer",autocommit=True) as i:
            writer=Writer(org["org_id"],e,org["roles"]["editor"]["token"],i,
                          org["roles"]["importer"]["token"])
            initial=[item for item in rows if item.fields["predecessor"]=="root"]
            assert 0<len(initial)<len(rows)
            writer.write(initial)
            token=org["roles"]["reader"]["token"]
            with db.connect("reviewer",autocommit=True) as reviewer,db.connect("reader",autocommit=True) as reader:
                first_release=_publish(e,reviewer,org,bundle.contracts[0],"admission-initial",date(2026,8,1))
                old_id=first_release["release_id"]
                frozen=pub.read_release(reader,token,old_id)["entries"]
                assert first_release["entry_counts"]["ext_adm_outcome"]==len(initial)
            first=writer.write(rows)
            assert first==writer.write(rows)
            assert all(x["receipts"] for x in first.values())
            with db.connect("reviewer",autocommit=True) as reviewer,db.connect("reader",autocommit=True) as reader:
                release=_publish(e,reviewer,org,bundle.contracts[0],"admission-run",date(2026,8,1))
                active=pub.read_active_release(reader,org["roles"]["reader"]["token"],
                                               org["org_id"],"admission")
                assert active["id"]==release["release_id"]
                assert release["entry_counts"]["ext_adm_outcome"]==len(events)
                assert active["id"]!=old_id
                reader.execute("set time zone 'Asia/Kathmandu'")
                assert pub.verify_release(reader,token,old_id)["snapshot_verified"]
                assert pub.read_release(reader,token,old_id)["entries"]==frozen
                assert pub.verify_release(reader,token,active["id"])["valid"]
        with db.admin() as c:
            stored=c.execute("select release_code,seats,checksum,operation,predecessor from ext.ext_adm_outcome_v1").fetchall()
            assert sorted(stored)==sorted((k,n,h,kind,parent or "root") for k,n,h,kind,parent in events)
        return dict(product=HEAD,postgres="16.12",records=len(stored),replayed=True,
                    active=True,previous_verified=True,initial=len(initial),
                    counts=release["entry_counts"],receipts=sum(
                    len(x["receipts"]) for x in first.values()))

