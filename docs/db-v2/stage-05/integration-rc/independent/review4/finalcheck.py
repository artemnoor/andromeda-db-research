"""Run from Product root as described in finalcheck.md, beside recheck.py."""

import sys
import tempfile
from pathlib import Path
from datetime import date
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).parent))
from recheck import (
    verify_sdk,
    conftest,
    Lab,
    rebind,
    QuarantinedExtract,
    PortalError,
    sample,
)
from test_portal import change_direction


def probe(db):
    head = None
    for slug, year, supersedes, period in [
        ("before", 2026, True, (2024, 2026)),
        ("after", 2026, True, (2027, 2028)),
        ("december", 2026, True, (date(2026, 12, 31), 2027)),
        ("jan", 2026, False, (2026, date(2026, 1, 2))),
        ("undated", 2026, True, (None, None)),
        ("independent", 2026, False, (None, None)),
        ("missingyear", None, True, (None, None)),
        ("partial", 2026, True, (2026, None)),
    ]:
        row = sample(slug)
        if year is None:
            row.update(coverage="outline", cohort=None, admission=[])
        lab = Lab(db, slug, [row])
        initial = lab.install(head)
        before = lab.reader.program(lab.id)
        batch = lab.approve()
        revised, version = change_direction(lab, supersedes=supersedes, period=period)
        try:
            head = lab.editor.install(lab.org, batch, initial, uuid4())["release_id"]
            install = "allowed"
        except PortalError as e:
            assert e.status_code == 422
            head = initial
            install = "refused"

        def attach(rows, target):
            try:
                bound = rebind(lab, rows)
                assert bound[0]["direction_version_id"] == target
                issue = lab.importer.stage(lab.org, uuid4(), bound)["issue"]
                return issue or "accepted"
            except QuarantinedExtract as exc:
                return exc.receipt["issue"]

        old = attach(lab.rows, lab.bound[0]["direction_version_id"])
        new = attach(revised, version)
        assert before == lab.editor.history(lab.id, initial)
        print(slug, install, old, new)
        with db.admin() as root:
            assert (
                root.execute(
                    "SELECT count(*) FROM prg.direction WHERE organization_id=%s",
                    (lab.org,),
                ).fetchone()[0]
                == 1
            )
            if year is None:
                print(
                    "explicit undated successor selected by academic model",
                    root.execute(
                        """select distinct v.version_id::text=%s from
                (values ('1900-01-01'::date),('2026-07-01'::date),('2300-12-31'::date)) as days(d)
                cross join lateral pub._visible_versions(d,clock_timestamp(),false,'direction',
                (select entity_id from prg.direction_version where version_id=%s)) v""",
                        (version, version),
                    ).fetchall(),
                )


if __name__ == "__main__":
    verify_sdk()
    with tempfile.TemporaryDirectory() as tmp:
        cluster = conftest.DisposableCluster(Path(tmp))
        try:
            cluster.start()
            config = conftest.template_cluster.__wrapped__(cluster)
            db = conftest._make_test_database(config, config["template_db"])
            probe(db)
            print(
                "size MiB",
                sum(p.stat().st_size for p in Path(tmp).rglob("*") if p.is_file())
                // 1048576,
            )
        finally:
            cluster.stop()
