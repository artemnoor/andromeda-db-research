"""Verify the saved integration results without PostgreSQL or model weights."""
import json
from pathlib import Path
import sys

file = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("results.json")
result = json.loads(file.read_text(encoding="utf-8"))
names = ("control", "incremental", "intake")
assert len({result[name]["common"]["manifest"] for name in names}) == 1
assert len({result[name]["common"]["fixture_sha"] for name in names}) == 1
assert len({result[name]["common"]["public_total"] for name in names}) == 1
for name in names:
    assert result[name]["common"]["history"] == [450000, 460000, 460000, 450000]
    assert result[name]["common"]["after_revocation"] == {"facts": 100, "graph": 100, "aggregate": 100}
    assert result[name]["restore"]["replayed_after_backup"] and result[name]["restore"]["documents_verified"]
releases = result["incremental"]["additional"]["releases"]
assert len(releases) == 30
assert all(row["changed"] == 1 and row["universities"] == result["universities"] for row in releases)
assert sum(row["pause"] for row in releases) == 3
assert result["incremental"]["additional"]["concurrent_accepted"] == 1
receipts = result["intake"]["additional"]["receipts"]
assert [r["published"][0]["value"] for r in receipts] == [60, 62]
assert len(receipts[0]["disputes"]["extra"]) == 2 and len(receipts[1]["quarantine"]) == 1
assert result["intake"]["additional"]["targeted"]["candidates"][0]["value"] == 62
assert len(result["intake"]["additional"]["search"]["candidates"]) == 3
print("PASS: common parity, 30 incremental releases, 2 imports, PostgreSQL recovery for all variants")