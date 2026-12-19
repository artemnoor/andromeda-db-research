"""Validate original 0011 runs with the original gates, exporting aggregates only."""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parents[1] / "hardening-03"
sys.path.insert(0, str(OLD))
import collect as gates


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    gates.OUT = HERE / "baseline"
    gates.OUT.mkdir(exist_ok=True)
    gates.inventory()
    gates.labs()
    gates.scale()
    actual = dict(
        re.findall(
            r"::(test_\w+) (PASSED|FAILED|SKIPPED|ERROR)\s+\[",
            gates.read("verified-positive.log"),
        )
    )
    expected = json.loads(
        (gates.OLD / "compatibility.json").read_text(encoding="utf-8")
    )
    assert actual == expected["positive"]
    gates.save("positive", actual)
    runs = gates.suites("verified", 96)
    gates.save("suites", runs)
    print({k: (len(v["tests"]), v["seconds"]) for k, v in runs.items()})


if __name__ == "__main__":
    main()
