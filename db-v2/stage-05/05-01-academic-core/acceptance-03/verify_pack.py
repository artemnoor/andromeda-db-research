"""Audit this delivery offline. Run from a complete research clone.

python -B verify_pack.py CLEAN_PRODUCT [--reduced DIRECTORY_REBUILT_BY_COLLECT]
The optional comparison reads another reduction of the *same* private run.
New benchmark runs have their own timings and working identifiers.
"""

import argparse
import ast
import csv
import hashlib
import json
import random
import re
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median
from urllib.parse import unquote, urlsplit

import matrix
from collect import EXTERNAL, check_domain_receipts, check_receipt_counts
from inventory import (
    BASE,
    PUBLISHED_12,
    PUBLISHED_13,
    PUBLISHED_14,
    PUBLISHED_15,
    PUBLISHED_16,
    PUBLISHED_17,
    REVISION,
)
from replay_0012 import BEFORE_RETRY, CAPTURE, DRAFT_18, PILOT_17, SERIES
from run import GROUPS, HERE, ORDERS, RESEARCH, SEED, git

BASE_RESEARCH = "3faa5d660f5d834c167ab37b48c7681482b4b2c4"
STAGE_START = "ebcd50f4ff25bb145d6c88aa6d04bd8ce4b4cfc5"
PRIOR_AUDIT = "ed6f126e6eae840248b036248fdeb2c7ae3a00e3"
AREA = HERE.relative_to(RESEARCH).as_posix()
ACCEPTED_15 = "465b6dbb8387513c39eb79be764cda84c66e6dc4"
RUNNER_16 = "d3692b6b284da6a4d3665d4ab11b33db662c94bd"
ARCHIVE_16 = "fa51d6bb54c4bd2a4b3221b3f5d606bf9c8bef75"
RUNNER_17 = "e146d12936f33102332e85b5b5c8ac6d1aafe185"
ARCHIVE_17 = "275c5719e9f54b950d4df86edd1efda434e7b95d"
REPORT = HERE / "sdk-18"
SUBTREE = REPORT.relative_to(RESEARCH).as_posix()
RESULTS = REPORT / "results"
SUPPORT = REPORT / "comparisons"

RESULT_NAMES = frozenset(
    [
        "ac09",
        "benchmark",
        "campus",
        "checks",
        "collection",
        "domains",
        "fleet",
        "growth",
        "import",
        "large",
        "pitr",
        "positive",
        "registry",
        "restore",
        "run",
        "schema",
        "scope",
        "slices",
        "suites",
    ]
)
PAIRS = {
    "cases.json": PUBLISHED_12,
    "cases-0014.json": PUBLISHED_14,
    "cases-files.json": CAPTURE,
    "cases-migration.json": BEFORE_RETRY,
    "cases-0016.json": PUBLISHED_16,
    "cases-pilot.json": PILOT_17,
    "cases-shared.json": PUBLISHED_17,
    "cases-draft.json": DRAFT_18,
}
COMPARISONS = frozenset(
    [
        *(Path(f).stem for f in PAIRS),
        "feed",
        "onboarding",
        "quality",
        "trails",
        "registry-0012/registry",
        "registry-0012/checks",
        "registry-0012/run",
        "registry-alone",
        "bounded-0011",
        "paired-0011",
        "bounded-0017",
        "paired-0017",
        "lookups-0013",
        "lookups-0017",
        "universities",
        "dependencies",
        "balanced",
    ]
)
REPORTS = (
    {f"{SUBTREE}/results/{name}.json" for name in RESULT_NAMES}
    | {f"{SUBTREE}/comparisons/{name}.json" for name in COMPARISONS}
    | {f"{SUBTREE}/{name}.csv" for name in ("acceptance", "findings")}
)


