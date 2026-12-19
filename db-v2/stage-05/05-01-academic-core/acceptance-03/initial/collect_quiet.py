"""Reduce a bench + large run from the 0011 release to comparable public statistics."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def reduce(source):
    def result(job):
        assert not (source / f"verified-{job}.err").read_text(encoding="utf8").strip()
        return read(source / f"verified-{job}.out")

    measured = result("bench")
    expected = read(HERE / "baseline/benchmark.json")
    for key in ("schema", "postgres", "digest", "structural_rows"):
        assert expected[key] == measured[key]
    basis = measured["basis"]
    del basis["bindings"]
    assert basis == read(HERE / "baseline/import.json")["evidence"]
    stats = {k: measured[k] for k in expected if k != "shared_hits"}
    stats["shared_hits"] = {
        k: v[0]["Plan"]["Shared Hit Blocks"] for k, v in measured["plans"].items()
    }
    large = result("large")
    expected = read(HERE / "baseline/large.json")
    for key in ("base_entries", "server_version", "target_entries", "validations"):
        assert expected[key] == large[key]
    assert set(large["timings_s"]) == set(expected["timings_s"])
    return {"benchmark": stats, "large": large}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    data = reduce(Path(sys.argv[1]))
    print(json.dumps(data, indent=2, allow_nan=False))
