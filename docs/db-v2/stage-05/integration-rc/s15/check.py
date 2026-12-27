"""Offline checks for calculations and corruption handling. No PostgreSQL."""

import tempfile
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import MagicMock, Mock, patch

import run


RECOVERY = dict.fromkeys(("timeout", "disconnect", "fast_restart"), True)


def window(ms=1):
    return run.summarize(
        [(i, op, 0, ms, ms, True, "", True) for i, op in enumerate(run.OPS)], 1, 10
    )


class Control(TestCase):
    def test_sampler(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, "psutil") as ps:
            db = MagicMock(pg=Path(tmp), client_pid=42, api_pid=None)
            (db.pg / "postmaster.pid").write_bytes(b"37\n\xc0\xc1\n")
            pg, client, api = Mock(), Mock(), Mock()
            pg.memory_info.return_value.rss = 10
            pg.children.return_value = []
            api.children.return_value = []
            api.cpu_percent.return_value = 15
            client.memory_info.return_value.rss = 123
            api.memory_info.return_value.rss = 234
            ps.Process.side_effect = {37: pg, 42: client, 51: api}.__getitem__
            for pids in (None, [51]):
                db.api_pid = pids
                stop = Mock()
                stop.wait.side_effect = [False, True]
                rows = []
                run.observe(db, stop, rows)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["client_rss_bytes"], 123)
                self.assertEqual(rows[0]["postgres_sum_rss_bytes"], 10)
                if pids:
                    self.assertEqual(rows[0]["api_rss_bytes"], 234)
                else:
                    self.assertEqual(rows[0]["postgres_process_count"], 1)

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
                        item.update(step=window(2), recovery=RECOVERY.copy())
                    results[key] = item
        profile = {"mode": "full"}
        valid = run.report(profile, results)
        self.assertEqual(len(valid["p95_ratios"]), 51)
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
                    incomplete = run.report(profile, results)
                    self.assertEqual(incomplete["status"], "FAIL")
                    self.assertEqual(incomplete["s16_failures"], ["(1, 10, 100)"])
        probe["recovery"] = RECOVERY.copy()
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
        item["recovery"] = {}
        with self.assertRaises(ValueError):
            run.report(profile, results)
        item["recovery"] = RECOVERY.copy()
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
        self.assertEqual(result["ops_per_second"], 1)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(result["semantic_mismatches"], 1)
        self.assertEqual(result["by_operation"]["card"]["timeouts"], 1)
        self.assertCountEqual(
            result["failures"],
            ["card:flow_or_error", "fts:flow_or_error", "compare:flow_or_error", "throughput"],
        )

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