def check_delivery(delta, additions, outside):
    # Only new output files may be added. In particular layout.json, example
    # CSVs and the executed steps in new-type.md are inputs to this acceptance.
    notes = {f"{AREA}/README.md", f"{AREA}/TASK_STATE.md"}
    notes |= {
        f"{SUBTREE}/{name}.md" for name in ("README", "performance", "verification")
    }
    unexpected = delta - REPORTS - notes - outside
    if unexpected:
        raise ValueError(
            f"Runner input or unrelated file changed: {sorted(unexpected)}"
        )
    if REPORTS - additions:
        raise ValueError(f"Missing new reports: {sorted(REPORTS - additions)}")


def definitions(file):
    return [
        fn.name
        for fn in ast.parse(file.read_text(encoding="utf-8-sig")).body
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and fn.name.startswith("test_")
    ]


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON member {key}")
        result[key] = value
    return result


def invalid(n):
    raise ValueError(n)


def read(path):
    return json.loads(
        path.read_text(encoding="utf-8-sig"),
        object_pairs_hook=unique,
        parse_constant=invalid,
    )


def result(name):
    return read(RESULTS / (name + ".json"))


def changed(root, before, after):
    return set(
        git(root, "diff", "--no-renames", "--name-only", before, after).splitlines()
    )


