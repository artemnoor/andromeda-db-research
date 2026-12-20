"""Rehearse the manual Campus adapter upgrade, mixed backup, and recovery."""

import hashlib
import json
import os
import secrets
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from pathlib import Path
from uuid import uuid4

import psycopg
from andromeda_db2 import operations_publication as pub
from andromeda_db2.extensions import Contract, Item, Writer
from auth_helpers import seed_provenance
from psycopg import sql
from remediation_helpers import make_org
from test_0512_legacy import (
    legacy as legacy,  # noqa: PLC0414 - re-exported pytest fixture
)
from test_remediation_migration_upgrade import _upgrade

ADAPTER = Path(__file__).resolve().parents[1] / "evolution-03/campus/adapter.sql"
KIT = Contract(
    {
        "kind": "ext_kit",
        "channel": "equipment",
        "version": 1,
        "fields": {
            "title": {"type": "text"},
            "quantity": {"type": "integer", "min": 1},
        },
    }
)


def _campus(db, org):
    oid, roles = org["org_id"], org["roles"]
    et, rt = roles["editor"]["token"], roles["reviewer"]["token"]
    room, talk = (
        seed_provenance(db, oid, roles, label=label) for label in ("room", "forum")
    )
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("reviewer", autocommit=True) as r,
        db.admin(autocommit=True) as c,
    ):
        campus = e.execute(
            """SELECT core.create_campus(%s,%s,'A','known','A','A',
               NULL,NULL,'active',NULL,NULL,false,false,%s,%s,'campus-a')""",
            (et, oid, room["observation_id"], room["decision_id"]),
        ).fetchone()[0]
        adapter = ADAPTER.read_text(encoding="utf-8")
        # Source from 3faa5d6, with CRLF normalized by read_text.
        assert hashlib.sha256(adapter.encode()).hexdigest() == (
            "c168d478cd07a4066620ef6a3bf9a8edb11138a15facafa39288ea33096acaa3"
        )
        c.execute(adapter)
        club, host, speaker, event, venue, vv, edition = [uuid4() for _ in range(7)]
        c.execute("INSERT INTO campus_lab.club VALUES (%s,%s,'Science')", (club, oid))
        c.execute(
            "INSERT INTO campus_lab.member VALUES (%s,%s),(%s,%s)",
            (host, oid, speaker, oid),
        )
        c.execute("INSERT INTO campus_lab.event VALUES (%s,%s)", (event, club))
        c.execute(
            """INSERT INTO campus_lab.venue(id,version_id,site_version,room,obs,decision)
            VALUES (%s,%s,%s,'101',%s,%s)""",
            (
                venue,
                vv,
                campus["version_id"],
                room["observation_id"],
                room["decision_id"],
            ),
        )
        c.execute(
            """INSERT INTO campus_lab.edition
               (id,event,rev,title,venue,slot,organizer,speaker,obs,decision)
               VALUES (%s,%s,1,'Robotics',%s,
                 tstzrange('2027-01-10 09:00+00','2027-01-10 10:00+00','[)'),%s,%s,%s,%s)""",
            (
                edition,
                event,
                venue,
                host,
                speaker,
                talk["observation_id"],
                talk["decision_id"],
            ),
        )
        c.execute(
            "INSERT INTO campus_lab.booking SELECT event,venue,slot FROM campus_lab.edition"
        )
        rid = pub.create_release(e, et, oid, "campus", "robotics")
        pub.add_manifest_entries(
            e, et, rid, [("ext_event", str(edition)), ("ext_venue", str(vv))]
        )
        dec = pub.create_decision(r, rt, oid, "publish", "forum", [rid])
        validation = pub.validate_release(r, rt, rid, dec, policy_key="campus-lab")
        assert validation["status"] == "passed", validation["errors"]
        pub.activate_release(e, et, rid, "publish")
        return rid


