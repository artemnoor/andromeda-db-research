"""Cross-check the current laboratory run against the accepted 05.3.1-R results."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree


def read(directory, name):
    return json.loads((directory / name).read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def semantics(run):
    fields = ("checked", "recomputed", "changed", "deleted", "unchanged", "digest")
    return {name: {key: scenario[key] for key in fields} for name, scenario in run["scenarios"].items()}


def clean_tests(results, accepted):
    xml = ElementTree.parse(results / "research.xml")
    nodes = list(xml.iter("testcase"))
    require(all(node.find(status) is None for node in nodes for status in ("failure", "error", "skipped")),
            "research tests had failures, errors or skips")
    names = {(node.attrib["classname"], node.attrib["name"]) for node in nodes}
    old_names = {(module, name) for module, name, status in accepted["research"]["items"] if status == "passed"}
    require(old_names <= names and len(names) == len(nodes), "an accepted research test is missing or duplicated")
    return {"passed": len(names), "preserved": len(old_names)}


def verify(results, accepted):
    reference = read(accepted, "impact.json")
    original = read(results, "impact.json")
    current = read(results, "impact-current.json")
    sdk = read(results, "sdk.json")
    original_released = sdk["stored_projection"]["impact"]
    current_released = sdk["current_projection"]["impact"]
    require(semantics(original) == semantics(reference) == semantics(original_released), "original scenarios changed")
    require(original["original_digest"] == reference["original_digest"] == original_released["original_digest"],
            "the initial original projection changed")
    require(semantics(current) == semantics(current_released), "current direct and released projections differ")
    require(current["original_digest"] == current_released["original_digest"], "current initial projections differ")
    require((results / "audit.json").read_bytes() == (accepted / "audit.json").read_bytes(),
            "accepted original audit changed")
    require(len(current["scenarios"]) == 12, "not all dependency cases ran")
    require(all(branch["history_equal"] for branch in [sdk["stored_projection"], sdk["current_projection"]]),
            "historical releases changed")
    release_digests = {key: value["semantic_digest"] for key, value in sdk["releases"].items()}
    old_releases = read(accepted, "sdk.json")["releases"]
    require(release_digests == {key: value["semantic_digest"] for key, value in old_releases.items()},
            "accepted release semantics changed before the experimental revocation")
    gate = sdk["revoked_live_gate"]
    require(all(gate[k] for k in ("active_career_blocked", "activation_blocked", "historical_manifest_unchanged",
                                  "refreshed_release_active"))
            and gate["current_state"] == "revoked" and gate["historical_state"] == "reasoned",
            "authoritative withdrawal did not complete")
    stress = sdk["stress"]
    require(stress["all_supply_rollbacks"] == stress["post_restart_supplies"] == len(sdk["imports"])
            and all(entry["replayed"] for entry in sdk["imports"]), "not all imports passed stress")
    tusur = read(results, "tusur-only.json")["imports"]
    require(len(tusur) == 1 and tusur[0]["source"] == "tusur-pe-2023" and tusur[0]["replayed"],
            "the standalone TUSUR import did not replay")
    cases = {}
    for name, scenario in current["scenarios"].items():
        cases[name] = {key: scenario[key] for key in ("checked", "dependency_keys_checked", "unchanged", "timings", "digest")}
        cases[name].update({key: len(scenario[key]) for key in ("recomputed", "changed", "deleted")})
    return {"research": clean_tests(results, read(accepted, "test-identities.json")),
            "audit_sha256": sha256((results / "audit.json").read_bytes()).hexdigest(),
            "original_baseline_pairs": original["baseline_pairs"], "current_baseline_pairs": current["baseline_pairs"],
            "catalog": gate, "stress": stress, "published_initial_digests": release_digests, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--accepted-results", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    summary = verify(args.results, args.accepted_results)
    args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
