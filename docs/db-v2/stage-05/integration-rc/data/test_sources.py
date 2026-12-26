"""Serving intake invariants. No live network, database or extra documents required."""

import hashlib
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import acquire
import prepare
import spb_check


class Intake(unittest.TestCase):
    def setUp(self):
        self.by_id = {p["id"]: p for p in prepare.prepare()["programs"]}

    def test_demo_digest_and_scope(self):
        self.assertEqual(len(self.by_id), 8)
        self.assertEqual(self.by_id["nn-rpis-2024"]["admission"], [])
        self.assertIn("44", self.by_id["nn-rpis-2025"]["admission"][0]["statement"])
        self.assertIn("41", self.by_id["nn-pip-2026"]["admission"][0]["statement"])
        self.assertIn("Калужский", self.by_id["bm-pe-2026"]["admission"][0]["statement"])
        self.assertEqual(
            self.by_id["nn-rpis-2025"]["source"]["sha256"],
            "eb7660e33a812d861a2d0cf455b8cbe14d0d1a4acbaa43e0aead9d4de4818a36",
        )

    def test_campaign_identity_and_locator(self):
        catalog = {p["id"]: p for p in prepare.records("programs")}
        rows = list(prepare.plan_rows(catalog, None, None)) + list(prepare.catalog_rows(catalog))
        self.assertEqual(len(rows), 40)
        self.assertEqual(len({x["id"] for x in rows}), 40)
        self.assertEqual(len({x["organization"] for x in rows}), 7)
        self.assertEqual(sum(bool(x["admission"]) for x in rows), 22)
        for row in rows:
            for info in row["admission"]:
                self.assertEqual(row["cohort"], info["year"])
            for source in [row["source"], *(a["source"] for a in row["admission"])]:
                self.assertTrue(source["locator"])
                self.assertTrue(source["url"].startswith("https://"))
                self.assertIsNotNone(datetime.fromisoformat(source["observed_at"]).utcoffset())
                self.assertRegex(source["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual([x["id"] for x in rows if x["campus"] is None and x["organization"]!="spb"], ["tusur-se-2026"])
        routes = [x for x in rows if x["organization"]=="spb"]
        self.assertEqual(len(routes),9)
        self.assertTrue(all(x["campus"] is None for x in routes))
        self.assertEqual({x["route"]["program"] for x in routes},{"spb-development", "spb-se-direction"})
        separate = [x["route"] for x in routes if x["route"]["scope"]=="program"]
        self.assertEqual(len(separate),3)
        self.assertEqual({x["duration_months"] for x in separate},{None,30,36})
        self.assertTrue(all(x["study_form"]=="очно-заочная" and x["delivery_mode"]=="online" for x in separate))
        ids = {x["id"] for x in rows}
        self.assertNotIn("bm-ivt-2026", ids)
        self.assertTrue({"bm-ivt-2023", "bm-ivt-2024", "bm-ivt-2025"}.issubset(ids))
        self.assertEqual([x["id"] for x in rows if x["cohort"] is None], ["it-ai360-unknown"])
        self.assertEqual([x["admission"] for x in rows if x["coverage"] == "outline"], [[]])

    def test_frozen_corpus_identity(self):
        audit = json.loads((prepare.LAB / "remediation/results/audit.json").read_bytes())
        metrics = Counter(m["status"] for row in audit["totals"] for m in row["metrics"].values())
        self.assertEqual(metrics, {"equal": 302, "incomplete": 94})
        catalog = {p["id"]: p for p in prepare.records("programs")}
        recorded = {(x["document"], x["cohort"]) for x in audit["metrics"]}
        current = {(x["source"]["id"], x["cohort"]) for x in prepare.plan_rows(catalog, None, None)}
        self.assertEqual(
            current - recorded,
            {(f"tusur-pe-{y}", y) for y in (2020, 2021, 2023)} | {("tusur-econ-2023", 2023)},
        )
        self.assertFalse(recorded - current)

    def test_independent_admissions_crosswalk(self):
        control = json.loads((HERE.parent / "independent/spb.json").read_bytes())
        parsed = json.loads((HERE / "polytechnic.json").read_bytes())
        self.assertEqual(control["minimum_per_exam"], parsed["minimum"])
        self.assertIsNone(control["mode_of_study"])
        self.assertIsNone(control["year_in_table"])
        vocabulary = {
            "Математика": "mathematics",
            "Физика": "physics",
            "Русский язык": "Russian",
            "Информатика": "informatics",
            "Элементы высшей математики": "higher mathematics elements",
            "Информационные технологии": "IT",
            "Основы непрерывного образования": "continuing education fundamentals",
        }
        scopes = {
            None: "se",
            "prior higher education 2.5 years": "vo",
            "prior vocational education 3 years": "spo",
            "online accelerated without stated length": "online",
        }
        self.assertEqual({row.get("scope") for row in control["rows"]}, set(scopes))
        for row in control["rows"]:
            key = scopes[row.get("scope")]
            route = parsed["routes"][key]
            self.assertEqual(row["code"], "09.03.04" if key == "se" else "09.03.04_03")
            self.assertEqual(row["professional"], [vocabulary[x] for x in route["professional"]])
            school = route["school"]
            if school is None:
                self.assertIsNone(row["general"])
            else:
                options = [vocabulary[x] for x in school[1]]
                self.assertEqual(
                    row["general"],
                    [
                        vocabulary[school[0]],
                        options if len(options) > 1 else options[0],
                        vocabulary[school[2]],
                    ],
                )

    def test_control_all_routes(self):
        for year, totals in [(2025, (4, 5, 14)), (2026, (5, 7, 22))]:
            cards = [c for c in prepare.polytechnic_rows() if c["cohort"] == year]
            stats = spb_check.check_cards(cards, year)
            self.assertEqual((stats["cards"], stats["rows"], stats["subjects"]), totals)
            self.assertEqual(stats["known"], totals[-1])
            with self.assertRaises(ValueError):
                spb_check.check_cards(cards[:-1], year)

    def test_reject_crossed_inputs(self):
        for field in (
            "minimum",
            "funding",
            "basis",
            "slot",
            "subject",
            "form",
            "code",
            "order",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                cards = [c for c in prepare.polytechnic_rows() if c["cohort"] == 2025]
                statement = cards[0]["admission"][0]
                if field == "form":
                    statement["statement"] = "Очно-заочная" + statement["statement"][5:]
                elif field == "code":
                    cards[1]["source"]["locator"] = cards[1]["source"]["locator"].replace(
                        "09.03.04", "09.03.04_03"
                    )
                elif field == "order":
                    statement["exams"].reverse()
                else:
                    cards[1]["admission"][0]["exams"][0][field] = None
                spb_check.check_cards(cards, 2025)

    def test_admission_boundaries(self):
        catalog = {p["id"]: p for p in prepare.records("programs")}
        rows = list(prepare.plan_rows(catalog, None, None)) + list(prepare.catalog_rows(catalog))
        admissions = {r["id"]: r["admission"] for r in rows if r["admission"]}
        self.assertNotIn("nn-rpis-2026", admissions)
        self.assertEqual(
            {admissions["nn-rpis-2025"][0]["exams"][i]["applicability"] for i in range(4)},
            {"limited"},
        )
        for key in ("bm-pe-2026", "bm-ai-2026"):
            self.assertEqual([x["minimum"] for x in admissions[key][0]["exams"]], [40, 40, 41, 46])
            self.assertTrue(all(x["slot"] is None for x in admissions[key][0]["exams"]))
        for key, scores in [
            ("rudn-ai-2026", [65] * 4 + [42, 45, 46, 41]),
            ("rudn-pi-2026", [40, 40, 46, 41] * 2),
        ]:
            tests = admissions[key][0]["exams"]
            self.assertEqual(
                [(x["funding"], x["minimum"]) for x in tests],
                list(zip(["Б"] * 4 + ["К"] * 4, scores, strict=True)),
            )
        for item in admissions["it-ai360-2026"]:
            self.assertEqual([x["minimum"] for x in item["exams"]], [75, 75, 60])
            self.assertEqual([x["applicability"] for x in item["exams"][:2]], ["conflicting"] * 2)
        unknown = [
            k
            for k, entries in admissions.items()
            for e in entries
            for t in e["exams"]
            if t["minimum_state"] == "unknown"
        ]
        self.assertCountEqual(unknown, ["tsu-se-ru-2026"] * 3 + ["tusur-se-2026"] * 3)

    def test_no_partial_inputs(self):
        with self.assertRaises(ValueError):
            prepare.prepare(Path("raw"))
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(FileNotFoundError):
            prepare.prepare(Path(tmp), Path(tmp))

    def test_damaged_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            (target / "damaged.pdf").write_bytes(b"edited")
            doc = {
                "id": "damaged",
                "ext": "pdf",
                "sha256": hashlib.sha256(b"original").hexdigest(),
            }
            with (
                patch.object(prepare, "delivery_documents", return_value=[doc]),
                self.assertRaisesRegex(ValueError, "expected"),
            ):
                prepare.prepare(target, target)

    def test_acquisition_contract(self):
        self.assertEqual(len(list(acquire.manifest())), 32)
        self.assertEqual(len(list(acquire.manifest(research=True))), 393)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            item = (
                "raw",
                "test.pdf",
                "https://example.test",
                hashlib.sha256(b"one").hexdigest(),
            )
            self.assertEqual(acquire.obtain(item, target, {"raw": None}, False), "absent")
            output = target / "raw/test.pdf"
            output.write_bytes(b"two")
            self.assertEqual(acquire.obtain(item, target, {"raw": None}, False), "digest_mismatch")
            self.assertEqual(output.read_bytes(), b"two")
            with self.assertRaises(ValueError):
                acquire.obtain(("raw", "../test.pdf", "", ""), target, {"raw": None}, False)

    def test_reacquisition_does_not_change_pins(self):
        report = json.loads((HERE / "reacquisition.json").read_bytes())
        self.assertEqual(
            {x["document"]: x["pinned"] for x in report},
            {x["id"]: x["sha256"] for x in prepare.delivery_documents()},
        )
        for row in report:
            if "observed" in row:
                self.assertEqual(row["observed"] == row["pinned"], row["status"] == "exact")
                self.assertIsNotNone(re.fullmatch(r"[a-f0-9]{64}", row["observed"]))


if __name__ == "__main__":
    unittest.main()
