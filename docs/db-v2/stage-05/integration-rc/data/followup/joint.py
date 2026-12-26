"""Public Czech registry agreement in a disposable local PostgreSQL only."""

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import andromeda_db2
import psycopg
import pytest
from andromeda_db2 import operations_publication as pub

URL = "https://smlouvy.gov.cz/smlouva/soubor/13945940/PRF_2019_0236_Redig.pdf"
SHA = "fcdb46f884ea932b389d280816c41a5e2be2a5ed88606974df05bc1cfb9ee58b"
OBSERVED = "2026-12-26T16:18:18+00:00"
PROGRAM = "Copernicus Master in Digital Earth"
TITLE = "Consortium Agreement: " + PROGRAM
SCHOOLS = [
    "University of Salzburg",
    "University of South Brittany",
    "Palacký University Olomouc",
]
TERM = ("2018-10-01", "2024-10-01")
INTAKES = {y: (f"{y}-10-01", f"{y + 2}-10-01") for y in range(2019, 2023)}


def register(db, payload, school):
    from auth_helpers import setup_org_roles
    from remediation_helpers import _facts

    oid = str(uuid4())
    roles = setup_org_roles(db, oid, read=True)
    it, et, rt = (roles[k]["token"] for k in ("importer", "editor", "reviewer"))
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
    ):
        source = i.execute(
            """select prv.register_source(%s,%s,%s,'Registr smluv','document_repository',
            'official_primary','unknown',NULL)""",
            (it, oid, "cde-" + oid),
        ).fetchone()[0]
        artifact = i.execute(
            """select prv.ingest_artifact(%s,%s,%s,%s,%s,%s,'application/pdf',%s,'stored','original')""",
            (it, oid, source, URL, URL, OBSERVED, payload),
        ).fetchone()[0]
        edition = i.execute(
            """select prv.register_document_edition(%s,%s,%s,'source',%s,%s,'contract',
            'PRF_2019_0236',NULL,NULL,%s,NULL)""",
            (it, oid, artifact, source, TITLE, SHA),
        ).fetchone()[0]
        observations = {}

        def evidence(key, pages, fields):
            obs = i.execute(
                """select prv.record_observation(%s,%s,%s,%s,'page',%s,%s,%s,'import',%s,
                'ok','known','manual-cde-v1')""",
                (
                    it,
                    oid,
                    artifact,
                    edition,
                    pages,
                    json.dumps(fields, ensure_ascii=False),
                    key,
                    OBSERVED,
                ),
            ).fetchone()[0]
            dec = r.execute(
                """select gov.create_decision(%s,%s,'accept',ARRAY['academic']::text[],%s,
                '{}'::text[],NULL,NULL,%s)""",
                (rt, oid, "Local historical test " + key + " " + SHA, key),
            ).fetchone()[0]
            observations[key] = {"observation_id": obs, "decision_id": dec}

        evidence("school", "7,13", {"name": school})
        if school == SCHOOLS[0]:
            evidence(
                "program",
                "6-9,13,16,28,31",
                {
                    "program": PROGRAM,
                    "acronym": "CDE",
                    "coordinator": school,
                    "partners": SCHOOLS[1:],
                    "initial_term_half_open": TERM,
                },
            )
            for y, span in INTAKES.items():
                evidence(
                    str(y),
                    "16,19,28",
                    {
                        "program": PROGRAM,
                        "language": "English",
                        "form": "full-time",
                        "period_half_open": span,
                    },
                )
        proof = observations["school"]
        entity = e.execute(
            """select core.create_organization(%s,%s,%s,'university',NULL,NULL,'active',
            NULL,NULL,false,false,%s,%s,'org')""",
            (et, oid, school, proof["observation_id"], proof["decision_id"]),
        ).fetchone()[0]
        _facts(
            i,
            e,
            oid,
            roles,
            proof,
            "organization",
            oid,
            entity["version_id"],
            {"official_name": school, "status": "active"},
            "org",
        )
    return oid, roles, observations, edition, artifact


