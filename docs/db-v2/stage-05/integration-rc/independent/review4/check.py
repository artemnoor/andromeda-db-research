"""Run from Product root, installed SDK and test dependencies, ANDROMEDA_DB2_PG_BIN."""

import sys, tempfile
from pathlib import Path
from uuid import uuid4
from copy import deepcopy
import andromeda_db2

assert "site-packages" in andromeda_db2.__file__
sys.path.insert(0, str(Path("backend/db_v2/tests").resolve()))
import conftest
from test_portal import Lab, sample, rebind, QuarantinedExtract, PortalError, compete


def probe(db):
    lab = Lab(db)
    head = lab.install()
    row = sample("first", "new")
    conflicting = dict(lab.rows[0], name="Transient error")

    def stage(rows):
        try:
            bound = rebind(lab, rows)
        except QuarantinedExtract as exc:
            return exc.receipt["issue"]
        return lab.importer.stage(lab.org, uuid4(), bound)["issue"]

    print("mixed delivery", stage([row, conflicting]))
    print("corrected", stage([dict(row, name="Corrected title")]))
    print("current unchanged", lab.reader.program(lab.id)["release_id"] == head)
    original = lab.reader.program(lab.id)
    key = uuid4()

    def correct():
        return lab.editor.publish(lab.id, head, key, lab.correction)

    a, b = compete(correct, correct)
    assert a == dict(b, replayed=not b["replayed"])
    changed = a["release_id"]
    edited = lab.reader.program(lab.id)
    reverted = lab.editor.rollback(lab.id, changed, uuid4(), head)["release_id"]
    card = lab.reader.program(lab.id)
    assert card == dict(original, release_id=reverted)
    assert edited == lab.editor.history(lab.id, changed)
    with db.admin() as root:
        locator = root.execute(
            """select g.evidence_refs[2] from portal.release r
                 join gov.editorial_decision g on g.id=r.decision_id where r.id=%s""",
            (reverted,),
        ).fetchone()[0]
        print("rollback locator", card["source"]["locator"], "decision", locator)
    try:
        lab.editor.publish(
            lab.id, reverted, uuid4(), dict(lab.correction, locator="\t", note="\n")
        )
        print(
            "blank correction accepted",
            repr(lab.reader.program(lab.id)["source"]["locator"]),
        )
    except PortalError as e:
        print("blank correction rejected", e.code)
    rows = []
    for scope in ["direction", "program"]:
        r = sample("second", scope)
        rows.append(
            dict(
                r,
                route=dict(
                    scope=scope,
                    program="parent",
                    name=r["direction"],
                    code=r["code"],
                    study_form="очная",
                    duration_months=48,
                    delivery_mode="campus",
                ),
            )
        )
    try:
        other = Lab(db, "second", rows)
        other.install(lab.reader.catalog()["release_id"])
        cards = other.reader.catalog()["items"]
        print(
            "two scopes",
            [c["route"]["scope"] for c in cards],
            len(set(c["program_version_id"] for c in cards)),
        )
    except (PortalError, AssertionError) as e:
        print("two scopes rejected", getattr(e, "code", None))
    # Separate owner so both tenants can reuse upstream programme and source identifiers.
    late = Lab(db, "late")
    initial = late.install(lab.reader.catalog()["release_id"])
    before = late.reader.program(late.id)
    previous = late.bound
    refreshed = deepcopy(late.rows)
    admission = refreshed[0]["admission"][0]
    admission["source"] = dict(
        admission["source"], sha256="2" * 64, observed_at="2026-03-28T19:31:00-04:00"
    )
    admission["exams"][0]["minimum"] = 61
    late.bound = rebind(late, refreshed)
    updated = late.install(initial)
    late.bound = previous
    try:
        late.install(updated)
        raise AssertionError("older observation installed")
    except PortalError as e:
        assert e.status_code == 422
    assert late.reader.program(late.id)["admission"][0]["exams"][0]["minimum"] == 61
    assert late.editor.history(late.id, initial) == before
    assert lab.reader.program(lab.id)["admission"][0]["exams"][0]["minimum"] == 0
    assert all(c["organization"] == "first" for c in lab.reader.catalog()["items"])
    other_key = lab.rows[1]["id"]

    def revoke():
        return late.editor.revoke(late.id, updated, uuid4())

    def edit_other():
        return lab.editor.publish(other_key, updated, uuid4(), lab.correction)

    race = compete(revoke, edit_other)
    assert race.count(409) == 1
    winner = next(r for r in race if r != 409)
    if race[0] == 409:
        late.editor.revoke(late.id, winner["release_id"], uuid4())
    assert late.id not in {c["id"] for c in late.reader.catalog()["items"]}
    assert late.editor.history(late.id, initial) == before
    assert correct() == dict(a, replayed=True)
    assert late.id not in {c["id"] for c in late.reader.catalog()["items"]}
    print("offset-time, late update, two owners, race, revoke, replay and history OK")
    from andromeda_api.application.compat_import import project, project_bundle
    from andromeda_db2.compat import (
        install,
        snapshot,
        withdraw,
        CompatibilityUnavailable,
    )

    mapped = project_bundle(Path("backend/data/bmstu-2026"))
    data = project(mapped)
    item = next(r for r in data if r["kind"] == "items")
    receipt = install(db.role_dsns["importer"], mapped.input_digest, data)

    def inspect():
        with snapshot(db.role_dsns["reader"]) as s:
            k = item["external_key"]
            exact = s.read(
                "items", {"study_plan_key": item["body"]["study_plan_key"]}, k, None, 1
            )
            print(
                "compat exact item",
                exact["total"],
                "get returned None",
                s.get("items", k) is None,
            )

    inspect()
    withdraw(db.role_dsns["editor"], receipt["release_key"])
    replay = install(db.role_dsns["importer"], mapped.input_digest, data)
    print("post-withdraw replayed", replay["replayed"])
    try:
        inspect()
        raise AssertionError("withdrawn release readable")
    except CompatibilityUnavailable:
        print("post-withdraw unavailable")


if __name__ == "__main__":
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
