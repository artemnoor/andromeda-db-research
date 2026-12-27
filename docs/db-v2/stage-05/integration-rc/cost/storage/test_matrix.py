"""Offline checks with fabricated counters only."""

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import matrix


def fixture(n, repeat):
    def tables(releases):
        rows = {
            "portal.release": releases,
            "portal.delta": releases,
            "portal.current_card": n,
            "portal.card": n,
            "cur.document": n,
            "cur.element": n * 94,
        }
        return {
            "database": 10000000,
            "indexes": 10000,
            "tables": {
                name: {
                    "total": value * 100,
                    "index": value * 10,
                    "rows": value,
                    "bytes_per_row": 100,
                }
                for name, value in rows.items()
            },
        }

    actions = [
        "prepare",
        "bind",
        "plan",
        "stage",
        "review",
        "install",
        "repeat",
        "read",
    ]
    return {
        "n": n,
        "sdk": matrix.measure.bench.__version__,
        "migration": "fake",
        "repeat": repeat,
        "postgres": 160012,
        "plan_bytes": 100 * n,
        "document_bytes": 100 * n,
        "vector_candidates": 0,
        "generated_vector_bytes": 0,
        "archive_bytes": 200000,
        "card_bytes": 10 * n,
        "reply_bytes": 20 * n,
        "wal_positions": [10, 20, 30],
        "loaded": tables(n),
        "final": tables(2 * n),
        "projection": {
            "full": {"returned": n, "ns": 100},
            "incremental": {"returned": 1, "ns": 10},
        },
        "events": [
            {"action": a, "wal": 1, "ms": 10, "client_cpu_ms": 1, "client_rss": 100}
            for a in ["provision"] + actions * n + ["edit"] * n + ["backup"]
        ],
    }


class MatrixTests(unittest.TestCase):
    def test_grid(self):
        data = {
            "migration": "fake",
            "failed_runs": [],
            "runs": [fixture(n, i) for n in (1, 10, 30, 100) for i in range(1, 4)],
        }
        summary = matrix.summarize(data)
        self.assertEqual(list(summary), ["1", "10", "30", "100"])
        cases = summary["100"]["sensitivity"]
        self.assertEqual(len(cases), 10)
        self.assertEqual(cases[0]["object_bytes"] - cases[7]["object_bytes"], 15360000)
        self.assertAlmostEqual(
            cases[-1]["month_rub"], cases[0]["month_rub"] * 1.2, places=3
        )
        with self.assertRaises(ValueError):
            matrix.summarize(data | {"failed_runs": [{}]})
        with self.assertRaises(ValueError):
            matrix.summarize(data | {"runs": data["runs"][:-1]})
        data["runs"][-1]["repeat"] = 2
        with self.assertRaises(ValueError):
            matrix.summarize(data)

    def test_invalid_run(self):
        sample = fixture(1, 1)
        for key, value in (
            ("postgres", 160011),
            ("sdk", "x"),
            ("events", []),
            ("document_bytes", 99),
            ("vector_candidates", 1),
            ("generated_vector_bytes", 1),
            ("wal_positions", [10, 20, 19]),
            ("final", sample["loaded"]),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                matrix.validate(sample | {key: value}, 1, 1)

    def test_stale(self):
        conn = Mock()
        conn.execute.side_effect = [
            [("a", 1)],
            [("a", 2)],
            Mock(fetchall=lambda: [("a", 1)]),
        ]
        with self.assertRaises(ValueError):
            matrix.projection(conn, 1, 1)

    def test_failure_is_sanitized(self):
        output = io.StringIO()
        with (
            patch.object(matrix, "observe", side_effect=RuntimeError("private")),
            redirect_stdout(output),
        ):
            self.assertEqual(matrix.main(False), 1)
        data = json.loads(output.getvalue())
        self.assertNotIn("private", output.getvalue())
        self.assertEqual(data["status"], "FAIL")
        self.assertEqual(
            data["failed_runs"], [{"n": 1, "repeat": 1, "error": "RuntimeError"}]
        )


if __name__ == "__main__":
    unittest.main()
