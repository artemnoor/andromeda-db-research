"""Exercise the acceptance parser and delivery boundary without a database."""

from collect import passed
from verify_pack import AREA, REPORTS, SUBTREE, check_delivery


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    expected = ["tests/test_cli.py::test_mapping[changes0-already exists]"]
    line = expected[0] + " PASSED [100%]"
    summary = "====== 1 passed in 1.01s ======"
    assert passed(f"{line}\n{summary}", expected, suite=True)["tests"] == expected
    for bad in (
        line.replace("exists]", "exists"),
        line.replace("already exists", "already\nexists"),
        line.replace(" PASSED", " SKIPPED"),
        line.replace(" PASSED", " XFAIL"),
        line.replace(" PASSED", " FAILED"),
        line.replace("already", "never"),
        line + "\n" + line,
    ):
        try:
            passed(f"{bad}\n{summary}", expected, suite=True)
        except AssertionError:
            continue
        raise AssertionError(f"Bad test record accepted {bad!r}")
    print("Validated multi-word parameter and rejected 7 invalid records")
    check_delivery(REPORTS, REPORTS, set())
    extra = {
        f"{AREA}/{path}"
        for path in (
            "comparisons/campus/layout.json",
            "comparisons/trails.py",
            "comparisons/draft_variants.py",
            "comparisons/campus/services.tsv",
            "comparisons/campus/test_feed.py",
            "new-type.md",
            "baseline.py",
            "assemble.py",
            "0017/acceptance.csv",
            "0017/results/schema.json",
            "sdk-18/domain-review.md",
            "accept.py",
            "verify_pack.py",
            "results/run.json",
            "comparisons/quality.json",
            "acceptance.csv",
        )
    }
    extra.update((f"{SUBTREE}/comparisons/more.json", f"{SUBTREE}/results/fake.json"))
    for changed in extra:
        try:
            check_delivery({changed} | REPORTS, REPORTS, set())
        except ValueError:
            continue
        raise AssertionError(f"Accepted a change to {changed}")
    for missing in REPORTS:
        try:
            check_delivery(REPORTS, REPORTS - {missing}, set())
        except ValueError:
            continue
        raise AssertionError(f"Accepted a missing report {missing}")
    print(
        f"Validated {len(REPORTS)} files, rejected {len(extra)} additions and {len(REPORTS)} omissions"
    )


if __name__ == "__main__":
    main()
