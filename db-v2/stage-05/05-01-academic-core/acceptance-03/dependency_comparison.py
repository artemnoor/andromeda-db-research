"""Evaluate the 0015 and current dependency paths on identical physical rows.

Call through capacity.py dependencies. Historical SQL is installed into
the disposable cluster, renamed under pub, and rolled back after each size.
No catalog data, generated identifiers or user content is exported.
"""

from statistics import median
from time import perf_counter

from inventory import PUBLISHED_15
from run import git

SQL = "backend/db_v2/andromeda_db2/sql/"


def _install_previous(c, product):
    def definition(filename, prefix, end="END $$;"):
        text = git(product, "show", f"{PUBLISHED_15}:{SQL}{filename}.sql")
        assert text.count(prefix) == 1
        body = text[text.index(prefix) :]
        return body[: body.index(end) + len(end)]

    typed = definition(
        "0006_remediation", "CREATE OR REPLACE FUNCTION pub.entry_references("
    )
    dispatch = definition("0010_domain", "CREATE FUNCTION pub.entry_references(")
    snapshot = definition(
        "0013_selection", "CREATE OR REPLACE FUNCTION pub._selection(", "$$;"
    )
    assert dispatch.count("pub._academic_edges(") == 1
    assert snapshot.count("pub.entry_references(") == 2

    def rename(statement, old, new):
        return statement.replace(f"pub.{old}(", f"pub._previous_{new}(")

    c.execute(rename(typed, "entry_references", "academic"))
    c.execute(
        rename(
            rename(dispatch, "entry_references", "point"), "_academic_edges", "academic"
        )
    )
    c.execute(
        rename(rename(snapshot, "_selection", "selection"), "entry_references", "point")
    )


def _compare(c, statements, args=(), pairs=5):
    """Warm first. Alternate forward and reverse order, verify each actual sorted row, include fetch."""
    raw = {key: [] for key in statements}
    rows = None
    for i in range(-1, pairs * 2):
        order = list(statements)
        if i % 2:
            order.reverse()
        for key in order:
            start = perf_counter()
            other = c.execute(statements[key], args, prepare=False).fetchall()
            end = perf_counter()
            if rows is None:
                rows = other
            if rows != other:
                raise AssertionError((key, len(rows), len(other)))
            if i >= 0:
                raw[key].append(round(1000 * (end - start), 3))
    buffers = {}
    for key, query in statements.items():
        plan = c.execute(
            "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) " + query,
            args,
            prepare=False,
        ).fetchone()[0][0]["Plan"]
        assert plan["Actual Rows"] == len(rows)
        buffers[key] = {
            field: plan[field]
            for field in (
                "Shared Hit Blocks",
                "Shared Read Blocks",
                "Temp Read Blocks",
                "Temp Written Blocks",
            )
        }
    return {
        "rows": len(rows),
        "same_ordered_rows": True,
        "samples_ms": raw,
        "median_ms": {k: median(data) for k, data in raw.items()},
        "buffers": buffers,
    }


def _trial(c, product, oid, refs):
    c.execute("ANALYZE")
    with c.transaction(force_rollback=True):
        c.execute('SET LOCAL ROLE "andromeda_db2_owner"')
        _install_previous(c, product)
        select = """SELECT * FROM pub.{}(%s,'academic',(now() AT TIME ZONE 'UTC')::date,now())
            ORDER BY 1,2,3,4"""
        old = select.format("_previous_selection")
        current = select.format("_selection")
        rows = c.execute(old, (oid,)).fetchall()
        assert sorted((k, str(v)) for k, v, _e, _s in rows) == sorted(refs)
        c.execute("CREATE TEMP TABLE work_refs AS " + old, (oid,))
        c.execute("ANALYZE work_refs")
        kinds = dict(
            c.execute(
                "SELECT component_kind,count(*) FROM work_refs GROUP BY 1 ORDER BY 1"
            ).fetchall()
        )
        point = """SELECT r.component_kind,r.row_version_ref,e.ref_kind,e.ref_id FROM work_refs r
                 CROSS JOIN LATERAL pub.{}(r.component_kind,r.row_version_ref) e
                 ORDER BY 1,2,3,4"""
        batch = """SELECT b.kind,e.source_ref,e.ref_kind,e.ref_id FROM (
                  SELECT component_kind AS kind, array_agg(DISTINCT row_version_ref) AS ids
                  FROM work_refs GROUP BY 1) b
                  CROSS JOIN LATERAL pub._academic_edge_batch(b.kind,b.ids) e
                  ORDER BY 1,2,3,4"""
        return {
            "kinds": kinds,
            "edges": _compare(
                c,
                {
                    "previous": point.format("_previous_point"),
                    "point": point.format("entry_references"),
                    "batch": batch,
                },
            ),
            "selection": _compare(c, {"previous": old, "current": current}, (oid,)),
        }


def compare(db, product, pinned, extra_names):
    oid, roles, report, refs, _ = pinned(db, product)
    with db.admin(autocommit=True) as c:
        short = _trial(c, product, oid, refs)
        large = _trial(
            c, product, oid, refs + extra_names(db, oid, roles, report, 9000)
        )
    return {"prior": PUBLISHED_15, "pinned": short, "extended": large}
