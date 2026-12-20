"""Run the Russian new-type exercise on a disposable DB 2.0 cluster.

Invoke as python comparisons/trails.py PRODUCT LOG_DIRECTORY. The three
data files, decisions, receipts and DDL live only in the temporary lab.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve()
LAB = HERE.parents[1]
TYPE = "ext_trail"
CHANNEL = "trails"


def test_trails(db, tmp_path):
    from andromeda_db2 import operations_publication as pub
    from andromeda_db2.extensions import Bundle, Writer
    from andromeda_db2.extensions.__main__ import main as cli
    from andromeda_db2.intake import claim_run
    from auth_helpers import seed_provenance
    from remediation_helpers import make_org
    from test_domains import DAY, tokens

    def sheet(folder, rows):
        path = tmp_path / folder / "trails.csv"
        path.parent.mkdir()
        path.write_text(rows, encoding="utf-8", newline="\r\n")
        return path

    east = sheet("east", "Код;Название\n001;Лесная тропа\n002;Путь к реке\n")
    west = sheet("west", "Код;Название\n001;Вдоль озера\n")
    revised = sheet(
        "revised",
        "Код;Название;Покрытие\n001;Лесная тропа;Песок\n002;К реке;Грунт\n003;Квартал 7;\n",
    )
    v1, v2 = tmp_path / "v1", tmp_path / "v2"

    def invoke(*args):
        assert cli(list(map(str, args))) == 0

    invoke(
        "scaffold",
        east,
        "--kind",
        TYPE,
        "--channel",
        CHANNEL,
        "--separator",
        "semicolon",
        "--key-column",
        "Код",
        "--key-field",
        "code",
        "-o",
        v1,
    )
    invoke(
        "evolve", revised, v1 / "contracts", "--layout", v1 / "layout.json", "-o", v2
    )
    for root in (v1, v2):
        invoke("check", root / "contracts", "--complete")
    sql = tmp_path / "install.sql"
    invoke("compile", v2 / "contracts", "--complete", "--transaction", "-o", sql)
    assert sql.read_text(encoding="utf-8").count("ext.install(") == 2

    def setup(root):
        schema = Bundle.load(root / "contracts")
        with db.admin() as owner:
            owner.execute("SET LOCAL ROLE andromeda_db2_owner")
            first = schema.install(owner)
            assert first == schema.install(owner)
        return schema, first

    org = make_org(db, "walks")
    oid, roles = org["org_id"], org["roles"]
    et, it, rt, rd = tokens(db, oid, roles)
    receipts = []
    with (
        db.connect("editor", autocommit=True) as e,
        db.connect("importer", autocommit=True) as i,
        db.connect("reviewer", autocommit=True) as reviewer,
        db.connect("reader", autocommit=True) as reader,
    ):

        def upload(path, name, root, bundle, codes, prior=None):
            template = path.parent / "private.json"
            options = {"layout": root / "layout.json", "namespace": name}
            plan = bundle.plan(
                path, preview=True, evidence_template=template, **options
            )
            assert plan["rows"] == len(codes)
            keys = json.loads(template.read_text(encoding="utf-8"))
            assert keys == {f"{name}.{TYPE}:{code}": [None, None] for code in codes}
            # One observed artifact here covers every row of this exact file.
            data = path.read_bytes()
            key = f"{name}-{root.name}"
            ev = seed_provenance(db, oid, roles, label=key, payload=data)
            mapping = {k: [ev["observation_id"], ev["decision_id"]] for k in keys}
            rows = bundle.read(path, evidence=mapping, **options)
            args = (
                i,
                it,
                oid,
                key,
                key,
                hashlib.sha256(data).hexdigest(),
                [ev["artifact_id"]],
            )
            with claim_run(*args) as run:
                assert run.result is None
                writer = Writer(
                    oid, run.writer(e, et, "edit"), et, run.writer(i, it, "ingest"), it
                )
                if prior is None:
                    written = writer.write(rows)
                else:
                    written = writer.revise(rows, previous=prior, edition=key)
                sealed = run.finish(e, et, "succeeded", {"canonical_total": 1})
                versions = sealed["receipt"]["effects"]["by_table"]["ext.revision"]
                assert versions == {"INSERT": len(rows)}
                receipts.append(versions["INSERT"])
            with claim_run(*args) as replay:
                assert replay.result == sealed
            return written

        def publish(version, expected):
            release = pub.publish_release(
                e,
                et,
                reviewer,
                rt,
                oid,
                CHANNEL,
                f"routes-{version}",
                valid_on=DAY,
                policy_key=TYPE,
                policy_version=str(version),
            )
            assert release["validation"]["status"] == "passed"
            rid = release["release_id"]
            data = pub.read_active_release(reader, rd, oid, CHANNEL, exact=True)
            assert (
                data["id"] == rid
                and data["coverage_report"]["evidence"]["unclassified"] == 0
            )
            values = [
                entry["canonical"]["fields"]
                for entry in data["entries"]
                if entry["component_kind"] == TYPE
            ]
            assert len(values) == len(expected)
            assert {
                (v["code"], v["column_1"], v.get("column_2")) for v in values
            } == expected
            # Only the active reader describes the pointer that selected this release.
            fixed = pub.read_release(reader, rd, rid, exact=True)
            assert data["activation_status"] == "active"
            assert set(data) - set(fixed) == {
                "activation_status",
                "activated_at",
                "active_activation_id",
            }
            assert {k: data[k] for k in fixed} == fixed
            return rid, fixed

        old, before = setup(v1)
        first = upload(east, "east", v1, old, ["001", "002"])
        other = upload(west, "west", v1, old, ["001"])
        assert (
            first["east.ext_trail:001"]["entity_id"]
            != other["west.ext_trail:001"]["entity_id"]
        )
        historic = publish(
            1,
            {
                ("001", "Лесная тропа", None),
                ("002", "Путь к реке", None),
                ("001", "Вдоль озера", None),
            },
        )
        new, after = setup(v2)
        assert before.items() <= after.items() and len(after) == 2
        updated = upload(
            revised,
            "east",
            v2,
            new,
            ["001", "002", "003"],
            {**first, "east.ext_trail:003": None},
        )
        for key in first:
            assert first[key]["entity_id"] == updated[key]["entity_id"]
            assert first[key]["version_id"] != updated[key]["version_id"]
            assert updated[key]["ordinal"] == 2
        current = publish(
            2,
            {
                ("001", "Лесная тропа", "Песок"),
                ("002", "К реке", "Грунт"),
                ("003", "Квартал 7", None),
                ("001", "Вдоль озера", None),
            },
        )
        for rid, exported in (historic, current):
            assert pub.verify_release(reader, rd, rid)["valid"]
            assert pub.read_release(reader, rd, rid, exact=True) == exported
    with db.admin() as conn:
        assert conn.execute("SHOW server_version").fetchone() == ("16.12",)
        counts = conn.execute(
            "SELECT count(DISTINCT entity_id),count(*) FROM ext.revision WHERE kind=%s",
            [TYPE],
        ).fetchone()
        assert counts == (4, 6)
    print(
        "TRAILS_JSON="
        + json.dumps(
            {
                "synthetic": True,
                "postgres": "16.12",
                "contracts": len(after),
                "subjects": counts[0],
                "revisions": counts[1],
                "insertions": receipts,
                "confirmed_replays": len(receipts),
                "verified": 2,
                "mixed_versions": True,
                "old_release_equal": True,
                "separate_supplier_keys": True,
            }
        )
    )


def execute():
    sys.path.insert(0, str(LAB))
    from run import lab_environment, private_directory, versions

    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("product", type=Path)
    cli.add_argument("logs", type=Path)
    cli.add_argument("--working", action="store_true", help="mark an unpublished trial")
    args = cli.parse_args()
    product = args.product.resolve(strict=True)
    package = product / "backend/db_v2"
    assert (package / "tests/conftest.py").is_file()
    trees = versions(product, args.working)
    logs = private_directory(args.logs)
    env, scratch = lab_environment(product, logs)
    log = logs / "trails.log"
    with tempfile.TemporaryDirectory(dir=scratch) as root, log.open("xb") as out:
        env.update(
            PYTHONPATH=os.pathsep.join(map(str, [package / "tests", package, LAB])),
            ANDROMEDA_DB2_TMP=root,
            TMP=root,
            TEMP=root,
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "no:cacheprovider",
                "-p",
                "conftest",
                "--tb=short",
                "-vv",
                "-rP",
                str(HERE) + "::test_trails",
            ],
            cwd=package,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
        )
    assert versions(product, args.working) == trees
    data = log.read_text(encoding="utf-8")
    assert data.count("::test_trails PASSED") == 1 and " 1 passed in " in data
    (line,) = [row for row in data.splitlines() if row.startswith("TRAILS_JSON=")]
    summary = json.loads(line.removeprefix("TRAILS_JSON="))
    assert summary["insertions"] == [2, 1, 3]
    with (logs / "trails.json").open("x", encoding="utf-8", newline="\n") as out:
        json.dump(
            {"trees": trees, "observed": summary},
            out,
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
        out.write("\n")


if __name__ == "__main__":
    execute()
