"""Attribute full release costs on 1,479 real entries plus 9,000 generated names."""

import json
import os
from pathlib import Path
import sys
import time
from andromeda_db2 import operations_publication as pub

script = Path(__file__).resolve().parents[1] / "re-audit/scripts/benchmark_reaudit.py"
sys.path.insert(0, str(script.parent))
from benchmark_reaudit import add_designations


def inspect(db, roles, oid, obs, report, refs):
    add_designations(db, roles, oid, obs, report["decision_id"], 0, 9000)
    with db.admin(autocommit=True) as c, db.connect("editor", autocommit=True) as e:
        refs = refs + [
            ("designation", str(x[0]))
            for x in c.execute(
                "select id from core.entity_designation where designation_value like 'Re-audit benchmark designation %' order by id"
            )
        ]
        assert len(set(refs)) == 10479
        token = roles["editor"]["token"]
        rid = pub.create_release(e, token, oid, "academic", "attribution")
        pub.add_manifest_entries(e, token, rid, refs)
        series = {}
        for run in ("initial", "analyzed"):
            if run == "analyzed":
                c.execute("analyze")
                c.execute("discard plans")
            series[run] = {}
            for label, query, params in [
                ("roots", "select count(*) from pub._snapshot_roots(%s,now())", (oid,)),
                (
                    "closure",
                    "select count(*) from pub._required_full_snapshot(%s,now())",
                    (oid,),
                ),
                (
                    "coverage",
                    "select pub._evaluate(r,now())->'errors' from pub.release r where r.id=%s",
                    (rid,),
                ),
                ("orgs", "select cardinality(pub.release_required_orgs(%s))", (rid,)),
                (
                    "manifest",
                    "select pub._collect_manifest_errors(%s,'academic-core-05.1','1',%s)",
                    (rid, oid),
                ),
                ("evidence", "select pub._collect_provenance_errors(%s)", (rid,)),
                ("digest", "select length(pub.compute_manifest_digest(%s))", (rid,)),
            ]:
                start = time.perf_counter()
                value = c.execute(query, params).fetchone()[0]
                elapsed = round(time.perf_counter() - start, 4)
                if label == "roots":
                    assert 0 < value <= 10479
                else:
                    assert value == {"closure": 10479, "orgs": 1, "digest": 64}.get(
                        label, []
                    ), label
                series[run][label] = elapsed
        return series


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new local cluster with assertions enabled")
    # Use upstream setup and import unchanged, replacing only the benchmark driver.
    src = script.read_text(encoding="utf8")
    setup = src.split("        timings = {}")[0]
    assert setup.endswith("\n") and setup.count("def main()") == 1
    driver = """        print(json.dumps(inspect(db,roles,org_id,org_obs,report,base_refs),indent=2))
    finally:
        env.close()
main()
"""
    exec(
        compile(setup + driver, script, "exec"),
        dict(__file__=str(script), inspect=inspect),
    )
