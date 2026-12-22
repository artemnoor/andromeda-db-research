"""Reconcile the pinned 2026 rules and exercise their bounded DB 2.0 projections."""

import argparse
import json
import os
import re
import sys
import tempfile
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

import psycopg
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "05-02-07-adm"
backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests"), str(PRIOR)]
from andromeda_db2 import __version__
from check import exam_id
from conftest import template_cluster
from helpers import DisposableCluster
from integration import new_case_database, scope_guard
from test_adm import Lab, application, manifest, u
from test_adm_0019 import record

CODE = re.compile(r"\b\d{2}\.\d{2}\.\d{2}\b")
MAT_ICT = "математика в информационно-коммуникационных технологиях"
MAT_ENG = "математика в инженерных науках"
MAT_ECO = "математика в эко- и биотехнологиях"
RUSSIAN = "русский язык"
DRAWING = "рисунок и композиция"
GROUPS = (
    (MAT_ICT, "информационные технологии", (
        "01.03.02", "02.03.03", "09.03.01", "09.03.02", "09.03.03", "09.03.04", "10.03.01",
        "11.03.02", "11.03.03", "15.03.04", "15.03.06", "24.03.02", "27.03.04", "27.03.05",
    )),
    (MAT_ENG, "физика в инженерных науках", ("03.03.02", "12.03.03", "12.03.05", "16.03.01")),
    (MAT_ICT, "физика в инженерных науках", ("12.03.01", "13.03.02")),
    (MAT_ECO, "химия в эко- и биотехнологиях", ("04.03.01", "18.03.01", "18.03.02", "19.03.01")),
    (MAT_ECO, "биология в эко- и биотехнологиях", ("05.03.06", "12.03.04")),
    (MAT_ICT, "общество и право", ("38.03.05",)),
    (MAT_ICT, "английский язык в гуманитарных и экономических науках", ("45.03.04",)),
    ("литература для визуального искусства", DRAWING, ("54.03.01",)),
)


def pinned_documents(registry, current, previous):
    results = {}
    for key, document in registry["documents"].items():
        file = current / document["file"]
        if not file.exists():
            file = previous / document["file"]
        raw = file.read_bytes()
        if sha256(raw).hexdigest() != document["sha256"]:
            raise ValueError(f"Different source edition: {document['file']}")
        results[key] = raw
    return results


def html_soup(raw):
    return BeautifulSoup(raw, "html.parser")


def rows(table):
    for tr in table.select("tr")[1:]:
        yield tuple(" ".join(cell.stripped_strings) for cell in tr.find_all(["td", "th"], recursive=False))


def web_exam_slots(raw):
    result = {}
    table = html_soup(raw).select("table")[1]
    for row in rows(table):
        code = CODE.search(row[0]).group()
        assert code not in result and len(row) == 5
        subjects = tuple(re.sub(r"^вступительное испытание [1-9]\s+", "", text.lower()) for text in row[2:])
        if code == "54.03.01":
            assert DRAWING in subjects[1]
            subjects = subjects[0], DRAWING, subjects[2]
        result[code] = subjects
    return result


