"""Paired, alternating membership and keyed lookup on exactly the same rows.

Requires the research tree and a clean product checkout. Extends the originally
published probe at its last successful consistency check. No input arguments.
"""

import hashlib
import os
import statistics
import time
from pathlib import Path

from inventory import REVISION

STAGE = Path(__file__).resolve().parents[1]
PROBE = STAGE / "remediation-02/scripts/probe.py"


def install_selection_12(c, root):
    """Use all three published selector functions, including the old root rules."""
    source = (root / "0012_publication.sql").read_text(encoding="utf-8")
    aliases = {
        "_academic_scope": "_lab_scope_12",
        "_visible_versions": "_lab_visible_12",
        "_selection": "_lab_selection_12",
    }
    for name in aliases:
        start = source.index(f"FUNCTION pub.{name}(")
        body = "CREATE " + source[start:].split("$$;", 1)[0] + "$$;"
        for old, new in aliases.items():
            body = body.replace(f"pub.{old}(", f"pub.{new}(")
        c.execute(body)


def compare(c, data, rid, org):
    assert data["schema"] == REVISION and data["postgres"] == "16.12"
    root = (
        Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2/andromeda_db2/sql"
    )
    data["basis"] = c.execute(
        "select coverage_report->'evidence' from pub.release_validation where release_id=%s",
        (rid,),
    ).fetchone()[0]
    assert (
        data["basis"]["predicate_fields"] == 1459 and not data["basis"]["unclassified"]
    )
    assert (
        c.execute("select pub._basis_proof(%s)", (rid,)).fetchone()[0] == data["basis"]
    )
    with c.transaction(force_rollback=True):
        # The old selection used the very same _snapshot_roots still present
        # on 0013. Copy the trusted historical function definitions under new
        # names in an uncommitted transaction in this disposable database.
        for file, start, name, alias in (
            (
                "0006_remediation.sql",
                "CREATE OR REPLACE FUNCTION pub.entry_entity_id(",
                "pub.entry_entity_id",
                "pub._lab_entity",
            ),
            (
                "0010_snapshot.sql",
                "CREATE FUNCTION pub._selection(",
                "pub._selection",
                "pub._lab_selection",
            ),
        ):
            src = (root / file).read_text(encoding="utf-8")
            fn = src[src.index(start) :].split("$$;", 1)[0] + "$$;"
            assert fn.count(name) == 1
            c.execute(fn.replace(name, alias))
        install_selection_12(c, root)
        tests = {
            "entity": (
                (
                    "select component_kind,row_version_ref,pub.{}(component_kind,row_version_ref) "
                    "from pub.release_manifest_entry where release_id=%s order by 1,2"
                ),
                rid,
                ("_lab_entity", "_academic_entity"),
            ),
            "selection": (
                "select * from pub.{}(%s,'academic',(now() at time zone 'UTC')::date,now()) order by 1,2",
                org,
                ("_lab_selection", "_selection"),
            ),
        }
        tests["selection_12"] = (
            *tests["selection"][:2],
            ("_lab_selection_12", "_selection"),
        )
        data["paired_ms"] = {}
        for case, (sql, param, pair) in tests.items():
            durations = {name: [] for name in pair}
            expected = c.execute(sql.format(pair[0]), (param,)).fetchall()
            assert len(expected) == 1479
            for i in range(9):
                for name in pair if i % 2 == 0 else pair[::-1]:
                    t = time.perf_counter()
                    rows = c.execute(sql.format(name), (param,)).fetchall()
                    elapsed = round(1000 * (time.perf_counter() - t), 3)
                    assert rows == expected
                    if i:
                        durations[name].append(elapsed)
            data["paired_ms"][case] = {
                name: {"samples": ms, "median": statistics.median(ms)}
                for name, ms in durations.items()
            }
        data["basis_ms"] = []
        for _ in range(5):
            t = time.perf_counter()
            assert (
                c.execute("select pub._basis_proof(%s)", (rid,)).fetchone()[0]
                == data["basis"]
            )
            data["basis_ms"].append(round(1000 * (time.perf_counter() - t), 3))


if __name__ == "__main__":
    if not __debug__ or os.getenv("AUDIT_ADMIN_DSN") or os.getenv("AUDIT_TEMPLATE_DB"):
        raise RuntimeError("Only a new local cluster with assertions enabled")
    anchor = 'assert sum(data["structural_rows"].values()) == 897'
    code = PROBE.read_text(encoding="utf8")
    assert (
        hashlib.sha256(code.encode()).hexdigest()
        == "e73907c60f82235a4bc3829aafb4488fa7401ec591c3eac4e31a853aa12637c7"
    )
    assert code.count(anchor) == 1
    code = code.replace(anchor, anchor + "\n            compare(c, data, rid, org)")
    exec(  # noqa: S102 - digest-pinned local audit harness
        compile(code, str(PROBE), "exec"),
        {"__name__": "__main__", "__file__": str(PROBE), "compare": compare},
    )
