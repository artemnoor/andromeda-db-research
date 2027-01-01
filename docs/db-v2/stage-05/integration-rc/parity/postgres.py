"""Run against one disposable loopback cluster and the installed SDK only."""

import argparse
import json
import os
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import andromeda_db2
import psycopg
from alembic import command
from alembic.config import Config
from andromeda_db2.curriculum import CurriculumClient
from andromeda_db2.models import Base
from sqlalchemy.engine import make_url


def migrate(url, database, environment):
    target = make_url(url)
    assert target.host == "127.0.0.1" and target.port == active_port
    assert target.database == database == "andromeda_db2_test_template"
    assert environment == "test"
    cfg = Config()
    cfg.set_main_option(
        "script_location", str(package / "migrations").replace("%", "%%")
    )
    with patch.dict(
        os.environ,
        ANDROMEDA_DB2_ENVIRONMENT="test",
        ANDROMEDA_DB2_EXPECTED_DATABASE=database,
        ANDROMEDA_DB2_URL=url,
    ):
        command.upgrade(cfg, "head")
    return SimpleNamespace(returncode=0)


def schema(db):
    from test_remediation_orm_contract import (
        test_orm_schema_contract_authority_and_alembic_guard,
    )

    test_orm_schema_contract_authority_and_alembic_guard(db)
    with db.admin() as root:
        (head,) = root.execute(
            "SELECT version_num FROM db2_meta.alembic_version_db2"
        ).fetchone()
        contract = json.loads(
            (package / "models/schema-contract.json").read_text("utf8")
        )
        assert head == contract["migration_chain"][-1]
        observed = set(
            root.execute("""
            SELECT n.nspname||'.'||c.relname, a.attname FROM pg_attribute a
            JOIN pg_class c ON c.oid=a.attrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname NOT IN ('pg_catalog','information_schema','db2_meta')
            AND c.relkind IN ('r','p') AND a.attnum>0 AND NOT a.attisdropped""")
        )
        assert observed == {
            (key, col.name) for key, t in Base.metadata.tables.items() for col in t.c
        }
    with ExitStack() as stack:
        sessions = []
        for role in ("reader", "editor", "reviewer", "importer"):
            conn = stack.enter_context(db.connect(role))
            sessions.append(
                conn.execute("SELECT current_user,pg_backend_pid()").fetchone()
            )
        assert len({r for r, p in sessions}) == len({p for r, p in sessions}) == 4
    return {
        "head": head,
        "tables": len(Base.metadata.tables),
        "columns": len(observed),
        "sessions": len(sessions),
    }