def itmo_facts(documents, readings, previous):
    web = web_exam_slots(documents["itmo-html-exams"])
    annex_pages = {
        code: int(page) for page, codes in readings["itmo_appendix7_by_physical_page"].items() for code in codes
    }
    signed = {code: (one, two, RUSSIAN) for one, two, codes in GROUPS for code in codes}
    old = {r["code"] for r in previous["unmapped_routes"] if r["source"] == "itmo-exams"}
    assert len(annex_pages) == 29 and annex_pages.keys() == signed.keys()
    assert len(old) == 28 and old == web.keys()
    conflicts = {code for code, slots in web.items() if slots != signed[code]}
    assert conflicts == {"12.03.01", "13.03.02"}
    assert all(web[code][0] == signed[code][0] and web[code][2] == RUSSIAN for code in conflicts)
    assert all(web[code][1] == "информационные технологии" for code in conflicts)
    extra = readings["itmo_extra_row"]
    assert signed.keys() - web.keys() == {extra["code"]}
    assert tuple(s.lower() for s in extra["profile_exams"]) == signed[extra["code"]][:2]
    assert annex_pages[extra["code"]] == extra["physical_page"]
    minima = readings["itmo_minima"]
    thresholds = html_soup(documents["itmo-html-minima"])
    tables = [
        {a.removeprefix("Общеобразовательный предмет ").lower():
         int(b.removeprefix("Минимальное количество баллов ")) for a, b in rows(t)}
        for t in thresholds.select("table")
    ]
    assert all(t[RUSSIAN] == minima["russian"] == 60 for t in tables)
    assert "Компьютерные технологии" in thresholds.get_text(" ", strip=True)
    assert tables[0]["математика"] == 60 and tables[1]["математика"] == 75
    known_minima = {RUSSIAN: minima["russian"], DRAWING: minima["drawing_and_composition"]}
    routes = [
        {
            "code": code,
            "physical_pdf_page": annex_pages[code],
            "web_comparison": "different_exam_2" if code in conflicts else "equal" if code in web else "absent",
            "web_exam_2_if_different": web[code][1] if code in conflicts else None,
            "slots": [{"subject": subject, "minimum": known_minima.get(subject)} for subject in subjects],
            "status": "incomplete_rule",
        } for code, subjects in signed.items()
    ]
    unknown = sum(slot["minimum"] is None for r in routes for slot in r["slots"])
    assert unknown == 57 and sum(any(s["minimum"] == 60 and s["subject"] == RUSSIAN for s in r["slots"])
                                for r in routes) == 29
    return {
        "matched_previous_spo_routes": len(old),
        "exact_exam_list_matches": len(old) - len(conflicts),
        "signed_spo_routes": len(routes),
        "additional_signed_code": extra["code"],
        "exam_list_conflicts": sorted(conflicts),
        "unknown_professional_minima": unknown,
        "scope": "Annex 7, eligible corresponding SPO, bachelor's, budget or paid Russian nationals as specified",
        "spo_admission_routes_ready": 0,
        "routes": sorted(routes, key=lambda route: route["code"]),
        "separate_holds": [
            {"scope": "01.03.02 EGE outside Computer Technologies with non-Russian scores 60–74",
             "status": "threshold_scope_conflict", "signed_direction_threshold": 75, "general_html_threshold": 60},
            {"scope": "v2.0 §12 cross-reference",
             "status": "wrong_appendix_reference", "cited": 2, "verified_2026_minima_appear_in": 3},
        ],
    }


def unn_facts(documents, readings, previous):
    founder = html_soup(documents["unn-affiliation"]).select_one('[itemprop="nameUchred"]')
    assert "Министерства науки и высшего образования Российской Федерации" in founder.get_text(" ", strip=True)
    route = next(r for r in previous["source_revisions"] if r["code"] == "04.05.01")
    assert (route["initial_location"], route["standalone_location"]) == ("page 50", "page 2")
    floor = readings["unn_founder_minima_2026_27"]
    expressions = [
        [[(subject, max(minimum, floor[subject])) for subject, minimum in slot] for slot in item]
        for item in (route["initial_slots"], route["standalone_slots"])
    ]
    published = [next(value for group in route[key] for subject, value in group if subject == "физика")
                 for key in ("initial_slots", "standalone_slots")]
    assert expressions[0] == expressions[1] and published == [40, 41]
    return {
        "code": route["code"],
        "channel": "EGE",
        "education_basis": "СОО",
        "year": 2026,
        "raw_local_physics_minima": published,
        "founder_minimum": floor["физика"],
        "verified_effective_physics_minimum": 41,
        "same_effective_expression_for_both_pinned_local_versions": True,
        "local_edition_lineage_confirmed": False,
        "items": expressions[0],
    }


def scoped_catalog(lab, facts, binding):
    doc = manifest(lab.org)
    doc["title"] = "Source review " + facts["code"]
    for proof in doc["proofs"]:
        proof["corpus"] = binding
    return doc


def unn_boundary(template, facts, binding):
    with ExitStack() as stack:
        db = new_case_database(template, "andromeda_db2_test_adm5210_unn")
        lab = Lab(db, stack)
        doc = scoped_catalog(lab, facts, binding)
        doc["level"] = "specialist"
        parts = facts["items"]
        doc["exams"] = [{"id": exam_id(label), "subject": label, "channel": "EGE"}
                        for label in sorted({subject for group in parts for subject, _ in group})]
        doc["slots"] = [
            {"pool": u(pool), "slot": slot, "exam": exam_id(subject), "minimum": minimum, "priority": slot}
            for pool in (6, 7) for slot, group in enumerate(parts, 1) for subject, minimum in group
        ]
        lab.setup(doc)
        required = {"химия": 40, "русский язык": 40}
        cases = {u(510 + i): score for i, score in enumerate((39, 40, 41, 42))}
        for position, (person, score) in enumerate(cases.items(), 1):
            number = 509 + position
            row = application(number, 6, 40)
            assert row["person"] == person
            row["preferences"][0]["bonus"] = 0
            row["scores"] = [
                {"exam": exam_id(label), "score": score if label == "физика" else required[label]}
                if label in required or label == "физика" else
                {"exam": exam_id(label), "score": None, "state": "not_taken"}
                for group in parts for label, _ in group
            ]
            assert lab.packet(row, position, position - 1)["status"] == "accepted"
        lab.seal(40, len(cases), len(cases))
        lab.seal(41, 0, len(cases) + 1)
        answers = lab.editor.read("snapshot")["input"]["admissions"]
        assert len(answers) == len(cases)
        result = {str(cases[row[1]]): row[-1] for row in answers}
        assert result == {"39": "below_minimum", "40": "below_minimum", "41": "eligible", "42": "eligible"}
        return result


