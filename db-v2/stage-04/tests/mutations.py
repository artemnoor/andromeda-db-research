"""Distinguish semantic observations, changed error codes, and harness faults."""
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE.parent / "stage-03/validation"
sys.path.insert(0, str(UPSTREAM))
import logical_guards as original
import mutation_testing as upstream


def probe(module, check):
    record = []
    ordinary = upstream.expect_code

    def observe(g, fn, expected, *args, **kwargs):
        try:
            fn(*args, **kwargs)
        except g.GuardError as exc:
            record.append({"expected_code": expected, "actual_code": exc.code, "accepted": False})
        else:
            record.append({"expected_code": expected, "accepted": True})

    upstream.expect_code = observe
    try:
        check(module)
    except AssertionError as exc:
        outcome = "observable_assertion"
        record.append(str(exc))
    except Exception as exc:
        outcome = "tool_or_unclassified_exception"
        record.append(type(exc).__name__ + ": " + str(exc))
    else:
        if any(isinstance(r, dict) and r["accepted"] for r in record):
            outcome = "acceptance_changed"
        elif any(isinstance(r, dict) and r["expected_code"] != r["actual_code"] for r in record):
            outcome = "error_code_only_in_fixture"
        else:
            outcome = "no_observed_change"
    finally:
        upstream.expect_code = ordinary
    return {"outcome": outcome, "observations": record}


def coverage_isolated(g):
    r = upstream.exact_v3(g)
    r["coverage_completeness"] = "partial"
    upstream.expect_code(g, g.validate_seat_aggregate_result, "exact_without_coverage_completeness", r)


def release_isolated(g):
    manifest, release, approval = upstream.release_and_validation(g, required_component_count=2)
    release["status"] = "draft"
    required = ("core.organization", "adm.seat_allocation")
    upstream.expect_code(g, g.activate_release, "release_not_validated", [], release,
                         "public", "ORG-A", "2026-03-01T00:00:00Z", validation=approval,
                         manifest_entries=manifest, required_components=required,
                         component_registry=required)


def main():
    source = (UPSTREAM / "logical_guards.py").read_text(encoding="utf-8")
    result = []
    for mid, label, old, new, check in upstream.MUTATIONS:
        assert old in source
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "logical_guards_mutated.py"
            file.write_text(source.replace(old, new, 1), encoding="utf-8")
            mutant = upstream.load_mutated_module(file, f"lg_stage04_{mid}")
            baseline = probe(original, check)
            observed = probe(mutant, check)
            enhanced = {"M05": coverage_isolated, "M17": release_isolated}.get(mid)
            if enhanced:
                baseline_plus, observed_plus = probe(original, enhanced), probe(mutant, enhanced)
                assert baseline_plus["outcome"] == "no_observed_change"
            else:
                baseline_plus = observed_plus = None
            assert baseline["outcome"] == "no_observed_change", (mid, baseline)
            result.append({"id": mid, "description": label, "upstream_class": upstream.CLASSIFICATIONS[mid],
                           "baseline": baseline, "mutant": observed, "isolated_baseline": baseline_plus,
                           "isolated_mutant": observed_plus})
    counts = dict(Counter((r["isolated_mutant"] or r["mutant"])["outcome"] for r in result))
    data = {"counts": counts, "mutations": result}
    (STAGE / "raw-results/mutation-observability.json").write_text(json.dumps(data, indent=2)+"\n",
                                                                  encoding="utf-8")
    print(counts)


if __name__ == "__main__":
    main()
