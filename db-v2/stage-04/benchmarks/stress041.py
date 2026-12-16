"""Short 100→500 ops/s stress diagnostics; full S16 acceptance remains separate."""
from datetime import datetime, timezone
import csv
import gzip
import json
import threading

from pilot import STAGE, deploy, isolated, metrics, observe_window, phase, setup, success


def run(cluster):
    result=[]
    with cluster.connect(autocommit=True) as conn:
        deploy(conn)
        setup(conn,100)
        phase(cluster,size=100,rate=100,secs=5,workers=32,phase_id=0)
        for group,rate in enumerate((100,500),1):
            before=success(conn,"SELECT pg_current_wal_insert_lsn()")[0]
            samples=[]
            stop=threading.Event()
            observer=threading.Thread(target=observe_window,args=(cluster,stop,samples))
            observer.start()
            started=datetime.now(timezone.utc).isoformat()
            try:
                rows,elapsed=phase(cluster,size=100,rate=rate,secs=15,workers=32,phase_id=group)
            finally:
                stop.set()
                observer.join(timeout=20)
            wal=success(conn,"SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint",(before,))[0]
            written=success(conn,"SELECT count(*) FROM lab.bench_projection WHERE id BETWEEN %s AND %s",
                            (group*10000000,group*10000000+9999999))[0]
            assert written==sum(row[1]=="transaction" and row[-2] for row in rows)
            path=STAGE/"raw-results"/f"benchmark-stage041-burst-{rate}.csv.gz"
            with gzip.open(path,"wt",encoding="utf-8",newline="") as stream:
                writer=csv.writer(stream)
                writer.writerow(("i","operation","queue_ms","from_due_ms","service_ms","correct","error"))
                writer.writerows(rows)
            result.append({"universities":100,"rate":rate,"workers":32,"warmup_seconds_first_level":5,
                           "window_seconds":15,"start_utc":started,"wall_seconds":elapsed,
                           "wal_bytes":wal,"resource_samples":samples,"raw":path.name,**metrics(rows,elapsed)})
    return result


if __name__=="__main__":
    with isolated() as cluster:
        numbers=run(cluster)
    (STAGE/"raw-results/benchmark-stage041-burst.json").write_text(json.dumps(numbers,indent=2)+"\n",
                                                                  encoding="utf-8",newline="\n")
    for item in numbers:
        print({k:item[k] for k in ("rate","ops_per_second","errors","semantic_mismatches","max_queue_delay_ms")})
