"""Offline checks. No external API or database."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import matrix
from traffic import OPS, Oracle, Problem


RECOVERY = dict.fromkeys(("refuse_read", "refuse_publish", "retry_replay_history"), True)


def phase(ms=1):
    rows = [(i, op, 0, ms * 1000, "", 0, 1, True) for i, op in enumerate(OPS)]
    return matrix.summarize(rows, 1, [{"error": ""}], 10)


class Tests(unittest.TestCase):
    def test_pin(self):
        def seed(path, size):
            path.write_bytes(b"fixture")
            digest = matrix.sha(path)
            path.with_suffix(".dump.sha256").write_text(digest)
            return {
                "archive": {"sha256": digest},
                "owners": ["u001"],
                "cards": [{"name": "План"}],
                "releases": ["release"],
                "after_bytes": 7,
            }

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(matrix, "template", side_effect=seed) as create,
        ):
            out = Path(tmp)
            profile = {"programs_per_owner": 1}
            original = matrix.pinned_template(out, 1, profile)
            archive, metadata, digest = original
            self.assertEqual(metadata["cards"][0]["name"], "План")
            self.assertEqual(len(digest), 64)
            self.assertEqual(matrix.pinned_template(out, 1, profile), original)
            with self.assertRaisesRegex(Problem, "invalid_template"):
                matrix.pinned_template(out, 1, dict(profile, workers=4))
            for name in ("seed.json", "seed.dump", "seed.dump.sha256"):
                path = archive.parent / name
                content = path.read_bytes()
                path.write_bytes(b"broken")
                with self.assertRaisesRegex(Problem, "invalid_template"):
                    matrix.pinned_template(out, 1, profile)
                path.write_bytes(content)
            archive.parent.rename(out / "unavailable")
            pending = out / "pending-u1-test"
            pending.mkdir()
            with self.assertRaisesRegex(Problem, "missing_template"):
                matrix.pinned_template(out, 1, profile)
            pending.rename(out / "r1-u1-q20")
            with self.assertRaisesRegex(Problem, "missing_template"):
                matrix.pinned_template(out, 1, profile)
            self.assertEqual(create.call_count, 1)

    def test_matrix(self):
        results = {}
        for repeat in range(1, 4):
            for size in (1, 10, 30, 100):
                for rate in (20, 100, 500):
                    key = (repeat, size, rate)
                    item = {
                        "name": str(key),
                        "integrity": True,
                        "window": phase(),
                        "warmup": phase(),
                    }
                    if rate == 100 and size > 1:
                        item.update(step=phase(2), recovery=RECOVERY.copy())
                    results[key] = item
        profile = {"mode": "full"}
        valid = matrix.report(profile, results)
        self.assertEqual(valid["status"], "PASS")
        probe = results[1, 10, 100]
        for key in RECOVERY:
            for value in (None, 1, "false"):
                with self.subTest(key=key, value=value):
                    probe["recovery"] = RECOVERY.copy()
                    if value is None:
                        del probe["recovery"][key]
                    else:
                        probe["recovery"][key] = value
                    incomplete = matrix.report(profile, results)
                    self.assertEqual(incomplete["status"], "FAIL")
                    self.assertEqual(incomplete["s16_failures"], ["(1, 10, 100)"])
                    self.assertIn(probe["name"], matrix.failures(results.values()))
        probe["recovery"] = RECOVERY.copy()
        self.assertEqual(len(valid["p95_ratios"]), 51)
        results[1, 10, 100]["step"] = phase(2.001)
        results[1, 10, 100]["recovery"]["retry_replay_history"] = False
        results[2, 1, 500]["warmup"]["failures"] = ["publication"]
        results[3, 100, 500]["window"] = phase(301)
        failed = matrix.report(profile, results)
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual(failed["s15_failures"], ["(2, 1, 500)", "(3, 100, 500)"])
        self.assertIn("(1, 10, 100)-step", failed["s16_failures"])
        self.assertIn("(1, 10, 100)", failed["s16_failures"])
        self.assertIn("(3, 100, 500)-volume", failed["s16_failures"])
        self.assertIn("(3, 100, 500)-rate", failed["s16_failures"])
        del results[1, 10, 100]["step"]
        with self.assertRaises(Problem):
            matrix.report(profile, results)

    def test_paired(self):
        results = {
            (1, size, 100): {
                "name": str(size),
                "window": phase(),
                "warmup": phase(),
                "integrity": True,
                "recovery": RECOVERY.copy(),
                "step": phase(),
            }
            for size in (1, 10)
        }
        profile = {"mode": "diagnostic"}
        result = matrix.report(profile, results)
        self.assertEqual(result["status"], "DIAGNOSTIC")
        self.assertEqual(set(result["p95_ratios"]), {"1-step", "10-step", "10-volume"})
        self.assertEqual(matrix.failures(results.values()), {})
        results[1, 10, 100]["step"] = phase(1001)
        self.assertIn("10", matrix.failures(results.values()))
        self.assertEqual(matrix.report(profile, results)["status"], "DIAGNOSTIC")

    def test_oracle(self):
        oracle = Oracle.__new__(Oracle)
        oracle.versions = {"previous": (0, "sha1", {}), "current": (1, "sha2", {})}
        oracle.expected = {"a": {"id": "a", "cohort": 2026}}
        oracle.current = "current"
        client = Mock()
        item = {"id": "a", "cohort": 2026, "release_id": "current", "editorial": None, "plan": None}
        for change in (
            {"cohort": 2024},
            {"release_id": "previous"},
            {"id": "b"},
            {"editorial": {"note": "bad"}},
        ):
            client.call.return_value = (200, dict(item, **change))
            with self.assertRaises(Problem):
                oracle.get(client, "a")
        client.call.return_value = (200, item.copy())
        self.assertEqual(oracle.get(client, "a"), 1)

    def test_comparison(self):
        oracle = Oracle.__new__(Oracle)
        oracle.orgs = ["u001"]
        oracle.size = 1
        oracle.get = Mock(side_effect=[0, 1, 1, 1, 0, 1, 1, 2])
        self.assertEqual(oracle.read(None, 2), (1, 4))
        with self.assertRaises(Problem):
            oracle.read(None, 2)

    def test_omissions(self):
        rows = [(i, op, 0, 1, "", 0, 1, True) for i, op in enumerate(OPS)]
        rows[0] = (0, "card", 1000001, 1000002, "queue_timeout", -1, 0, False)
        result = matrix.summarize(rows, 1, [], 10)
        self.assertEqual(result["errors"], 1)
        self.assertIn("publication", result["failures"])
        self.assertIn("card:flow_or_error", result["failures"])


if __name__ == "__main__":
    unittest.main()
