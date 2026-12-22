"""Replay the 0017 public consumer on the 0019 catalog in disposable PG16."""

import inspect
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

here = Path(__file__).resolve().parent
contract = here.parent / "05-02-02-adm"
sdk = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path[:0] = [str(contract), str(sdk), str(sdk / "tests")]
from conftest import _make_test_database, template_cluster
from helpers import DisposableCluster
from integration import PG, checksum, review, terminal
from integration import exercise as prior_exercise


# Source: 05-02-02-adm/integration.py, with the catalog assertion for 0019.
# isort: off
def exercise(db, work):
    from andromeda_db2 import operations_publication as pub
    from andromeda_db2.extensions import Bundle, Writer
    from remediation_helpers import make_org
    from test_0513_extensions import _publish

    bundle = Bundle.load(PG / "outcome.toml")
    with db.admin() as c:
        c.execute("set role andromeda_db2_owner")
        # Use the actual catalog after migrations, not SQL file names.
        for table, columns in {
            "prg.implementation_version": "version_id entity_id program_id organization_id admission_year",
            "prg.direction_version": "version_id entity_id",
            "prv.accepted_fact": "canonical_version_id predicate value_digest decision_id",
            "prv.document_fragment": "id",
            "prv.observation": "id",
            "pub.release_manifest_entry": "release_id component_kind row_version_ref content_digest",
            "pub.release": "id scope_org_id channel manifest_digest",
            "pub.release_activation": "release_id validation_id manifest_digest previous_activation_id",
            "pub.release_validation": "receipt_ids evaluated_at coverage_report",
            "pub.outbox_event": "publication_event_id",
            "gov.access_epoch": "epoch",
            "ing.run_command": "run_id transaction_id",
            "ing.run_effect": "transaction_id relation_name row_key row_digest",
        }.items():
            actual = {
                r[0]
                for r in c.execute(
                    "select attname from pg_attribute where attrelid=%s::regclass and attnum>0 and not attisdropped",
                    (table,),
                )
            }
            assert set(columns.split()) <= actual, (table, actual)
        assert c.execute(
            "select to_regclass('adm.offering') is not null, to_regclass('prv.completeness_proof')"
        ).fetchone() == (True, None)
        assert bundle.install(c) == bundle.install(c)
    with db.admin() as c:
        events = review(c)
    org = make_org(db, "admission")
    university = str(org["org_id"])
    lines = []
    for code, parent, operation, seats in events:
        fields = {
            "release_code": code,
            "seats": seats,
            "operation": operation,
            "predecessor": parent or "root",
            "university": university,
        }
        fields["checksum"] = checksum(fields)
        lines.append(
            json.dumps(
                {
                    "kind": "ext_adm_outcome",
                    "version": 1,
                    "key": code,
                    "fields": fields,
                    "valid_from": "2026-01-01",
                    "valid_to_open": True,
                }
            )
        )
    payloads = [json.loads(line)["fields"] for line in lines]
    codes = {item["release_code"] for item in payloads}
    assert terminal(payloads, university, codes) == (
        "ready",
        {"r924s1": 1, "r924s2": 1},
    )
    path = work / "public.jsonl"
    path.write_text("\n".join(lines), encoding="utf8")
    rows = bundle.read(
        path,
        observation_id=org["prov"]["observation_id"],
        decision_id=org["prov"]["decision_id"],
    )
    roles = org["roles"]
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("importer", autocommit=True) as i,
        db.connect("reviewer", autocommit=True) as r,
        db.connect("reader", autocommit=True) as rd,
    ):
        writer = Writer(
            org["org_id"], e, roles["editor"]["token"], i, roles["importer"]["token"]
        )
        token = roles["reader"]["token"]
        for n, subset in enumerate(
            (
                ["initial"],
                ["initial", "withdrawal"],
                ["initial", "withdrawal", "application"],
            )
        ):
            batch = [x for x in rows if x.fields["operation"] in subset]
            result = writer.write(batch)
            assert result == writer.write(batch)
            assert len(result) == (2, 3, 5)[n] and all(
                x["receipts"] for x in result.values()
            )
            release = _publish(
                e, r, org, bundle.contracts[0], f"adm-{n}", date(2026, 8, 1)
            )
            active = pub.read_active_release(
                rd, token, org["org_id"], "admission", exact=True
            )
            assert active["id"] == release["release_id"]
            assert release["entry_counts"]["ext_adm_outcome"] == len(batch)
            assert active["coverage_report"]["evidence"]["unclassified"] == 0
            public = [
                x["canonical"]["fields"]
                for x in active["entries"]
                if x["component_kind"] == "ext_adm_outcome"
            ]
            snapshot_codes = {x.fields["release_code"] for x in batch}
            expected = (
                {"r920": 1, "r930": 1},
                {"w922": 0, "r930": 1},
                {"r924s1": 1, "r924s2": 1},
            )[n]
            assert terminal(public, university, snapshot_codes) == ("ready", expected)
            assert pub.verify_release(rd, token, active["id"])["valid"]
            if n == 1:
                previous = active["id"]
                frozen = pub.read_release(rd, token, previous, exact=True)["entries"]
        rd.execute("set time zone 'Asia/Kathmandu'")
        assert pub.verify_release(rd, token, previous)["snapshot_verified"]
        assert pub.read_release(rd, token, previous, exact=True)["entries"] == frozen
    with db.admin() as c:
        actual = c.execute("""select release_code,predecessor,operation,seats,checksum
                             from ext.ext_adm_outcome_v1 order by release_code""").fetchall()
        assert actual == [
            tuple(
                row[k]
                for k in (
                    "release_code",
                    "predecessor",
                    "operation",
                    "seats",
                    "checksum",
                )
            )
            for row in payloads
        ]


# isort: on
def run():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    expected = inspect.getsource(prior_exercise).replace(
        "select to_regclass('adm.offering'),", "select to_regclass('adm.offering') is not null,"
    ).replace("== (None, None)", "== (True, None)")
    assert inspect.getsource(exercise) == expected
    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"]) as root:
        cluster = DisposableCluster(Path(root))
        try:
            cluster.start()
            template = template_cluster.__wrapped__(cluster)
            db = _make_test_database(template, template["template_db"])
            with db.admin() as conn:
                assert conn.execute("select to_regclass('adm.mandate') is not null").fetchone()[0]
            exercise(db, Path(root))
        finally:
            cluster.stop()
    print("0019 PASS: catalog, review, rollback, SDK 2/3/5, replay, previous release")


if __name__ == "__main__":
    run()