def trees(product, run):
    for root in (product, RESEARCH):
        if git(root, "status", "--porcelain"):
            raise ValueError(f"Expected clean checkout: {root.name}")
        git(root, "fsck", "--connectivity-only")
    assert run["working"] is False
    assert git(product, "rev-parse", "HEAD") == run["product"]
    for root, first, last in (
        (product, STAGE_START, BASE),
        (RESEARCH, PRIOR_AUDIT, BASE_RESEARCH),
        (product, BASE, PUBLISHED_15),
        (product, PUBLISHED_15, PUBLISHED_16),
        (product, PUBLISHED_16, PILOT_17),
        (product, PILOT_17, PUBLISHED_17),
        (product, PUBLISHED_17, DRAFT_18),
        (product, DRAFT_18, "HEAD"),
        (RESEARCH, ACCEPTED_15, RUNNER_16),
        (RESEARCH, RUNNER_16, ARCHIVE_16),
        (RESEARCH, ARCHIVE_16, RUNNER_17),
        (RESEARCH, RUNNER_17, ARCHIVE_17),
        (RESEARCH, ARCHIVE_17, run["research"]),
        (RESEARCH, BASE_RESEARCH, run["research"]),
        (RESEARCH, run["research"], "HEAD"),
    ):
        git(root, "merge-base", "--is-ancestor", first, last)
    # Recheck the user's original boundary, including the intervening 0011 work.
    original = changed(product, STAGE_START, "HEAD")
    assert all(f.startswith("backend/db_v2/") for f in original)
    assert not any(
        re.search(r"/(?:sql|migrations/versions)/000[1-8]_", f) for f in original
    )
    prior = HERE.parent.relative_to(RESEARCH).as_posix() + "/independent-audit-02"
    assert not git(RESEARCH, "diff", "--name-only", PRIOR_AUDIT, "HEAD", "--", prior)
    for path in changed(RESEARCH, ACCEPTED_15, "HEAD"):
        if path.startswith(AREA + "/") and not path.startswith(
            (SUBTREE + "/", AREA + "/0016/", AREA + "/0017/")
        ):
            assert not path.endswith((".json", ".csv")), path
    pilot = AREA + "/0016"
    assert not git(RESEARCH, "diff", "--name-only", ARCHIVE_16, "HEAD", "--", pilot)
    assert not git(
        RESEARCH, "diff", "--name-only", ARCHIVE_17, "HEAD", "--", AREA + "/0017"
    )
    # SDK-only revision. No change to PostgreSQL, the model or the earlier tests.
    sdk = changed(product, PUBLISHED_17, "HEAD")
    assert sdk and all(
        path.startswith(
            (
                "backend/db_v2/andromeda_db2/extensions/",
                "backend/db_v2/examples/herbarium/",
            )
        )
        or path
        in {
            "backend/db_v2/andromeda_db2/__init__.py",
            "backend/db_v2/QUICKSTART.ru.md",
            "backend/db_v2/README.md",
            "backend/db_v2/EXTENSIONS.md",
            "backend/db_v2/tests/test_0513_source_links.py",
            "backend/db_v2/tests/test_0513_draft_bundle.py",
        }
        for path in sdk
    )
    prod_files = changed(product, BASE, "HEAD")
    research_files = changed(RESEARCH, BASE_RESEARCH, "HEAD")
    assert prod_files and all(p.startswith("backend/db_v2/") for p in prod_files)
    outside = {
        str(HERE.parent.relative_to(RESEARCH).as_posix()) + "/PROGRESS.md",
        "db-v2/PROJECT_STATE.md",
        "db-v2/DECISIONS.md",
        "db-v2/OPEN_QUESTIONS.md",
    }
    assert research_files and all(
        p.startswith(AREA + "/") or p in outside for p in research_files
    )
    # The runner commit can predate the final documentation and results, but no
    # tracked test input, fixture or executable it used may change afterwards.
    after = changed(RESEARCH, run["research"], "HEAD")
    additions = git(
        RESEARCH,
        "diff",
        "--diff-filter=A",
        "--no-renames",
        "--name-only",
        run["research"],
        "HEAD",
    ).splitlines()
    check_delivery(after, set(additions), outside)
    schema = result("schema")
    assert (schema["product"], schema["postgres"]) == (run["product"], "16.12")
    assert schema["deploy"]["alembic_version"] == REVISION
    for name, count, commit in (
        ("0001_0011", 36, BASE),
        ("0012", 14, PUBLISHED_12),
        ("0013", 5, PUBLISHED_13),
        ("0014", 2, PUBLISHED_14),
        ("0015", 4, PUBLISHED_15),
        ("0016", 2, PUBLISHED_16),
        ("0017", 5, PUBLISHED_17),
    ):
        historical = schema["immutable_" + name]
        assert len(historical) == count
        for path, oid in historical.items():
            assert git(product, "rev-parse", f"{commit}:{path}") == oid
            assert git(product, "rev-parse", f"HEAD:{path}") == oid
    first_15 = "2ed6eb1be346424871181ab88265374df024645c"
    prefix = "backend/db_v2/andromeda_db2/"
    migration = [
        prefix + "migrations/versions/0015_receipts.py",
        *(
            prefix + "sql/0015_" + name + ".sql"
            for name in ("identifiers", "lineage", "primary")
        ),
    ]
    assert not git(product, "diff", "--name-only", first_15, "HEAD", "--", *migration)
    release_16 = PUBLISHED_16
    git(product, "merge-base", "--is-ancestor", release_16, "HEAD")
    assert not git(
        product,
        "diff",
        "--name-only",
        release_16,
        "HEAD",
        "--",
        prefix + "migrations/versions/0016_dependencies.py",
        prefix + "sql/0016_dependencies.sql",
    )
    return len(prod_files), len(research_files)


