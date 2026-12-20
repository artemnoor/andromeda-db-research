"""Check receipts, counts and order before exporting a new directory of safe aggregates.

python collect.py PRIVATE_LOGS NEW_OUTPUT [jobs/groups...] [--working]
A subset never certifies a complete run. Paths and database identifiers stay private.
"""

import ast
import json
import math
import random
import re
from collections import Counter

from inventory import BASE, REVISION
from run import (
    HERE,
    OLD,
    ORDERS,
    PREVIOUS,
    RESEARCH,
    SEED,
    artifacts,
    checksum,
    git,
    options,
)
from scope import ADDED

# A pytest parameter ID can contain multiple words. Keep the closing
# bracket mandatory and never consume whitespace across records.
LABEL = r"[a-zA-Z0-9._-]+(?: [a-zA-Z0-9._-]+)*"
NODE = rf"tests/(?:\w+/)*test_\w+\.py::(?:\w+::)*test_\w+(?:\[{LABEL}\])?"
EXTERNAL = {
    "upgrade": ["test_legacy_recovery[False]", "test_legacy_recovery[True]"],
    "delivery": ["test_revoke_serializes_handoff_but_cannot_recall_bytes"],
    "slices": ["test_real_slices"],
    "ac09": ["test_repeat"],
    "ac10": ["test_ac10_upgrade"],
    "evidence": [
        "test_reject_mixed_revisions_and_changed_files",
        "test_refuse_dirty_tree",
        "test_refuse_skips_duplicates_partial_and_order_drift",
    ],
    "extra_imports": [
        "test_cross_run_quarantine",
        "test_wrong_run_artifact_on_split_replay",
        "test_reused_split_on_second_run",
        "test_counter_contract",
        "test_unattached_bmstu_then_recovery",
    ],
    "restore": ["test_restore_extension"],
    "domains": ["test_domains"],
    "growth": ["test_catalog_growth"],
    "registry": ["test_paired_registry"],
    "wheel": ["test_installed_wheel"],
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def previous(name):
    return load(OLD / "results" / (name + ".json"))


def checked_logs(root, names, working):
    logs = {}
    trees = None
    for name in names:
        receipt = load(root / (name + ".json"))
        files = artifacts(name)
        assert receipt["rc"] == 0 and set(receipt["files"]) == set(files), name
        for f in files:
            assert checksum(root / f) == receipt["files"][f], f
        assert not (root / files[1]).read_text(encoding="utf8").strip(), name
        current = receipt["trees"]
        assert set(current) == {"product", "research", "working"}
        assert current["working"] is working
        assert all(
            re.fullmatch("[0-9a-f]{40}", current[k]) for k in ("product", "research")
        )
        assert trees is None or current == trees, "Mixed revisions"
        trees = current
        logs[name] = (root / files[0]).read_text(encoding="utf-8-sig")
        if name == "slices":
            logs["slice_result"] = (root / files[2]).read_text(encoding="utf-8-sig")
    if not working:
        assert trees["research"] == git(RESEARCH, "rev-parse", "HEAD")
        assert not git(RESEARCH, "status", "--porcelain")
    return trees, logs


def passed(text, names, *, suite=False, positive=False):
    pattern = rf"^({NODE})" if suite else r"^.*::(test_\w+(?:\[\w+\])?)"
    actual = re.findall(pattern + r" PASSED\s+\[", text, re.MULTILINE)
    assert actual == names and len(names) == len(set(names)) > 0, (
        "Unexpected tests or order"
    )
    assert not re.search(r" (?:FAILED|SKIPPED|ERROR|XFAIL|XPASS)\b", text)
    deselected = ", 1 deselected" if positive else ""
    summary = re.findall(
        rf"^=+ {len(names)} passed{deselected} in ([\d.]+)s(?: \([0-9:]+\))? =+\s*\Z",
        text,
        re.MULTILINE,
    )
    assert len(summary) == 1, "Unexpected pytest summary"
    return {"tests": actual, "seconds": float(summary[0])}


def suites(logs, out):
    text = logs["collection"]
    tests = re.findall(rf"^({NODE})$", text, re.MULTILINE)
    assert re.search(
        rf"^{len(tests)} tests collected in [\d.]+s\s*\Z", text, re.MULTILINE
    )
    assert (
        len(tests)
        == len(set(tests))
        == len([line for line in text.splitlines() if "::" in line])
    )
    assert set(previous("suites")["normal"]["tests"]) <= set(tests)
    assert not re.search(r"(?:deselected|skipped|errors?|failed)\s+in ", text)
    out["collection"] = {"count": len(tests), "tests": tests}
    for name in ORDERS:
        if name not in logs:
            continue
        expected = tests.copy()
        if name == "reverse":
            expected.reverse()
        elif name == "shuffle":
            random.Random(SEED).shuffle(expected)
        out.setdefault("suites", {})[name] = passed(logs[name], expected, suite=True)


def numeric_shape(data, template):
    """Only numeric leaves may vary. Block added output fields and all unexpected text."""
    if isinstance(template, dict):
        assert isinstance(data, dict) and set(data) == set(template)
        for key in template:
            numeric_shape(data[key], template[key])
    elif isinstance(template, list):
        assert isinstance(data, list)
        for value, sample in zip(data, template, strict=True):
            numeric_shape(value, sample)
    elif type(template) in (float, int):
        assert type(data) in (float, int) and math.isfinite(data) and data >= 0
    else:
        assert data == template and type(data) is type(template)


def access(logs, out):
    expected = previous("scope")
    for key, roles in ADDED.items():
        expected[key] = {
            role: {
                "foreign": "42501",
                "invalid": "28000",
                "principal_mismatch": "28000",
            }
            for role in roles
        }
    for key in (
        "ext.describe",
        "ext.put_revision",
        "prv.canonical_history_checked",
        "prv.canonical_version_at_checked",
        "prv.accepted_fact_at_checked",
        "idn.canonical_identity_checked",
        "idn.resolve_identity_at_checked",
        "idn.resolve_identity_targets_at_checked",
    ):
        for cases in expected[key].values():
            cases.update(foreign_unknown="42501", invalid_unknown="28000")
    for key in ("ext.record_fields", "ext.accept_fields"):
        for cases in expected[key].values():
            cases.update(foreign_missing="42501", invalid_missing="28000")
    expected["ext.put_revision"]["editor"]["foreign_partner"] = "42501"
    if "scope" in logs:
        observed = json.loads(logs["scope"])
        assert observed == expected
        out["scope"] = observed
    if "inventory" in logs:
        inv = json.loads(logs["inventory"])
        assert inv["postgres"] == "16.12" and inv["base"] == BASE
        assert inv["product"] == out["run"]["product"]
        assert inv["changed"] and all(
            f.startswith("backend/db_v2/") for f in inv["changed"]
        )
        old = previous("schema")
        assert inv["deploy"] == dict(old["deploy"], alembic_version=REVISION)
        assert set(inv["fingerprint"]) == set(old["fingerprint"])
        assert all(re.fullmatch("[a-f0-9]{64}", v) for v in inv["fingerprint"].values())
        frozen = inv["immutable_0001_0011"]
        assert (
            len(frozen) == 36 and old["immutable_0001_0010"].items() <= frozen.items()
        )
        for name, value in frozen.items():
            assert re.fullmatch(
                r"backend/db_v2/andromeda_db2/(sql/\d{4}_\w+\.sql|migrations/versions/\d{4}_\w+\.py)",
                name,
            )
            assert re.fullmatch("[a-f0-9]{40}", value)
        assert len(inv["immutable_0012"]) == 14
        for path, blob in inv["immutable_0012"].items():
            assert re.fullmatch(
                r"backend/db_v2/andromeda_db2/(sql/0012_\w+\.(sql|json)|migrations/versions/0012_extension\.py)",
                path,
            )
            assert re.fullmatch("[a-f0-9]{40}", blob)
        assert len(inv["immutable_0013"]) == 5
        for path, blob in inv["immutable_0013"].items():
            assert re.fullmatch(
                r"backend/db_v2/andromeda_db2/(sql/0013_\w+\.sql|migrations/versions/0013_registry\.py)",
                path,
            )
            assert re.fullmatch("[a-f0-9]{40}", blob)
        assert set(inv["immutable_0014"]) == {
            "backend/db_v2/andromeda_db2/sql/0014_manifest.sql",
            "backend/db_v2/andromeda_db2/migrations/versions/0014_manifest.py",
        }
        for blob in inv["immutable_0014"].values():
            assert re.fullmatch("[a-f0-9]{40}", blob)
        prefix = "backend/db_v2/andromeda_db2/"
        assert set(inv["immutable_0015"]) == {
            prefix + "migrations/versions/0015_receipts.py",
            *(
                prefix + "sql/0015_" + n + ".sql"
                for n in ("primary", "lineage", "identifiers")
            ),
        }
        for blob in inv["immutable_0015"].values():
            assert re.fullmatch("[a-f0-9]{40}", blob)
        assert set(inv["immutable_0016"]) == {
            prefix + "migrations/versions/0016_dependencies.py",
            prefix + "sql/0016_dependencies.sql",
        }
        for blob in inv["immutable_0016"].values():
            assert re.fullmatch("[a-f0-9]{40}", blob)
        assert set(inv["immutable_0017"]) == {
            prefix + "migrations/versions/0017_temporal_basis.py",
            *(
                prefix + "sql/0017_" + name + ".sql"
                for name in ("lineage", "selection", "evidence", "validation")
            ),
        }
        for blob in inv["immutable_0017"].values():
            assert re.fullmatch("[a-f0-9]{40}", blob)
        numeric_shape(inv["schema_inventory"], old["schema_inventory"])
        assert len(inv["api"]) == len(expected)
        assert {k: set(v) for k, _, v in inv["api"]} == {
            k: set(v) for k, v in expected.items()
        }
        schema = {
            k: inv[k]
            for k in (
                "product",
                "base",
                "postgres",
                "deploy",
                "fingerprint",
                "immutable_0001_0011",
                "immutable_0012",
                "immutable_0013",
                "immutable_0014",
                "immutable_0015",
                "immutable_0016",
                "immutable_0017",
                "schema_inventory",
            )
        }
        if "scope" in logs:
            roles = [r for row in expected.values() for r in row.values()]
            schema.update(
                endpoints=len(expected),
                role_pairs=len(roles),
                outcomes=Counter(x for r in roles for x in r.values()),
            )
        out["schema"] = schema


def check_domain_receipts(data):
    # Derived independently from underlying versions and attached receipts.
    assert data["receipt_counts"] == {
        "academic_before": 1459,
        "academic_after": 1459,
        "campus": 0,
        "museum": 822,
        "exhibit_before": 92,
        "exhibit_after": 93,
        "bounded": 17,
    }


def labs(logs, out):
    tests = dict(EXTERNAL)
    tests["review"] = [
        fn.name
        for fn in ast.parse(
            (HERE / "test_review.py").read_text(encoding="utf-8-sig")
        ).body
        if isinstance(fn, ast.FunctionDef) and fn.name.startswith("test_")
    ]
    for name, names in tests.items():
        if name in logs:
            out.setdefault("checks", {})[name] = passed(logs[name], names)
    for job in ("restore", "domains", "growth", "registry"):
        if job not in logs:
            continue
        records = [
            line.split("=", 1)[1]
            for line in logs[job].splitlines()
            if line.startswith(job.upper() + "_JSON=")
        ]
        assert len(records) == 1, job
        data = json.loads(records[0])
        if job == "growth":
            assert set(data) == {"growth"}
            previous_count = 0
            for sample, size in zip(
                data["growth"], (1, 8, 32, 64, 128, 256), strict=True
            ):
                numeric_shape(
                    sample,
                    {
                        "kinds": size,
                        "added": size - previous_count,
                        "first_still_valid": True,
                        "fields_read": {"first": [1, 1], "current": [size, size]},
                        "unfiltered_proof": {"reads": size, "ms": 1.0},
                        "filtered_proof_ms": 1.0,
                        "seconds": {
                            "install": 1,
                            "write": 1,
                            "publish": 1,
                            "verify_first": 1,
                        },
                    },
                )
                assert (
                    sample["kinds"] == size and sample["added"] == size - previous_count
                )
                assert all(t > 0 for t in sample["seconds"].values())
                assert sample["fields_read"] == {
                    "first": [1, 1],
                    "current": [size, size],
                }
                assert sample["unfiltered_proof"]["reads"] >= size
                assert (
                    min(sample["unfiltered_proof"]["ms"], sample["filtered_proof_ms"])
                    > 0
                )
                previous_count = size
        elif job == "registry":
            assert data["revision"] in (REVISION, "0012_extension")
            comparison = data["revision"] == "0012_extension"
            expected = (
                {"published", "dispatch", "compiled"} if comparison else {"published"}
            )
            for sample, kinds in zip(
                data["samples"], (1, 32, 64, 128, 256), strict=True
            ):
                assert set(sample) == expected | {
                    "kinds",
                    "verified",
                    "installed_seconds",
                }
                assert sample["kinds"] == kinds and sample["verified"] == 128
                assert sample["installed_seconds"] > 0
                for label in expected:
                    readings = sample[label]
                    assert readings["additional_relations"] == (
                        kinds if comparison and label == "published" else 1
                    )
                    assert readings["active_ms"] > 0 and readings["verify_ms"] > 0
                    for query in ("point", "full"):
                        series = readings[query]["samples_ms"]
                        assert len(series) == 7 and min(series) > 0
                        assert readings[query]["median_ms"] == sorted(series)[3]
            if "inventory" in logs:
                assert data["revision"] == out["schema"]["deploy"]["alembic_version"]
        elif job == "restore":
            assert data == {
                "postgres": 160012,
                "source": "0011_hardening",
                "typed_source": "0012_extension",
                "target": REVISION,
                "manual_adapter_unchanged": True,
                "basis_v1_entries": 2,
                "basis_v2_entries": 1,
                "predicate_fields": 2,
                "dump_exit": 0,
                "restore_exit": 0,
                "post_restore_write_replayed": True,
                "historical_evidence_equal": True,
                "verified_releases": 2,
            }
        else:
            assert (
                data["channels"] == 2 and data["contracts"] == 4 and data["kinds"] == 3
            )
            assert (
                data["owners"] == 2
                and data["objects"] == 216
                and data["versions"] == 217
            )
            assert (
                data["receipts"] == 856
                and data["academic"] == 1479
                and data["campus"] == 2
            )
            assert (
                data["museum"] == 211
                and data["exhibitions"] == 25
                and data["bounded"] == 5
            )
            assert data["history"] == [1, 1, 1, 1, 1, 2]
            check_domain_receipts(data)
            assert (
                data["academic_digest_unchanged"] is True
                and data["bounded_replay_equal"] is True
            )
            assert data["seconds"] and all(
                type(t) in (float, int) and math.isfinite(t) and t > 0
                for t in data["seconds"].values()
            )
        out[job] = data
    if "positive" in logs:
        expected = previous("positive")
        observed = passed(logs["positive"], list(expected), positive=True)
        out["positive"] = dict.fromkeys(observed["tests"], "PASSED")
    if "ac09" in logs:
        rows = [
            json.loads(line)
            for line in logs["ac09"].splitlines()
            if line.startswith("{")
        ]
        # AC-09 enumerates the real set of tables in each clean database.
        # New empty or technical tables increase this count, independently of
        # the reference business mutations and complete replay comparison.
        assert len(rows) == 1
        data = rows[0]
        expected = load(HERE / "ac09_bmstu.json")
        total = data["tables_reconciled"]
        affected = (
            set(data["first_run"]["by_table"])
            | set(data["same_input_new_key"]["by_table"])
            | set(data["staged_before_claim"])
        )
        assert type(total) is int and total >= len(affected)
        if "schema" in out:
            assert total <= out["schema"]["schema_inventory"]["tables"]
        assert data == dict(expected, tables_reconciled=total)
        out["ac09"] = data
    for name in ("campus", "slices"):
        if name in logs:
            data = json.loads(logs[name if name == "campus" else "slice_result"])
            assert data == previous(name)
            out[name] = data
    if "pitr" in logs:
        data = json.loads(logs["pitr"])
        for key in ("base_and_verify_seconds", "start_promote_and_verify_seconds"):
            assert type(data[key]) in (float, int) and 0 < data[key] < 86400
        expected = dict(previous("pitr"), head=REVISION)
        assert set(expected) == set(data)
        assert all(
            type(data[k]) is type(v) and (k.endswith("_seconds") or data[k] == v)
            for k, v in expected.items()
        )
        out["pitr"] = data


def check_receipt_counts(summary):
    assert set(summary) == {
        "contract",
        "count",
        "claim_links",
        "exact_membership",
        "unknown_periods",
        "unknown_claim_periods",
        "verified_ms",
    }
    assert summary["exact_membership"] is True
    assert summary["contract"] == "receipt-set-v1"
    assert summary["count"] == summary["claim_links"] == 1459
    for field in ("unknown_periods", "unknown_claim_periods"):
        assert type(summary[field]) is int and 0 <= summary[field] <= 1459
    assert len(summary["verified_ms"]) == 5
    assert all(
        type(t) in (float, int) and math.isfinite(t) and t > 0
        for t in summary["verified_ms"]
    )


def scale(logs, out):
    expected = load(PREVIOUS / "results/import.json")
    if "import" in logs:
        actual = json.loads(logs["import"])
        actual["counts"].pop("activation_id", None)
        assert all(actual[k] == v for k, v in expected.items())
        out["import"] = {k: actual[k] for k in expected}
    if "bench" in logs:
        data = json.loads(logs["bench"])
        basis = data["basis"]
        assert re.fullmatch("[0-9a-f]{64}", basis.pop("bindings"))
        # v2 freezes policies only for kinds in the historical manifest.
        # Derive the exact keys from the independently pinned membership.
        evidence = dict(previous("import")["evidence"], contract="basis-v2")
        kinds = {row["kind"] for row in expected["entries_by_kind"] if row["entries"]}
        assert set(evidence["predicates"]) - kinds == {
            "external_organization",
            "education_standard",
        }
        evidence["predicates"] = {
            k: v for k, v in evidence["predicates"].items() if k in kinds
        }
        assert basis == evidence
        assert basis["row_fields"] == sum(
            sum(values.values())
            for values in expected[
                "non_null_canonical_fields_without_predicate_receipt"
            ].values()
        )
        if "import" in out:
            out["import"]["evidence"] = basis
        metrics = {k: data[k] for k in previous("benchmark") if k != "shared_hits"}
        metrics["shared_hits"] = {
            k: v[0]["Plan"]["Shared Hit Blocks"] for k, v in data["plans"].items()
        }
        template = dict(previous("benchmark"), schema=REVISION)
        template["paired_ms"]["selection_12"] = {
            k: {"median": 1.0, "samples": [1.0] * 8}
            for k in ("_lab_selection_12", "_selection")
        }
        numeric_shape(metrics, template)
        assert metrics["digest"] == expected["manifest_digest"]
        assert metrics["structural_rows"] == previous("benchmark")["structural_rows"]
        check_receipt_counts(data["receipt_snapshot"])
        metrics["receipt_snapshot"] = data["receipt_snapshot"]
        out["benchmark"] = metrics
    if "large" in logs:
        data = json.loads(logs["large"])
        numeric_shape(data, previous("large"))
        assert data["base_entries"] == 1479 and data["target_entries"] == 10479
        assert data["validations"] == previous("large")["validations"]
        out["large"] = data
    if "fleet" in logs:
        rows = [json.loads(line) for line in logs["fleet"].splitlines() if line]
        for row, old in zip(rows, previous("fleet"), strict=True):
            numeric_shape(row, dict(old, sha=out["run"]["product"]))
            for key in (
                "orgs",
                "depth",
                "entries",
                "first_entries",
                "versions",
                "programs",
                "sources",
                "receipts",
                "issues",
            ):
                assert row[key] == old[key], key
        out["fleet"] = rows


def main():
    args = options(__doc__, "logs", "output")
    names = args.names.copy()
    if any(n in ORDERS for n in names) and "collection" not in names:
        names.insert(0, "collection")
    trees, logs = checked_logs(args.logs, names, args.working)
    out = {"run": dict(trees, jobs=names, seed=SEED)}
    if "collection" in logs:
        suites(logs, out)
    if "scope" in logs or "inventory" in logs:
        access(logs, out)
    labs(logs, out)
    scale(logs, out)
    target = args.output.resolve()
    target.mkdir(parents=True, exist_ok=False)
    for name, data in out.items():
        with (target / (name + ".json")).open(
            "x", encoding="utf8", newline="\n"
        ) as file:
            json.dump(data, file, ensure_ascii=False, allow_nan=False, indent=2)
            file.write("\n")
    print("Validated", ", ".join(names))


if __name__ == "__main__":
    main()
