"""Negative checks for local collection. All logs here are deliberately synthetic."""

import json

import pytest

from collect import checked_logs, passed
from run import artifacts, checksum, versions


def test_reject_mixed_revisions_and_changed_files(tmp_path):
    def make(name, product):
        files = artifacts(name)
        for f in files:
            (tmp_path / f).write_text(
                "" if f.endswith(".err") else "{}", encoding="utf-8"
            )
        data = {
            "trees": {"product": product, "research": "c" * 40, "working": True},
            "files": {f: checksum(tmp_path / f) for f in files},
            "rc": 0,
        }
        (tmp_path / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")

    make("inventory", "a" * 40)
    make("scope", "b" * 40)
    jobs = ["inventory", "scope"]
    with pytest.raises(AssertionError, match="Mixed revisions"):
        checked_logs(tmp_path, jobs, True)
    make("scope", "a" * 40)
    assert checked_logs(tmp_path, jobs, True)[0]["working"] is True
    with pytest.raises(AssertionError):
        checked_logs(tmp_path, jobs, False)
    (tmp_path / artifacts("scope")[0]).write_text("different", encoding="utf-8")
    with pytest.raises(AssertionError):
        checked_logs(tmp_path, jobs, True)


def test_refuse_dirty_tree(monkeypatch, tmp_path):
    def git(_root, *args):
        return "a" * 40 if args[0] == "rev-parse" else " M file"

    monkeypatch.setattr("run.git", git)
    with pytest.raises(RuntimeError, match="Clean product tree required"):
        versions(tmp_path, False)


def test_refuse_skips_duplicates_partial_and_order_drift():
    rows = [
        "test.py::test_a PASSED [ 50%]",
        "test.py::test_b PASSED [100%]",
        "=== 2 passed in 0.1s ===",
    ]
    expected = ["test_a", "test_b"]
    assert passed("\n".join(rows), expected)["tests"] == expected
    for bad in (
        [rows[1], rows[0], rows[2]],
        rows[1:],
        rows[:-1],
        [rows[0], *rows],
        [rows[0], "test.py::test_z SKIPPED [ 33%]", *rows[1:]],
    ):
        with pytest.raises(AssertionError):
            passed("\n".join(bad), expected)
