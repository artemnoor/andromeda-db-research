"""Cross-check the exported upgrade journals without credentials or a running server."""

from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from runpy import run_path

RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]
COMMITS = {
    "0.3.0.dev10": "2ce3966f9b9c5c44b888082d667a570022b84d96",
    "0.3.0.dev11": "a7c11392fc5bf749ede102a0c50358064ba52855",
}


def fingerprint(tables):
    payload = json.dumps(tables, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def verify(path, revision, version):
    report = json.loads(path.read_bytes())
    assert (
        report["source_revision"] == revision
        and report["target_revision"] == RELEASE.head
    )
    assert report["status"] == "PASS" and report["sdk"] == RELEASE.sdk
    steps = report["observations"]
    assert len(steps) == 8 and all(
        s["expected"] and s["passed"] and s["seconds"] > 0 for s in steps
    )
    first, source, recovered, aborted, upgrade, catalog, back, shadow = [
        s["observed"] for s in steps
    ]
    assert first["migration"] == {"version": version, "head": revision}
    assert first["commit"] == COMMITS[version] and first["version"] == version
    assert report["postgresql"] == "16.12"
    for name in ("install.py", "client.py", "upgrade.py"):
        normalized = Path(__file__).with_name(name).read_bytes().replace(b"\r\n", b"\n")
        assert report["files"][name] == hashlib.sha256(normalized).hexdigest()
    base = source["snapshot"]
    assert source["schema"] == revision
    assert (
        base["count"] == {"0023_adm_disclosure": 140, "0024_curriculum": 160}[revision]
    )
    assert fingerprint(base["tables"]) == base["sha256"]
    assert len(base["tables"]) == base["count"] == upgrade["unchanged_tables"]
    assert source["answers"]["bmstu"]["entries"] == 1479
    assert base["tables"]["ext.ext_adm_catalog_v1"][0] > 0
    for section in source["answers"].values():
        for key, value in section.items():
            if key.endswith("_sha256"):
                assert len(bytes.fromhex(value)) == 32
    assert source["answers"]["synthetic_admission"]["conflict"] == "key_conflict"
    assert ("nngu_excerpt" in source["answers"]) == (revision == "0024_curriculum")
    assert recovered["backup"]["sha256"] == recovered["restore"]["sha256"]
    assert recovered["backup"]["bytes"] > 0 and recovered["restore"]["seconds"] > 0
    assert (
        recovered["restore"]["schema"] == revision
        and aborted["interrupted_after"] == "0025_portal"
    )
    restored = recovered["comparison"]
    updated = upgrade["comparison"]
    assert restored == aborted["comparison"] == back
    assert restored["schema"] == revision and restored["sha256"] == base["sha256"]
    assert not set(base["tables"]).intersection(upgrade["added"])
    assert upgrade["added"]["ext.pre_registry_usage"][0] > 0
    union = {**base["tables"], **upgrade["added"]}
    expected = json.loads(
        (Path(__file__).resolve().parents[1] / "tables.json").read_bytes()
    )
    assert len(set(expected)) == len(expected) == RELEASE.tables
    assert set(union) == set(expected) | {
        "ext.ext_adm_catalog_v1",
        "ext.ext_adm_outcome_v1",
    }
    assert fingerprint(union) == updated["sha256"]
    assert updated["schema"] == shadow["schema"] == RELEASE.head
    assert updated["tables"] == shadow["tables"] == len(union)
    assert catalog["comparison"] == shadow and updated["sha256"] != shadow["sha256"]
    assert catalog["catalog"]["v1_records"] == 17936
    assert (
        catalog["catalog"]["programs"] > 0 and catalog["catalog"]["organizations"] > 1
    )
    assert "portal.exam" in union and "portal.plan_projection" in union
    for item in (restored, updated, shadow):
        assert item["sdk_answers_equal"] and item["replay_unchanged"]
    print(revision, version, base["count"], "->", updated["tables"], "PASS")
    return report


def negative_controls(report):
    """Verify that mismatched source, added table, client and commit are rejected."""
    data = json.loads(json.dumps(report))
    steps = [v["observed"] for v in data["observations"]]
    mutations = [
        (steps[1]["snapshot"]["tables"]["ext.ext_adm_catalog_v1"], 1, "0" * 64),
        (steps[4]["added"]["portal.exam"], 0, 5),
        (steps[6], "sdk_answers_equal", False),
        (steps[0], "commit", "f" * 40),
    ]
    with tempfile.TemporaryDirectory() as work:
        target = Path(work) / "inconsistent.json"
        for obj, key, value in mutations:
            previous = obj[key]
            obj[key] = value
            target.write_text(json.dumps(data), encoding="utf-8")
            try:
                verify(target, data["source_revision"], steps[0]["version"])
            except AssertionError:
                pass
            else:
                raise RuntimeError("Inconsistent journal accepted")
            obj[key] = previous
    print(report["source_revision"], "negative controls rejected:", len(mutations))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reports", type=Path)
    folder = cli.parse_args().reports
    old = verify(
        folder / "0023_adm_disclosure.json", "0023_adm_disclosure", "0.3.0.dev10"
    )
    newer = verify(folder / "0024_curriculum.json", "0024_curriculum", "0.3.0.dev11")
    assert (
        old["files"] == newer["files"] and old["product_head"] == newer["product_head"]
    )
    assert old["sdk"] == newer["sdk"]
    negative_controls(old)
    negative_controls(newer)
