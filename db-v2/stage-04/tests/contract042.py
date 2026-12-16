from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import Barrier

from integrated042 import ORG, STAGE, isolated, json, rejected, setup, success
from runtime041 import deploy_runtime, Sessions


def interval_protocol(cluster, admin):
    deploy_runtime(admin)
    sessions = Sessions(cluster, admin, [ORG])
    admin.execute("INSERT INTO r041.subject VALUES (%s,'program')", (ORG,))
    admin.execute("INSERT INTO r041.predicate VALUES ('capacity','number')")
    admin.commit()
    data = b"synthetic interval correction evidence"
    checksum = sha256(data).hexdigest()
    with sessions.connect("importer") as conn:
        conn.execute("SELECT a041.ingest_evidence(%s,'segments','segments','https://example.test/segments',%s,%s)",
                     (ORG, data, checksum))
        versions = [("a", "[2026-01-01,2026-07-01)", 10), ("b", "[2026-07-01,2027-01-01)", 20),
                    ("wide", "[2026-04-01,2026-10-01)", 30), ("a2", "[2026-04-01,2026-07-01)", 30),
                    ("b2", "[2026-07-01,2026-10-01)", 30)]
        for revision, period, amount in versions:
            conn.execute("SELECT a041.import_fact(%s,'program','capacity',%s,%s,%s::jsonb,'segments')",
                         (ORG, revision, period, str(amount)))
    accept = "SELECT a041.accept_fact(%s,'program','capacity',%s,%s,%s)"
    hashes = {n: sha256(str(n).encode()).hexdigest() for n in (10, 20, 30)}
    with sessions.connect("editor") as conn:
        with conn.transaction():
            conn.execute(accept, (ORG, "a", hashes[10], None))
            conn.execute(accept, (ORG, "b", hashes[20], None))
        checkpoint = success(admin, "SELECT clock_timestamp()")[0]
        assert rejected(conn, accept, (ORG, "wide", hashes[30], "b"))["sqlstate"] == "23514"
        conn.execute(accept, (ORG, "a2", hashes[30], "a"))
        assert rejected(conn, accept, (ORG, "b2", "0"*64, "b"))["sqlstate"] == "23514"
        conn.rollback()
        with sessions.connect("reader") as reader:
            latest = "SELECT a041.latest_fact(%s,'program','capacity',%s)"
            historical = "SELECT a041.fact_at(%s,'program','capacity',%s,%s)"
            assert [success(reader, latest, (ORG, day))[0] for day in ("2026-05-01", "2026-07-01")] == [10, 20]
        with conn.transaction():
            conn.execute(accept, (ORG, "a2", hashes[30], "a"))
            conn.execute(accept, (ORG, "b2", hashes[30], "b"))
    with sessions.connect("reader") as reader:
        assert [success(reader, latest, (ORG, day))[0] for day in
                ("2026-03-31", "2026-05-01", "2026-07-01", "2026-10-01")] == [10, 30, 30, 20]
        assert [success(reader, historical, (ORG, day, checkpoint))[0] for day in
                ("2026-05-01", "2026-07-01")] == [10, 20]
    return {"wide_rejected": True, "failed_second_segment_rolls_back_first": True,
            "historical": [10, 20], "latest_with_boundaries": [10, 30, 30, 20]}


def extensions(sessions, admin, program_ref="typed/program-real", plan_ref="typed/plan-real",
               pool_ref="typed/pool-real"):
    q = "INSERT INTO r042.extension_definition VALUES (%s,%s,%s,%s,'program',%s,%s,%s,%s)"
    editor = sessions.credentials["editor"][0]
    with admin.transaction():
        for prop, ctx, kind, rel, scale, single in [
            ("credits", "v1", "numeric", None, "credits", True),
            ("credits", "v2", "numeric", None, "hours", True),
            ("label", "v1", "text", None, None, False),
            ("badge", "v1", "boolean", None, None, True),
            ("plan", "v1", "relation", "plan", None, True)
        ]:
            admin.execute(q, (ORG, f"local.{prop}", ctx, editor, kind, rel, scale, single))
        assert rejected(admin, q, (ORG, "program.code", "v1", editor, "text", None, None, False))["sqlstate"] == "23514"
    sessions.grant_actor(admin, "other_editor", "editor", "edit", ORG)
    admin.commit()
    sql = "SELECT a041.put_typed_extension(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"

    def args(prop, *, ctx="v1", qty=None, unit=None, words=None, flag=None, related=None, component=program_ref):
        return (ORG, component, f"local.{prop}", ctx, "[2026-01-01,2027-01-01)", qty, unit, words, flag, related)

    barrier = Barrier(2)

    def contender(amount):
        import psycopg
        with sessions.connect("editor") as conn:
            barrier.wait(timeout=8)
            try:
                conn.execute(sql, args("credits", qty=amount, unit="credits"))
                conn.commit()
                return "accepted"
            except psycopg.errors.ExclusionViolation as error:
                return error.sqlstate

    with ThreadPoolExecutor(max_workers=2) as pool:
        race = sorted(pool.map(contender, [4, 5]))
    assert race == ["23P01", "accepted"]
    with sessions.connect("editor") as conn:
        success(conn, sql, args("credits", ctx="v2", qty=8, unit="hours"))
        assert rejected(conn, sql, args("credits", ctx="v2", qty=10, unit="credits"))["sqlstate"] == "23514"
        success(conn, sql, args("label", words="one"))
        success(conn, sql, args("label", words="two"))
        assert rejected(conn, sql, args("label", words="one"))["sqlstate"] in {"23505", "23P01"}
        assert rejected(conn, sql, args("label", flag=True))["sqlstate"] == "23514"
        assert rejected(conn, sql, args("badge", flag=True, component=plan_ref))["sqlstate"] == "23514"
        success(conn, sql, args("badge", flag=False))
        assert rejected(conn, sql, args("plan", related=pool_ref))["sqlstate"] == "23514"
        success(conn, sql, args("plan", related=plan_ref))
    with sessions.connect("other_editor") as conn:
        assert rejected(conn, sql, args("label", words="forbidden"))["sqlstate"] == "42501"
    with admin.transaction():
        admin.execute("INSERT INTO r042.extension_retired VALUES (%s,'local.label','v1')", (ORG,))
        assert rejected(admin, "UPDATE r042.extension_definition SET owner='forbidden'")["sqlstate"] == "55000"
    with sessions.connect("editor") as conn:
        assert rejected(conn, sql, args("label", words="later"))["sqlstate"] == "23514"
    received = admin.execute("SELECT property,context_version,count(*) FROM r042.extension_value GROUP BY 1,2 ORDER BY 1,2").fetchall()
    assert received == [("local.badge", "v1", 1), ("local.credits", "v1", 1), ("local.credits", "v2", 1),
                        ("local.label", "v1", 2), ("local.plan", "v1", 1)]
    return {"persisted": received, "concurrent_single": race, "negative_cases": 9,
            "typed_kinds": ["numeric", "text", "boolean", "relation"]}


def main():
    with isolated() as cluster, cluster.connect() as admin:
        corrections = interval_protocol(cluster, admin)
    with isolated() as cluster, cluster.connect() as admin:
        sessions, _, _, _ = setup(cluster, admin)
        typed = extensions(sessions, admin)
    result = {"corrections": corrections, "typed_extensions": typed}
    (STAGE / "raw-results/contract042.json").write_text(json.dumps(result, indent=2) + "\n",
                                                       encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
