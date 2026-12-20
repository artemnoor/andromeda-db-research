"""Run the same final acceptance cases against an old and a current clean tree.

Usage: python replay_0012.py OLD_PRODUCT PRODUCT NEW_PRIVATE_DIRECTORY
The old SHA selects a series of matched historical failures.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from inventory import PUBLISHED_12, PUBLISHED_14, PUBLISHED_16, PUBLISHED_17
from run import checksum, lab_environment, private_directory, versions

CAPTURE = "e5ec12cbbdedf20b66b095d0a7dff0173f0ab2cc"
BEFORE_RETRY = "cda2e91f975986e3e4cc92dd148d7002deec6e58"
MIGRATION_CASES = {
    "migration_retry": (
        "test_upgrade_retries_whole_transaction_after_deadlock",
        "test_two_upgrades_wait_for_the_same_migration_plan",
    )
}
FILE_CASES = {
    "supplied_files": tuple(
        f"test_delivery_identity[{field}-{state}]"
        for field in ("instant", "name", "dataset")
        for state in ("open", "closed")
    )
}

CASES = {
    "registry": (
        "test_point_read_opens_only_referenced_storage",
        "test_long_reader_does_not_block_installing_an_unrelated_type",
    ),
    "names": ("test_short_field_names_in_import_reuse_and_publication",),
    "agreement_scope": (
        "test_partner_leaves_implementation_after_non_contiguous_correction",
        "test_non_adjacent_transitive_replacements_preserve_earlier_snapshots",
    ),
}


CASES_14 = {
    "receipt_keys": (
        "test_primary_evidence_replay_keeps_the_selected_link[claim]",
        "test_primary_evidence_replay_keeps_the_selected_link[both]",
        "test_previous_primary_receipts_are_not_rewritten_or_guessed",
    ),
    "identifier_consistency": (
        "test_direct_and_recode_agree_on_periods[True-False-review_required_unknown_period]",
        "test_direct_and_recode_agree_on_periods[False-True-reuse_after_period]",
        "test_long_acyclic_lineage_has_no_arbitrary_cutoff",
        "test_only_overlapping_rows_determine_the_conflict_owner",
    ),
    "source_names": (
        "test_optional_only_schema_requires_a_nonempty_object",
        "test_two_sources_can_reuse_a_layout_and_link_the_right_objects",
        "test_two_sources_share_a_target_only_when_explicit",
        "test_source_namespace_is_explicit_stable_and_unambiguous",
    ),
}

CASES_16 = {
    "add_table": ("test_same_source_label_has_distinct_evidence",),
    "operational_edges": (
        "test_claim_finish_replay_with_mapping_rows",
        "test_describe_preserves_cursor_rows",
        "test_finish_during_open_writer_fails_without_waiting[importer]",
        "test_finish_during_open_writer_fails_without_waiting[editor]",
        "test_typed_delivery_and_publication_keep_application_row_factory",
        "test_recode_respects_predecessor_knowledge_time",
        "test_split_normalizes_equivalent_uuid_spellings",
    ),
    "temporal_basis": (
        "test_relation_timed_replacement",
        "test_future_replacement_cannot_be_withdrawn_before_recording",
        "test_future_receipt_cannot_be_withdrawn_before_recording",
        "test_academic_receipt_must_apply_to_release[outside]",
        "test_academic_receipt_must_apply_to_release[future]",
        "test_academic_receipt_must_apply_to_release[claim]",
        "test_competing_replacements_are_visible_but_not_publishable",
        "test_replacement_is_transitive_across_shorter_windows",
        "test_cycle_guard_uses_both_axes_and_displacement",
        "test_repeatable_read_must_retry_a_concurrent_relation_change",
        "test_transitive_receipt_correction_uses_the_same_date_as_the_reader",
    ),
    "composite_keys": ("test_source_columns_form_one_key",),
}


CAUSES_16 = {
    "test_same_source_label_has_distinct_evidence": "scope_mismatch",
    "test_claim_finish_replay_with_mapping_rows": "KeyError: 0",
    "test_describe_preserves_cursor_rows": "KeyError: 0",
    "test_finish_during_open_writer_fails_without_waiting[importer]": "LockNotAvailable",
    "test_finish_during_open_writer_fails_without_waiting[editor]": "LockNotAvailable",
    "test_typed_delivery_and_publication_keep_application_row_factory": "KeyError: 0",
    "test_recode_respects_predecessor_knowledge_time": "DID NOT RAISE <class 'psycopg.errors.CheckViolation'>",
    "test_split_normalizes_equivalent_uuid_spellings": "Target outside reservation",
    "test_relation_timed_replacement": "displaced relation in current snapshot",
    "test_future_replacement_cannot_be_withdrawn_before_recording": "DID NOT RAISE <class 'psycopg.errors.CheckViolation'>",
    "test_future_receipt_cannot_be_withdrawn_before_recording": "DID NOT RAISE <class 'psycopg.errors.CheckViolation'>",
    "test_academic_receipt_must_apply_to_release[outside]": "accepted an inapplicable receipt",
    "test_academic_receipt_must_apply_to_release[future]": "accepted an inapplicable receipt",
    "test_academic_receipt_must_apply_to_release[claim]": "assert 'known' == 'unknown'",
    "test_competing_replacements_are_visible_but_not_publishable": "'ambiguous'",
    "test_replacement_is_transitive_across_shorter_windows": "Left contains 1 more item",
    "test_cycle_guard_uses_both_axes_and_displacement": "CheckViolation: administrative_cycle",
    "test_repeatable_read_must_retry_a_concurrent_relation_change": "DID NOT RAISE <class 'psycopg.errors.SerializationFailure'>",
    "test_transitive_receipt_correction_uses_the_same_date_as_the_reader": "wrong receipt after correction",
    "test_source_columns_form_one_key": "ContractError: key column not found",
}


PILOT_17 = "28c81f8803fce669b88b98e9f133fc96e72620fb"
PILOT_CASES = {
    "operational_edges": ("test_describe_preserves_cursor_rows",),
    "temporal_basis": (
        "test_future_replacement_cannot_be_withdrawn_before_recording",
        "test_future_receipt_cannot_be_withdrawn_before_recording",
    ),
    "evolve": ("test_additive_package_corrections_and_new_rows_replay",),
    "incremental": ("test_load_books_without_rewriting_shelves_and_correct_one_book",),
}

PILOT_CAUSES = {
    "test_describe_preserves_cursor_rows": "assert None == {'saved': 2}",
    "test_future_replacement_cannot_be_withdrawn_before_recording": "DID NOT RAISE <class 'psycopg.errors.CheckViolation'>",
    "test_future_receipt_cannot_be_withdrawn_before_recording": "DID NOT RAISE <class 'psycopg.errors.CheckViolation'>",
    "test_additive_package_corrections_and_new_rows_replay": "assert (False)",
    "test_load_books_without_rewriting_shelves_and_correct_one_book": "assert False",
}


DRAFT_18 = "6327d13b4f693521a62eddb7f270a6b4b3cf532d"
SHARED_CAUSES = {
    "test_one_column_as_business_key_and_link[link]": "ContractError: expected a new, unmapped column",
    "test_one_column_as_business_key_and_link[link-key]": "ContractError: a composite link requires NAME TABLE and two or more headers",
    "test_add_relationship_without_changing_original_header": "ContractError: a composite key needs at least two distinct column names",
    "test_bound_writer_matches_normalized_organization": "ValueError: run writer must match the organization and operation",
}
DRAFT_CAUSES = {
    "test_empty_root_and_malformed_input_give_actionable_diagnostics": "Input: 'places.csv row 2 record requires a nonempty field object. Supply a field or keep the source key as a text field with --key-field when drafting.'",
}


@dataclass(frozen=True)
class Series:
    tests: dict
    names: set
    markers: tuple
    external: bool = False
    causes: dict | None = None

    def folder(self, product):
        if self.external:
            return Path(__file__).parent / "comparisons"
        return product / "backend/db_v2/tests"

    def filenames(self):
        return {f"test_0513_{suffix}.py" for suffix in self.tests}


SERIES = {
    DRAFT_18: Series(
        {"draft_bundle": tuple(DRAFT_CAUSES)},
        set(DRAFT_CAUSES),
        (),
        causes=DRAFT_CAUSES,
    ),
    PUBLISHED_17: Series(
        {"source_links": tuple(SHARED_CAUSES)},
        set(SHARED_CAUSES),
        (),
        causes=SHARED_CAUSES,
    ),
    PILOT_17: Series(
        PILOT_CASES,
        {name for cases in PILOT_CASES.values() for name in cases},
        (),
        causes=PILOT_CAUSES,
    ),
    PUBLISHED_16: Series(
        CASES_16,
        {name for cases in CASES_16.values() for name in cases},
        (),
        causes=CAUSES_16,
    ),
    BEFORE_RETRY: Series(
        MIGRATION_CASES,
        set(MIGRATION_CASES["migration_retry"]),
        (
            "psycopg.errors.DeadlockDetected",
            "0012_ingest.sql",
            "AccessExclusiveLock on relation",
            "ShareLock on transaction",
            "migration_gate_not_held",
        ),
    ),
    PUBLISHED_12: Series(
        CASES,
        {
            CASES["registry"][0],
            CASES["registry"][1],
            *(f"{CASES['names'][0]}[{label}]" for label in ("x", "v", "t", "xvt")),
            *(f"{CASES['agreement_scope'][0]}[{label}]" for label in ("False", "True")),
            CASES["agreement_scope"][1],
        },
        (
            "LockNotAvailable",
            "cannot delete from scalar",
            "NoDataFound",
            "AssertionError",
        ),
    ),
    PUBLISHED_14: Series(
        CASES_14,
        {name for cases in CASES_14.values() for name in cases},
        (
            "overlap_different_entity_conflict",
            "ingestion_effect_mismatch",
            "10000000-0000-4000-8000-000000000002",
            "DID NOT RAISE",
            "overlap_conflict",
            "disjoint_new",
            "identity_cycle",
            "minProperties",
            "unexpected keyword argument 'namespace'",
            "use kind, version and columns in layout",
        ),
    ),
    CAPTURE: Series(
        FILE_CASES,
        set(FILE_CASES["supplied_files"]),
        ("DID NOT RAISE",) * len(FILE_CASES["supplied_files"]),
        external=True,
    ),
}


def outcomes(log, status, old_sha):
    names = re.findall(r"::(test_\w+(?:\[[\w-]+\])?) (PASSED|FAILED)\s+\[", log)
    expected = SERIES[old_sha].names
    assert len(names) == len(expected) and dict(names) == dict.fromkeys(
        expected, status
    ), names
    assert (
        f"{len(expected)} " + ("passed" if status == "PASSED" else "failed") + " in "
        in log
    )
    assert not re.search(r" (?:ERROR|SKIPPED|XFAIL|XPASS)\s+\[", log)
    if status == "FAILED":
        causes = SERIES[old_sha].causes
        if causes:
            # Bind every failure to its own traceback. A missing API, wrong
            # fixture or unrelated failure must not qualify as a reproduction.
            sections = re.split(
                r"^_+ (test_\w+(?:\[[\w-]+\])?) _+\s*$",
                log.split(" short test summary info ")[0],
                flags=re.MULTILINE,
            )
            failures = dict(zip(sections[1::2], sections[2::2], strict=True))
            assert failures.keys() == causes.keys() == expected
            for name, reason in causes.items():
                assert any(
                    reason in line
                    for line in failures[name].splitlines()
                    if line.startswith("E ")
                ), name
        markers = SERIES[old_sha].markers
        for marker in set(markers):
            assert log.count(marker) >= markers.count(marker), marker
    return dict(names)


def compare(old, new, dest):
    starts = [versions(root, False) for root in (old, new)]
    old_sha = starts[0]["product"]
    series = SERIES[old_sha]
    assert starts[1]["product"] not in SERIES
    assert starts[0]["research"] == starts[1]["research"]
    logs = private_directory(dest)
    if any(logs.iterdir()):
        raise FileExistsError("Use an empty private output directory")
    result = {"files": {}, "runs": []}
    if series.causes:
        result["failure_markers"] = series.causes
    with tempfile.TemporaryDirectory(dir=logs) as tmp:
        args = []
        for suffix, tests in series.tests.items():
            name = "test_0513_" + suffix + ".py"
            path = Path(tmp) / name
            source = series.folder(new)
            shutil.copyfile(source / name, path)
            result["files"][name] = checksum(path)
            args.extend(f"{path}::{test}" for test in tests)
        for root, revision, expected in zip(
            (old, new), starts, ("FAILED", "PASSED"), strict=True
        ):
            package = root / "backend/db_v2"
            env, parent = lab_environment(root, logs)
            with tempfile.TemporaryDirectory(dir=parent) as work:
                env.update(
                    PYTHONPATH=os.pathsep.join(map(str, (package / "tests", package))),
                    TMP=work,
                    TEMP=work,
                    ANDROMEDA_DB2_TMP=work,
                )
                logpath = logs / (expected.lower() + ".log")
                with logpath.open("xb") as capture:
                    run = subprocess.run(
                        [
                            sys.executable,
                            "-B",
                            "-m",
                            "pytest",
                            "-p",
                            "no:cacheprovider",
                            "-p",
                            "conftest",
                            "-vv",
                            "--tb=short",
                            *args,
                        ],
                        cwd=package,
                        env=env,
                        stdout=capture,
                        stderr=subprocess.STDOUT,
                        timeout=900,
                        check=False,
                    )
                assert run.returncode == (1 if expected == "FAILED" else 0)
                data = outcomes(logpath.read_text(encoding="utf-8"), expected, old_sha)
                result["runs"].append({"trees": revision, "tests": data})
                print(revision["product"], len(data), expected, flush=True)
    assert starts == [versions(root, False) for root in (old, new)]
    with (logs / "cases.json").open("x", encoding="utf8", newline="\n") as out:
        json.dump(result, out, sort_keys=True, indent=2)
        out.write("\n")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "current", "logs"):
        cli.add_argument(name, type=Path)
    params = cli.parse_args()
    compare(
        params.previous.resolve(strict=True),
        params.current.resolve(strict=True),
        params.logs,
    )
