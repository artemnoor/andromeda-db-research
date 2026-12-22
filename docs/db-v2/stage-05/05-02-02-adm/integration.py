"""Run the review fixture and the public projection on a temporary SDK database."""

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import psycopg
from contract import checksum, terminal

HERE = Path(__file__).resolve().parent
PG = HERE.parent / "05-02-01-admission" / "postgres"
sys.path.insert(0, str(PG))
import sdk_check
from run import scalar

PINS = (
    "e436fbbfe73434d4b07b6c9a3fbc1d198abf7036",
    "d44e99cfb03c4ede425a62b6b58b6817c1970bb4",
)


def review(c):
    c.execute((HERE / "review.sql").read_text(encoding="utf8"))
    c.execute("""INSERT INTO stream(id,grp,holder,last_release,head)
                 VALUES (1,9,1,'r920','r920'), (2,9,2,'r930','r930');
                 INSERT INTO event VALUES ('r920',1,NULL,'initial',1),('r930',2,NULL,'initial',1)""")
    c.execute("select prepare_case(921,9,'change')")
    assert scalar(c, "select resolve_case(921,'source_changed','dispute')") == "blocked"
    withdraw = "select withdraw_once('922',1,1,'r920','signed test')"
    assert scalar(c, withdraw) == "released"
    assert scalar(c, withdraw) == "duplicate"
    assert scalar(c, "select withdraw_once('922',1,1,'r920','different')") == "conflict"
    assert c.execute(
        "select last_release,head,holder,rev from stream where id=1"
    ).fetchone() == ("r920", "w922", None, 1)
    assert scalar(c, "select resolve_case(921,'certified','old')") == "blocked"
    assert scalar(c, "select resolve_case(921,'rejected','decision')") == "rejected"
    c.execute("select prepare_case(923,9,'retry')")
    c.execute("update stream set rev=rev+1 where id=2")
    assert scalar(c, "select resolve_case(923,'certified','stale')") == "blocked"
    assert (
        scalar(c, "select resolve_case(923,'superseded','new facts')") == "superseded"
    )
    c.execute("select prepare_case(924,9,'rebuild')")
    # Reject the second stream after the first was written.
    c.execute("alter table event add check(code <> 'r924s2')")
    try:
        with c.transaction():
            c.execute("select resolve_case(924,'certified','ok')")
    except psycopg.errors.CheckViolation:
        pass
    else:
        raise AssertionError("fault injection did not fire")
    assert c.execute("select head,rev from stream order by id").fetchall() == [
        ("w922", 1),
        ("r930", 1),
    ]
    assert scalar(c, "select count(*) from event") == 3
    c.execute("alter table event drop constraint event_code_check")
    assert scalar(c, "select resolve_case(924,'certified','ok')") == "applied"
    assert scalar(c, "select resolve_case(924,'certified','ok')") == "closed"
    assert scalar(c, withdraw) == "duplicate"
    assert c.execute("select head,holder from stream order by id").fetchall() == [
        ("r924s1", 101),
        ("r924s2", 102),
    ]
    assert scalar(c, "select count(*) from transition") == 8
    events = c.execute(
        "select code,parent,operation,seats from event order by code"
    ).fetchall()
    c.execute("select prepare_case(925,9,'another correction')")
    assert (
        scalar(c, "select withdraw_once('926',2,102,'r924s2','confirmed')")
        == "released"
    )
    assert (
        scalar(c, "select resolve_case(925,'certified','racing decision')") == "blocked"
    )
    assert c.execute("select head,holder from stream where id=2").fetchone() == (
        "w926",
        None,
    )
    # The SDK test below explicitly publishes the historical cut ending at 924.
    return events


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
            "select to_regclass('adm.offering'), to_regclass('prv.completeness_proof')"
        ).fetchone() == (None, None)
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


def main(product):
    def git(*args):
        return subprocess.check_output(["git", "-C", product, *args]).decode().strip()

    head = git("rev-parse", "HEAD")
    if head not in PINS or git("status", "--porcelain", "--", "backend/db_v2"):
        raise ValueError("Expected a clean SDK at a tested revision")
    sdk = product / "backend/db_v2"
    sys.path[:0] = [str(sdk / "tests"), str(sdk)]
    import conftest
    from helpers import DisposableCluster

    with (
        tempfile.TemporaryDirectory() as tmp,
        sdk_check.cluster16(DisposableCluster(Path(tmp))) as cluster,
    ):
        template = conftest.template_cluster.__wrapped__(cluster)
        db = conftest._make_test_database(template, template["template_db"])
        exercise(db, Path(tmp))
    print(
        head[:7], "PG 16.12 PASS: review, rollback, SDK 2/3/5, replay, previous release"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("product", type=Path)
    main(parser.parse_args().product.resolve())
