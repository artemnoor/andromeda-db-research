"""RC regression derived from independent/proof-3, whose original remains intact.

The SDK now rejects M3 before binding any observations. Require that early
quarantine and all observed labels; replay the same PDF controls separately.
"""

import hashlib
import sys
from contextlib import ExitStack
from copy import deepcopy
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import pymupdf
from andromeda_db2 import config
from andromeda_db2.catalog_intake import AcademicBinder, QuarantinedExtract
from andromeda_db2.portal import PortalError
from andromeda_db2.sandbox import Sandbox

sys.path.insert(0, str(Path(__file__).parents[1] / "independent/proof-3"))
from probe import exercise as spb_exercise
from probe import sample

EXPECTED = {
    "baseline": "published",
    "M1": "academic_scope",
    "M4": "owner_conflict",
    "M2 update": "published",
    "M2 direct": 422,
    "M2 mixed": "mixed_editions",
    "M2 gap": "published",
    "M2 late": 422,
    "M5 invalid": "invalid_exam",
    "M5 corrected": "published",
    "M3": "academic_scope",
    "alias": 422,
    "cross-purpose": "published",
    "two editions": "ambiguous_source",
    "trailing subject": "conflicting_exams",
    "direction mismatch": "invalid_route",
    "historic collision": "ambiguous_source",
    "same instant two purposes": "ambiguous_source",
    "draft url corrected": "published",
    "draft hash corrected": "published",
}


