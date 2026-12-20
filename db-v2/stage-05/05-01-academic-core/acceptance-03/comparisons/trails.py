"""Run the Russian new-type exercise on a disposable DB 2.0 cluster.

Invoke as python comparisons/trails.py PRODUCT LOG_DIRECTORY. The three
data files, decisions, receipts and DDL live only in the temporary lab.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve()
LAB = HERE.parents[1]
TYPE = "ext_trail"
CHANNEL = "trails"


def test_trails(db, tmp_path):
    from andromeda_db2 import operations_publication as pub
    from andromeda_db2.extensions import Bundle, Writer
    from andromeda_db2.extensions.__main__ import main as cli
    from andromeda_db2.sources import CapturedFile
    from remediation_helpers import make_org

    from comparisons.file_feed import file_attempt, mapping_revision, typed_receipts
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
    editor_token, importer_token, reviewer_token, reader_token = tokens(db, oid, roles)
    receipts = []
    published = []
    maps = []
    with (
        db.connect("editor", autocommit=True) as editor,
        db.connect("importer", autocommit=True) as importer,
        db.connect("reviewer", autocommit=True) as reviewer,
        db.connect("reader", autocommit=True) as reader,
    ):

        def upload(path, name, root, bundle, codes, prior=None):
            template = path.parent / "private.json"
            layout = json.loads((root / "layout.json").read_text(encoding="utf-8-sig"))
            options = {"layout": layout, "namespace": name}
            file = CapturedFile.read(
                path,
                supplier=name,
                dataset=CHANNEL,
                edition=root.name,
                observed_at=datetime(2026, 12, 12 if root == v1 else 13, tzinfo=UTC),
            )
            plan = bundle.plan(
                file, preview=True, evidence_template=template, **options
            )
            assert plan["rows"] == len(codes)
            keys = json.loads(template.read_text(encoding="utf-8"))
            assert keys == {f"{name}.{TYPE}:{code}": [None, None] for code in codes}
            key = f"{name}-{root.name}"
            revision = mapping_revision(
                file, bundle, layout, namespace=name, prior=prior
            )
            maps.append(revision.split(":")[0])
            with file_attempt(
                db,
                file,
                oid,
                key,
                revision=revision,
                importer=importer,
                importer_token=importer_token,
                reviewer=reviewer,
                reviewer_token=reviewer_token,
            ) as (run, observation, decision):
                mapping = {k: [observation, decision] for k in keys}
                rows = bundle.read(file, evidence=mapping, **options)
                writer = Writer(
                    oid,
                    run.writer(editor, editor_token, "edit"),
                    editor_token,
                    run.writer(importer, importer_token, "ingest"),
                    importer_token,
                )
                if prior is None:
                    written = writer.write(rows)
                else:
                    written = writer.revise(rows, previous=prior, edition=key)
                sealed = run.finish(
                    editor, editor_token, "succeeded", {"canonical_total": 1}
                )
                versions = sealed["receipt"]["effects"]["by_table"]["ext.revision"]
                assert versions == {"INSERT": len(rows)}
                receipts.append(versions["INSERT"])
            return written

        def publish(version, bindings, expected):
            release = pub.publish_release(
                editor,
                editor_token,
                reviewer,
                reviewer_token,
                oid,
                CHANNEL,
                f"routes-{version}",
                valid_on=DAY,
                policy_key=TYPE,
                policy_version=str(version),
            )
            assert release["validation"]["status"] == "passed"
            rid = release["release_id"]
            data = pub.read_active_release(
                reader, reader_token, oid, CHANNEL, exact=True
            )
            assert (
                data["id"] == rid
                and data["coverage_report"]["evidence"]["unclassified"] == 0
            )
            entries = [row for row in data["entries"] if row["component_kind"] == TYPE]
            assert len(entries) == len(expected) == len(bindings)
            # A missing optional field cannot distinguish a v1 row from v2.
            actual = {
                row["row_version_ref"]: (
                    row["canonical"]["schema_version"],
                    row["canonical"]["fields"],
                )
                for row in entries
            }
            assert len(actual) == len(entries)
            assert actual.keys() == {r["version_id"] for r in bindings.values()}
            assert bindings.keys() == expected.keys()
            for source, receipt in bindings.items():
                schema, fields = actual[receipt["version_id"]]
                assert schema == receipt["schema_version"]
                assert (
                    schema,
                    fields["code"],
                    fields["column_1"],
                    fields.get("column_2"),
                ) == expected[source]
            published.append(sorted(version for version, _ in actual.values()))
            # Only the active reader describes the pointer that selected this release.
            fixed = pub.read_release(reader, reader_token, rid, exact=True)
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
            {**first, **other},
            {
                "east.ext_trail:001": (1, "001", "Лесная тропа", None),
                "east.ext_trail:002": (1, "002", "Путь к реке", None),
                "west.ext_trail:001": (1, "001", "Вдоль озера", None),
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
            {**updated, **other},
            {
                "east.ext_trail:001": (2, "001", "Лесная тропа", "Песок"),
                "east.ext_trail:002": (2, "002", "К реке", "Грунт"),
                "east.ext_trail:003": (2, "003", "Квартал 7", None),
                "west.ext_trail:001": (1, "001", "Вдоль озера", None),
            },
        )
        assert maps == ["ext_trail@1", "ext_trail@1", "ext_trail@2"]
        assert published == [[1, 1, 1], [1, 2, 2, 2]]
        for rid, exported in (historic, current):
            check = pub.verify_release(reader, reader_token, rid)
            assert check["valid"] and check["receipt_snapshot_verified"], check[
                "errors"
            ]
            assert pub.read_release(reader, reader_token, rid, exact=True) == exported
    with db.admin() as conn:
        assert conn.execute("SHOW server_version").fetchone() == ("16.12",)
        counts = conn.execute(
            "SELECT count(DISTINCT entity_id),count(*) FROM ext.revision WHERE kind=%s",
            [TYPE],
        ).fetchone()
        assert counts == (4, 6)
        documents = conn.execute(
            """SELECT count(*), count(DISTINCT a.source_id), count(DISTINCT f.edition_id),
                      array_agg(DISTINCT a.content_type), array_agg(DISTINCT f.locator_type),
                      bool_and(a.payload = convert_to(o.raw_value,'UTF8')),
                      bool_and(a.sha256 = o.raw_value_digest AND a.sha256 = f.fragment_digest)
                 FROM prv.source_artifact a
                 JOIN prv.observation o ON o.artifact_id = a.id
                 JOIN prv.document_fragment f ON f.id = o.fragment_id AND f.artifact_id = a.id
                WHERE a.payload IN (%s,%s,%s)""",
            (east.read_bytes(), west.read_bytes(), revised.read_bytes()),
        ).fetchone()
        assert documents == (3, 2, 3, ["text/csv"], ["file"], True, True)
        sealed = [
            typed_receipts(conn, historic[0], first, other),
            typed_receipts(conn, current[0], updated, other),
        ]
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
                "receipt_counts": sealed,
                "confirmed_replays": len(receipts),
                "verified": 2,
                "schema_versions": published,
                "maps": maps,
                "mixed_versions": len(set(published[-1])) > 1,
                "files": documents[0],
                "suppliers": documents[1],
                "editions": documents[2],
                "formats": documents[3],
                "locators": documents[4],
                "same_bytes_and_digests": documents[5] and documents[6],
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