def suites(run, product):
    all_jobs = ["collection", *(n for group in GROUPS.values() for n in group)]
    assert run["seed"] == SEED and run["jobs"] == all_jobs and len(set(all_jobs)) == 27
    catalog = result("collection")
    cases = catalog["tests"]
    assert len(set(cases)) == len(cases) == catalog["count"]
    root = product / "backend/db_v2"
    declared = [
        file.relative_to(root).as_posix() + "::" + name
        for file in (root / "tests").rglob("test_*.py")
        for name in definitions(file)
    ]
    assert len(set(declared)) == len(declared)
    assert {node.partition("[")[0] for node in cases} == set(declared)
    original = read(HERE / "initial" / "baseline" / "suites.json")
    previous = read(HERE / "initial" / "clean-ca2276f.json")
    assert previous["product"] == PUBLISHED_14 and len(set(previous["tests"])) == 222
    before_files = read(HERE / "initial" / "clean-2ed6eb1.json")
    assert before_files["product"] == "2ed6eb1be346424871181ab88265374df024645c"
    assert len(set(before_files["tests"])) == 240
    stopped = read(HERE / "initial" / "deadlock-cda2e91.json")
    assert stopped["trees"]["product"] == BEFORE_RETRY
    assert not stopped["accepted"] and not stopped["trees"]["working"]
    assert len(set(stopped["tests"])) == 249
    accepted = read(HERE / "results" / "collection.json")
    assert len(set(accepted["tests"])) == accepted["count"] == 256
    pilot = HERE / "0016" / "results"
    catalog16 = read(pilot / "collection.json")
    assert len(set(catalog16["tests"])) == catalog16["count"] == 276
    assert read(pilot / "run.json")["product"] == PUBLISHED_16
    assert read(pilot / "run.json")["research"] == RUNNER_16
    archived = HERE / "0017" / "results"
    catalog17 = read(archived / "collection.json")
    assert len(set(catalog17["tests"])) == catalog17["count"] == 328
    assert read(archived / "run.json")["product"] == PUBLISHED_17
    assert read(archived / "run.json")["research"] == RUNNER_17
    for name in ORDERS:
        report = stopped["suites"][name]
        failure = (
            ["tests/test_0512_legacy.py::test_nf04_nf05_0005_bmstu_legacy_history"]
            if name == "repeat"
            else []
        )
        assert report["failed"] == failure
        assert report["returncode"] == len(failure)
        assert report["passed"] == 249 - len(failure)
    assert (
        set(original["normal"]["tests"])
        <= set(previous["tests"])
        <= set(before_files["tests"])
        < set(stopped["tests"])
        < set(accepted["tests"])
        < set(catalog16["tests"])
        < set(catalog17["tests"])
        < set(cases)
    )
    rejected = read(HERE / "initial" / "file-observations.json")
    assert rejected["outcome"] == "FAILED"
    assert rejected["observed"] == [
        3,
        3,
        3,
        ["application/json"],
        ["line"],
        False,
        False,
    ]
    outcomes = result("suites")
    assert set(outcomes) == set(ORDERS)
    for name in ORDERS:
        expected = cases.copy()
        if name == "reverse":
            expected.reverse()
        elif name == "shuffle":
            random.Random(SEED).shuffle(expected)
        assert outcomes[name]["tests"] == expected
        assert outcomes[name]["seconds"] > 0
    checks = result("checks")
    assert set(checks) == set(GROUPS["checks"]) - {"pitr", "positive", "campus"}
    expected_checks = dict(EXTERNAL, review=definitions(HERE / "test_review.py"))
    assert {key: suite["tests"] for key, suite in checks.items()} == expected_checks
    independently_passed = result("positive")
    assert independently_passed == read(HERE / "initial" / "baseline" / "positive.json")
    assert set(independently_passed.values()) == {"PASSED"}
    return (
        len(cases),
        len(independently_passed),
        sum(len(s["tests"]) for s in checks.values()),
    )