def exercise(s):
    observed = {}
    o = str(uuid4())
    s.provision([o])
    read = s.portal()
    imp, rev, ed = [s.portal(k) for k in ("importer", "reviewer", "curator")]
    with ExitStack() as stack:
        b = AcademicBinder(
            o,
            *[
                stack.enter_context(s.connect(k, autocommit=True))
                for k in ("importer", "reviewer", "editor")
            ],
            s.local["tokens"],
        )
        head = None

        def put(label, rows, bound=False):
            nonlocal head
            try:
                batch = uuid4()
                x = imp.stage(o, batch, rows if bound else b.bind(rows))
                if x["issue"]:
                    result = x["issue"]
                else:
                    rev.review(o, batch, x["sha256"], "Independent local audit")
                    head = ed.install(o, batch, head, uuid4())["release_id"]
                    result = "published"
            except QuarantinedExtract as exc:
                result = exc.receipt["issue"]
            except PortalError as exc:
                result = exc.status_code
            assert label not in observed and result == EXPECTED[label], (label, result)
            observed[label] = result
            print(label, result)
            return result

        a, z = sample("a"), sample("z")
        ar, zr = b.bind([a, z])
        put("baseline", [ar, zr], True)
        base = head
        put(
            "M1",
            [
                dict(
                    ar,
                    program_version_id=zr["program_version_id"],
                    implementation_version_id=zr["implementation_version_id"],
                )
            ],
            True,
        )
        assert (
            read.program("a")["program_version_id"]
            == ed.history("a", base)["program_version_id"]
            == ar["program_version_id"]
        )
        put("M4", [dict(z, university="Другой вуз")])
        fresh = deepcopy(z)
        fresh["admission"][0]["source"].update(
            sha256="2" * 64, observed_at="2026-04-04T00:00:00Z"
        )
        fresh["admission"][0]["exams"][0]["minimum"] = 75
        put("M2 update", [fresh])
        put("M2 direct", [zr], True)
        put("M2 mixed", [dict(z, admission=z["admission"] + fresh["admission"])])
        put("M2 gap", [dict(z, admission=[])])
        put("M2 late", [zr], True)
        bad = sample("q")
        bad["admission"][0]["exams"][0]["minimum"] = 123
        put("M5 invalid", [bad])
        put("M5 corrected", [dict(sample("q"), name="Обработка данных и анализ")])
        with s.connect("editor", autocommit=True) as db:
            tok = s.local["tokens"]["editor"]
            entity = db.execute(
                "SELECT portal.academic_binding(%s,%s,'program','rc:program:course-t')",
                (tok, o),
            ).fetchone()[0]
            assert entity is None
            temp = sample("t")
            b.bind([dict(temp, id="t-other", cohort=2024, admission=[])])
            obs, dec = b.evidence(temp)
            entity = db.execute(
                "SELECT portal.academic_binding(%s,%s,'program','rc:program:course-t')",
                (tok, o),
            ).fetchone()[0]
            impl = db.execute(
                """SELECT prg.create_implementation(p_token=>%s,p_organization_id=>%s,p_program_id=>%s,p_admission_year=>2026,
            p_valid_from=>'2000-01-01'::date,p_valid_to=>'2001-01-01'::date,p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>'rc:cohort:t')""",
                (tok, o, entity["entity_id"], obs, dec),
            ).fetchone()[0]
            assert impl["version_id"]
            try:
                b.bind([temp])
            except QuarantinedExtract as exc:
                observed["M3"] = exc.receipt["issue"]
                print("M3", observed["M3"])
            else:
                raise RuntimeError("Disjoint cohort must be quarantined before binding")
        head = ed.revoke("q", head, uuid4(), "Reconcile offer")["release_id"]
        put(
            "alias", [dict(sample("q"), id="q-alias", name="Обработка данных и анализ")]
        )
        # Fresh document in the main reference, older copy as admissions.
        new = deepcopy(a)
        new["source"].update(sha256="3" * 64, observed_at="2026-05-04T00:00:00Z")
        new["admission"][0]["source"] = a["source"]
        put("cross-purpose", [new])
        # Same named source and time, conflicting content in another card of the same batch.
        u, v = sample("u"), sample("v")
        v["admission"][0]["source"]["sha256"] = "5" * 64
        v["admission"][0]["exams"][0]["minimum"] = 75
        put("two editions", [u, v])
        for card in ["a", "u", "v"]:
            try:
                x = read.program(card)
                print(
                    card,
                    x["admission"][0]["exams"][0]["minimum"],
                    [
                        (j["source"]["id"], j["source"]["sha256"][0])
                        for j in [x] + x["admission"]
                    ],
                )
            except PortalError:
                pass

        # Identical exam apart from outer whitespace.
        w = sample("w")
        w["admission"].append(deepcopy(w["admission"][0]))
        w["admission"][1]["exams"][0].update(subject="Тест ", minimum=75)
        if put("trailing subject", [w]) == "published":
            print(
                "scores",
                [
                    (j["exams"][0]["subject"].strip(), j["exams"][0]["minimum"])
                    for j in read.program("w")["admission"]
                ],
            )
        t = sample("d")
        t["route"] = {
            "scope": "direction",
            "name": "Химия",
            "program": "chemical",
            "code": "04.03.01",
            "study_form": "очная",
            "duration_months": None,
            "delivery_mode": None,
        }
        if put("direction mismatch", [t]) == "published":
            res = read.program("d")
            print(
                "directions",
                res["code"],
                res["direction"],
                res["route"]["code"],
                res["route"]["name"],
            )
        dup = sample("k")
        dup["admission"][0]["source"]["sha256"] = "6" * 64
        put("historic collision", [dup])
        dup = sample("l")
        dup["admission"][0]["source"] = dict(dup["source"], sha256="8" * 64)
        put("same instant two purposes", [dup])
        from draft import check

        check(b, imp, o, put, read, sample, uuid4)
        assert observed == EXPECTED
        assert (
            read.program("m")["admission"][0]["source"]["url"]
            == "https://example.test/correct"
        )
        assert read.program("n")["admission"][0]["source"]["sha256"] == "7" * 64
        print("verified", len(observed))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    sys.path.insert(0, sys.argv[1])
    from prepare import polytechnic_rows

    spb = list(polytechnic_rows())
    print(
        version("andromeda-db2"),
        hashlib.sha256(
            (config.PACKAGE_ROOT / "sql/0025_portal.sql").read_bytes()
        ).hexdigest(),
    )
    for key, page in [("adm-spb", 59), ("adm-spb25", 60)]:
        path = Path(sys.argv[2]) / (key + ".pdf")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert {c["source"]["sha256"] for c in spb if c["source"]["id"] == key} == {
            digest
        }
        with pymupdf.open(path) as pdf:
            txt = " ".join(pdf[page - 1].get_text().split())
            assert "09.03.04" in txt
            print(key, digest)
    with TemporaryDirectory(dir=Path.cwd()) as temp:
        for i, cards in enumerate([[], spb]):
            s = Sandbox(Path(temp) / str(i), creating=True)
            try:
                s.init_cluster()
                s.prepare_roles()
                s.verify()
                print(s.migrate())
                if cards:
                    spb_exercise(s, cards)
                    assert (
                        len(
                            {
                                s.portal().program(c["id"])["program_version_id"]
                                for c in cards
                            }
                        )
                        == 2
                    )
                else:
                    exercise(s)
            finally:
                s.stop()
