"""Offline checks for calculations and corruption handling. No PostgreSQL."""

import tempfile
from pathlib import Path
from unittest import TestCase, main

import run


def window(ms=1):
    return run.summarize(
        [(i, op, 0, ms, ms, True, "", True) for i, op in enumerate(run.OPS)], 1, 10
    )


class Control(TestCase):
    def test_matrix(self):
        results = {}
        for repeat in range(1, 4):
            for size in (1, 10, 30, 100):
                for rate in (20, 100, 500):
                    key = repeat, size, rate
                    item = {
                        "warmup": window(),
                        "window": window(),
                        "name": str(key),
                        "integrity": True,
                    }
                    if size > 1 and rate == 100:
                        item.update(step=window(2), recovery={"timeout": True})
                    results[key] = item
        profile = {"mode": "full"}
        valid = run.report(profile, results)
        self.assertEqual(len(valid["p95_ratios"]), 51)
        self.assertEqual(valid["status"], "PASS")
        item = results[3, 100, 100]
        item["step"] = window(2.001)
        item["recovery"]["timeout"] = False
        results[1, 10, 500]["window"] = window(301)
        failed = run.report(profile, results)
        self.assertEqual(failed["status"], "FAIL")
        self.assertEqual(failed["s15_failures"], ["(1, 10, 500)"])
        self.assertEqual(
            set(failed["s16_failures"]),
            {
                "(1, 10, 500)-volume",
                "(1, 10, 500)-rate",
                "(1, 10, 500)-baseline",
                "(3, 100, 100)",
                "(3, 100, 100)-step",
            },
        )
        results.pop((2, 10, 20))
        with self.assertRaises(ValueError):
            run.report(profile, results)

    def test_errors(self):
        rows = [
            (0, "card", 0, 1, 1, False, "57014", True),
            (1, "fts", 0, 1, 1, False, "", True),
            (2, "compare", 0, 1, 1, True, "", False),
        ]
        result = run.summarize(rows, 1, 3)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(result["semantic_mismatches"], 1)
        self.assertEqual(result["by_operation"]["card"]["timeouts"], 1)
        self.assertEqual(len(result["failures"]), 3)

    def test_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            folder = out / "r1-u1-q100"
            folder.mkdir()
            run.write(
                folder / "plan.json",
                {"profile": {}, "start": "test", "repeat": 1, "size": 1, "rate": 100},
            )
            run.write(folder / "result.json", {})
            for name in ("resources.json.gz", "requests.csv.gz"):
                (folder / name).write_bytes(b"test")
            run.write(folder / "checksums.json", {p.name: run.sha(p) for p in folder.iterdir()})
            run.cell(out, {}, 1, 100, 1)
            with self.assertRaises(ValueError):
                run.cell(out, {"changed": True}, 1, 100, 1)
            (folder / "requests.csv.gz").write_bytes(b"damaged")
            with self.assertRaises(ValueError):
                run.cell(out, {}, 1, 100, 1)


if __name__ == "__main__":
    main()
