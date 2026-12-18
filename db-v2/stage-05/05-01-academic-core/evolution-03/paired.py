"""Compare clean runs with the same probe and full release scripts."""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
logs = Path(sys.argv[1])
dest = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "results"
expected = {
    "old": (
        "ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5",
        "0008_quarantine",
        "Europe/Moscow",
    ),
    "new": ("97e10028e15da15c2a334c8724a9aaf22782a3ec", "0010_snapshot", "UTC"),
}
candidate = (logs / "new.sha").read_text(encoding="utf-8-sig").strip()
if candidate == "b66b6b69f4e9d73db89c6b7ddc5efdd67da537f0":
    expected["new"] = (candidate, "0010_snapshot", "UTC")
digests = json.loads((HERE / "compatibility.json").read_text(encoding="utf-8-sig"))[
    "digests"
]
runs = {}
for label, (sha, revision, zone) in expected.items():
    assert (logs / (label + ".sha")).read_text(encoding="utf-8-sig").strip() == sha
    d = json.loads((logs / (label + "-probe.json")).read_text(encoding="utf-8-sig"))
    assert d["schema"] == revision and d["postgres"] == "16.12"
    assert d["digest"] == digests[zone]["digest"]
    assert d["quarantine_cross_org"] == 0 and sum(d["structural_rows"].values()) == 897
    bench = json.loads((logs / (label + "-bench.json")).read_text(encoding="utf-8-sig"))
    assert bench["server_version"] == "16.12"
    assert all(
        bench["validations"][str(n)]
        == {"coverage_kind": "full", "entry_count": n, "status": "passed"}
        for n in (1479, 3479, 10479)
    )
    runs[label] = {
        "product": sha,
        "benchmark": bench,
        "probe": {
            k: d[k]
            for k in [
                "schema",
                "postgres",
                "digest",
                "median_ms",
                "structural_rows",
                "database_bytes",
                "wal_bytes_import_publish",
                "import_seconds",
            ]
        },
        "hits": {k: p[0]["Plan"]["Shared Hit Blocks"] for k, p in d["plans"].items()},
    }
assert (
    runs["old"]["probe"]["structural_rows"] == runs["new"]["probe"]["structural_rows"]
)
if candidate.startswith("b66b6b6"):
    for label in runs:
        rows = [
            json.loads(line)
            for line in (logs / (label + "-bounded.jsonl"))
            .read_text(encoding="utf-8-sig")
            .splitlines()
        ]
        assert [x["entries"] for x in rows] == [50, 250, 750, 1479] and all(
            x["same_digest"] for x in rows
        )
        runs[label]["bounded"] = rows
dest.mkdir(exist_ok=True)
(dest / "paired.json").write_text(
    json.dumps(runs, indent=2) + "\n", encoding="utf-8", newline="\n"
)
