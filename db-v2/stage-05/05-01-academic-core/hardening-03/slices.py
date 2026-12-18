"""Two real Stage 02 projections under synthetic decisions in a disposable DB."""

import hashlib
import json
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from auth_helpers import seed_provenance, setup_org_roles
from conftest import db, pg_cluster, template_cluster  # noqa: F401
from remediation_helpers import _facts, publish_release

from andromeda_db2 import operations_publication as pub

ROOT = Path(__file__).resolve().parents[3] / "stage-02" / "fixtures"


def load_slice(database, name):
    payload = (ROOT / f"real_{name}_slice.json").read_bytes()
    source = json.loads(payload)
    assert source["synthetic"] is False
    oid = str(uuid.uuid4())
    roles = setup_org_roles(database, oid, read=True)
    ids = {}
    counts = {}
    levels = {}
    with (
        database.connect("importer", autocommit=True) as imp,
        database.connect("editor", autocommit=True) as edit,
    ):
        for i, row in enumerate(source["entities"]):
            props = row["properties"]
            family = row["entity_id"]
            if family == "PRG-001":
                levels[row["instance_id"]] = props["code"]
                continue
            if family not in {"ORG-001", "PRG-004", "PRG-005"}:
                continue
            key = f"{name}-{i}"
            prov = seed_provenance(
                database,
                oid,
                roles,
                label=key,
                payload=json.dumps(row, ensure_ascii=False, sort_keys=True).encode(),
                observed_at=row["recorded_at"],
                rationale="Stage 02 projection, lab only",
            )
            common = roles["editor"]["token"], oid
            evidence = prov["observation_id"], prov["decision_id"], key
            if family == "ORG-001":
                kind = "organization"
                obj = edit.execute(
                    """SELECT core.create_organization(%s,%s,%s,%s,NULL,%s,%s,
                        NULL,NULL,false,false,%s,%s,%s)""",
                    (
                        *common,
                        props["official_name"],
                        props["organization_kind"],
                        props["official_site"],
                        props["status"],
                        *evidence,
                    ),
                ).fetchone()[0]
            elif family == "PRG-004":
                kind = "direction"
                assert ids[props["organization_ref"]] == oid
                obj = edit.execute(
                    """SELECT prg.create_direction(%s,%s,%s,%s,%s,NULL,NULL,%s,
                       NULL,NULL,false,false,%s,%s,%s)""",
                    (
                        *common,
                        levels[props["level_ref"]],
                        props["official_code"],
                        props["name"],
                        props["status"],
                        *evidence,
                    ),
                ).fetchone()[0]
            else:
                kind = "program"
                assert [ids[x] for x in props["owning_organizations"]] == [oid]
                obj = edit.execute(
                    """SELECT prg.create_program(%s,%s,%s,%s,%s,%s,NULL,NULL,
                       NULL,NULL,false,false,%s,%s,%s)""",
                    (
                        *common,
                        ids[props["direction_ref"]],
                        props["name"],
                        props["program_kind"],
                        props["status"],
                        *evidence,
                    ),
                ).fetchone()[0]
            ids[row["instance_id"]] = obj["entity_id"]
            counts[kind] = counts.get(kind, 0) + 1
            _facts(
                imp,
                edit,
                oid,
                roles,
                prov,
                kind,
                obj["entity_id"],
                obj["version_id"],
                props,
                key,
            )
    with database.admin() as c:
        refs = c.execute(
            "SELECT * FROM pub._required_full_snapshot(%s,now())", (oid,)
        ).fetchall()
    assert len(refs) == len(ids) + counts["program"]
    release = publish_release(
        database,
        {"roles": roles, "org_id": oid},
        [(k, str(v)) for k, v in refs],
        key=name,
        policy_key="slice-lab",
    )
    assert release["activation"], release["validation"]["errors"]
    return (
        roles["reader"]["token"],
        release["release_id"],
        {
            "input_sha256": hashlib.sha256(payload).hexdigest(),
            "objects": counts,
            "entries": len(refs),
            "input_entities": len(source["entities"]),
        },
    )


def test_real_slices(db):  # noqa: F811
    with db.admin() as c:
        c.execute("""INSERT INTO pub.publication_policy(
            policy_key,policy_version,channel,validator_version,required_components,sealed_digest)
            SELECT 'slice-lab','1','academic','slice-v1',k,
            pub.compute_policy_digest('slice-lab','1','academic','slice-v1',k)
            FROM (VALUES (ARRAY['organization','direction','program','program_owner'])) AS kinds(k)""")
        c.commit()
    data = {n: load_slice(db, n) for n in ("itmo", "urfu")}
    with db.connect("reader", autocommit=True) as rd:
        for token, rid, result in data.values():
            verification = pub.verify_release(rd, token, rid)
            assert verification["valid"] and verification["snapshot_verified"]
            assert len(pub.read_release(rd, token, rid)["entries"]) == result["entries"]
            for other, _, _ in data.values():
                if other != token:
                    with pytest.raises(psycopg.errors.InsufficientPrivilege):
                        pub.read_release(rd, other, rid)
    with db.admin() as c:
        assert c.execute("""SELECT array_agg(level_code ORDER BY level_code)
            FROM prg.direction_version WHERE official_code='06.03.01'""").fetchone()[
            0
        ] == ["bachelor", "basic_higher"]
    out = {k: v[2] for k, v in data.items()}
    Path(os.environ["SLICE_OUTPUT"]).write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )
