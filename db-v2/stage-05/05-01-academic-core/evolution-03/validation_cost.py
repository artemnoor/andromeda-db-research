"""Use database-local function statistics inside the actual validation transaction."""

import os
from pathlib import Path
from psycopg import sql

script = Path(__file__).resolve().parents[1] / "re-audit/scripts/benchmark_reaudit.py"


def enable(db):
    with db.admin(autocommit=True) as c:
        name = c.execute("select current_database()").fetchone()[0]
        assert name.startswith("andromeda_db2_test_")
        c.execute(
            sql.SQL("alter database {} set track_functions='all'").format(
                sql.Identifier(name)
            )
        )


def record(c, n, out):
    rows = c.execute("""select schemaname||'.'||funcname, calls, round(total_time::numeric,2)::float,
                 round(self_time::numeric,2)::float from pg_stat_xact_user_functions
                 where calls>0 order by self_time desc limit 25""").fetchall()
    assert rows and any(name == "pub.validate_release" for name, *_ in rows)
    out[str(n)] = rows


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new local cluster with assertions enabled")
    src = script.read_text(encoding="utf8")
    start = src.index("                val = rc.execute(")
    end = src.index('                timings[f"validate_', start)
    with_tx = "                with rc.transaction():\n"
    with_tx += "".join(
        "    " + line for line in src[start:end].splitlines(keepends=True)
    )
    with_tx += "                    record(rc,target,samples)\n"
    src = src[:start] + with_tx + src[end:]
    src = src.replace(
        "        timings = {}", "        enable(db)\n        timings = {}"
    )
    src = src.replace(
        '            "timings_s": timings,',
        '            "timings_s": timings, "functions_ms": samples,',
    )
    exec(
        compile(src, script, "exec"),
        dict(
            __name__="__main__",
            __file__=str(script),
            samples={},
            record=record,
            enable=enable,
        ),
    )