def exercise(db, original, with_estimates):
    from remediation_helpers import _facts
    from test_remediation_publication import _grant_all

    payload = original.read_bytes()
    if hashlib.sha256(payload).hexdigest() != SHA:
        raise ValueError("unapproved agreement")
    lead, roles, proof, edition, artifact = register(db, payload, SCHOOLS[0])
    partners = [register(db, payload, s)[0] for s in SCHOOLS[1:]]
    ids = [lead, *partners]
    et = roles["editor"]["token"]
    obs = proof["program"]["observation_id"]
    dec = proof["program"]["decision_id"]
    with (
        db.connect("importer", autocommit=True) as i,
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
    ):
        direction = e.execute(
            """select prg.create_direction(%s,%s,'master','CDE',%s,NULL,NULL,'active',
            %s,%s,false,false,%s,%s,'dir')""",
            (et, lead, PROGRAM, *TERM, obs, dec),
        ).fetchone()[0]
        _facts(
            i,
            e,
            lead,
            roles,
            proof["program"],
            "direction",
            direction["entity_id"],
            direction["version_id"],
            {"official_code": "CDE", "name": PROGRAM, "status": "active"},
            "dir",
        )

        def joint():
            return e.execute(
                """select prg.create_joint_program(%s,%s,%s,%s,ARRAY[%s::uuid,%s::uuid],
                %s,%s,2019,p_valid_from=>%s,p_valid_to=>%s,p_observation_id=>%s,p_decision_id=>%s,
                p_idempotency_key=>'joint')""",
                (
                    et,
                    lead,
                    direction["entity_id"],
                    PROGRAM,
                    *partners,
                    TITLE,
                    edition,
                    *TERM,
                    obs,
                    dec,
                ),
            ).fetchone()[0]

        for other in partners:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                joint()
            for role, spec in roles.items():
                if role != "organization_id":
                    for permission in spec["permissions"]:
                        _grant_all(db, other, spec["actor_id"], permission)
                    spec["token"] = db.issue_token_for(
                        role, spec["actor_id"], [role], lead
                    )
            et = roles["editor"]["token"]
        before = e.execute("select clock_timestamp()").fetchone()[0]
        result = joint()
        assert joint() == result
        _facts(
            i,
            e,
            lead,
            roles,
            proof["program"],
            "program",
            result["entity_id"],
            result["version_id"],
            {
                "name": PROGRAM,
                "program_kind": "joint",
                "first_admission_year": 2019,
                "status": "active",
            },
            "joint",
        )
        implementations = {}
        cohorts = {}
        for y, span in INTAKES.items():
            observation = proof[str(y)]
            item = e.execute(
                """select prg.create_implementation(%s,%s,%s,%s,NULL,'очная','known','en','known',
                p_duration_months=>24,p_joint_agreement_id=>%s,p_valid_from=>%s,p_valid_to=>%s,
                p_observation_id=>%s,p_decision_id=>%s,p_idempotency_key=>%s)""",
                (
                    et,
                    lead,
                    result["entity_id"],
                    y,
                    result["agreement_id"],
                    *span,
                    observation["observation_id"],
                    observation["decision_id"],
                    str(y),
                ),
            ).fetchone()[0]
            implementations[y] = item["version_id"]
            cohorts[y] = item["entity_id"]
            _facts(
                i,
                e,
                lead,
                roles,
                observation,
                "implementation",
                item["entity_id"],
                item["version_id"],
                {
                    "admission_year": y,
                    "language": "en",
                    "study_form": "очная",
                    "status": "active",
                },
                str(y),
            )
        with db.admin() as a:
            assert a.execute(
                """select document_edition_id::text,valid_from::text,valid_to::text
                from core.joint_agreement_version where entity_id=%s""",
                (result["agreement_id"],),
            ).fetchall() == [(str(edition), *TERM)]
            for sql, key in [
                (
                    "select participant_organization_id::text,role,valid_from::text,valid_to::text from core.joint_agreement_participant where agreement_id=%s",
                    "agreement_id",
                ),
                (
                    "select organization_id::text,role,valid_from::text,valid_to::text from prg.program_owner where program_id=%s",
                    "entity_id",
                ),
            ]:
                assert sorted(a.execute(sql, (result[key],)).fetchall()) == sorted(
                    (oid, "lead" if oid == lead else "partner", *TERM) for oid in ids
                )

            def selected(school, day, at=None):
                return set(
                    a.execute(
                        """select component_kind,row_version_ref::text from pub._selection(%s,'academic',%s,
                    coalesce(%s,statement_timestamp())) where component_kind in ('program','joint_agreement','implementation')""",
                        (school, day, at),
                    ).fetchall()
                )

            days = [
                "2018-09-30",
                "2018-10-01",
                "2019-10-01",
                "2021-09-30",
                "2021-10-01",
                "2022-10-01",
                "2024-09-30",
                "2024-10-01",
            ]
            for oid in ids:
                assert not selected(oid, "2021-10-01", before)
                for day in days:
                    expected = set()
                    if TERM[0] <= day < TERM[1]:
                        expected = {
                            ("program", result["version_id"]),
                            ("joint_agreement", result["agreement_version_id"]),
                        }
                    expected.update(
                        ("implementation", implementations[y])
                        for y, (start, end) in INTAKES.items()
                        if start <= day < end
                    )
                    assert selected(oid, day) == expected, (
                        day,
                        selected(oid, day),
                        expected,
                    )
        release = pub.publish_release(
            e,
            et,
            r,
            roles["reviewer"]["token"],
            lead,
            "academic",
            "cde",
            valid_on=date(2021, 10, 1),
        )
        # This is deliberately an extract, without the ten components below.
        # Neither invent facts nor relax the installed full academic policy.
        missing = sorted(
            [
                "campus",
                "org_unit",
                "profile",
                "program_unit",
                "implementation_unit",
                "implementation_campus",
                "designation",
                "org_relation",
                "taxonomy_version",
                "taxonomy_category",
            ]
        )
        assert sorted(release["validation"]["errors"]) == [
            "manifest_incomplete:" + key for key in missing
        ]
        assert release["validation"]["status"] == "failed"
        assert not release.get("activation")
        assert release["entry_counts"]["implementation"] == 2
    diagnostics = {}
    if with_estimates:
        from estimate import replay

        diagnostics["estimated_students"] = replay(
            db,
            payload,
            lead,
            roles,
            edition,
            artifact,
            result["agreement_id"],
            cohorts,
            INTAKES,
            partners,
            OBSERVED,
        )
    return {
        **diagnostics,
        "source": URL,
        "sha256": SHA,
        "sdk": andromeda_db2.__version__,
        "observed_at": OBSERVED,
        "coordinator": SCHOOLS[0],
        "partners": SCHOOLS[1:],
        "initial_term_half_open": TERM,
        "scheduled_intakes_half_open": INTAKES,
        "permission_denials": 2,
        "idempotent_replay": True,
        "days_per_school": days,
        "before_recording_absent": True,
        "candidate_2021_10_01": release["entry_counts"],
        "publication_refused_missing": missing,
    }


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions for the test")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--tmp", type=Path, required=True)
    parser.add_argument(
        "--with-plans", type=Path, help="Private directory of ITMO and UrFU files"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--estimates", action="store_true")
    args = parser.parse_args()
    if not os.environ.get("ANDROMEDA_DB2_PG_BIN"):
        raise ValueError("set ANDROMEDA_DB2_PG_BIN explicitly")
    sys.path.insert(0, str(args.product.resolve() / "backend/db_v2/tests"))
    from conftest import db as fixture
    from conftest import template_cluster
    from helpers import DisposableCluster

    args.tmp.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    with tempfile.TemporaryDirectory(dir=args.tmp.resolve(), prefix="cde-") as home:
        cluster = DisposableCluster(Path(home))
        try:
            cluster.start()
            with psycopg.connect(cluster.admin_dsn()) as connection:
                host, port, dbroot = connection.execute(
                    "select inet_server_addr()::text,inet_server_port(),textsend(current_setting('data_directory'))"
                ).fetchone()
                try:
                    dbroot = dbroot.decode("utf-8")
                except UnicodeDecodeError:
                    if os.name != "nt":
                        raise
                    dbroot = dbroot.decode("mbcs")
                if (
                    host != "127.0.0.1/32"
                    or port != cluster.port
                    or Path(dbroot).resolve() != cluster.data.resolve()
                ):
                    raise RuntimeError("unexpected PostgreSQL target")
            template = template_cluster.__wrapped__(cluster)
            clone = fixture.__wrapped__(template)
            database = next(clone)
            try:
                result = exercise(database, args.original, args.estimates)
                if args.with_plans:
                    from receipts import receive

                    result["evidence"] = receive(database, args.with_plans)
                result["postgresql"] = cluster.server_version_num
            finally:
                clone.close()
        finally:
            cluster.stop()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print("PASS", result["source"], round(perf_counter() - start, 3), "seconds")


if __name__ == "__main__":
    main()
