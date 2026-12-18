"""Repeat the pinned probe, test predicate equivalence, time both upload paths."""

import os
from pathlib import Path
import statistics
import sys
import time

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "independent-audit-02"))
from profile_queries import hot, probe
from andromeda_db2 import operations_publication as pub


def inspect(c, data, rid, org, refs, db, roles):
    assert data["schema"] == "0010_snapshot"
    sql = c.execute("""select prosrc from pg_proc
        where oid='pub._collect_provenance_errors(uuid)'::regprocedure""").fetchone()[0]
    sql = sql.replace("p_release_id", "%s::uuid")
    assert sql.count("%s") == 1
    c.execute("set jit=off")
    for step in ("initial", "analyzed"):
        if step == "analyzed":
            c.execute("analyze")
        assert c.execute(sql, (rid,)).fetchone()[0] == []
        plan = c.execute(
            "explain (analyze,buffers,format json,timing off) " + sql, (rid,)
        ).fetchone()[0][0]["Plan"]
        data[step] = dict(
            hits=plan["Shared Hit Blocks"],
            hot=sorted(hot(plan), reverse=True)[:5],
            temp_blocks=plan["Temp Written Blocks"],
        )
    # Compare against the actual 0006/0007 queries on the same MVCC snapshot.
    # Restrict substitutions to the two static, trusted function bodies.
    src = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2/andromeda_db2/sql"
    legacy = (src / "0007_evidence.sql").read_text(encoding="utf8")
    legacy = (
        legacy.split("FUNCTION pub._collect_provenance_errors(")[1]
        .split("AS $$")[1]
        .split("$$;")[0]
    )
    basis = (src / "0006_remediation.sql").read_text(encoding="utf8")
    basis = (
        basis.split("FUNCTION pub.entry_provenance(")[1]
        .split("AS $$")[1]
        .split("$$;")[0]
    )
    assert "p_ref" in basis and "p_kind" in basis
    legacy = legacy.replace(
        "pub.entry_provenance(e.component_kind, e.row_version_ref)",
        "("
        + basis.replace("p_kind", "e.component_kind").replace(
            "p_ref", "e.row_version_ref"
        )
        + ")",
    )
    legacy = legacy.replace("p_release_id", "%s::uuid")
    assert legacy.count("%s") == 1

    def parity():
        old, new = c.execute(
            "select (" + legacy + "), (" + sql + ")", (rid, rid)
        ).fetchone()
        assert old == new
        return len(new)

    data["clean_errors"] = parity()
    assert data["clean_errors"] == 0
    # Deliberately break a receipt only in this throwaway database, roll back.
    with c.transaction(force_rollback=True):
        c.execute("alter table prv.accepted_fact_claim disable trigger user")
        c.execute("""delete from prv.accepted_fact_claim where accepted_fact_id in
                     (select accepted_fact_id from prv.accepted_fact_claim order by 1 limit 3)""")
        data["broken_errors"] = parity()
        assert data["broken_errors"] > 0
    assert parity() == 0
    with db.connect("editor", autocommit=True) as e:
        token = roles["editor"]["token"]
        times = {"serial": [], "batch": []}
        for i, method in enumerate(
            ["serial", "batch", "batch", "serial", "serial", "batch"]
        ):
            current = pub.create_release(e, token, org, "academic", f"compare-{i}")
            start = time.perf_counter()
            with e.transaction():
                if method == "batch":
                    pub.add_manifest_entries(e, token, current, refs)
                else:
                    for kind, ref in refs:
                        e.execute(
                            "select pub.add_release_entry(%s,%s,%s,%s)",
                            (token, current, kind, ref),
                        )
            times[method].append(round(time.perf_counter() - start, 4))
            assert (
                c.execute(
                    "select pub.compute_manifest_digest(%s)", (current,)
                ).fetchone()[0]
                == data["digest"]
            )
        data["upload_s"] = {
            k: dict(samples=v, median=statistics.median(v)) for k, v in times.items()
        }


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new local cluster with assertions enabled")
    anchor = 'assert sum(data["structural_rows"].values()) == 897'
    code = Path(probe.__file__).read_text(encoding="utf8")
    assert code.count(anchor) == 1
    extra = "\n            inspect(c, data, rid, org, refs, db, roles)"
    exec(
        compile(code.replace(anchor, anchor + extra), probe.__file__, "exec"),
        dict(__name__="__main__", __file__=probe.__file__, inspect=inspect),
    )
