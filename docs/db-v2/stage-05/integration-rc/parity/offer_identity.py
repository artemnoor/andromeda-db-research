import os
import secrets
import sys
import tempfile
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import psycopg

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from andromeda_db2.bootstrap import create_test_login
from helpers import (
    GROUP_FOR_ROLE,
    LOGIN_ROLES,
    DisposableCluster,
    TestDatabase,
    run_migrations,
)
from test_portal import Lab, QuarantinedExtract, rebind, sample


def reject(lab, rows, expected):
    try:
        rebind(lab, rows)
    except QuarantinedExtract as exc:
        assert exc.receipt["issue"] == expected
        return exc.receipt
    raise AssertionError("Unexpected acceptance")


def probe(db):
    from test_portal import compete, error

    with db.admin() as root:
        head = root.execute(
            "select version_num from db2_meta.alembic_version_db2"
        ).fetchone()[0]
        print("Head", head)
        assert head == "0041_delivery_deadline"
    lab = Lab(db)
    base = lab.install()
    row = sample("first", "fresh")
    twin = dict(row, id="second-key")
    receipt = reject(lab, [row, twin], "identity_conflict")
    assert reject(lab, [row, twin], "identity_conflict") == dict(receipt, replayed=True)
    with db.admin() as root:
        assert root.execute(
            """select count(*) from ing.idempotency_record where
         scope in (%s,%s) and idempotency_key=any(%s)""",
            (
                "prg.create_program:" + lab.org,
                "prg.create_implementation:" + lab.org,
                [
                    "rc:program:course-fresh",
                    "rc:cohort:first-fresh",
                    "rc:cohort:second-key",
                ],
            ),
        ).fetchone() == (0,)
    lab.bound = rebind(lab, [row, dict(twin, program="course-new", name="Other")])
    base = lab.install(base)
    assert lab.reader.program("second-key")["name"] == "Other"
    print("BIND-2 PASS")
    for mark in ("\u200b", "\ufe0f", "\u2007", "\U000e0100", "\u00ad"):
        card = sample("first", "exam")
        ad = card["admission"][0]
        ad["exams"][0].update(subject="Русский язык", minimum=60)
        card["admission"].append(
            dict(
                ad,
                source=dict(ad["source"], id="other"),
                exams=[
                    dict(ad["exams"][0], subject="Русский" + mark + " язык", minimum=75)
                ],
            )
        )
        reject(lab, [card], "conflicting_exams")
    print("EXAM-3 PASS")
    row = dict(sample("first", "north"), campus="Северный")
    row["admission"][0]["exams"][0]["minimum"] = 60
    lab.bound = rebind(lab, [row])
    base = lab.install(base)
    twin = dict(deepcopy(row), id="north2", campus="Северный ")
    twin["admission"][0]["exams"][0]["minimum"] = 75
    twin["admission"][0]["source"] = dict(
        row["source"], id="other-north", sha256="2" * 64
    )
    reject(lab, [twin], "identity_conflict")
    assert lab.reader.program(row["id"])["admission"][0]["exams"][0]["minimum"] == 60
    withdrawn = lab.editor.revoke(row["id"], base, uuid4(), "Reconcile offer")["release_id"]
    for campus in ("Северный", " Северный", "СЕВЕРНЫЙ", "Северныи\u0306"):
        reject(lab, [dict(row, id="north3", campus=campus)], "identity_conflict")
    error(404, lab.reader.program, row["id"])
    assert lab.editor.history(row["id"], base)["campus"] == "Северный"
    print("CAMPUS-1 PASS")
    lab.bound = rebind(
        lab,
        [
            dict(row, id="south", campus="Южный"),
            dict(row, id="next", cohort=2027, admission=[]),
        ],
    )
    base = lab.install(withdrawn)
    assert lab.reader.program("south")["campus"] == "Южный"
    assert lab.reader.program("next")["cohort"] == 2027
    print("Distinct PASS")
    for pos in range(2):
        one = dict(sample("first", f"race{pos}"), campus="Нижний Новгород")
        pair = [one, dict(one, id=f"alias{pos}", campus="Нижний\u00a0Новгород ")]
        bids = []
        for proposal in pair:
            lab.bound = rebind(lab, [proposal])
            bids.append(lab.approve())
        cmds = [uuid4(), uuid4()]

        def install(i, bids=bids, base=base, cmds=cmds):
            return lab.editor.install(lab.org, bids[i], base, cmds[i])

        result = compete(lambda: install(0), lambda: install(1))
        assert result.count(409) == 1
        lose = result.index(409)
        win = 1 - lose
        assert install(win)["release_id"] == result[win]["release_id"]
        base = result[win]["release_id"]
        for withdrawn in [False, True]:
            if withdrawn:
                base = lab.editor.revoke(pair[win]["id"], base, uuid4(), "Reconcile offer")["release_id"]
            error(422, lab.editor.install, lab.org, bids[lose], base, uuid4())
            error(404, lab.reader.program, pair[lose]["id"])
            assert lab.reader.catalog()["release_id"] == base
        print("Race", pos, "PASS")

    corrected = dict(sample("first", "spacing"), campus="Верхний Город ")
    lab.bound = rebind(lab, [corrected])
    base = lab.install(base)
    latest = deepcopy(corrected)
    latest["source"].update(sha256="7" * 64, observed_at="2026-04-04T00:00:00Z")
    latest["admission"][0]["exams"][0]["minimum"] = 65
    latest["campus"] = "Верхний Город"
    with db.admin() as root:
        assert root.execute(
            "select portal.label_key(%s)=portal.label_key(%s)",
            (latest["campus"], corrected["campus"]),
        ).fetchone() == (True,)
    for key in [corrected["id"], "fresh-spacing"]:
        try:
            lab.bound = rebind(lab, [dict(latest, id=key)])
            base = lab.install(base)
            print("Accepted respelling", key)
            assert key == corrected["id"]
            assert lab.reader.program(key)["campus"] == latest["campus"]
            assert lab.reader.program(key)["admission"][0]["exams"][0]["minimum"] == 65
            reject(lab, [dict(latest, id="fresh-spacing")], "identity_conflict")
            print("RESUPPLY PASS")
            return
        except QuarantinedExtract as exc:
            print("Respelling quarantine", key, exc.receipt["issue"])
    print(
        "Current minimum",
        lab.reader.program(corrected["id"])["admission"][0]["exams"][0]["minimum"],
    )
    lab.bound = rebind(lab, [dict(latest, campus=corrected["campus"])])
    base = lab.install(base)
    print(
        "Same raw campus",
        lab.reader.program(corrected["id"])["admission"][0]["exams"][0]["minimum"],
    )