def issuers(db):
    from auth_helpers import seed_provenance, setup_org_roles

    ids = []
    for _ in range(2):
        org = str(uuid4())
        roles = setup_org_roles(db, org, read=True)
        proof = seed_provenance(db, org, roles, label="42")
        ids.append(proof["edition_id"])
    with db.admin() as root:
        rows = root.execute(
            """SELECT d.id,d.issuer_id,d.document_number FROM prv.document d
                              JOIN prv.document_edition e ON e.document_id=d.id
                              WHERE e.id=ANY(%s::uuid[])""",
            (ids,),
        ).fetchall()
        assert len(rows) == len({r[0] for r in rows}) == len({r[1] for r in rows}) == 2
        assert {r[2] for r in rows} == {"fixture-42"}
    with db.connect("editor", autocommit=True) as conn:
        conn.execute(
            """SELECT core.create_organization(%s,%s::uuid,'Fixture','university',
                     NULL,'https://example.test','active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (
                roles["editor"]["token"],
                org,
                proof["observation_id"],
                proof["decision_id"],
                "new-org",
            ),
        )
    return org, roles, proof


def manifest(db, args):
    org, roles, _ = args
    with db.admin() as root:
        (ref,) = root.execute(
            "SELECT version_id FROM core.organization_version WHERE entity_id=%s",
            (org,),
        ).fetchone()
    with db.connect("editor", autocommit=True) as conn:
        token = roles["editor"]["token"]
        (release,) = conn.execute(
            "SELECT pub.create_release(%s,%s::uuid,'academic','isolated',NULL,NULL,NULL)",
            (token, org),
        ).fetchone()
        insert = "SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)"
        for kind in ("analytics_event", "analytics_metric"):
            try:
                conn.execute(insert, (token, release, kind, ref))
            except psycopg.errors.ForeignKeyViolation as exc:
                assert "canonical_entry_missing" in exc.diag.message_primary
            else:
                raise AssertionError("analytics in academic manifest")
        conn.execute(insert, (token, release, "organization", ref))
        try:
            conn.execute(
                "SELECT pub.activate_release(%s,%s::uuid,'before decision',NULL)",
                (token, release),
            )
        except psycopg.errors.CheckViolation as exc:
            assert exc.diag.message_primary == "invalid_release_state"
        else:
            raise AssertionError("publication before review")
    with db.admin() as root:
        assert root.execute(
            "SELECT component_kind FROM pub.release_manifest_entry WHERE release_id=%s",
            (release,),
        ).fetchall() == [("organization",)]


def competing(db, args):
    from test_m3_academic import create_direction

    org, roles, proof = args
    direction = create_direction(db, *args, code="88.08.08")
    token = roles["editor"]["token"]
    basis = (proof["observation_id"], proof["decision_id"])
    with db.connect("editor", autocommit=True) as conn, db.admin() as root:
        for first, second in (("Alpha", "Beta"), ("Beta", "Alpha")):
            (program,) = conn.execute(
                """SELECT prg.create_program(p_token=>%s,p_organization_id=>%s::uuid,
                p_direction_id=>%s::uuid,p_name=>%s,p_valid_from=>'2026-01-01'::date,
                p_valid_to=>'2027-01-01'::date,p_observation_id=>%s::uuid,p_decision_id=>%s::uuid)""",
                (token, org, direction["entity_id"], first, *basis),
            ).fetchone()
            conn.execute(
                """SELECT prg.add_program_version(p_token=>%s,p_organization_id=>%s::uuid,
                p_program_id=>%s::uuid,p_name=>%s,p_status=>'active',p_valid_from=>'2026-01-01'::date,
                p_valid_to=>'2027-01-01'::date,p_observation_id=>%s::uuid,p_decision_id=>%s::uuid)""",
                (token, org, program["entity_id"], second, *basis),
            )
            (verdict,) = root.execute(
                """SELECT prv.canonical_version_at('program',%s::uuid,
                         '2026-07-01'::date,clock_timestamp())""",
                (program["entity_id"],),
            ).fetchone()
            assert (
                verdict["status"] == "contradictory"
                and verdict["reason"] == "overlapping_accepted_versions"
            )


def partner(db):
    from test_0513_audit import _joint
    from test_m3_academic import create_direction, create_program

    lead, other, shared, _ = _joint(db)
    args = (other["org_id"], other["roles"], other["prov"])
    direction = create_direction(db, *args)
    try:
        create_program(
            db, *args, direction_id=direction["entity_id"], name="Shared", kind="joint"
        )
    except psycopg.errors.CheckViolation as exc:
        assert exc.diag.message_primary == "joint_program_requires_agreement"
    else:
        raise AssertionError("second joint program without agreement")
    with db.admin() as root:
        owners = root.execute("""SELECT o.program_id::text,o.organization_id::text FROM prg.program_owner o
            JOIN prg.program_version v ON o.program_id=v.entity_id WHERE v.name='Shared'""").fetchall()
        assert sorted(owners) == sorted(
            (str(shared["entity_id"]), party["org_id"]) for party in (lead, other)
        )


def curriculum(db, args):
    from test_curriculum_career import ControlAdapter, source
    from test_m3_academic import create_direction, create_implementation, create_program

    direction = create_direction(db, *args)
    program = create_program(db, *args, direction_id=direction["entity_id"])
    implementation = create_implementation(db, *args, program_id=program["entity_id"])

    class Twins(ControlAdapter):
        def parse(self, document):
            plans = super().parse(document)
            for item in plans[0]["elements"][:2]:
                item.update(title="Same", code="shared")
                item["terms"][0]["controls"] = [
                    {"kind": "exam", "locator": "E" + item["locator"]},
                    {"kind": "coursework", "locator": "W" + item["locator"]},
                ]
            return plans

    org, roles, _ = args
    with db.connect("importer", autocommit=True) as conn:
        client = CurriculumClient(conn, roles["importer"]["token"], org)
        delivery = client.deliver(
            "twins", source("twins"), Twins(implementation["version_id"], 2026)
        )
        assert delivery["status"] == "accepted"
    edition = delivery["editions"][0]["id"]
    with db.admin() as root:
        rows = root.execute(
            """SELECT d.locator, c.kind FROM cur.discipline d
             JOIN cur.content_version v USING(organization_id,edition_id,locator)
             JOIN cur.occurrence o USING(organization_id,edition_id,locator)
             JOIN cur.control c USING(organization_id,edition_id,locator,ordinal)
             WHERE d.edition_id=%s AND d.code='shared' AND v.title='Same' AND o.semester=6
             ORDER BY d.locator,c.position""",
            (edition,),
        ).fetchall()
        assert rows == [
            (loc, form) for loc in ("63", "64") for form in ("exam", "coursework")
        ]
    return delivery


def excerpt(db, args, delivery, tmp):
    """Keep a separate extract usable when the upstream file cannot be reopened."""
    from dataclasses import replace
    from hashlib import sha256

    from andromeda_db2.curriculum import BinarySource
    from test_curriculum_career import source

    org, roles, _ = args
    with db.admin() as root:
        (academic,) = root.execute(
            "SELECT implementation_version_id FROM cur.edition WHERE id=%s",
            (delivery["editions"][0]["id"],),
        ).fetchone()
    extract = {
        "plan": "partial-plan",
        "cohort": 2026,
        "coverage": "outline",
        "groups": [{"key": "g", "minimum": 1, "maximum": 1, "locator": "line1"}],
        "elements": [
            {
                "locator": loc,
                "title": loc,
                "kind": "item",
                "scope": "choice",
                "block": "B",
                "choice": "g",
                "selectable": True,
                "terms": [],
            }
            for loc in ("A", "B")
        ],
    }
    data = json.dumps(
        {"extract": extract, "upstream_sha256": sha256(b"original").hexdigest()}
    ).encode()
    wrapper = replace(
        source("partial"),
        media_type="application/json",
        payload=data,
        expected_sha256=sha256(data).hexdigest(),
    )

    class Extract:
        version = "catalog-excerpt-v1"

        def parse(self, document):
            return [
                dict(
                    json.loads(document.payload)["extract"],
                    implementation_version=str(academic),
                )
            ]

    with db.connect("importer", autocommit=True) as conn:
        receipt = CurriculumClient(conn, roles["importer"]["token"], org).deliver(
            "partial", wrapper, Extract()
        )
        assert receipt["status"] == "accepted"
    with (
        db.connect("reader", autocommit=True) as rc,
        db.connect("editor", autocommit=True) as ec,
    ):
        reader = CurriculumClient(rc, roles["reader"]["token"], org)
        editor = CurriculumClient(ec, roles["editor"]["token"], org)
        revision = reader.answer(plan="partial-plan")["revision"]
        assert editor.publish(revision)["release"]
        expected = reader.answer(plan="partial-plan")
        (entry,) = expected["editions"]
        assert entry["coverage"] == "outline" and entry["choice_groups"][0][
            "options"
        ] == ["A", "B"]
        try:
            BinarySource.from_file(Path(tmp) / "absent.xlsx")
        except FileNotFoundError:
            pass
        else:
            raise AssertionError("upstream file unexpectedly found")
        with db.admin(autocommit=True) as root:
            try:
                root.execute(
                    "DELETE FROM cur.document WHERE id=%s", (receipt["document"],)
                )
            except psycopg.Error as exc:
                assert "immutable_record" in exc.diag.message_primary
            else:
                raise AssertionError("deleted supporting extract")
            assert not root.execute(
                "SELECT FROM cur.occurrence WHERE edition_id=%s", (entry["id"],)
            ).fetchall()
        assert reader.answer(plan="partial-plan") == expected


def classification(db, args, delivery):
    from test_m3_academic import (
        create_category,
        create_taxonomy,
        create_taxonomy_version,
    )

    org, roles, proof = args
    edition = delivery["editions"][0]["id"]
    with db.admin() as root:
        (digest,) = root.execute(
            "SELECT sha256 FROM prv.source_artifact WHERE id=%s",
            (proof["artifact_id"],),
        ).fetchone()
    tax = create_taxonomy(db, *args)
    with db.connect("editor", autocommit=False) as conn:
        version = str(create_taxonomy_version(db, *args, connection=conn, taxonomy_id=tax, digest=digest))
        category = str(create_category(db, *args, connection=conn, version_id=version, code="one"))
    event = {
        "sequence": 1,
        "key": f"{edition}:63:{version}:{category}",
        "action": "accept",
        "kind": "classification",
        "review": "independent",
        "edition": edition,
        "plan_locator": "63",
        "taxonomy_version": version,
        "category": category,
        "algorithm": "method-v1",
        "input_sha256": "b" * 64,
        "review_status": "needs_review",
        "document": delivery["document"],
        "locator": "63",
    }
    with ExitStack() as stack:

        def client(role):
            conn = stack.enter_context(db.connect(role, autocommit=True))
            return CurriculumClient(conn, roles[role]["token"], org)

        review, reader, editor = map(client, ("reviewer", "reader", "editor"))
        revision = reader.answer(plan="control-plan")["revision"]
        for field in ("algorithm", "input_sha256"):
            invalid = event.copy()
            del invalid[field]
            try:
                review.edit_catalog(revision, [invalid])
            except psycopg.errors.NotNullViolation as exc:
                assert exc.diag.column_name == field
            else:
                raise AssertionError(field)
        change = review.edit_catalog(revision, [event])
        assert change["status"] == "accepted"
        assert editor.publish(change["revision"])["release"]
        answer = reader.answer(plan="control-plan")
        labels = answer["editions"][0]["classifications"]
        assert len(labels) == 1 and labels[0]["review_status"] == "needs_review"
        try:
            review.edit_catalog(
                change["revision"], [dict(event, review_status="approved")]
            )
        except psycopg.errors.InvalidParameterValue as exc:
            assert "immutable_catalog_prefix" in exc.diag.message_primary
        else:
            raise AssertionError("retroactive approval")
        with db.admin(autocommit=True) as root:
            for sql in (
                "UPDATE cur.content_version SET title='changed' WHERE edition_id=%s",
                "DELETE FROM cur.control WHERE edition_id=%s",
            ):
                try:
                    root.execute(sql, (edition,))
                except psycopg.Error as exc:
                    assert "immutable_record" in exc.diag.message_primary
                else:
                    raise AssertionError("published row changed")
        assert reader.answer(plan="control-plan") == answer


def main():
    global package, active_port
    if not __debug__:
        raise RuntimeError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", type=Path, required=True)
    root = parser.parse_args().product.resolve()
    package = Path(andromeda_db2.__file__).resolve().parent
    assert "site-packages" in package.parts
    sys.path.insert(0, str(root / "backend/db_v2/tests"))
    import conftest

    with tempfile.TemporaryDirectory(prefix="db2-parity-") as tmp:
        cluster = conftest.DisposableCluster(Path(tmp))
        try:
            cluster.start()
            active_port = cluster.port
            with patch.object(conftest, "run_migrations", migrate):
                config = conftest.template_cluster.__wrapped__(cluster)
            db = conftest._make_test_database(config, config["template_db"])
            results = schema(db)
            args = issuers(db)
            manifest(db, args)
            delivery = curriculum(db, args)
            classification(db, args, delivery)
            excerpt(db, args, delivery, tmp)
            competing(db, args)
            partner(db)
            results.update(
                synthetic=True,
                postgres=cluster.server_version_num,
                cases=[
                    "issuers",
                    "manifest",
                    "curriculum",
                    "classification",
                    "excerpt",
                    "competing",
                    "partner",
                ],
                size_mib=sum(
                    f.stat().st_size for f in Path(tmp).rglob("*") if f.is_file()
                )
                // 1048576,
            )
        finally:
            cluster.stop()
    print(json.dumps(results))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - never emit DSNs or SQL parameters
        import traceback

        print(
            json.dumps(
                {
                    "error": type(error).__name__,
                    "sqlstate": getattr(error, "sqlstate", None),
                    "frames": [
                        (f.name, f.lineno)
                        for f in traceback.extract_tb(error.__traceback__)[-8:]
                    ],
                }
            )
        )
        sys.exit(1)
