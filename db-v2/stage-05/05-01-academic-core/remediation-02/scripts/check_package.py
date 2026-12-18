"""Static consistency checks on published evidence. Does not connect to a database."""
from collections import Counter
import csv
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT.parent / "re-audit"
RAW = ROOT / "raw-results"


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        table = list(csv.DictReader(stream, strict=True))
    assert table and all(None not in row and None not in row.values() for row in table), path
    return table


def read(path):
    return path.read_text(encoding="utf-8-sig")


def main():
    old = rows(AUDIT / "acceptance-matrix.csv")
    ac = rows(ROOT / "acceptance-matrix.csv")
    findings = rows(ROOT / "findings-resolution.csv")
    trace = rows(ROOT / "requirements-traceability.csv")
    original = rows(AUDIT / "findings-verification.csv") + rows(AUDIT / "new-findings.csv")
    assert len(ac) == len(old) == 21 and len(findings) == len(original) == 34
    assert {r["id"] for r in findings} == {r["id"] for r in original}
    assert {i for r in trace for i in r["criteria"].split(";")} == {r["id"] for r in ac}
    for ref, row in zip(old, ac):
        assert all(ref[k] == row[k] for k in ("id", "criterion", "category")), row
        assert ref["status"] == row["baseline"]
    assert Counter(r["status"] for r in ac) == {"PASS": 14, "PARTIAL": 7}
    assert Counter(r["result"] for r in findings) == {
        "FIXED_LOCAL": 12, "RECONFIRMED": 15, "REFUTED": 2, "ACCEPTED_LIMITATION": 3, "BLOCKED": 2}
    for row in ac + findings + trace:
        for record in row["evidence"].split(" | "):
            name, _, tests = record.partition("#")
            file = ROOT / name
            assert file.is_file(), file
            for test in tests.split("; ") if tests else ():
                assert "::" + test in read(file), (file, test)
    for path in ROOT.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", read(path)):
            if not link.startswith("https://"):
                assert (path.parent / link.split("#")[0]).exists(), (path, link)
        for block in re.findall(r"```json\s+([^`]+)```", read(path)):
            json.loads(block)
    data = {x.stem: json.loads(read(x)) for x in RAW.glob("*.json")}
    inv, scope, prov = (data[k] for k in ("inventory", "scope", "provenance"))
    assert inv["postgres"] == "16.12" and len(inv["immutable_0001_0006"]) == 12
    assert inv["deploy"]["alembic_version"] == "0008_quarantine"
    assert inv["deploy"]["schema_fingerprint_equal_clean_vs_template"]
    assert all(v["rejected"] for v in inv["deploy"]["guard_rejects"].values())
    assert len(inv["api"]) == len(scope) == 85
    for func, _, roles in inv["api"]:
        assert set(roles) == set(scope[func]), func
    assert Counter(s for item in scope.values() for s in item.values()) == {
        "42501": 115, "deny_decision": 10, "epoch_metadata": 5, "P0002": 1}
    assert prov["complete_chain_count"] == prov["all_receipts_assert_receipt_checked"] == 1459
    assert prov["roundtrip"] == {"checked": 1096, "errors": [], "ok": True}
    assert len(prov["sample_traces"]) == 9
    assert all("raw_value_excerpt" not in t and "canonical_value" not in t for t in prov["sample_traces"])
    for suffix in ("before", "after"):
        probe, bench = data["probe-" + suffix], data["benchmark-" + suffix]
        assert probe["postgres"] == bench["server_version"] == "16.12"
        assert probe["digest"] == prov["manifest_digest"] and probe["quarantine_cross_org"] == 0
        assert sum(probe["structural_rows"].values()) == 897
        assert set(probe["structural_rows"]) == set(prov["no_predicate_component_kinds"])
        assert set(bench["validations"]) == {"1479", "3479", "10479"}
        assert all(v["status"] == "passed" for v in bench["validations"].values())
    for name, count, failures in [("product", 67, 0), ("positive", 21, 0), ("baseline", 63, 18)]:
        log = read(RAW / (name + ".txt"))
        assert log.startswith(inv["base" if name == "baseline" else "product"])
        passed = re.findall(r"^(\S+::test_\S+) PASSED$", log, re.M)
        assert len(passed) == len(set(passed)) == count, name
        assert log.count(" FAILED\n") == failures
    with tempfile.TemporaryDirectory() as work:
        for src in (AUDIT / "reproduction-tests").glob("*.py"):
            (Path(work) / src.name).write_text(read(src), encoding="utf-8", newline="\n")
        subprocess.run(["git", "apply", "--check", "--whitespace=error", "-"], cwd=work,
                       input=read(ROOT / "regression-tests/acceptance.patch").encode(), check=True)
    print("OK: 34 findings, 21 unchanged criteria, 85 functions, 131 role calls, 67 + 21 checks")


if __name__ == "__main__":
    main()