def reductions(generated):
    original = read(HERE / "initial" / "baseline" / "import.json")
    latest = result("import")
    for name in (
        "counts",
        "roundtrip",
        "manifest_digest",
        "bundle_digest",
        "entries_by_kind",
        "receipts_by_kind",
    ):
        assert latest[name] == original[name], name
    assert latest["roundtrip"] == {"ok": True, "checked": 1096, "errors": []}
    assert result("benchmark")["digest"] == latest["manifest_digest"]
    assert latest["counts"]["accepted_facts"] == latest["complete_chain_count"] == 1459
    intake = result("ac09")
    assert intake["terminal_replay_identical"] and intake["tables_reconciled"] == 66
    for name in ("first_run", "same_input_new_key"):
        part = intake[name]
        assert part["contract"] == "effects-v1" and part["line_count"] == 410
        assert part["checked_keys_and_digests"] == part["mutations"] + part["reuses"]
    assert intake["same_input_new_key"]["mutations"] == 0
    assert intake["first_run"]["mutations"] == 12596
    assert intake["same_input_new_key"]["reuses"] == 11472
    for attempt in ("first_run", "same_input_new_key"):
        assert intake[attempt]["transactions"] == 113
        assert intake[attempt]["queue"] == 21
    domains = result("domains")
    assert domains["academic_digest_unchanged"] and domains["bounded_replay_equal"]
    assert domains["objects"] == 216 and domains["versions"] == 217
    assert domains["receipts"] == 856 and domains["owners"] == 2
    check_domain_receipts(domains)
    assert result("restore")["target"] == REVISION
    assert result("restore")["post_restore_write_replayed"]
    restored = result("pitr")
    assert restored["fsync"] and restored["backup_verified"]
    assert restored["active_payload_equal"] and restored["digest_equal"]
    assert restored["marker_on_primary"] == 1 and restored["marker_at_target"] == 0
    assert restored["recovered_releases"] == 1 and restored["promoted_writable"]
    assert result("restore")["historical_evidence_equal"]
    assert result("pitr")["verify_before_after"]
    assert result("growth")["growth"][-1]["fields_read"] == {
        "first": [1, 1],
        "current": [256, 256],
    }
    inventory = result("schema")
    counts = inventory["schema_inventory"]
    assert (
        counts["rls_enabled_tables"],
        counts["views"],
        counts["functions"],
        counts["security_definer"],
    ) == (89, 13, 321, 135)
    assert counts["public_execute"] == counts["secdef_without_safe_search_path"] == 0
    scope = result("scope")
    roles = [r for a in scope.values() for r in a.values()]
    assert (
        len(scope) == inventory["endpoints"] and len(roles) == inventory["role_pairs"]
    )
    assert Counter(o for r in roles for o in r.values()) == inventory["outcomes"]
    if generated:

        def normalized(root):
            return {p.name: p.read_text(encoding="utf8") for p in root.glob("*.json")}

        assert normalized(generated) == normalized(RESULTS), (
            "private log export differs"
        )


def verify_pair(product, run, commit, cases):
    series = SERIES[commit]
    fields = {"files", "runs"}
    if series.causes:
        fields.add("failure_markers")
        assert cases.get("failure_markers") == series.causes
    assert set(cases) == fields
    assert set(cases["files"]) == series.filenames()
    for path, digest in cases["files"].items():
        if series.external:
            assert AREA + "/comparisons/" + path not in changed(
                RESEARCH, run["research"], "HEAD"
            )
        # Paired experiments copied checkout bytes. Accept either Git checkout
        # line-ending convention and no other difference.
        data = (series.folder(product) / path).read_bytes()
        lf = data.replace(b"\r\n", b"\n")
        assert digest in (
            hashlib.sha256(lf).hexdigest(),
            hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest(),
        )
    for record, revision, status in zip(
        cases["runs"], (commit, run["product"]), ("FAILED", "PASSED"), strict=True
    ):
        assert set(record) == {"trees", "tests"}
        assert record["trees"] == {
            "working": False,
            "research": run["research"],
            "product": revision,
        }
        assert record["tests"] == dict.fromkeys(series.names, status)


def baseline_metadata(collector):
    return {
        "product": BASE,
        "research": BASE_RESEARCH,
        "collector": collector,
        "working": False,
        "jobs": ["bench", "large"],
    }


