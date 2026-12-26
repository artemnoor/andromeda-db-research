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
from test_portal import Lab, PortalError, QuarantinedExtract, rebind, sample


def probe(db):
    lab = Lab(db)
    base = lab.install()
    row = sample("first", "fresh")
    twin = dict(row, id="second-key")
    lab.bound = rebind(lab, [row, twin])
    try:
        lab.install(base)
    except PortalError as e:
        print("Duplicate install", e.status_code, e.code)
    with db.admin() as root:
        print(
            "Reserved",
            root.execute(
                """select idempotency_key from ing.idempotency_record where
         scope in (%s,%s) and idempotency_key=any(%s) order by 1""",
                (
                    "prg.create_program:" + lab.org,
                    "prg.create_implementation:" + lab.org,
                    [
                        "rc:program:course-fresh",
                        "rc:cohort:first-fresh",
                        "rc:cohort:second-key",
                    ],
                ),
            ).fetchall(),
        )
    try:
        rebind(lab, [row, dict(twin, program="course-new", name="Other")])
    except QuarantinedExtract as e:
        print("Corrected", e.receipt["issue"])
    print("Public count", len(lab.reader.catalog()["items"]))
    for mark in ("\u200b", "\ufe0f", "\u2007"):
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
        try:
            lab.bound = rebind(lab, [card])
            base = lab.install(base)
            print(
                "published",
                hex(ord(mark)),
                [
                    a["exams"][0]["minimum"]
                    for a in lab.reader.program(card["id"])["admission"]
                ],
            )
        except QuarantinedExtract as e:
            print("blocked", hex(ord(mark)), e.receipt["issue"])

    row = dict(sample("first", "north"), campus="Северный")
    row["admission"][0]["exams"][0]["minimum"] = 60
    lab.bound = rebind(lab, [row])
    base = lab.install(base)
    twin = dict(deepcopy(row), id="north2", campus="Северный ")
    twin["admission"][0]["exams"][0]["minimum"] = 75
    twin["admission"][0]["source"] = dict(
        row["source"], id="other-north", sha256="2" * 64
    )
    lab.bound = rebind(lab, [twin])
    base = lab.install(base)
    print(
        "Both campuses",
        [
            (
                lab.reader.program(k)["campus"],
                lab.reader.program(k)["admission"][0]["exams"][0]["minimum"],
            )
            for k in (row["id"], twin["id"])
        ],
    )
    withdrawn = lab.editor.revoke(row["id"], base, uuid4())["release_id"]
    for campus in ("Северный", " Северный"):
        revived = dict(row, id="north3", campus=campus)
        lab.bound = rebind(lab, [revived])
        try:
            lab.install(withdrawn)
            print("Republished", repr(lab.reader.program("north3")["campus"]))
        except PortalError as e:
            print("Blocked", repr(campus), e.status_code, e.code)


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
