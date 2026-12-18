"""Compare closure plans with statistics describing the previous release."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
from andromeda_db2 import operations_publication as pub
from large import add_designations, script

PREVIOUS = "97e10028e15da15c2a334c8724a9aaf22782a3ec"
PATH = "backend/db_v2/andromeda_db2/sql/0010_manifest.sql"


def sql_query(src):
    start = src.index("WITH entries AS MATERIALIZED")
    end = src.index("INTO v_part FROM errors;", start)
    return src[start:end].replace("p_release_id", "%s::uuid") + " FROM errors"


def collect(node):
    yield [
        node["Node Type"],
        node["Plan Rows"],
        node["Actual Rows"],
        node["Actual Loops"],
        node.get("Rows Removed by Join Filter", 0),
        node.get("Temp Written Blocks", 0),
    ]
    for child in node.get("Plans", []):
        yield from collect(child)


def inspect(db, roles, oid, obs, report, refs):
    root = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])
    prev = subprocess.check_output(
        ["git", "-C", str(root), "show", PREVIOUS + ":" + PATH], encoding="utf-8"
    )
    new = (root / PATH).read_text(encoding="utf8")
    assert "OVER (PARTITION BY kind,subject)" in new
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
        for n in (1479, 3479):
            old = pub.create_release(e, token, oid, "academic", f"prior-{n}")
            pub.add_manifest_entries(e, token, old, refs[:n])
        c.execute("analyze")
        rid = pub.create_release(e, token, oid, "academic", "next")
        installed = (
            c.execute(
                "select prosrc from pg_proc where oid='pub._collect_manifest_errors(uuid,text,text,uuid)'::regprocedure"
            )
            .fetchone()[0]
            .replace("\r\n", "\n")
            .strip()
        )
        assert installed == new.split("AS $$")[1].split("$$;")[0].strip()
        assert (
            c.execute(
                "select prorows from pg_proc where oid='pub.entry_references(text,uuid)'::regprocedure"
            ).fetchone()[0]
            == 4
        )
        measured = {
            "deployed_manifest_sha256": hashlib.sha256(
                installed.encode("utf8")
            ).hexdigest(),
            "edge_rows": 4,
        }
        pub.add_manifest_entries(e, token, rid, refs)
        for phase in ["prior_stats", "fresh_stats"]:
            if phase == "fresh_stats":
                c.execute("analyze")
            measured[phase] = {}
            for label, src in [("before", prev), ("window", new)]:
                q = sql_query(src)
                plan = c.execute(
                    "explain (analyze,buffers,timing off,format json) " + q, (rid,)
                ).fetchone()[0][0]
                measured[phase][label] = dict(
                    ms=plan["Execution Time"], nodes=list(collect(plan["Plan"]))
                )
                assert c.execute(q, (rid,)).fetchone()[0] == []
        # Negative differential check. Removing a target leaves edges to it.
        with c.transaction(force_rollback=True):
            c.execute("alter table pub.release_manifest_entry disable trigger user")
            c.execute("alter table pub.release_manifest_reference disable trigger user")
            c.execute(
                """delete from pub.release_manifest_reference where entry_id in
                (select id from pub.release_manifest_entry where release_id=%s and component_kind='organization')""",
                (rid,),
            )
            c.execute(
                "delete from pub.release_manifest_entry where release_id=%s and component_kind='organization'",
                (rid,),
            )
            a, b = [c.execute(sql_query(s), (rid,)).fetchone()[0] for s in [prev, new]]
            assert a == b and len(a) >= 9000
            measured["equal_missing_errors"] = len(a)
        return measured


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new local cluster with assertions enabled")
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