def timings_series(run):
    series = read(SUPPORT / "balanced.json")
    assert series["order"] == ["base1", "main", "repeat", "base2"]
    assert series["product_0011"] == BASE and series["research_0011"] == BASE_RESEARCH
    assert series["repeat"]["run"] == {**run, "jobs": ["bench", "large"]}
    current = {"benchmark": result("benchmark"), "large": result("large")}
    legacy = read(HERE / "initial" / "quiet-0011.json")
    for mode in series["order"]:
        expected = legacy if mode.startswith("base") else current
        record = current if mode == "main" else series[mode]
        bench = record["benchmark"]
        for key in ("schema", "digest", "structural_rows", "postgres"):
            assert bench[key] == expected["benchmark"][key]
        assert bench["digest"] == result("import")["manifest_digest"]
        if mode.startswith("base"):
            assert record["run"] == baseline_metadata(run["research"])
        else:
            check_receipt_counts(bench["receipt_snapshot"])
            for name in (
                "count",
                "claim_links",
                "unknown_periods",
                "unknown_claim_periods",
            ):
                assert (
                    bench["receipt_snapshot"][name]
                    == current["benchmark"]["receipt_snapshot"][name]
                )
        assert bench["import_seconds"] > 0
        assert set(bench["median_ms"]) == set(expected["benchmark"]["median_ms"])
        assert all(value > 0 for value in bench["median_ms"].values())
        large = record["large"]
        assert large["validations"] == legacy["large"]["validations"]
        assert large["server_version"] == "16.12"
        assert set(large["timings_s"]) == set(legacy["large"]["timings_s"])
        assert all(value > 0 for value in large["timings_s"].values())


