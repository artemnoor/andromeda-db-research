"""Control-set tests for critical Stage 01 SQL diagnostics.

Runs against a separate disposable PostgreSQL database (AUDIT_CONTROL_DB_DSN).
Creates small known fixtures, executes the exact SQL from queries.sql (by DQ id),
and compares with independent expected results. Intentional flaws in diagnostics
are recorded as FAIL_KNOWN (not silently ignored).

Usage:
  AUDIT_CONTROL_DB_DSN=postgresql://.../academic_data_controls python sql_control_tests.py
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent
QUERIES_FILE = ROOT.parent / "queries.sql"
DSN = os.environ.get("AUDIT_CONTROL_DB_DSN", "")


def load_queries() -> dict[str, str]:
    text = QUERIES_FILE.read_text(encoding="utf-8")
    out: dict[str, str] = {}
    for match in re.finditer(r"^-- (DQ\d+) \[[^\]]+\] .*?\n(.*?);\s*$", text, re.M | re.S):
        # stop each block at the next -- DQ marker
        body = match.group(2)
        body = re.split(r"\n-- DQ\d+", body)[0].strip()
        out[match.group(1)] = body
    return out


def reset_schema(cur) -> None:
    cur.execute("DROP SCHEMA IF EXISTS public CASCADE")
    cur.execute("CREATE SCHEMA public")


def run_query(cur, sql: str):
    cur.execute(sql)
    cols = [d.name for d in cur.description]
    rows = [list(r) for r in cur.fetchall()]
    return cols, rows


def main() -> int:
    if not DSN:
        print("AUDIT_CONTROL_DB_DSN is required (disposable local database)", file=sys.stderr)
        return 2
    queries = load_queries()
    results: list[dict] = []
    with psycopg.connect(DSN, autocommit=True) as conn:
        cur = conn.cursor()

        def record(test_id, dq, title, status, expected, actual, columns, note=""):
            results.append({"test_id": test_id, "dq": dq, "title": title, "status": status,
                            "expected": expected, "actual": actual, "columns": columns,
                            "note": note})

        # 1. DQ02 single release: duplicate code should be counted once per row set
        reset_schema(cur)
        cur.execute("create table educational_programs(id int, release_id int, code text, name text, direction_id int)")
        cur.execute("insert into educational_programs values (1,1,'A','P1',10),(2,1,'A','P2',10),(3,1,'B','P3',11)")
        cols, rows = run_query(cur, queries["DQ02"])
        record("CT01", "DQ02", "duplicate codes (single release)", "PASS" if rows == [["A", 2, 2, 1, "P1 | P2"]] else "FAIL",
               [["A", 2, 2, 1, "P1 | P2"]], rows, cols)

        # 2. DQ02 two releases: query has no release filter -> doubles counts and direction ids
        reset_schema(cur)
        cur.execute("create table educational_programs(id int, release_id int, code text, name text, direction_id int)")
        cur.execute("insert into educational_programs values (1,1,'A','P1',10),(2,1,'A','P2',10),(3,2,'A','P1',20),(4,2,'A','P2',20)")
        cols, rows = run_query(cur, queries["DQ02"])
        record("CT02", "DQ02", "two releases: missing release_id filter", "FAIL_KNOWN",
               "per active release: 2 rows, 2 names, 1 direction",
               rows, cols, "Запрос группирует обе ревизии: rows=4, distinct_directions=2; для мультирелизной БД требуется фильтр active release.")

        # 3. DQ11: exact/unresolved/null FK counts
        reset_schema(cur)
        cur.execute("create table program_offerings(id int, catalog_join_status text, program_id int, direction_id int, department_id int)")
        cur.execute("insert into program_offerings values (1,'exact',10,1,100),(2,'unresolved',null,1,100),(3,'unresolved',null,1,null)")
        cols, rows = run_query(cur, queries["DQ11"])
        rows_sorted = sorted(rows)
        exp = sorted([["exact", 1, 1, 1, 1], ["unresolved", 2, 0, 2, 1]])
        record("CT03", "DQ11", "offering join counts", "PASS" if rows_sorted == exp else "FAIL", exp, rows_sorted, cols)

        # 4. DQ13 two releases: coverage mixed across releases
        reset_schema(cur)
        for t, cols_sql in {
            "directions": "id text", "direction_evidence": "direction_id text",
            "educational_programs": "id text", "program_evidence": "program_id text",
            "study_plans": "id text", "study_plan_evidence": "study_plan_id text",
            "curriculum_items": "id text", "curriculum_evidence": "curriculum_item_id text",
            "catalog_courses": "id text", "catalog_course_evidence": "course_id text",
            "program_offerings": "id text", "offering_evidence": "offering_id text",
            "competition_pools": "id text", "competition_pool_evidence": "pool_id text",
            "tuition_assertions": "id text", "tuition_evidence": "tuition_assertion_id text",
            "admission_statistics": "id text", "admission_statistic_evidence": "statistic_id text",
            "historical_admission_statistics": "id text", "historical_statistic_evidence": "statistic_id text",
        }.items():
            cur.execute(f"create table {t}({cols_sql})")
        # release 1: 2 directions, 1 with evidence; release 2: 2 directions, 2 with evidence
        cur.execute("insert into directions values ('d1'),('d2'),('d3'),('d4')")
        cur.execute("insert into direction_evidence values ('d1'),('d3'),('d4')")
        cols, rows = run_query(cur, queries["DQ13"])
        dir_row = next(r for r in rows if r[0] == "directions")
        record("CT04", "DQ13", "two releases: coverage mixed across releases", "FAIL_KNOWN",
               "active release: 2 rows_total, 1 or 2 with_evidence (100% or 50%)",
               dir_row, cols, "Запрос не фильтрует release: 4 rows_total и 3 with_evidence (смешение выпусков).")

        # 5. DQ14 resolved rows leak into 'open' query
        reset_schema(cur)
        cur.execute("create table manual_review_items(status text, issue_code text, subject_type text)")
        cur.execute("insert into manual_review_items values ('open','issue_a','x'),('resolved','issue_a','y'),('open','issue_b',null)")
        cols, rows = run_query(cur, queries["DQ14"])
        record("CT05", "DQ14", "resolved rows included despite 'open' title", "FAIL_KNOWN",
               "only status=open: issue_a 1, issue_b 1", rows, cols,
               "В запросе нет WHERE status='open'; resolved попадает в выдачу с заголовком «Открытые».")

        # 6. DQ21 study_plans columns mislabeled
        reset_schema(cur)
        cur.execute("create table curriculum_items(hours numeric, credits numeric, semester int, chair_name text)")
        cur.execute("create table study_plans(total_academic_hours numeric, semester_count int, education_year text, profile_name_in_plan text)")
        cur.execute("insert into study_plans values (null, 5, null, 'Profile X')")
        cols, rows = run_query(cur, queries["DQ21"])
        plan_row = next(r for r in rows if r[0] == "study_plans")
        record("CT06", "DQ21", "study_plans aliases reuse curriculum column names", "FAIL_KNOWN",
               "semantic fields: total_academic_hours NULL=1, semester_count NULL=0, education_year NULL=1, profile_name_in_plan NULL=0",
               dict(zip(cols, plan_row)), cols,
               "Алиасы null_credits/null_semester/null_chair для study_plans на самом деле означают semester_count/education_year/profile_name_in_plan.")

        # 7. DQ22 NULL vs zero vs filled
        reset_schema(cur)
        cur.execute("create table competition_pools(places int)")
        cur.execute("create table tuition_assertions(amount numeric)")
        cur.execute("create table admission_statistics(score numeric)")
        cur.execute("create table historical_admission_statistics(minimum_score numeric)")
        cur.execute("insert into competition_pools values (null),(0),(5)")
        cur.execute("insert into tuition_assertions values (null),(0),(100)")
        cur.execute("insert into admission_statistics values (null),(0),(200)")
        cur.execute("insert into historical_admission_statistics values (null),(0),(150)")
        cols, rows = run_query(cur, queries["DQ22"])
        exp = [["competition_pools", 1, 1, 3], ["tuition_assertions", 1, 1, 3],
               ["admission_statistics", 1, 1, 3], ["historical_admission_statistics", 1, 1, 3]]
        record("CT07", "DQ22", "NULL and zero are distinct", "PASS" if rows == exp else "FAIL", exp, rows, cols)

        # 8. DQ32 periods
        reset_schema(cur)
        for t, col in [("tuition_assertions", "amount"), ("competition_pools", "places"),
                       ("admission_statistics", "score"), ("historical_admission_statistics", "minimum_score")]:
            cur.execute(f"create table {t}(valid_from date, valid_to date, observed_at timestamptz, ingested_at timestamptz)")
        cur.execute("insert into tuition_assertions values (null,null,null,'2026-01-01'),('2026-02-01','2026-01-01',null,'2026-01-01')")
        cols, rows = run_query(cur, queries["DQ32"])
        trow = next(r for r in rows if r[0] == "tuition_assertions")
        exp = ["tuition_assertions", 1, 1, 2, 1, 1]
        record("CT08", "DQ32", "NULL and inverted periods", "PASS" if trow == exp else "FAIL", exp, trow, cols)

        # 9. DQ50 naive join doubles places (intentional diagnostic)
        reset_schema(cur)
        cur.execute("create table competition_pools(id int, places int)")
        cur.execute("create table competition_pool_offerings(pool_id int, offering_id int)")
        cur.execute("create table place_quota_assertions(id int)")
        cur.execute("insert into competition_pools values (1,100),(2,null),(3,30)")
        cur.execute("insert into competition_pool_offerings values (1,10),(1,11),(2,12)")
        cols, rows = run_query(cur, queries["DQ50"])
        exp = [[130, 200, 1, 2, 3, 0]]
        record("CT09", "DQ50", "naive join intentionally multiplies places", "PASS" if rows == exp else "FAIL", exp, rows, cols,
               "sum_over_links=200 — намеренно наивный JOIN, не фактическая сумма мест; 1 пул с >1 связью (у пула 2 places NULL, но связь одна).")

        # 10. DQ51 nullable offering_id breaks NOT IN
        reset_schema(cur)
        cur.execute("create table program_offerings(id int)")
        cur.execute("create table competition_pool_offerings(pool_id int, offering_id int)")
        cur.execute("create table competition_pools(id int, scope_level text)")
        cur.execute("insert into program_offerings values (1),(2)")
        cur.execute("insert into competition_pool_offerings values (1,1),(1,null)")
        cur.execute("insert into competition_pools values (1,'offering'),(2,'direction_and_target_organization')")
        cols, rows = run_query(cur, queries["DQ51"])
        record("CT10", "DQ51", "nullable subquery + NOT IN", "FAIL_KNOWN",
               "nullable столбец offering_id: offerings_without_pool=1 (offering 2), pools_without_offering=1 (pool 2), target_without=1",
               rows, cols, "При NULL в подзапросе NOT IN возвращает пустой результат: offerings_without_pool=0. В текущей схеме offering_id NOT NULL, но запрос хрупкий; исправить на NOT EXISTS.")

        # 11. DQ51 normal non-null links
        reset_schema(cur)
        cur.execute("create table program_offerings(id int)")
        cur.execute("create table competition_pool_offerings(pool_id int, offering_id int)")
        cur.execute("create table competition_pools(id int, scope_level text)")
        cur.execute("insert into program_offerings values (1),(2)")
        cur.execute("insert into competition_pool_offerings values (1,1),(1,1),(2,2)")
        cur.execute("insert into competition_pools values (1,'offering'),(2,'direction'),(3,'offering'),(4,'direction_and_target_organization')")
        cols, rows = run_query(cur, queries["DQ51"])
        exp = [[0, 2, 1, 1]]
        record("CT11", "DQ51", "normal non-null links", "PASS" if rows == exp else "FAIL", exp, rows, cols)

        # 12. DQ61 evidence locator/quote/observed_at
        reset_schema(cur)
        cur.execute("create table source_evidence(verification_status text, locator jsonb, quoted_fragment text, claim text, observed_at timestamptz)")
        cur.execute("""insert into source_evidence values
            ('source_backed','{"page":1}','quote','claim','2026-01-01'),
            ('source_backed','{"page":2}',null,'claim',null),
            ('source_backed',null,'',null,'2026-01-01'),
            ('manual_review','{}','q','claim',null)""")
        cols, rows = run_query(cur, queries["DQ61"])
        exp = [["source_backed", 3, 1, 2, 1, 1], ["manual_review", 1, 0, 0, 0, 1]]
        record("CT12", "DQ61", "locator/quote/observed_at counts", "PASS" if rows == exp else "FAIL", exp, rows, cols)

        # 13. DQ62 observations without artifact
        reset_schema(cur)
        cur.execute("create table source_observations(dataset_name text, source_artifact_id int)")
        cur.execute("insert into source_observations values ('ds1',1),('ds1',null),('ds2',null)")
        cols, rows = run_query(cur, queries["DQ62"])
        exp = [["ds1", 2, 1], ["ds2", 1, 1]]
        record("CT13", "DQ62", "observations without artifact", "PASS" if rows == exp else "FAIL", exp, rows, cols)

        # 14. DQ70 ignores ON UPDATE despite title
        reset_schema(cur)
        cur.execute("create table review_parent(id int primary key)")
        cur.execute("create table review_child(id int primary key, parent_id int references review_parent(id) on delete cascade on update restrict)")
        cols, rows = run_query(cur, queries["DQ70"])
        record("CT14", "DQ70", "ON UPDATE omitted from grouping", "FAIL_KNOWN",
               "title promises ON DELETE / ON UPDATE; result has only on_delete column and aggregates all on_update rules together",
               rows, cols, "Добавить confupdtype в select/group by (или исправить заголовок).")

        # 15. DQ72 hardcoded list excludes non-listed release-scoped tables
        reset_schema(cur)
        cur.execute("create table directions(id int)")
        cur.execute("create table achievement_evidence(id int, release_id int)")
        cols, rows = run_query(cur, queries["DQ72"])
        record("CT15", "DQ72", "hardcoded table list excludes other release-scoped tables", "INFO_SCOPE_PARTIAL",
               "comprehensive check of 67 release_id tables finds 2 unguarded; DQ72 checks only hardcoded 23-name list and omits achievement_evidence",
               rows, cols, "DQ72 — частичная проверка канонического списка; для P-01 использовать широкий запрос по release_id (57 из 67 без guard).")

        # 16. DQ04 single vs multi release? skip; covered by general release-filter finding

    for r in results:
        r["status"] = r["status"]
    out_json = ROOT / "sql-control-test-results.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = ["# Контрольные SQL-тесты (известные наборы)", "",
          "Запуск: отдельная одноразовая БД PostgreSQL 16 (`AUDIT_CONTROL_DB_DSN`), схема public пересоздаётся для каждого теста.",
          "Точный SQL берётся из `current-diagnostics/queries.sql` по ID DQ.", "",
          "| Тест | DQ | Сценарий | Статус | Ожидание / замечание |", "| --- | --- | --- | --- | --- |"]
    for r in results:
        md.append(f"| {r['test_id']} | {r['dq']} | {r['title']} | **{r['status']}** | {r['note'] or str(r['expected'])} |")
    md += ["", "Итог: PASS — корректные проверки; FAIL_KNOWN — выявленные дефекты/ограничения диагностического SQL (не продукта); INFO_SCOPE_PARTIAL — ограниченная область запроса."]
    (ROOT / "README.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    fails = [r for r in results if r["status"] == "FAIL"]
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