if __name__ == "__main__":
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(dir=".") as scratch:
        cluster = DisposableCluster(Path(scratch).resolve())
        try:
            cluster.start()
            name = "andromeda_db2_test_contract"
            m = cluster.bootstrap(name)
            assert run_migrations(m["migrator_dsn"], name).returncode == 0
            dsns = {}
            for key, login in LOGIN_ROLES.items():
                _, pw = create_test_login(
                    cluster.admin_dsn(),
                    "postgres",
                    login,
                    GROUP_FOR_ROLE[key],
                    secrets.token_urlsafe(24),
                )
                dsns[key] = psycopg.conninfo.make_conninfo(
                    host="127.0.0.1",
                    port=cluster.port,
                    user=login,
                    password=pw,
                    dbname=name,
                )
            print(cluster.server_version_num)
            from helpers import clone_from_template
            from test_career_attempt import (
                test_concurrent_withdrawal_clears_committed_attempts,
            )
            from test_compat import seed_profiles
            from test_portal import (
                test_new_joint_owner_requires_a_review_covering_the_partner,
            )

            extra = "andromeda_db2_test_previous"
            clone_from_template(cluster.admin_dsn(), name, extra)
            controls = TestDatabase(
                cluster.admin_dsn(extra),
                extra,
                {
                    key: psycopg.conninfo.make_conninfo(dsn, dbname=extra)
                    for key, dsn in dsns.items()
                },
                m["migrator_dsn"],
            )
            test_new_joint_owner_requires_a_review_covering_the_partner(controls)
            print("Partner: PASS")
            test_concurrent_withdrawal_clears_committed_attempts(
                seed_profiles(controls), "repeatable read"
            )
            print("Withdrawal: PASS")
            probe(TestDatabase(cluster.admin_dsn(name), name, dsns, m["migrator_dsn"]))
        finally:
            cluster.stop()
            print(
                "Size",
                sum(f.stat().st_size for f in Path(scratch).rglob("*") if f.is_file()),
            )
