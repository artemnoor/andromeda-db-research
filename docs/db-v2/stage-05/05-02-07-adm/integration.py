"""Project real exam requirements into isolated DB 2.0 campaigns."""

import json
import os
import sys
import tempfile
from contextlib import ExitStack
from datetime import date
from hashlib import sha256
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(backend), str(backend / "tests")]
from andromeda_db2 import __version__
from check import exam_id
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster, clone_from_template
from test_adm import Lab, application, manifest, u
from test_adm_0019 import mandate, record


def run_case(db, stack, route, state, source_hash, tuition):
    lab = Lab(db, stack)
    doc = manifest(lab.org)
    doc["title"] = "Source review " + route["id"]
    for proof in doc["proofs"]:
        proof["corpus"] = source_hash
    doc["exams"] = [
        {"id": exam_id(label), "subject": label, "channel": "archive_projection"}
        for label in sorted({item["subject"] for item in route["items"]})
    ]
    doc["slots"] = [
        {"pool": u(pool), "slot": item["priority"], "exam": exam_id(item["subject"]),
         "minimum": item["minimum"], "priority": item["priority"]}
        for pool in (6, 7) for item in route["items"]
    ]
    if tuition is not None:
        doc["prices"] = [
            {"pool": u(6), "period": "published_annual_rate", "amount": int(tuition),
             "currency": "RUB", "state": "known"},
        ]
    lab.setup(doc)
    row = application(505, 6, 70)
    row["preferences"][0]["bonus"] = 0
    scores = []
    selected = {}
    alternatives = 0
    for exam in route["items"]:
        slot = exam["priority"]
        if slot not in selected:
            selected[slot] = exam["minimum"]
            scores.append({"exam": exam_id(exam["subject"]), "score": exam["minimum"]})
        elif state == "closed":
            scores.append({"exam": exam_id(exam["subject"]), "score": None, "state": "not_taken"})
            alternatives += 1
        else:
            alternatives += 1
    assert alternatives > 0
    row["scores"] = scores
    assert lab.packet(row, 1, 0)["status"] == "accepted"
    lab.seal(40, 1, 1)
    lab.seal(41, 0, 2)
    revision, plan = lab.editor.prepare()
    report = {"route": route["id"], "source": route["source"], "alternative_state": state}
    if state == "unknown":
        assert plan["status"] == "missing_result"
        assert lab.reader.read("balance")["last_commit"] is None
        return {**report, "status": plan["status"]}
    assert plan["objective"] == [1, sum(selected.values()), -1]
    result = lab.editor.commit("document-replay", revision, plan)
    assert result["status"] == "published"
    assert lab.editor.commit("document-replay", revision, plan) == result
    assert lab.editor.read("certificate", result["certificate"])["objective"][1] == sum(selected.values())
    if tuition is not None:
        quote = lab.reader.query("tuition", u(6), valid_on=date(2026, 8, 1))
        assert quote["value"][0]["amount"] == tuition
        assert lab.reader.query("tuition", u(7), valid_on=date(2026, 8, 1))["status"] == "unknown"
        report["tuition_rub"] = tuition
    return {**report, "status": "certified_fixture", "score": sum(selected.values())}


def scope_guard(db, stack):
    lab = Lab(db, stack)
    lab.setup()
    mandate(lab)
    args = {
        "method": "deferred-acceptance-v1",
        "contests": [
            {"pool": u(p), "criteria": [{"key": "score", "direction": "desc"}]} for p in (6, 7)
        ],
    }
    try:
        record(lab, "selection_policy", **args)
    except psycopg.errors.InvalidParameterValue as exc:
        assert "deferred_non_substitutable" in str(exc)
    else:
        raise AssertionError("A closed local method accepted a shared fund and a floor")
    assert lab.reader.read("balance")["last_commit"] is None
    return "deferred_non_substitutable"


def dated_rule(db, stack, revision, use_amendment):
    lab = Lab(db, stack)
    doc = manifest(lab.org)
    key = "standalone_slots" if use_amendment else "initial_slots"
    parts = revision[key]
    doc["exams"] = [
        {"id": exam_id(label), "subject": label, "channel": "archive_projection"}
        for label in sorted({subject for group in parts for subject, _ in group})
    ]
    doc["slots"] = [
        {"pool": u(pool), "slot": slot, "exam": exam_id(label), "minimum": threshold, "priority": slot}
        for pool in (6, 7) for slot, group in enumerate(parts, 1) for label, threshold in group
    ]
    lab.setup(doc)
    row = application(505, 6, 40)
    row["preferences"][0]["bonus"] = 0
    row["scores"] = [
        {"exam": exam_id(label), "score": 40} if label in {"химия", "физика", "русский язык"}
        else {"exam": exam_id(label), "score": None, "state": "not_taken"}
        for group in parts for label, _ in group
    ]
    assert lab.packet(row, 1, 0)["status"] == "accepted"
    lab.seal(40, 1, 1)
    lab.seal(41, 0, 2)
    status = lab.editor.read("snapshot")["input"]["admissions"][0][-1]
    assert status == ("below_minimum" if use_amendment else "eligible")
    return status


def new_case_database(template, name):
    clone_from_template(template["cluster"].admin_dsn("postgres"), template["template_db"], name)
    return _make_test_database(template, name)


def run(template):
    corpus_text = (HERE / "corpus.json").read_bytes()
    corpus = json.loads(corpus_text)
    source_hash = sha256(corpus_text).hexdigest()
    picked = {
        "itmo-6-general": None,
        "hse-2-4": next(row["amount_rub"] for row in corpus["tuition"] if row["id"] == "hse-fees-5"),
        "unn-1-05.03.06-СОО-standard": None,
    }
    report = []
    for route in [r for r in corpus["routes"] if r["id"] in picked]:
        for state in ("unknown", "closed"):
            with ExitStack() as stack:
                db = new_case_database(template, f"andromeda_db2_test_doc_{len(report)}")
                report.append(run_case(db, stack, route, state, source_hash, picked[route["id"]]))
    assert len(report) == 6
    with ExitStack() as stack:
        guard = scope_guard(new_case_database(template, "andromeda_db2_test_policy_guard"), stack)
    revision = next(row for row in corpus["source_revisions"] if row["status"] == "superseded_by_order")
    old_and_new = {}
    for key, amended in (("initial", False), ("amended", True)):
        with ExitStack() as stack:
            db = new_case_database(template, f"andromeda_db2_test_unn_{key}")
            old_and_new[key] = dated_rule(db, stack, revision, amended)
    return {"package": __version__, "corpus_sha256": source_hash, "campaigns": report,
            "Q-073_guard": guard, "unn_18_03_01": old_and_new}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"]) as directory:
        cluster = DisposableCluster(Path(directory))
        try:
            cluster.start()
            results = run(template_cluster.__wrapped__(cluster))
        finally:
            cluster.stop()
    print(json.dumps(results, ensure_ascii=False, indent=2))
