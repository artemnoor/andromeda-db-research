"""Join the two aggregate JSONL streams, checking content and timing medians."""
import json
from pathlib import Path
import statistics
import sys

cohorts = [(1,0),(2,0),(5,0),(10,0),(20,0),(30,0),(30,12)]


def read(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8-sig").splitlines()]
    assert [(r["orgs"],r["depth"]) for r in rows] == cohorts
    for i, row in enumerate(rows):
        assert row["issues"] == i + 1 and row["sources"] == 2 * row["orgs"]
        for label in ("first","fleet","active","auth"):
            sample = row[label]
            assert len(sample["samples_ms"]) == 3
            assert statistics.median(sample["samples_ms"]) == sample["median_ms"]
    assert rows[-1]["versions"] - rows[-2]["versions"] == 360
    assert rows[-1]["entries"] == rows[-2]["entries"]
    return rows


if __name__ == '__main__':
    before, after = map(read,sys.argv[1:3])
    for b,a in zip(before,after,strict=True):
        for key in ["orgs","depth","entries","first_entries","versions","programs","sources","receipts","issues"]:
            assert a[key] == b[key], (key,b[key],a[key])
    print(json.dumps(dict(before=before,after=after),indent=2))
