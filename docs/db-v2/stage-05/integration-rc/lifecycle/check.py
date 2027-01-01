"""Protocol checks, no cluster or external connection."""

from unittest import TestCase, main

from run import ACTIONS, MODES, check_projection, summarize


def fixture():
    return [
        {
            "mode": mode,
            "repeat": n,
            "semantic_sha256": "same",
            "events": {
                action: {"ms": n * (2 if mode == "cold" else 1)} for action in ACTIONS
            },
        }
        for n in range(1, 4)
        for mode in MODES
    ]


class Protocol(TestCase):
    def test_strata(self):
        result = summarize(fixture(), 3)
        for op in ACTIONS:
            self.assertEqual(result[op]["cold"], {"first_ms": 2, "p50_ms": 4, "n": 3})
            self.assertEqual(result[op]["warm"], {"first_ms": 1, "p50_ms": 2, "n": 3})

    def test_missing_operation(self):
        rows = fixture()
        del rows[-1]["events"]["revoke"]
        with self.assertRaises(RuntimeError):
            summarize(rows, 3)

    def test_duplicate_pair(self):
        rows = fixture()
        rows[-1]["repeat"] = 2
        with self.assertRaises(RuntimeError):
            summarize(rows, 3)

    def test_divergence(self):
        rows = fixture()
        rows[0]["semantic_sha256"] = "other"
        with self.assertRaises(RuntimeError):
            summarize(rows, 3)

    def test_basis(self):
        check_projection([("edition", 1, [3], True)], "edition", 3)
        for bad in [
            ("other", 1, [3], True),
            ("edition", 2, [3], True),
            ("edition", 1, [2], True),
            ("edition", 1, [3], False),
        ]:
            with self.assertRaises(RuntimeError):
                check_projection([bad], "edition", 3)


if __name__ == "__main__":
    main()