def incomplete_spo_guard(template, rule, binding, index):
    with ExitStack() as stack:
        db = new_case_database(template, f"andromeda_db2_test_adm5210_spo_{index}")
        lab = Lab(db, stack)
        doc = scoped_catalog(lab, rule, binding)
        doc["unresolved"] = [f"spo:{rule['code']}:{slot['subject']}" for slot in rule["slots"] if slot["minimum"] is None]
        try:
            lab.setup(doc)
        except psycopg.errors.InvalidParameterValue as exc:
            assert "unresolved_catalog" in str(exc)
        else:
            raise AssertionError("A partial SPO catalog became operational")
        with db.admin() as conn:
            assert conn.execute("SELECT count(*) FROM adm.campaign").fetchone()[0] == 0
        return {"code": rule["code"], "status": "unresolved_catalog", "published_adm_campaigns": 0}


def reviewed_transfer(template, binding):
    with ExitStack() as stack:
        db = new_case_database(template, "andromeda_db2_test_adm5210_transfer")
        lab = Lab(db, stack)
        doc = scoped_catalog(lab, {"code": "ITMO §104 synthetic"}, binding)
        doc["resources"].append({"id": u(9), "kind": "seat", "reusable": True, "capacity": 0})
        doc["pools"][1]["fund"] = u(9)
        doc["allocations"].append({"id": u(18), "fund": u(9), "quantity": 0, "state": "known",
                                   "semantics": "pool_capacity", "locator": "synthetic.main"})
        doc["relations"] = [{"a": u(8), "b": u(18), "kind": "disjoint"}]
        lab.setup(doc)
        before = lab.reader.read("balance")
        step = {"phase": 1, "from": u(3), "to": u(9), "units": 1}
        try:
            record(lab, "transfer_batch", steps=[step, {**step, "phase": 2}])
        except psycopg.errors.CheckViolation:
            assert lab.reader.read("balance") == before
        else:
            raise AssertionError("Capacity was copied from an empty fund")
        record(lab, "transfer_batch", steps=[step])
        funds = lab.reader.read("balance")["funds"]
        assert [row["capacity"] for row in funds] == [0, 1]
        assert sum(row["used"] for row in funds) == 0
        return {"approved_transfer_conserved_one_place": True, "over_transfer_rolled_back": True}


def main(current, previous):
    texts = (HERE / "sources.json").read_bytes()
    registry = json.loads(texts)
    source_bytes = pinned_documents(registry, current, previous)
    earlier = json.loads((PRIOR / "corpus.json").read_bytes())
    itmo = itmo_facts(source_bytes, registry["manual_readings"], earlier)
    unn = unn_facts(source_bytes, registry["manual_readings"], earlier)
    binding = sha256(texts).hexdigest()
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"], prefix="adm5210-rules-") as work:
        cluster = DisposableCluster(Path(work))
        try:
            cluster.start()
            template = template_cluster.__wrapped__(cluster)
            db_unn = unn_boundary(template, unn, binding)
            codes = {"01.03.02", "12.03.01", "13.03.02", "15.03.04", "54.03.01"}
            gates = [incomplete_spo_guard(template, rule, binding, index)
                     for index, rule in enumerate(itmo["routes"]) if rule["code"] in codes]
            transfer = reviewed_transfer(template, binding)
            with ExitStack() as stack:
                scope = scope_guard(new_case_database(template, "andromeda_db2_test_adm5210_policy"), stack)
        finally:
            cluster.stop()
    return {"package": __version__, "pinned_sources": len(source_bytes), "unn_ege": unn,
            "itmo_spo": itmo,
            "db2": {"unn_physics_score_results": db_unn, "itmo_partial_catalog_denials": gates,
                    "itmo_synthetic_reviewed_transfer": transfer, "unsupported_joint_floor": scope}}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions for the campaign verification")
    parser = argparse.ArgumentParser()
    parser.add_argument("sources", type=Path)
    parser.add_argument("prior_sources", type=Path)
    args = parser.parse_args()
    print(json.dumps(main(args.sources, args.prior_sources), ensure_ascii=False, indent=2))