def _snapshot(db, org, rid, channel, contract):
    token = org["roles"]["reader"]["token"]
    with db.connect("reader", autocommit=True) as rd:
        issue = pub.read_active_release(rd, token, org["org_id"], channel)
        assert issue["id"] == rid
        assert pub.verify_release(rd, token, rid)["valid"]
        evidence = issue["coverage_report"]["evidence"]
        assert evidence["contract"] == contract and evidence["unclassified"] == 0
        assert pub.read_release(rd, token, rid)["entries"] == issue["entries"]
    # Rebuild bindings from physical sources without pub.domain_catalog,
    # pub.entry_basis or the version-specific proof implementation.
    if contract == "basis-v1":
        rows = sql.SQL("""
            SELECT 'ext_event' kind,id ver,obs,decision FROM campus_lab.edition
            UNION ALL
            SELECT 'ext_venue',version_id,obs,decision FROM campus_lab.venue
        """)
        assert KIT.kind not in evidence["predicates"]
    else:
        rows = sql.SQL("""
            SELECT r.kind,r.version_id ver,r.observation_id obs,r.decision_id decision
              FROM ext.revision r JOIN ext.ext_kit_v1 USING(kind,version_id)
        """)
        assert evidence["predicates"] == {KIT.kind: ["quantity", "title"]}
    with db.admin() as c:
        bindings = c.execute(
            sql.SQL("""
                WITH physical AS ({})
                SELECT count(*),prv.json_digest(jsonb_agg(jsonb_build_array(
                         p.kind,p.ver,e.content_digest,p.obs,p.decision)
                         ORDER BY p.kind COLLATE "C",p.ver))
                  FROM pub.release_manifest_entry e JOIN physical p
                    ON p.kind=e.component_kind AND p.ver=e.row_version_ref
                 WHERE e.release_id=%s
            """).format(rows),
            (rid,),
        ).fetchone()
        assert bindings == (len(issue["entries"]), evidence["bindings"])
    return issue["entries"], issue["manifest_digest"], evidence


def _kit(db, org, key, title):
    roles = org["roles"]
    source = seed_provenance(db, org["org_id"], roles, label=key)
    item = Item(
        KIT,
        key,
        {"title": title, "quantity": 3},
        source["observation_id"],
        source["decision_id"],
        valid_from_open=True,
        valid_to_open=True,
    )
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("importer", autocommit=True) as i,
    ):
        writer = Writer(
            org["org_id"], e, roles["editor"]["token"], i, roles["importer"]["token"]
        )
        result = writer.write([item])
        assert len(result[key]["receipts"]) == 2
        assert writer.write([item]) == result
        return result[key]["version_id"]


@contextmanager
def _restored(cluster, source):
    name = "andromeda_db2_test_restore_" + secrets.token_hex(5)
    env = {
        "PGPASSWORD": cluster.password,
        "PGUSER": "postgres",
        "PGHOST": "127.0.0.1",
        "PGPORT": str(cluster.port),
    }

    def invoke(tool, *args):
        run = subprocess.run(
            [cluster._bin(tool), *args],
            check=False,
            env={**os.environ, **env},
            timeout=180,
            capture_output=True,
        )
        if run.returncode:
            raise AssertionError(f"{tool} exited {run.returncode}")

    with tempfile.TemporaryDirectory(dir=os.environ["ANDROMEDA_DB2_TMP"]) as tmp:
        archive = str(Path(tmp) / "mixed.dump")
        invoke(
            "pg_dump", "--format=custom", "--file", archive, "--dbname", source.database
        )
        info = cluster.bootstrap(name)
        target = replace(
            source,
            database=name,
            admin_dsn=cluster.admin_dsn(name),
            migrator_dsn=info["migrator_dsn"],
            role_dsns={
                k: psycopg.conninfo.make_conninfo(dsn, dbname=name)
                for k, dsn in source.role_dsns.items()
            },
        )
        try:
            with target.admin() as c:
                assert c.execute("SELECT current_database()").fetchone()[0] == name
                c.execute("DROP SCHEMA db2_meta CASCADE")
                assert not c.execute(
                    """SELECT FROM pg_namespace WHERE nspname NOT LIKE 'pg_%'
                       AND nspname NOT IN ('public','information_schema')"""
                ).fetchall()
            invoke(
                "pg_restore",
                "--exit-on-error",
                "--single-transaction",
                "--dbname",
                name,
                archive,
            )
            with target.admin() as c:
                c.execute("SET ROLE andromeda_db2_owner")
                c.execute("DELETE FROM db2_meta.environment")
                c.execute(
                    "INSERT INTO db2_meta.environment(environment,database_name) VALUES ('test',current_database())"
                )
            yield target
        finally:
            with psycopg.connect(cluster.admin_dsn("postgres"), autocommit=True) as c:
                c.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                        sql.Identifier(name)
                    )
                )


