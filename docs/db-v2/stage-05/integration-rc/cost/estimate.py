"""Price observed S17 runs. No network, no provisioned services."""

import argparse
import hashlib
import json
import math
from pathlib import Path
from runpy import run_path
from statistics import median

RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]
RATES = {
    "checked": "2026-12-26",
    "currency": "RUB",
    "server": "https://timeweb.cloud/services/cloud-servers",
    "MSK Ultra 50 monthly with 12 months": 4932,
    "storage": "https://timeweb.cloud/services/s3-storage",
    "standard_gb_month": [[1, 1], [10, 79], [100, 349], [250, 639]],
    "network": "https://timeweb.cloud/docs/s3-storage/tariffication",
    "standard_outbound_gb": 1.3,
}
GB = 10**9
HERE = Path(__file__).parent
PILOT_SHA256 = "3578264aed96a05a79170543ac237ac3f45214581fd857fc49bcf732c4c1393b"
GRID = {2, 5, 10, 30}


def require(test):
    if not test:
        raise ValueError("Incompatible or incomplete observations")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def price(db, archive, artifact, wal_per_edit, seconds, programs):
    cases = []
    server = RATES["MSK Ultra 50 monthly with 12 months"]
    for edits, days, copies, passages, factor in [
        (1, 7, 1, 0, 1),
        (100, 30, 2, 100, 1),
        (100, 30, 2, 100, 1.2),
    ]:
        wal = round(edits * days * wal_per_edit)
        vectors = programs * passages * 1536
        stored = archive * days + artifact * copies + wal + vectors
        capacity, storage = next(
            (cap, rate)
            for cap, rate in RATES["standard_gb_month"]
            if cap * GB >= stored
        )
        traffic = archive / GB * RATES["standard_outbound_gb"]
        cases.append(
            {
                "edits_daily": edits,
                "retention_days": days,
                "source_copies": copies,
                "passages_per_program": passages,
                "price_factor": factor,
                "wal_bytes": wal,
                "float_bytes": vectors,
                "object_bytes": stored,
                "bucket_gb": capacity,
                "base_month_rub": storage,
                "one_dump_download_base_rub": round(traffic, 7),
                "month_rub": round(factor * (server + storage + traffic), 4),
            }
        )
    return {
        "db_bytes": db,
        "db_fraction_50gb": round(db / (50 * GB), 7),
        "one_archive_bytes": archive,
        "external_source_bytes": artifact,
        "window_seconds": round(seconds, 5),
        "window_allocation_rub": round(server * seconds / (30 * 86400), 8),
        "cases": cases,
    }


def batches(data, n):
    runs = [r for r in data["runs"] if r["n"] == n]
    require(len(runs) == 3)
    metrics = {}
    for action in (
        "provision",
        "prepare",
        "bind",
        "plan",
        "stage",
        "review",
        "install",
        "repeat",
        "read",
        "edit",
        "backup",
    ):
        groups = [[e for e in r["events"] if e["action"] == action] for r in runs]
        require(
            all(
                len(g) == (1 if action in ("backup", "provision") else n)
                for g in groups
            )
        )
        metrics[action] = {
            k: round(median(sum(e[k] for e in g) for g in groups), 5)
            for k in ("ms", "client_cpu_ms", "wal")
        }
    for r in runs:
        require(
            len(r["events"]) == 2 + 9 * n
            and all(
                type(e[k]) in (int, float) and math.isfinite(e[k]) and e[k] >= 0
                for e in r["events"]
                for k in ("ms", "client_cpu_ms", "client_rss", "wal")
            )
        )
        require(
            r["final"]["tables"]["portal.release"]["rows"] == n * 2
            and r["final"]["tables"]["cur.element"]["rows"] == 94 * n
        )

    def mid(*keys):
        def get(r):
            for k in keys:
                r = r[k]
            return r

        return median(map(get, runs))

    seconds = median(sum(e["ms"] for e in r["events"]) for r in runs) / 1000
    return {
        "packages": n,
        "median_totals": metrics,
        "json_reply_bytes": mid("reply_bytes"),
        "history_delta_allocated_bytes": mid(
            "final", "tables", "portal.delta", "total"
        ),
        "max_client_rss_sample": max(
            e["client_rss"] for r in runs for e in r["events"]
        ),
        **price(
            mid("final", "database"),
            mid("archive_bytes"),
            mid("plan_bytes") + mid("card_bytes"),
            metrics["edit"]["wal"] / n,
            seconds,
            n,
        ),
    }


