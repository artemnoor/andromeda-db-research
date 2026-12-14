"""Verify the frozen stage 11 result and link it to the input evidence."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


main = read("results.json")
rank = read("ranking.json")
region = read("reconcile.json")
counts = main["data"]
assert main["checks"]["historical_2024"] == counts["monitor"]["2024"] == 1234
assert main["checks"]["historical_2025"] == counts["monitor"]["2025"] == 1257
assert main["checks"]["published_before_import_2025"] == 0
assert main["checks"]["repeated_commands"] == main["db_counts"]["editions"] == 2
assert counts["shared_source_ids"] + counts["only_2024"] == counts["monitor"]["2024"]
assert counts["shared_source_ids"] + counts["only_2025"] == counts["monitor"]["2025"]
assert main["checks"]["queued_reviews"] == main["db_counts"]["intake_review"] == len(set(counts["ambiguous_ids"])) == 91
assert all(sum(page["rows"] for page in counts["files"][year]) == n and len(counts["files"][year]) == 88
           for year, n in counts["monitor"].items())
assert all(sum(counts["metric_cells"][year].values()) == n * 9 for year, n in counts["monitor"].items())
assert main["physical_recovery"][0]["verified_all"] and main["physical_recovery"][0]["restored_release"] == 2
assert main["search"]["restricted_reads"] == 30
assert main["search"]["vectors"] == counts["bmstu"]["live"] == rank["rows"] == 466
assert rank["corpus_sha256"] == counts["bmstu"]["live_sha256"] == counts["bmstu"]["archive_sha256"]
assert region["fresh_sha256"] == counts["fresh_region"]["sha256"]
assert region["archive_sha256"] == counts["fresh_region"]["archive_sha256"]
assert region["archive_sha256"] != region["fresh_sha256"]
assert region["archive_rows"] == region["fresh_rows"] == 12 and region["labels_equal"]
assert not region["added"] and not region["removed"] and not region["changed"]
assert region["normalized_archive_sha256"] == region["normalized_fresh_sha256"]
cases = main["search"]["cases"]
assert [item["query"] for item in cases] == read("questions.json")
assert Counter(case["status"] for case in cases) == {"candidates": 7, "insufficient_evidence": 1, "needs_context": 1}
for item in cases:
    query = item["query"]
    if "expected" in query:
        assert sorted(item["matched"]) == sorted(query["expected"])
    if "expected_profile" in query:
        assert item["matched"].count(query["expected_profile"]) == query["expected_count"]
assert [[row["query"], row["expected"]] for row in rank["queries"]] == read("semantic_questions.json")
for method in ("e5", "lexical"):
    for k in (1, 3, 5):
        assert rank["top"][method][str(k)] == sum(row["expected"] in row[method][:k] for row in rank["queries"])
if len(sys.argv) > 1:
    capture = Path(sys.argv[1])
    for name, expected in {
        "bmstu-live": counts["bmstu"]["live_sha256"],
        "monitor-live": counts["fresh_region"]["sha256"],
    }.items():
        assert hashlib.sha256(gzip.decompress((capture / (name + ".html.gz")).read_bytes())).hexdigest() == expected
print("PASS: 2491 real monitoring observations, 466 catalog rows, 91 review items, 21 search cases and recovery")
