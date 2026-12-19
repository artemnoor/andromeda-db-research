"""Independent, aggregate-only provenance check of two BMSTU attempts."""

# pytest discovers the product fixtures re-exported by this external test.
# ruff: noqa: F401, F811
import json

from andromeda_db2.adapters.bmstu import SOURCE_REVISION, import_academic_slice
from auth_helpers import setup_org_roles
from conftest import (
    db,
    imported_base,
    imported_db,
    pg_cluster,
    template_cluster,
)
from psycopg import sql


def measure(c, report):
    effect = report["finish_result"]["receipt"]["effects"]
    rows = c.execute(
        """select e.relation_name, e.action, count(*)
             from ing.run_command rc join ing.run_effect e using(transaction_id)
            where rc.run_id=%s group by 1,2 order by 1,2""",
        (report["run_id"],),
    ).fetchall()
    matched = 0
    for table, action, n in rows:
        assert n == effect["by_table"][table][action]
        schema, relation = table.split(".")
        keys = c.execute(
            """select a.attname, format_type(a.atttypid,a.atttypmod)
                from pg_constraint p join pg_attribute a
                    on p.conrelid=a.attrelid and a.attnum=any(p.conkey)
               where p.conrelid=%s::regclass and p.contype='p'""",
            (table,),
        ).fetchall()
        assert keys
        predicates = [
            sql.SQL("t.{}::text = e.row_key->>{}").format(
                sql.Identifier(key), sql.Literal(key)
            )
            for key, _ in keys
        ]
        statement = sql.SQL(
            """select count(*) from ing.run_command rc join ing.run_effect e using(transaction_id)
               join {} t on {}
              where rc.run_id=%s and e.relation_name=%s and e.action=%s
                and e.row_digest=prv.json_digest(ing._snapshot(t))"""
        ).format(sql.Identifier(schema, relation), sql.SQL(" AND ").join(predicates))
        checked = c.execute(statement, (report["run_id"], table, action)).fetchone()[0]
        assert checked == n, (table, action, checked, n)
        matched += checked
    assert matched == effect["mutations"] + effect["reuses"]
    return {
        "checked_keys_and_digests": matched,
        "queue": report["finish_result"]["receipt"]["items"],
        **{k: v for k, v in effect.items() if k != "digest"},
    }


def population(c):
    # Enumerate independently of the trigger list. Include both populated
    # tables and those for which no change is expected.
    tables = c.execute(
        """select n.nspname, t.relname from pg_class t join pg_namespace n on n.oid=t.relnamespace
           where t.relkind='r' and (n.nspname in ('core','cls','prg','idn','prv','ext')
             or (n.nspname='gov' and t.relname='editorial_decision'))"""
    ).fetchall()
    return {
        f"{schema}.{table}": c.execute(
            sql.SQL("select count(*) from {}").format(sql.Identifier(schema, table))
        ).fetchone()[0]
        for schema, table in tables
    }


def test_repeat(db, imported_db, imported_base):
    # The fixture issues five grants, each with a separate editorial decision.
    setup_org_roles(db, imported_base["organization_id"], read=True)
    with db.admin() as empty:
        before = population(empty)
    db, roles = imported_db, imported_base["roles"]
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.admin(autocommit=True) as c,
    ):

        def run():
            return import_academic_slice(
                product_root=None,
                importer_conn=i,
                importer_token=roles["importer"]["token"],
                editor_conn=e,
                editor_token=roles["editor"]["token"],
                reviewer_conn=r,
                reviewer_token=roles["reviewer"]["token"],
                run_key="ac09-independent-key",
            )

        initial = measure(c, imported_base["report"])
        after = population(c)
        assert before.keys() == after.keys()
        staged = {"prv.source": 1, "prv.source_artifact": 7}
        inserted = {t: n - before[t] for t, n in after.items() if n != before[t]}
        assert inserted == {
            **staged,
            **{t: action["INSERT"] for t, action in initial["by_table"].items()},
        }
        assert initial["line_count"] == 410
        assert c.execute(
            """select count(*) from prv.source_artifact a join ing.ingestion_run r
                  on a.id=any(r.input_artifacts) where r.id=%s""",
            (imported_base["report"]["run_id"],),
        ).fetchone() == (7,)
        second = run()
        assert not second["replayed"]
        reused = measure(c, second)
        assert population(c) == after
        assert reused["mutations"] == 0
        assert reused["distinct_inputs"] == initial["distinct_inputs"]
        replay = run()
        assert replay["replayed"] and replay["finish_result"] == second["finish_result"]
        assert measure(c, replay) == reused
        print(
            json.dumps(
                {
                    "source": SOURCE_REVISION,
                    "tables_reconciled": len(after),
                    "fixture_decisions": before["gov.editorial_decision"],
                    "staged_before_claim": staged,
                    "postgres": c.execute("show server_version_num").fetchone()[0],
                    "first_run": initial,
                    "same_input_new_key": reused,
                    "terminal_replay_identical": True,
                },
                sort_keys=True,
            )
        )
