"""Paired planner experiment on one fixed dataset, inside a disposable test database."""

import json
from datetime import date
from statistics import median
from time import perf_counter

from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import Bundle, Writer
from remediation_helpers import make_org

from test_domains import seed_items
from test_growth import declaration

DISPATCH = """
CREATE OR REPLACE FUNCTION ext._trial_fields(k text,v int,ref uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT SET search_path=pg_catalog,pg_temp AS $$
DECLARE
    fields jsonb;
BEGIN
    EXECUTE format('SELECT ext._encode(x.*) FROM ext.%I x WHERE x.version_id=$1',
                    k||'_v'||v::text) INTO STRICT fields USING ref;
    RETURN fields;
END $$;
REVOKE ALL ON FUNCTION ext._trial_fields(text,int,uuid) FROM PUBLIC;
CREATE OR REPLACE VIEW ext.payload WITH (security_invoker=true) AS
 SELECT r.version_id,ext._trial_fields(r.kind,r.schema_version,r.version_id) AS fields
 FROM ext.revision r
"""
POINT = "SELECT fields FROM ext.payload WHERE version_id=%s"
ALL = "SELECT version_id,fields FROM ext.payload ORDER BY version_id"
LOCKS = """
SELECT count(DISTINCT c.oid) FROM pg_locks l JOIN pg_class c ON c.oid=l.relation
 WHERE l.pid=pg_backend_pid() AND c.relnamespace='ext'::regnamespace
 AND c.relkind='r' AND starts_with(c.relname,'ext_sample_')
"""


def measure(conn, sql, args, expected):
    def one():
        return conn.execute(sql, args, prepare=False).fetchall()

    assert one() == expected
    samples = []
    for _ in range(7):
        start = perf_counter()
        actual = one()
        samples.append(round(1000 * (perf_counter() - start), 4))
        assert actual == expected
    result = conn.execute(
        "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, args, prepare=False
    ).fetchone()[0][0]
    return {
        "median_ms": median(samples),
        "planning_ms": result["Planning Time"],
        "execution_ms": result["Execution Time"],
        "samples_ms": samples,
    }


def compare(db, rows):
    with db.admin(autocommit=True) as conn, conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL ROLE andromeda_db2_owner")
        conn.execute("SET LOCAL statement_timeout='45s'")
        reference, fields = rows[0]
        before = conn.execute(LOCKS).fetchone()[0]
        point = measure(conn, POINT, (reference,), [(fields,)])
        locks = conn.execute(LOCKS).fetchone()[0] - before
        full = measure(conn, ALL, (), rows)
        return {"point": point, "additional_relations": locks, "full": full}


def compiled(count):
    # Contract names in this experiment are deterministic synthetic fixtures.
    def branch(a, b):
        if a == b:
            name = f"ext_sample_{a:03d}_v1"
            return f"""IF target<>'{name}' THEN RAISE EXCEPTION 'missing'; END IF;
                       SELECT ext._encode(x.*) INTO STRICT fields FROM ext.{name} x WHERE x.version_id=$3;"""
        mid = (a + b) // 2
        return f"IF target COLLATE \"C\" <= 'ext_sample_{mid:03d}_v1' THEN {branch(a, mid)} ELSE {branch(mid + 1, b)} END IF;"

    return (
        DISPATCH[: DISPATCH.index("BEGIN")]
        + f" target text:=k||'_v'||v::text; BEGIN {branch(1, count)} "
        + DISPATCH[DISPATCH.index("RETURN fields;") :]
    )


def test_paired_registry(db):
    with db.admin() as c:
        head = c.execute(
            "SELECT version_num FROM db2_meta.alembic_version_db2"
        ).fetchone()[0]
        assert head in ("0012_extension", "0017_temporal_basis")
    prototype = head == "0012_extension"
    org = make_org(db, "registry")
    oid, roles = org["org_id"], org["roles"]
    et, it, rt, rd = (
        roles[k]["token"] for k in ("editor", "importer", "reviewer", "reader")
    )
    first = declaration(1)
    samples = []
    previous = 0
    for size in (1, 32, 64, 128, 256):
        bundle = Bundle(declaration(i) for i in range(previous + 1, size + 1))
        start = perf_counter()
        with db.admin() as conn:
            conn.execute("SET LOCAL ROLE andromeda_db2_owner")
            conn.execute("SET LOCAL statement_timeout='60s'")
            bundle.install(conn)
        seconds = round(perf_counter() - start, 4)
        if previous == 0:
            dataset = {
                f"s{i}": (first, {"label_1": f"Sample {i}", "order_no": i}, ())
                for i in range(1, 129)
            }
            items = seed_items(db, oid, roles, dataset, "registry-data")
            with (
                db.connect("editor", autocommit=True) as e,
                db.connect("importer", autocommit=True) as i,
                db.connect("reviewer", autocommit=True) as r,
            ):
                written = Writer(oid, e, et, i, it).write(items.values())
                assert len(written) == 128
                result = pub.publish_release(
                    e,
                    et,
                    r,
                    rt,
                    oid,
                    "samples",
                    "initial",
                    valid_on=date(2026, 1, 1),
                    policy_key=first.kind,
                    policy_version="1",
                )
                assert result["validation"]["status"] == "passed"
                rid = result["release_id"]
            with db.admin() as c:
                rows = c.execute(ALL).fetchall()
                assert len(rows) == len(dataset)
                assert {str(v): fields for v, fields in rows} == {
                    written[key]["version_id"]: item.fields
                    for key, item in items.items()
                }
        else:
            assert rows
        with db.admin(autocommit=True) as c:
            c.execute("ANALYZE")
        outcome = {"kinds": size, "installed_seconds": seconds}
        with db.admin() as c:
            definition = c.execute(
                "SELECT pg_get_viewdef('ext.payload'::regclass, false)"
            ).fetchone()[0]
        original = (
            "CREATE OR REPLACE VIEW ext.payload WITH (security_invoker=true) AS "
            + definition
        )
        payload = None
        variants = (
            [
                ("published", original),
                ("compiled", compiled(size)),
                ("dispatch", DISPATCH),
            ]
            if prototype
            else [("published", None)]
        )
        for label, definition in reversed(variants) if size in (32, 128) else variants:
            if definition:
                with db.admin() as c:
                    c.execute("SET LOCAL ROLE andromeda_db2_owner")
                    c.execute(definition)
            readings = compare(db, rows)
            outcome[label] = readings
            assert readings["additional_relations"] == (
                size if prototype and label == "published" else 1
            )
            with db.connect("reader", autocommit=True) as c:
                c.execute("SET statement_timeout='60s'")
                start = perf_counter()
                proof = pub.verify_release(c, rd, rid)
                readings["verify_ms"] = round(1000 * (perf_counter() - start), 3)
                assert proof["valid"] and proof["entries_checked"] == 128
                start = perf_counter()
                active = pub.read_active_release(c, rd, oid, "samples")
                readings["active_ms"] = round(1000 * (perf_counter() - start), 3)
                assert active["id"] == rid and len(active["entries"]) == 128
                if payload is not None:
                    assert active == payload
                payload = active
                outcome["verified"] = 128
        if prototype:
            with db.admin() as c:
                c.execute("SET LOCAL ROLE andromeda_db2_owner")
                c.execute(original)
        samples.append(outcome)
        previous = size
        print("REGISTRY_SAMPLE=" + json.dumps(outcome, sort_keys=True), flush=True)
    assert len(samples) == 5
    print(
        "REGISTRY_JSON="
        + json.dumps({"revision": head, "samples": samples}, sort_keys=True)
    )