def comparisons(product, run):
    timings_series(run)

    def expected(rev):
        return {
            key: rev if key == "product" else run[key]
            for key in ("product", "research", "working")
        }

    def consumer(record_name, scenario):
        report = read(SUPPORT / record_name)
        revision = report["trees"]["research"]
        git(RESEARCH, "merge-base", "--is-ancestor", run["research"], revision)
        git(RESEARCH, "merge-base", "--is-ancestor", revision, "HEAD")
        assert report["trees"] == {**expected(run["product"]), "research": revision}
        protected = (
            AREA + "/comparisons/" + scenario,
            AREA + "/comparisons/file_feed.py",
        )
        assert not any(
            path.startswith(protected) for path in changed(RESEARCH, revision, "HEAD")
        )
        return report["observed"]

    f = consumer("feed.json", "campus/")
    assert f["postgres"] == "16.12" and f["synthetic"] and f["academic_unchanged"]
    assert f["campus_entries"] == [2, 6, 7] and f["receipts"] == 20
    assert f["verified"] == 5 and f["confirmed_replays"] == 3
    assert f["typed_revisions"] == {"ext_helpdesk": 1, "ext_service": 3}
    assert f["receipt_counts"] == [0, 8, 15]
    assert f["file_media_types"] == [
        "application/x-ndjson",
        "text/tab-separated-values",
        "text/tab-separated-values",
    ]
    assert f["verified_file_captures"] == 3
    assert f["maps"] == ["ext_helpdesk@1", "ext_service@1", "ext_service@2"]
    assert f["effects"] == [{"INSERT": n, "REUSE": n} for n in (1, 1, 2)]

    assert consumer("trails.json", "trails.py") == {
        "confirmed_replays": 3,
        "contracts": 2,
        "insertions": [2, 1, 3],
        "receipt_counts": [6, 10],
        "mixed_versions": True,
        "schema_versions": [[1, 1, 1], [1, 2, 2, 2]],
        "maps": ["ext_trail@1", "ext_trail@1", "ext_trail@2"],
        "files": 3,
        "suppliers": 2,
        "editions": 3,
        "formats": ["text/csv"],
        "locators": ["file"],
        "same_bytes_and_digests": True,
        "old_release_equal": True,
        "postgres": "16.12",
        "revisions": 6,
        "separate_supplier_keys": True,
        "subjects": 4,
        "synthetic": True,
        "verified": 2,
    }

    assert set(PAIRS.values()) == set(SERIES) and len(PAIRS) == 8
    for filename, revision in PAIRS.items():
        verify_pair(product, run, revision, read(SUPPORT / filename))
    cli = read(SUPPORT / "onboarding.json")
    assert cli["product"] == run["product"]
    assert cli["offline"] == {
        "variants": {
            "depths": [2, 5, 10, 20],
            "widths": [1, 2, 3],
            "seed": 513,
            "packages": 12,
            "types": 111,
            "rows_per_order": 555,
            "links_per_order": 495,
            "no_partial_draft": 12,
            "orders": 2,
        },
        "version": "0.2.0.dev18",
        "commands_in_quickstart": 21,
        "preview_sizes": [4, 2, 2, 4, 5, 7, 5, 4, 8],
        "install_calls": 3,
        "schema_checked": True,
        "overwrite_rejected": 12,
        "drafted_together": 3,
        "linked_scalar_and_composite": True,
        "composite_keys": 3,
        "binding_preview": {"matched": 2, "new": 2, "outside_input": 0},
        "expanded_install_calls": 4,
        "earlier_contracts_kept": 3,
        "unbound_write_plan_rejected": True,
    }
    quality = read(SUPPORT / "quality.json")
    assert quality["tool"] == "ruff 0.16.10"
    assert quality["before"] == BASE and quality["product"] == run["product"]
    assert sum(quality["baseline_counts"].values()) > 0 and quality["current"] == 0
    exceptions = quality["immutable_only"]
    assert len(exceptions) == 6 and set(exceptions.values()) == {"F401"}
    assert all(
        ("backend/db_v2/" + name) in result("schema")["immutable_0001_0011"]
        for name in exceptions
    )
    prior = SUPPORT / "registry-0012"
    assert read(prior / "run.json") == dict(
        expected(PUBLISHED_12), jobs=["registry"], seed=SEED
    )
    separate = read(SUPPORT / "registry-alone.json")
    assert set(separate) == {"0012", "0017"}
    for tag, revision in (("0012", PUBLISHED_12), ("0017", run["product"])):
        entry = separate[tag]
        assert entry["run"] == dict(expected(revision), jobs=["registry"], seed=SEED)
        assert entry["checks"]["registry"]["tests"] == ["test_paired_registry"]
        for sample in entry["registry"]["samples"]:
            expected_relations = sample["kinds"] if tag == "0012" else 1
            assert sample["published"]["additional_relations"] == expected_relations
    for data in (
        read(prior / "registry.json"),
        result("registry"),
        separate["0012"]["registry"],
        separate["0017"]["registry"],
    ):
        assert [p["kinds"] for p in data["samples"]] == [1, 32, 64, 128, 256]
        assert all(p["verified"] == 128 for p in data["samples"])

    def report(name, revision, mode):
        data = read(SUPPORT / (name + ".json"))
        assert data["postgres"] == "16.12" and data["mode"] == mode
        assert data["trees"] == expected(revision)
        if revision == run["product"]:
            assert data["head"] == REVISION
        return data["result"]

    for tag, revision in (("0011", BASE), ("0017", run["product"])):
        bounded = report("bounded-" + tag, revision, "bounded")
        assert bounded["entries"] == 1479 and len(bounded["seconds"]) == 3
        assert bounded["digest"] == result("import")["manifest_digest"]
        paired = report("paired-" + tag, revision, "paired")
        assert paired["same_digest"] and paired["entries"] == 10479
        assert paired["order"] == ["row", "batch", "batch", "row"]
    for tag, revision in (("0013", PUBLISHED_13), ("0017", run["product"])):
        paths = report("lookups-" + tag, revision, "lookups")
        assert paths["exact_set"] and paths["synthetic"] == 4096
        assert [p["rows"] for p in paths["samples"]] == [256, 1024, 4096]
        if tag == "0017":
            assert all(0 < p["visited"] < 12 * p["rows"] for p in paths["samples"])
            assert 0 < paths["replay_visited"] < 12 * 4096
    dependency = report("dependencies", run["product"], "dependencies")
    assert dependency["prior"] == PUBLISHED_15
    for workload, size in (("pinned", 1479), ("extended", 10479)):
        sample = dependency[workload]
        assert sum(sample["kinds"].values()) == size
        assert sample["selection"]["rows"] == size
        assert sample["edges"]["rows"] > 0
        for part in ("edges", "selection"):
            stats = sample[part]
            keys = (
                {"previous", "point", "batch"}
                if part == "edges"
                else {"previous", "current"}
            )
            assert (
                set(stats["buffers"])
                == set(stats["samples_ms"])
                == set(stats["median_ms"])
                == keys
            )
            assert stats["same_ordered_rows"] is True
            for key, times in stats["samples_ms"].items():
                assert len(times) == 10 and all(value > 0 for value in times)
                assert stats["median_ms"][key] == median(times)
                assert set(stats["buffers"][key]) == {
                    "Shared Hit Blocks",
                    "Shared Read Blocks",
                    "Temp Read Blocks",
                    "Temp Written Blocks",
                }
                assert all(
                    isinstance(n, int) and n >= 0
                    for n in stats["buffers"][key].values()
                )
    assert (
        dependency["extended"]["edges"]["rows"]
        == dependency["pinned"]["edges"]["rows"] + 9000
    )
    scale = report("universities", run["product"], "universities")
    assert scale["synthetic"] is True
    for sample, n in zip(scale["cohorts"], (1, 2, 5, 10, 20, 30), strict=True):
        assert (
            sample["universities"]
            == sample["releases"]
            == sample["active_digests_checked"]
            == n
        )
        assert sample["verify_first"] and sample["differences"] == 0
        for key, rate in (
            ("versions", 636),
            ("manifest_entries", 1478),
            ("programs", 210),
            ("receipts", 2114),
            ("sources", 2),
        ):
            assert sample[key] == rate * n


