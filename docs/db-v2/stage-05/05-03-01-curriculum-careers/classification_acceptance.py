"""Verify native Product classification review against both historical definitions."""

import argparse
import secrets
import sys
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import andromeda_db2
from alembic import command
from alembic.config import Config
from andromeda_db2.bootstrap import create_test_login
from andromeda_db2.curriculum import BinarySource, CurriculumClient
from psycopg.errors import ForeignKeyViolation
from sqlalchemy.engine import URL

from historical import taxonomy_sources
from lab import write_json
from model import canonical
from product_validation import academic_versions, add_org, demand


def register_taxonomies(db, org, tokens, product, roles, seed_provenance):
    bound = []
    # The published version and its hierarchy commit together from migration 0034.
    with db.connect("editor", autocommit=False) as conn:
        for record in taxonomy_sources(product):
            key, version = record["id"], record["version"]
            definition = canonical(record).encode()
            witness = seed_provenance(db, org, roles, label=key, payload=definition)
            anchor = (witness["observation_id"], witness["decision_id"])
            base = (tokens["editor"], org)
            taxonomy = conn.execute(
                """SELECT cls.create_taxonomy(%s,%s::uuid,%s,%s,'Historical classification',
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
                (*base, key, key, *anchor, f"classification:{key}"),
            ).fetchone()[0]
            version_ref = conn.execute(
                """SELECT cls.create_taxonomy_version(%s,%s::uuid,%s::uuid,%s,%s,
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
                (
                    *base,
                    taxonomy,
                    version,
                    sha256(definition).hexdigest(),
                    *anchor,
                    f"classification:{key}:{version}",
                ),
            ).fetchone()[0]
            categories = []
            for category in record["categories"]:
                ordinal = category["ordinal"]
                code = category["code"]
                category_ref = conn.execute(
                    """SELECT cls.create_taxonomy_category(%s,%s::uuid,%s::uuid,%s,%s,%s,%s,
                    p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,p_idempotency_key=>%s)""",
                    (
                        *base,
                        version_ref,
                        code,
                        code,
                        f"Archived code {code}",
                        ordinal,
                        *anchor,
                        f"classification:{key}:{version}:{ordinal}",
                    ),
                ).fetchone()[0]
                categories.append(str(category_ref))
            bound.append(
                {
                    "key": key,
                    "version": version,
                    "version_ref": str(version_ref),
                    "categories": categories,
                    "definition_sha256": sha256(definition).hexdigest(),
                }
            )
    return bound


class SyntheticContent:
    version = "classification-fixture-v1"

    def __init__(self, academic):
        self.academic = academic

    def parse(self, _):
        return [
            {
                "plan": "control:plan",
                "cohort": 2025,
                "implementation_version": self.academic,
                "coverage": "parsed",
                "groups": [],
                "elements": [
                    {
                        "locator": "fixture:1",
                        "block": "one",
                        "title": "Synthetic semantic control",
                        "kind": "item",
                        "scope": "mandatory",
                        "terms": [
                            {
                                "semester": 1,
                                "control_state": "unknown",
                                "controls": [],
                                "quantities": [
                                    {
                                        "measure": "hours",
                                        "unit": "academic_hour",
                                        "state": "known",
                                        "value": 0,
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        ]


def controls(db, product, setup_roles, seed_provenance):
    org, roles, provenance = add_org(
        db, "taxonomy-controls", setup_roles, seed_provenance
    )
    tokens = {
        name: data["token"] for name, data in roles.items() if isinstance(data, dict)
    }
    catalogs = register_taxonomies(db, org, tokens, product, roles, seed_provenance)
    demand(
        [len(c["categories"]) for c in catalogs] == [16, 22],
        "incorrect classification source counts",
    )
    version = academic_versions(
        db,
        org,
        tokens,
        provenance,
        {"control": {2025}},
        {
            "control": {
                "code": "09.03.04",
                "direction": "Software Engineering",
                "name": "Control",
            }
        },
    )
    payload = b'{"projection":"synthetic classified plan"}'
    source = BinarySource(
        source_key="classification-control",
        edition="v1",
        publisher="Synthetic control",
        origin="https://example.test/classification",
        observed_at=datetime(2026, 1, 1, tzinfo=UTC),
        media_type="application/json",
        payload=payload,
        expected_sha256=sha256(payload).hexdigest(),
    )
    with db.connect("importer", autocommit=True) as conn:
        delivery = CurriculumClient(conn, tokens["importer"], org).deliver(
            "classification-control",
            source,
            SyntheticContent(version["control"][2025]),
        )
    ref = delivery["editions"][0]["id"]
    events = []
    for pos, (catalog, status) in enumerate(
        zip(catalogs, ("needs_review", "approved"), strict=True), 1
    ):
        category = catalog["categories"][0]
        scope = catalog["version_ref"]
        key = f"{ref}:fixture:1:{scope}:{category}"
        events.append(
            {
                "sequence": pos,
                "kind": "classification",
                "key": key,
                "action": "accept",
                "review": "Synthetic independent decision",
                "taxonomy_version": scope,
                "category": category,
                "edition": ref,
                "plan_locator": "fixture:1",
                "algorithm": "classifier-fixture-v1",
                "input_sha256": source.sha256,
                "review_status": status,
                "document": delivery["document"],
                "locator": "fixture:1",
            }
        )

    with (
        db.connect("reader", autocommit=True) as rd,
        db.connect("editor", autocommit=True) as wr,
        db.connect("reviewer", autocommit=True) as rv,
    ):
        reader = CurriculumClient(rd, tokens["reader"], org)
        publisher = CurriculumClient(wr, tokens["editor"], org)
        editor = CurriculumClient(rv, tokens["reviewer"], org)
        base = reader.answer(plan="control:plan")["revision"]
        active = editor.edit_catalog(base, events)["revision"]
        prior = publisher.publish(active)["release"]

        def outcome(release=None):
            data = reader.answer(plan="control:plan", release=release)
            return {
                row["taxonomy"]: (
                    row["taxonomy_version"],
                    row["category"],
                    row["review_status"],
                )
                for row in data["editions"][0]["classifications"]
            }

        before = outcome()
        demand(
            before["bmstu-subject-domain-16"][2] == "needs_review",
            "unreviewed 16-category result was promoted",
        )
        demand(before["taxonomy-22"][2] == "approved", "22-category status lost")
        category = catalogs[1]["categories"][0]
        wrong = dict(
            events[0],
            sequence=3,
            category=category,
            key=f"{ref}:fixture:1:{catalogs[0]['version_ref']}:{category}",
        )
        try:
            editor.edit_catalog(active, [*events, wrong])
        except ForeignKeyViolation:
            pass
        else:
            raise RuntimeError("foreign category accepted")
        demand(outcome() == before, "rejected review altered catalog")
        update = dict(
            events[0],
            sequence=3,
            review_status="approved",
            review="Approve only the 16-category decision",
        )
        new = editor.edit_catalog(active, [*events, update])["revision"]
        demand(
            reader.answer(plan="control:plan")["status"] == "stale",
            "catalog update did not gate older result",
        )
        publisher.publish(new)
        after = outcome()
        demand(
            after["bmstu-subject-domain-16"][2] == "approved",
            "16-category approval lost",
        )
        demand(
            after["taxonomy-22"] == before["taxonomy-22"] and outcome(prior) == before,
            "histories are entangled",
        )
    return {
        "category_counts": [16, 22],
        "before": before,
        "after": after,
        "history_preserved": True,
        "foreign_category_rejected": True,
        "synthetic_classification": True,
    }


@contextmanager
def isolated_database(product):
    demand(
        product not in Path(andromeda_db2.__file__).resolve().parents,
        "install the SDK outside the checkout",
    )
    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    import os

    from auth_helpers import seed_provenance, setup_org_roles
    from helpers import GROUP_FOR_ROLE, LOGIN_ROLES, DisposableCluster, TestDatabase

    name = "andromeda_db2_test_taxonomy_controls"
    with tempfile.TemporaryDirectory(prefix="stage0532-taxonomy-") as work:
        cluster = DisposableCluster(Path(work))
        try:
            cluster.start()
            deployed = cluster.bootstrap(name)
            os.environ.update(
                ANDROMEDA_DB2_ENVIRONMENT="test",
                ANDROMEDA_DB2_EXPECTED_DATABASE=name,
                ANDROMEDA_DB2_URL=deployed["migrator_dsn"],
            )
            alembic = Config()
            alembic.set_main_option(
                "script_location",
                str(Path(andromeda_db2.__file__).parent / "migrations"),
            )
            command.upgrade(alembic, "head")
            dsns = {}
            for role, user in LOGIN_ROLES.items():
                _, password = create_test_login(
                    cluster.admin_dsn(),
                    "postgres",
                    user,
                    GROUP_FOR_ROLE[role],
                    secrets.token_urlsafe(24),
                )
                dsns[role] = URL.create(
                    "postgresql",
                    username=user,
                    password=password,
                    host="127.0.0.1",
                    port=cluster.port,
                    database=name,
                ).render_as_string(hide_password=False)
            db = TestDatabase(
                cluster.admin_dsn(name), name, dsns, deployed["migrator_dsn"]
            )
            yield db, setup_org_roles, seed_provenance
        finally:
            cluster.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    product = args.product.resolve()
    with isolated_database(product) as (db, setup_roles, seed_provenance):
        write_json(args.out, controls(db, product, setup_roles, seed_provenance))


if __name__ == "__main__":
    main()