def test_restore_extension(legacy, template_cluster):
    cluster = template_cluster["cluster"]
    assert cluster.server_version_num == "160012"
    _upgrade(legacy.migrator_dsn, legacy.database, "0011_hardening")
    org = make_org(legacy, "robotics")
    original = _campus(legacy, org)

    def old(db):
        return _snapshot(db, org, original, "campus", "basis-v1")

    first = old(legacy)
    assert {e["component_kind"] for e in first[0]} == {"ext_event", "ext_venue"}
    assert len(first[0]) == first[2]["structural_rows"] == 2
    _upgrade(legacy.migrator_dsn, legacy.database, "0012_extension")
    assert old(legacy) == first
    with legacy.admin() as c:
        c.execute("SET ROLE andromeda_db2_owner")
        KIT.install(c)
    initial = _kit(legacy, org, "lab", "Robotics kit")
    with (
        legacy.connect("editor", autocommit=True) as e,
        legacy.connect("reviewer", autocommit=True) as r,
    ):
        roles = org["roles"]
        result = pub.publish_release(
            e,
            roles["editor"]["token"],
            r,
            roles["reviewer"]["token"],
            org["org_id"],
            KIT.channel,
            "kits",
            valid_on=date(2027, 1, 10),
            policy_key=KIT.kind,
        )
        assert result["validation"]["status"] == "passed"

    def new(db):
        return _snapshot(db, org, result["release_id"], KIT.channel, "basis-v2")

    second = new(legacy)
    assert len(second[0]) == 1 and second[0][0]["component_kind"] == KIT.kind
    assert second[2]["predicate_fields"] == 2
    assert old(legacy) == first
    for revision in (
        "0013_registry",
        "0014_manifest",
        "0015_receipts",
        "0016_dependencies",
        "0017_temporal_basis",
    ):
        _upgrade(legacy.migrator_dsn, legacy.database, revision)
        assert old(legacy) == first and new(legacy) == second, revision
    with _restored(cluster, legacy) as restored:
        for key in ("editor", "importer", "reviewer", "reader"):
            role = org["roles"][key]
            role["token"] = restored.issue_token_for(
                key, role["actor_id"], [key], org["org_id"]
            )
        assert old(restored) == first and new(restored) == second
        assert _kit(restored, org, "new", "Sensor kit") != initial
        with restored.admin() as c:
            assert c.execute("SELECT count(*) FROM ext.ext_kit_v1").fetchone()[0] == 2
        assert old(restored) == first and new(restored) == second
    print(
        "RESTORE_JSON="
        + json.dumps(
            {
                "postgres": 160012,
                "source": "0011_hardening",
                "typed_source": "0012_extension",
                "target": "0017_temporal_basis",
                "manual_adapter_unchanged": True,
                "basis_v1_entries": len(first[0]),
                "basis_v2_entries": len(second[0]),
                "predicate_fields": second[2]["predicate_fields"],
                "dump_exit": 0,
                "restore_exit": 0,
                "post_restore_write_replayed": True,
                "historical_evidence_equal": True,
                "verified_releases": 2,
            },
            sort_keys=True,
        )
    )
