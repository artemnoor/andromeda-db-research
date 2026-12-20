"""Check that each published comparison rejects incomplete or mislabeled evidence."""

import argparse
from copy import deepcopy
from pathlib import Path

from replay_0012 import (
    BEFORE_RETRY,
    CAPTURE,
    PILOT_17,
    PUBLISHED_12,
    PUBLISHED_14,
    PUBLISHED_16,
)
from verify_pack import SUPPORT, read, result, verify_pair


def samples(report):
    missing = deepcopy(report)
    missing["files"].clear()
    yield "empty file list", missing
    names = deepcopy(report)
    for record in names["runs"]:
        tests = record["tests"]
        tests["unrelated"] = tests.pop(next(iter(tests)))
    yield "simultaneous substitution of a case", names
    digest = deepcopy(report)
    digest["files"][next(iter(digest["files"]))] = "0" * 64
    yield "wrong scenario digest", digest
    extra = deepcopy(report)
    extra["files"]["unrelated.py"] = "0" * 64
    yield "extra file", extra
    swapped = deepcopy(report)
    swapped["runs"].reverse()
    yield "swapped revisions", swapped
    dirty = deepcopy(report)
    dirty["runs"][0]["trees"]["working"] = True
    yield "working copy", dirty
    truncated = deepcopy(report)
    truncated["runs"].pop()
    yield "missing second run", truncated
    if "failure_markers" in report:
        reasons = deepcopy(report)
        reasons["failure_markers"].popitem()
        yield "missing failure marker", reasons


def check(product):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    run = result("run")
    for filename, commit in (
        ("cases.json", PUBLISHED_12),
        ("cases-0014.json", PUBLISHED_14),
        ("cases-files.json", CAPTURE),
        ("cases-migration.json", BEFORE_RETRY),
        ("cases-0016.json", PUBLISHED_16),
        ("cases-pilot.json", PILOT_17),
    ):
        report = read(SUPPORT / filename)
        verify_pair(product, run, commit, report)
        count = 0
        for label, variant in samples(report):
            try:
                verify_pair(product, run, commit, variant)
            except (AssertionError, ValueError):
                count += 1
            else:
                raise AssertionError(f"{filename} accepted {label}")
        assert count == (8 if commit in {PUBLISHED_16, PILOT_17} else 7)
        print(filename, "complete accepted,", count, "incomplete variants rejected")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("product", type=Path)
    check(cli.parse_args().product.resolve(strict=True))
