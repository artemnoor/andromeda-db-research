"""Run in the Product checkout, with its API packages installed. No network or SQL."""

import csv
import gzip
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
import time
import types
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from uuid import UUID

import anyio
from fastapi import FastAPI

BASE = "64f4163531a4b83b285228332b54d7ed6b0915c6"
ROOT = Path("backend/services/api/src")
ROUTER = ROOT / "andromeda_api/routers/v2.py"
sys.path.insert(0, str(ROOT.resolve()))
KEY = str(UUID(int=1))
ITEM = {
    "id": "u001-p001",
    "program": "p001",
    "organization": "u001",
    "university": "Университет 1",
    "code": "09.03.01",
    "name": "Аналитика",
    "campus": None,
    "level": "bachelor",
    "direction": "Информатика",
    "cohort": 2025,
    "source": {
        "id": "id",
        "url": "url",
        "locator": "here",
        "sha256": "0" * 64,
        "observed_at": "2026-03-01",
    },
    "admission": [],
    "coverage": "catalog",
    "release_id": KEY,
    "editorial": None,
    "review_decision_id": KEY,
    "program_version_id": KEY,
    "direction_version_id": KEY,
    "implementation_version_id": None,
    "curriculum_release": None,
}
FACETS = {
    "organizations": [
        {"organization": f"u{n:03}", "university": f"Университет {n}"}
        for n in range(1, 101)
    ],
    "years": [2025],
}


class Fixture:
    def program(self, key):
        return dict(ITEM, plan=None, id=key)

    def catalog(self, q, **kwargs):
        rows = [dict(ITEM, id=f"u001-p{n:03}") for n in range(1, 2 if q else 6)]
        return {
            "items": rows,
            "manifest_sha256": "0" * 64,
            "facets": FACETS,
            "release_id": KEY,
            "next_after": None if q else rows[-1]["id"],
        }


def application(label, source):
    module = types.ModuleType(label)
    sys.modules[label] = module
    exec(compile(source, str(ROUTER), "exec"), module.__dict__)  # noqa: S102 - trusted Product routers
    module.portal = lambda request: Fixture()
    app = FastAPI()
    app.state.db2_closers = anyio.CapacityLimiter(28)
    # Product overrides unrelated DB 1 dependencies. Keep this branch enabled.
    app.dependency_overrides[Fixture] = Fixture
    app.include_router(module.router)
    return app


async def call(app, op):
    messages = []

    async def send(message):
        messages.append(message)

    async def receive():
        return {"type": "http.request", "body": b""}

    path = "/api/v2/programs"
    query = b"organization=u001&limit=5"
    if op == "card":
        path += "/u001-p001"
        query = b""
    if op == "search":
        query += b"&q=%D0%90&year=2025"
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "query_string": query,
        "headers": [],
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    return messages, scope["state"]["release"], scope["state"]["source"]


def routers():
    sources = {
        "before": subprocess.check_output(
            ["git", "show", f"{BASE}:{ROUTER.as_posix()}"]
        ).decode(),
        "after": ROUTER.read_text(encoding="utf-8"),
    }
    return sources


async def bench(sources):
    apps = {key: application(key, src) for key, src in sources.items()}
    assert apps["before"].openapi() == apps["after"].openapi()
    result = {
        "openapi_equal": True,
        "baseline": BASE,
        "router_sha256_lf": {
            k: hashlib.sha256(v.encode()).hexdigest() for k, v in sources.items()
        },
        "python": platform.python_version(),
        "dependencies": {
            k: version(k) for k in ("fastapi", "pydantic", "anyio", "starlette")
        },
        "batch_size": 60,
        "operations": {},
    }
    for op in ("card", "search", "catalog"):
        first = await call(apps["before"], op)
        assert first == await call(apps["after"], op) and first[0][0]["status"] == 200
        metrics = result["operations"][op] = {
            "asgi_equal": True,
            "response_bytes": len(first[0][1]["body"]),
            "runs": {},
        }
        for concurrency in (1, 4):

            async def repeated(app, concurrency=concurrency, op=op):
                for _ in range(60 // concurrency):
                    await call(app, op)

            samples = {key: [] for key in apps}
            for key in ("before", "after", "after", "before") * 3:
                start = time.perf_counter_ns()
                async with anyio.create_task_group() as group:
                    for _ in range(concurrency):
                        group.start_soon(repeated, apps[key])
                samples[key].append(round((time.perf_counter_ns() - start) / 60000, 2))
            metrics["runs"][str(concurrency)] = {
                "batch_us_per_response": samples,
                "median_us": {
                    k: round(statistics.median(v), 2) for k, v in samples.items()
                },
            }
    return result


def pilot(folder):
    def p95(values):
        return sorted(values)[math.ceil(len(values) * 0.95) - 1] / 1000

    def instant(row):
        return datetime.fromisoformat(row["utc"])

    with gzip.open(folder / "requests.csv.gz", "rt") as stream:
        rows = list(csv.DictReader(stream))
    with gzip.open(folder / "resources.json.gz", "rt") as stream:
        samples = json.load(stream)
    middle = json.loads((folder / "summary.json").read_text())["cells"][0]["middle"]
    data = {
        "sha256": {
            name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
            for name in ("summary.json", "requests.csv.gz", "resources.json.gz")
        }
    }
    for phase in ("window", "step"):
        phase_rows = sorted(
            [row for row in rows if row["phase"] == phase],
            key=lambda row: int(row["i"]),
        )
        data[phase] = {}
        for op in ("card", "search", "catalog", "compare"):
            pairs = [
                (int(row["total_us"]), int(row["queue_us"]))
                for row in phase_rows
                if row["op"] == op
            ]
            data[phase][op] = {
                "n": len(pairs),
                "p95_ms": p95([t for t, q in pairs]),
                "after_start_p95_ms": p95([t - q for t, q in pairs]),
            }

    def stats(subset):
        queues = [int(row["queue_us"]) for row in subset]
        return {
            "n": len(queues),
            "queue_above_2ms": sum(x > 2000 for x in queues),
            "queue_p95_ms": p95(queues),
        }

    centers = [
        round(((instant(s) - instant(middle)).total_seconds() - 0.15) * 500)
        for s in samples
        if instant(s) > instant(middle)
    ]
    assert len(phase_rows) == 45000 and all(
        int(row["i"]) == i for i, row in enumerate(phase_rows)
    )
    data["step_alignment"] = {"phase": stats(phase_rows), "samples": len(centers)}
    centers = [c for c in centers if 50 <= c <= len(phase_rows) - 40]
    data["step_alignment"]["complete_samples"] = len(centers)
    for ms in (-100, -40, 40):
        ids = {c + i for c in centers for i in range(ms // 2, ms // 2 + 20)}
        data["step_alignment"][str(ms)] = stats(
            [row for i, row in enumerate(phase_rows) if i in ids]
        )
    return data


if __name__ == "__main__":
    report = {"admission": False, "synthetic_asgi": anyio.run(bench, routers())}
    if len(sys.argv) > 1:
        report["private_pilot114"] = pilot(Path(sys.argv[1]))
    print(json.dumps(report, indent=2))
