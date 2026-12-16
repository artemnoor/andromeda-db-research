"""Authenticated HTTP smoke and deterministic revoke/stream concurrency."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import statistics
import sys
import threading
import time

import psycopg
from psycopg import sql

STAGE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE/"validation"))
from cluster import isolated
from http042 import DeliveryServer,Pool
from integrated042 import ORG,activate,project,setup
from lab import rejected,success

ACTOR="test041_reader"


def row_token(admin, actor):
    token=secrets.token_urlsafe(28)
    checksum=hashlib.sha256(token.encode()).hexdigest()
    admin.execute("""INSERT INTO r042.http_identity VALUES (%s,%s,clock_timestamp()+interval '1 hour')""",
                  (checksum,actor))
    return token


def pooled(cluster,admin):
    username="test042_http_transport"
    password=secrets.token_urlsafe(24)
    admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(username),sql.Literal(password)))
    admin.execute(sql.SQL("GRANT s042_http TO {}").format(sql.Identifier(username)))
    admin.commit()

    def connect():
        return psycopg.connect(host="127.0.0.1",port=cluster.port,dbname="postgres",user=username,password=password,
                               connect_timeout=5,options="-c statement_timeout=15000 -c lock_timeout=8000")
    pool=Pool(connect)
    with pool.checkout() as conn:
        assert success(conn,"SELECT session_user")[0]==username
        assert rejected(conn,"SELECT * FROM r042.revision")["sqlstate"]=="42501"
    return pool


@contextmanager
def serve(pool):
    with DeliveryServer(pool) as server:
        thread=threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)


def request(server, token, resource="/catalog", release="official-slice", etag=None, org=ORG):
    client=HTTPConnection("127.0.0.1",server.server_port,timeout=10)
    headers={"Authorization":"Bearer "+token} if token else {}
    if etag:
        headers["If-None-Match"]=etag
    sep="&" if "?" in resource else "?"
    client.request("GET",f"{resource}{sep}org={org}&release={release}",headers=headers)
    return client,client.getresponse()


def get(*args,**kwargs):
    conn,res=request(*args,**kwargs)
    try:
        body=res.read()
        return res.status,res.getheader("ETag"),json.loads(body) if body else None
    finally:
        conn.close()


def grant(admin):
    admin.execute("INSERT INTO r041.access(actor,organization,capability) VALUES (%s,%s,'read')",(ACTOR,ORG))
    admin.commit()


def revoke(admin):
    admin.execute("DELETE FROM r041.access WHERE actor=%s AND organization=%s",(ACTOR,ORG))
    admin.commit()


def revoke_before_gate(server, admin, token):
    reached=threading.Event()
    proceed=threading.Event()

    def hold(_):
        reached.set()
        if not proceed.wait(5):
            raise RuntimeError("coordinator timeout")

    server.before_gate=hold
    with ThreadPoolExecutor(max_workers=1) as executor:
        future=executor.submit(get,server,token)
        assert reached.wait(5)
        try:
            revoke(admin)
        finally:
            proceed.set()
        assert future.result(timeout=10)[0]==403
    server.before_gate=None
    grant(admin)


def revoke_during_send(server, cluster, admin, token):
    reached=threading.Event()
    proceed=threading.Event()
    started=threading.Event()
    backend=[]

    def hold(_):
        reached.set()
        if not proceed.wait(5):
            raise RuntimeError("coordinator timeout")

    def change():
        with cluster.connect() as change_conn:
            backend.append(success(change_conn,"SELECT pg_backend_pid()")[0])
            started.set()
            revoke(change_conn)

    server.before_send=hold
    with ThreadPoolExecutor(max_workers=2) as executor:
        reader=executor.submit(get,server,token)
        assert reached.wait(5)
        change_future=executor.submit(change)
        assert started.wait(5)
        end=time.perf_counter()+3
        blocked=False
        try:
            while time.perf_counter()<end:
                if success(admin,"SELECT cardinality(pg_blocking_pids(%s))",(backend[0],))[0]>0:
                    blocked=True
                    break
                time.sleep(.025)
        finally:
            proceed.set()
        assert blocked
        assert reader.result(timeout=10)[0]==200
        change_future.result(timeout=10)
    server.before_send=None
    assert get(server,token)[0]==403
    grant(admin)


def revoke_stream(server,admin,token):
    reached=threading.Event()
    proceed=threading.Event()

    def hold():
        reached.set()
        if not proceed.wait(5):
            raise RuntimeError("coordinator timeout")

    server.after_chunk=hold
    client,res=request(server,token,"/stream")
    try:
        assert res.status==200
        assert json.loads(res.readline())["status"]=="item"
        assert reached.wait(5)
        revoke(admin)
        proceed.set()
        assert [json.loads(row) for row in res]==[{"status":"denied"}]
    finally:
        proceed.set()
        client.close()
    server.after_chunk=None
    grant(admin)


def measurements(server,token):
    def execute(_):
        start=time.perf_counter()
        status,_,value=get(server,token)
        assert status==200 and len(value["items"])==5
        return 1000*(time.perf_counter()-start)
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as executor:
        times=sorted(executor.map(execute,range(40)))
    return {"requests":len(times),"clients":4,"scram_pool_connections":2,
            "p50_ms":statistics.median(times),"p95_ms":times[37],"p99_ms":times[-1],
            "throughput_per_second":len(times)/(time.perf_counter()-start),"errors":0}


def main():
    with isolated() as cluster,cluster.connect() as admin:
        sessions,_,_,_=setup(cluster,admin)
        token=row_token(admin,ACTOR)
        wrong=row_token(admin,"test041_importer")
        pool=pooled(cluster,admin)
        try:
            with serve(pool) as server:
                activate(sessions,"official-slice","http-start")
                assert get(server,token)[0]==503
                project(sessions,"http-start")
                assert get(server,None)[0]==401 and get(server,wrong)[0]==403
                assert get(server,token,org="other-tenant")[0]==403
                code,tag,catalog=get(server,token)
                assert code==200 and len(catalog["items"])==5
                assert get(server,token,etag=tag)[0]==304
                search=get(server,token,"/search?term=RUB")[2]
                assert [x["kind"] for x in search["items"]]==["tuition"]
                assert len(get(server,token,"/export?offset=2&limit=2")[2]["items"])==2
                revoke_before_gate(server,admin,token)
                revoke_during_send(server,cluster,admin,token)
                revoke_stream(server,admin,token)
                revoke(admin)
                assert get(server,token,etag=tag)[0]==403
                grant(admin)
                activate(sessions,"changed-fixture","change-http")
                assert get(server,token,etag=tag)[0]==409
                assert get(server,token,release="changed-fixture")[0]==503
                project(sessions,"change-http")
                assert get(server,token,release="changed-fixture")[0]==200
                activate(sessions,"official-slice","return-http")
                project(sessions,"return-http")
                result={"scram_actor_separate":True,"http_statuses":{"missing_auth":401,"wrong_scope":403,
                            "unbuilt":503,"stale_release":409,"allowed_cache":304},
                        "revoked_cache":403,"revoke_before_read":403,"physical_send_holds_lock":True,
                        "stream_chunks_before_revoke":1,"stream_chunks_after_revoke":0,
                        "regression":measurements(server,token)}
        finally:
            pool.close()
    (STAGE/"raw-results/http042.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
