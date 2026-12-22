"""Run a synthetic admission campaign through the normal SQL and SDK entry points."""

import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from test_adm import Lab
from test_adm_0021 import catalog_for, offer, ready_packets


def run(db, stack):
    lab = Lab(db, stack)
    pools, entries_per_pool, capacity = 20, 50, 30
    lab.setup(catalog_for(lab, pools, capacity))
    forms = [
        offer(2000 + i * entries_per_pool + rank, [6 + i], 46 + rank)
        for i in range(pools) for rank in range(entries_per_pool)
    ]
    t = perf_counter()
    ready_packets(lab, forms, governed=False)
    intake_seconds = perf_counter() - t
    t = perf_counter()
    revision, plan = lab.editor.prepare()
    prepare_seconds = perf_counter() - t
    assert plan["status"] == "candidate" and plan["components"] == pools
    t = perf_counter()
    proof = lab.editor.certify(plan)
    certify_seconds = perf_counter() - t
    assert proof["status"] == "certified" and proof["objective"] == plan["objective"]
    t = perf_counter()
    payload = {field: plan[field] for field in ("projection", "plan", "stamp")}
    result = lab.editor.command("commit", "mass-campaign", revision, **payload)
    commit_seconds = perf_counter() - t
    assert result["status"] == "published"
    assert lab.editor.command("commit", "mass-campaign", revision, **payload) == result
    expected = pools * capacity
    with db.admin() as conn:
        counts = conn.execute(
            """SELECT (SELECT count(*) FROM adm.assignment),
                      (SELECT count(*) FROM adm.movement),
                      (SELECT count(*) FROM adm.resource WHERE used=%s AND epoch=%s)""",
            (capacity, capacity),
        ).fetchone()
        assert counts == (expected, expected, pools)
        assert not conn.execute(
            """SELECT EXISTS(SELECT FROM adm.movement m GROUP BY resource
                 HAVING min(epoch)<>1 OR count(*)<>max(epoch) OR sum(delta)<>count(*))"""
        ).fetchone()[0]
        version = conn.execute("SHOW server_version").fetchone()[0]
    return {
        "input": "synthetic",
        "postgres": version,
        "applicants": len(forms),
        "competitions": pools,
        "certified_components": proof["components"],
        "assigned": expected,
        "movements": expected,
        "intake_seconds": round(intake_seconds, 3),
        "prepare_seconds": round(prepare_seconds, 3),
        "certify_seconds": round(certify_seconds, 3),
        "commit_seconds": round(commit_seconds, 3),
        "replay_equal": True,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"]) as directory:
        cluster = DisposableCluster(Path(directory))
        try:
            cluster.start()
            template = template_cluster.__wrapped__(cluster)
            with ExitStack() as stack:
                report = run(_make_test_database(template, template["template_db"]), stack)
        finally:
            cluster.stop()
    print(json.dumps(report, indent=2))