def documents(product):
    count = 0
    for doc in HERE.rglob("*.md"):
        for target in re.findall(r"\]\(([^ )]+)", doc.read_text(encoding="utf-8-sig")):
            url = urlsplit(target)
            if not url.scheme:
                assert (doc.parent / unquote(url.path)).exists(), (doc.name, target)
            elif url.hostname == "github.com":
                owner, repo, kind, rev, path = (
                    unquote(url.path).strip("/").split("/", 4)
                )
                assert owner == "artemnoor" and repo in (
                    "andromeda",
                    "andromeda-db-research",
                )
                assert kind in ("tree", "blob") and re.fullmatch("[0-9a-f]{40}", rev)
                git(
                    product if repo == "andromeda" else RESEARCH,
                    "cat-file",
                    "-e",
                    rev + ":" + path,
                )
            count += 1
    for name in ("acceptance.csv", "findings.csv"):
        with (REPORT / name).open(encoding="utf-8-sig", newline="") as src:
            rows = list(csv.DictReader(src))
            assert all(None not in row and None not in row.values() for row in rows)
            assert (
                len(rows)
                == len({r["id"] for r in rows})
                == (21 if name == "acceptance.csv" else 38)
            )
    with tempfile.TemporaryDirectory() as tmp:
        matrix.build(Path(tmp))
        for name in ("acceptance.csv", "findings.csv"):
            assert (Path(tmp) / name).read_text(encoding="utf-8") == (
                REPORT / name
            ).read_text(encoding="utf-8")
    return count


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("product", type=Path)
    cli.add_argument("--reduced", type=Path)
    args = cli.parse_args()
    product = args.product.resolve(strict=True)
    run = result("run")
    changed_counts = trees(product, run)
    paths = sorted(HERE.rglob("*.json"))
    for path in paths:
        read(path)
    totals = suites(run, product)
    reductions(args.reduced)
    comparisons(product, run)
    links = documents(product)
    print(
        "OK",
        {
            "json": len(paths),
            "links": links,
            "test_counts": totals,
            "changed_files": changed_counts,
            "runner": run["research"],
            "product": run["product"],
            "report": git(RESEARCH, "rev-parse", "HEAD"),
        },
    )


if __name__ == "__main__":
    main()
