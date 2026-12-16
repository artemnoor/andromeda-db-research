"""Contract controls for canonical evidence, history, and release closure."""
import json
from pathlib import Path
import sys

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE.parent / "stage-03"
sys.path[:0] = [str(UPSTREAM / "validation"), str(UPSTREAM / "tests")]
import logical_guards as g
from stage031_helpers import make_manifest_entry, make_receipt, make_release, make_validation

AT = "2026-06-02T00:00:00Z"
REQUIRED = ("core.organization", "adm.seat_allocation")


def strict_receipt(receipt, canonical_reader):
    if not callable(canonical_reader):
        raise ValueError("canonical reader required")
    return g.validate_accepted_fact_receipt(receipt, canonical_reader=canonical_reader)


def strict_activation(release, manifest, validation):
    return g.activate_release([], release, "public", "ORG-A", AT, validation=validation,
                              manifest_entries=manifest, required_components=REQUIRED,
                              component_registry=REQUIRED)


def historical_value(rows, valid_on, knowledge_at):
    if knowledge_at is None:
        raise ValueError("knowledge time required")
    return g.bitemporal_value_at(rows, valid_on, knowledge_at)


def check(function, *args):
    try:
        result = function(*args)
    except g.GuardError as exc:
        return {"rejected": exc.code}
    except ValueError as exc:
        return {"rejected": str(exc)}
    return {"accepted": True, "status": result.get("status") if isinstance(result, dict) else None}


def run():
    receipt = make_receipt(canonical_target_ref="missing", canonical_version_ref="missing")
    one = [make_manifest_entry()]
    incomplete = make_release(entries=one)
    reviewed = make_validation(incomplete, entries=one, required_components=())
    future = [{"id": "future", "value": 7, "status": "accepted",
               "valid_from": "2026-01-01", "valid_to": "2027-01-01",
               "recorded_at": "2026-06-05T00:00:00Z"}]
    result = {
        "receipt_without_reader": {"baseline": check(g.validate_accepted_fact_receipt, receipt),
                                   "strict": check(strict_receipt, receipt, None),
                                   "missing_canonical": check(strict_receipt, receipt, lambda *_: None)},
        "manifest_without_policy": {
            "baseline": check(lambda: g.activate_release([], incomplete, "public", "ORG-A", AT,
                                                         validation=reviewed, manifest_entries=one)),
            "strict": check(strict_activation, incomplete, one, reviewed)},
        "knowledge_time": {"baseline": check(g.value_at, future, "2026-06-01"),
                           "strict_missing": check(historical_value, future, "2026-06-01", None),
                           "strict_before_record": check(historical_value, future, "2026-06-01", AT)},
    }
    assert result["receipt_without_reader"]["baseline"]["accepted"]
    assert result["manifest_without_policy"]["baseline"]["accepted"]
    assert result["manifest_without_policy"]["strict"]["rejected"] == "manifest_incomplete"
    assert result["knowledge_time"]["strict_before_record"]["status"] == "unknown"
    (STAGE / "raw-results/contract-controls.json").write_text(json.dumps(result, indent=2)+"\n",
                                                              encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    run()
