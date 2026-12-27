"""Offline checks for grid completeness, version separation and the S17 budget."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from runpy import run_path

import estimate

HERE = Path(__file__).parent
RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]
PILOT = HERE / "pilot.json"
HEAD = {"sdk": RELEASE.sdk, "migration": RELEASE.head}


class Input:
    def __init__(self, value):
        self.value = value

    def read_bytes(self):
        return json.dumps(self.value).encode()


def synthetic():
    # Fabricated observations based on the public pilot structure, never measurements.
    data = json.loads(PILOT.read_bytes())
    for row in data["runs"]:
        row.update(HEAD)
        for event in row["events"]:
            event["ms"] = 2 if row["n"] == 10 and event["action"] == "edit" else 1
    return Input(data)


def scale(n, repeats=100):
    return Input(
        {
            **HEAD,
            "universities": n,
            "postgres": "16.12",
            "status": "PASS",
            "profile": "synthetic",
            "seed_sha256": estimate.digest(HERE.parent / "scale/seed.py"),
            "counts": {
                "portal.card": 152 * n,
                "cur.document": 551 * n,
                "cur.element": 14165 * n,
            },
            "database_bytes": {"final": 1000},
            "import_seconds": 1,
            "audit_seconds": 1,
            "wal_bytes": {"import": 300, "mixed_and_audit": 100},
            "parallel": {
                "errors": 0,
                "history": "PASS",
                "wall_seconds": 1,
                "operations": {
                    k: {"n": repeats} for k in ("publish", "card", "search")
                },
            },
        }
    )


def estimate_json(batch, files, full=False):
    output = io.StringIO()
    with redirect_stdout(output):
        estimate.main(batch, files, require_full=full)
    return json.loads(output.getvalue())


class Contract(unittest.TestCase):
    def test_exact_pilot_only(self):
        self.assertEqual(
            estimate_json(PILOT, []), json.loads((HERE / "sample.json").read_bytes())
        )
        with self.assertRaises(ValueError):
            estimate_json(Input(json.loads(PILOT.read_bytes())), [])
        with self.assertRaises(ValueError):
            estimate_json(PILOT, [scale(2)])
        with self.assertRaises(ValueError):
            estimate_json(PILOT, [], True)

    def test_partial_never_satisfies_gate(self):
        for sizes, missing in (([], [2, 5, 10, 30]), ([10], [2, 5, 30])):
            files = [scale(n) for n in sizes]
            partial = estimate_json(synthetic(), files)
            self.assertEqual(partial["scale_status"], "PARTIAL")
            self.assertEqual(partial["scale_missing"], missing)
            with self.assertRaises(ValueError):
                estimate_json(synthetic(), files, True)

    def test_full_grid_does_not_override_time_or_cost(self):
        result = estimate_json(synthetic(), [scale(n) for n in estimate.GRID], True)
        self.assertEqual(result["scale_status"], "PASS")
        self.assertEqual(result["scale_missing"], [])
        self.assertEqual(result["comparison"]["total_cost_status"], "PARTIAL")
        self.assertEqual(
            result["comparison"]["server_time"]["edit"]["server_time_120pct"], "above"
        )

    def test_wrong_repeats_duplicates_and_release(self):
        for timings in ([scale(n, 2) for n in estimate.GRID], [scale(2)] * 4):
            with self.assertRaises(ValueError):
                estimate_json(synthetic(), timings, True)
        data = synthetic()
        data.value["runs"][1]["sdk"] = "0.4.0rc1"
        with self.assertRaises(ValueError):
            estimate_json(data, [])

    def test_invalid_counters(self):
        for v in (-1, float("nan"), float("inf"), True):
            data = synthetic()
            data.value["runs"][2]["events"][0]["ms"] = v
            with self.assertRaises(ValueError):
                estimate_json(data, [])


if __name__ == "__main__":
    unittest.main()
