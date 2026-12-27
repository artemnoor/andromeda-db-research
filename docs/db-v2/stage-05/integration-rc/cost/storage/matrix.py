"""S17 grid. Single-process observer for the existing synthetic cost workload."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import estimate
import measure

GRID = (1, 10, 30, 100)
PG = 160012
HISTORY = ("portal.release", "portal.delta")
require = estimate.require


def projection(conn, n, repeat):
    """Replay only the final publication, then reconcile every (key, revision)."""
    full = "SELECT card_key, max(revision) FROM portal.delta GROUP BY card_key"
    previous = dict(
        conn.execute(
            "SELECT card_key, max(revision) FROM portal.delta WHERE revision < %s GROUP BY card_key",
            (2 * n,),
        )
    )
    expected = dict(conn.execute("SELECT card_key, revision FROM portal.current_card"))
    require(len(previous) == len(expected) == n)
    result = {}
    for kind in ("full", "incremental") if repeat % 2 else ("incremental", "full"):
        start = perf_counter_ns()
        if kind == "full":
            rows = conn.execute(full).fetchall()
            rebuilt = dict(rows)
        else:
            rows = conn.execute(
                "SELECT card_key, revision FROM portal.delta WHERE revision > %s",
                (2 * n - 1,),
            ).fetchall()
            rebuilt = previous.copy()
            rebuilt.update(rows)
        elapsed = perf_counter_ns() - start
        require(len(rows) == (n if kind == "full" else 1))
        require(rebuilt == expected and previous != expected)
        result[kind] = {"ns": elapsed, "returned": len(rows)}
    return result


def observe(n, repeat):
    original = measure.storage
    windows = []
    extra = {}

    def snapshot(box):
        values = original(box)
        windows.append(measure.bench.wal(box))
        with box.connect() as conn:
            require(conn.info.server_version == PG)
            if len(windows) == 3:
                extra["postgres"] = conn.info.server_version
                extra["document_bytes"] = conn.execute(
                    "SELECT sum(octet_length(payload)) FROM cur.document"
                ).fetchone()[0]
                extra["vector_candidates"] = conn.execute("""
                    SELECT count(*) FROM pg_attribute a
                    JOIN pg_class c ON c.oid=a.attrelid
                    JOIN pg_namespace s ON s.oid=c.relnamespace
                    JOIN pg_type t ON t.oid=a.atttypid
                    WHERE a.attnum>0 AND NOT a.attisdropped AND c.relkind IN ('r','p','m')
                    AND s.nspname !~ '^pg_' AND s.nspname <> 'information_schema'
                    AND (t.typname ~ '^_?(vector|halfvec|sparsevec)$'
                      OR c.relname ~* 'embed|vector' OR a.attname ~* 'embed|vector')
                """).fetchone()[0]
                require(extra["vector_candidates"] == 0)
                extra["generated_vector_bytes"] = 0
                extra["projection"] = projection(conn, n, repeat)
        return values

    with patch.object(measure, "storage", snapshot):
        run = measure.run(n)
    require(len(windows) == 3)
    return dict(run, **extra, repeat=repeat, wal_positions=windows)


def sensitivity(batch):
    # Vary a single input against a common anchor. All rates are from estimate.py.
    cases = []
    anchor = {
        "edits_daily": 10,
        "days": 14,
        "source_fraction": 1,
        "passages": 100,
        "factor": 1,
    }
    for change in (
        {},
        {"edits_daily": 1},
        {"edits_daily": 100},
        {"days": 7},
        {"days": 30},
        {"source_fraction": 0},
        {"source_fraction": 0.5},
        {"passages": 0},
        {"passages": 1000},
        {"factor": 1.2},
    ):
        p = anchor | change
        wal = batch["median_totals"]["edit"]["wal"] / batch["packages"]
        stored = (
            p["days"] * (batch["one_archive_bytes"] + p["edits_daily"] * wal)
            + batch["external_source_bytes"] * p["source_fraction"]
            + batch["packages"] * p["passages"] * 1536
        )
        rates = estimate.RATES
        bucket = next(
            rate
            for gb, rate in rates["standard_gb_month"]
            if stored <= gb * estimate.GB
        )
        traffic = (
            batch["one_archive_bytes"] * rates["standard_outbound_gb"] / estimate.GB
        )
        price = p["factor"] * (
            rates["MSK Ultra 50 monthly with 12 months"] + bucket + traffic
        )
        cases.append(dict(p, object_bytes=round(stored), month_rub=round(price, 4)))
    return cases


def validate(run, n, repeat):
    require((run["n"], run["repeat"], run["postgres"]) == (n, repeat, PG))
    require(run["sdk"] == measure.bench.__version__ and run["migration"])
    require(run["document_bytes"] == run["plan_bytes"] > 0)
    require(run["vector_candidates"] == run["generated_vector_bytes"] == 0)
    require(run["archive_bytes"] > 0 and run["card_bytes"] > 0)
    start, loaded, final = run["wal_positions"]
    require(0 < start < loaded < final)
    for phase, releases in (("loaded", n), ("final", 2 * n)):
        tables = run[phase]["tables"]
        require(run[phase]["database"] > run[phase]["indexes"] > 0)
        for key in HISTORY:
            require(tables[key]["rows"] == releases)
        for key, count in (
            ("cur.document", n),
            ("cur.element", 94 * n),
            ("portal.card", n),
            ("portal.current_card", n),
        ):
            require(tables[key]["rows"] == count)
        for t in tables.values():
            require(t["total"] >= t["index"] >= 0)
            require(t["bytes_per_row"] == round(t["total"] / t["rows"], 2))
    for k, count in (("full", n), ("incremental", 1)):
        require(
            run["projection"][k]["returned"] == count and run["projection"][k]["ns"] > 0
        )
    actions = [
        "prepare",
        "bind",
        "plan",
        "stage",
        "review",
        "install",
        "repeat",
        "read",
    ]
    require(
        [e["action"] for e in run["events"]]
        == ["provision"] + actions * n + ["edit"] * n + ["backup"]
    )
    require(all(e["wal"] >= 0 and e["ms"] >= 0 for e in run["events"]))


def summarize(data):
    require(not data["failed_runs"] and len(data["runs"]) == 3 * len(GRID))
    summary = {}
    for n in GRID:
        runs = [r for r in data["runs"] if r["n"] == n]
        require(len(runs) == 3)
        for i, run in enumerate(runs, 1):
            validate(run, n, i)
            require(run["migration"] == data["migration"])
        batch = estimate.batches(data, n)
        batch["sensitivity"] = sensitivity(batch)
        batch["projection_ns"] = {
            k: median(r["projection"][k]["ns"] for r in runs)
            for k in ("full", "incremental")
        }
        batch["wal_bytes"] = {
            key: median(r["wal_positions"][b] - r["wal_positions"][a] for r in runs)
            for key, a, b in (("load", 0, 1), ("local_edits", 1, 2), ("all", 0, 2))
        }
        batch["history_allocated_bytes"] = {
            phase: median(
                sum(r[phase]["tables"][k]["total"] for k in HISTORY) for r in runs
            )
            for phase in ("loaded", "final")
        }
        batch["indexes_bytes"] = median(r["final"]["indexes"] for r in runs)
        summary[str(n)] = batch
    return summary


def main(smoke):
    root = Path(measure.andromeda_db2.__file__).parent
    data = {
        "status": "FAIL",
        "s17": "PARTIAL",
        "runs": [],
        "failed_runs": [],
        "summary": {},
        "date": datetime.now(timezone.utc).isoformat(),
        "sdk": measure.bench.__version__,
        "rates": estimate.RATES,
        "profile": "synthetic",
        "inputs": {
            f.name: estimate.digest(f)
            for f in map(
                Path,
                (
                    __file__,
                    measure.__file__,
                    estimate.__file__,
                    measure.seed.__file__,
                    measure.bench.__file__,
                ),
            )
        },
        "sdk_tree": hashlib.sha256(
            b"".join(
                f.relative_to(root).as_posix().encode()
                + hashlib.sha256(f.read_bytes()).digest()
                for f in sorted(root.rglob("*"), key=lambda x: x.as_posix())
                if f.is_file() and f.suffix != ".pyc"
            )
        ).hexdigest(),
    }
    try:
        for repeat in range(1, 2 if smoke else 4):
            for n in GRID[:1] if smoke else GRID:
                run = observe(n, repeat)
                data["runs"].append(run)
                validate(run, n, repeat)
                data.setdefault("migration", run["migration"])
                data["postgres"] = run["postgres"]
                require(run["migration"] == data["migration"])
        if not smoke:
            data["summary"] = summarize(data)
        data["status"] = "SMOKE" if smoke else "PASS"
    except Exception as exc:  # noqa: BLE001 - never disclose SQL or temporary paths
        data["failed_runs"].append(
            {"n": n, "repeat": repeat, "error": type(exc).__name__}
        )
    print(json.dumps(data, allow_nan=False))
    return int(data["status"] == "FAIL")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    sys.exit(main(parser.parse_args().smoke))
