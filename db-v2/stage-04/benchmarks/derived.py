"""DB comparison of scoped revision activation and rebuilding all rows."""
from collections import defaultdict
import json
from pathlib import Path
import sys
import time

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "validation"))
from cluster import isolated
from lab import success


DDL = """
CREATE TABLE revision (org integer, local_rev integer, id integer, quantity integer,
                       PRIMARY KEY(org,local_rev,id));
CREATE TABLE head (org integer PRIMARY KEY, local_rev integer);
CREATE TABLE result (org integer PRIMARY KEY, total bigint);
CREATE TABLE baseline AS TABLE result WITH NO DATA;
CREATE TABLE edge (org integer, parent integer, child integer, PRIMARY KEY(org,parent,child));
CREATE VIEW published AS SELECT r.org,r.id,r.quantity FROM revision r JOIN head h USING(org,local_rev);
"""


def timed(conn, sql, args=()):
    before = success(conn, "SELECT pg_current_wal_insert_lsn()")[0]
    start = time.perf_counter()
    conn.execute(sql, args)
    conn.commit()
    elapsed = time.perf_counter()-start
    wal = success(conn, "SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)::bigint", (before,))[0]
    return {"wall_ms": 1000*elapsed, "wal_bytes": wal}


def run(cluster, size):
    database = f"deriv_{size}"
    with cluster.connect(autocommit=True) as db:
        db.execute(f"CREATE DATABASE {database}")
    with cluster.connect(db=database) as conn:
        conn.execute(DDL)
        conn.execute("INSERT INTO revision SELECT n,1,i,1 FROM generate_series(1,%s) n,generate_series(1,500) i", (size,))
        conn.execute("INSERT INTO head SELECT n,1 FROM generate_series(1,%s) n", (size,))
        conn.execute("INSERT INTO result SELECT org,sum(quantity) FROM published GROUP BY org")
        conn.execute("INSERT INTO baseline SELECT * FROM result")
        conn.execute("INSERT INTO edge SELECT 1,i,i+1 FROM generate_series(1,100) i")
        conn.execute("INSERT INTO edge VALUES (1,101,1),(1,3,7)")
        conn.commit()
        measures = {}
        # 500 changed rows in one university per size; all other university rows remain live.
        for mode in ("incremental", "rebuild"):
            conn.execute("UPDATE head SET local_rev=1 WHERE org=1")
            conn.execute("DELETE FROM revision WHERE org=1 AND local_rev=2")
            conn.execute(f"UPDATE {('result' if mode=='incremental' else 'baseline')} SET total=500")
            conn.commit()
            if mode == "incremental":
                refresh = """INSERT INTO result SELECT org,sum(quantity) FROM published WHERE org=1 GROUP BY org
                              ON CONFLICT(org) DO UPDATE SET total=excluded.total"""
            else:
                refresh = "TRUNCATE baseline; INSERT INTO baseline SELECT org,sum(quantity) FROM published GROUP BY org"
            measures[mode] = timed(conn, """INSERT INTO revision SELECT 1,2,id,2 FROM revision
                                          WHERE org=1 AND local_rev=1;
                                          UPDATE head SET local_rev=2 WHERE org=1; """+refresh)
            table = "result" if mode == "incremental" else "baseline"
            actual = conn.execute(f"SELECT org,total FROM {table} ORDER BY org").fetchall()
            assert actual == [(i, 1000 if i == 1 else 500) for i in range(1,size+1)]
            assert success(conn, "SELECT count(*) FROM head WHERE local_rev=2") == (1,)
        # UNION deduplicates revisits, including the deliberate cycle.
        actual = conn.execute("""WITH RECURSIVE reach(x) AS (VALUES(1) UNION
           SELECT child FROM edge JOIN reach ON parent=x WHERE org=1)
           SELECT x FROM reach ORDER BY x""").fetchall()
        edges = conn.execute("SELECT parent,child FROM edge WHERE org=1").fetchall()
        adjacency = defaultdict(set)
        for parent, child in edges:
            adjacency[parent].add(child)
        pending = [1]
        visited = set()
        while pending:
            node = pending.pop()
            if node not in visited:
                visited.add(node)
                pending.extend(adjacency[node]-visited)
        assert actual == [(i,) for i in sorted(visited)]
        return {"universities": size, "changed_rows": 500, "canonical_rows": size*500,
                "graph_reachable": len(visited), "oracle_parity": True,
                "database_bytes": success(conn, "SELECT pg_database_size(current_database())")[0],
                **measures}


if __name__ == "__main__":
    with isolated() as cluster:
        result = [run(cluster, size) for size in (1, 10, 30, 100)]
    (STAGE / "raw-results/derived.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