def compare_cost(one, ten):
    # This is an allocation of elapsed server time at the quoted rate. No
    # inference of staff, classifier, API, or negotiated site costs follows.
    result = {}
    rate = RATES["MSK Ultra 50 monthly with 12 months"] / (30 * 86400 * 1000)
    for action, single in one["median_totals"].items():
        many = ten["median_totals"][action]
        unit = {k: many[k] / 10 for k in single}
        if single["ms"] <= 0:
            ratio = None
            verdict = "unmeasured"
        else:
            ratio = unit["ms"] / single["ms"]
            verdict = "within" if ratio <= 1.2 else "above"
        result[action] = {
            "elapsed_per_package_ms": [single["ms"], unit["ms"]],
            "allocated_server_rub_per_package": [
                single["ms"] * rate,
                unit["ms"] * rate,
            ],
            "server_time_ratio": ratio,
            "server_time_120pct": verdict,
            "wal_per_package": [single["wal"], unit["wal"]],
            "client_cpu_ms_per_package": [
                single["client_cpu_ms"],
                unit["client_cpu_ms"],
            ],
        }
    return {
        "same_quality_scope": "synthetic plan, one publication and an editorial revision per package",
        "scope": "rental allocation only",
        "total_cost_status": "PARTIAL",
        "server_time": result,
    }


def main(path, files, *, require_full=False):
    payload = path.read_bytes()
    batch_digest = hashlib.sha256(payload).hexdigest()
    historical = batch_digest == PILOT_SHA256
    require(not historical or not (files or require_full))
    expected = (
        ("0.4.0rc1", "0026_compat") if historical else (RELEASE.sdk, RELEASE.head)
    )
    data = json.loads(payload)
    require(len(data["runs"]) == 6)
    for name in ("seed.py", "bench.py"):
        require(data["inputs"][name] == digest(HERE.parent / "scale" / name))
    require(data["inputs"]["measure.py"] == digest(HERE / "measure.py"))

    def valid(r):
        require((r["sdk"], r["migration"]) == expected)

    for run in data["runs"]:
        valid(run)
    scale = {}
    repeats = set()
    for file in files:
        raw_scale = file.read_bytes()
        r = json.loads(raw_scale)
        valid(r)
        p = r["parallel"]
        n = r["universities"]
        require(
            type(n) is int
            and n in GRID
            and n not in scale
            and r["status"] == "PASS"
            and r["postgres"] == "16.12"
            and r["profile"] == "synthetic"
            and r["seed_sha256"] == data["inputs"]["seed.py"]
            and p["errors"] == 0
            and p["history"] == "PASS"
        )
        for table, count in (
            ("portal.card", 152),
            ("cur.document", 551),
            ("cur.element", 14165),
        ):
            require(r["counts"][table] == count * n)
        for action in ("publish", "card", "search"):
            repeats.add(p["operations"][action]["n"])
        count = p["operations"]["publish"]["n"]
        require(len(repeats) == 1 and type(count) is int and count > 0)
        db = r["database_bytes"]["final"]
        mixed = r["wal_bytes"]["mixed_and_audit"]
        scale[n] = {
            "input_sha256": hashlib.sha256(raw_scale).hexdigest(),
            "operations_each": count,
            "import_wal": r["wal_bytes"]["import"],
            "mixed_wal": mixed,
            "archive_proxy": "database_bytes.final",
            "source_size_unavailable": True,
            **price(
                db,
                db,
                0,
                mixed / count,
                r["import_seconds"] + r["audit_seconds"] + p["wall_seconds"],
                152 * n,
            ),
        }
    complete = set(scale) == GRID and repeats == {100}
    if require_full:
        require(complete)
    series = [batches(data, n) for n in (1, 10)]
    # Retain exact JSON compatibility only for the immutable pilot.
    scope = (
        {}
        if historical
        else {
            "scale_status": "PASS" if complete else "PARTIAL",
            "scale_missing": sorted(GRID - set(scale)),
        }
    )
    print(
        json.dumps(
            {
                "rates": RATES,
                "batches_sha256": batch_digest,
                **scope,
                "batches": series,
                "comparison": compare_cost(*series),
                "scale": scale,
            },
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-full", action="store_true", help="Require the RC grid at 100 repeats"
    )
    parser.add_argument("batches", type=Path)
    parser.add_argument("scale", type=Path, nargs="*")
    args = parser.parse_args()
    main(args.batches, args.scale, require_full=args.require_full)
