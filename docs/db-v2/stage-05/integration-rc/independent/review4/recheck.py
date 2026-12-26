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


def verify_sdk():
    from importlib.metadata import version
    from hashlib import sha256

    assert version("andromeda-db2") == "0.4.0rc1"
    for name in [
        "sql/0025_portal.sql",
        "sql/0026_compat.sql",
        "catalog_intake.py",
        "portal.py",
        "compat.py",
    ]:
        source = Path("backend/db_v2/andromeda_db2", name).read_text("utf8")
        assert source == Path(andromeda_db2.__file__).parent.joinpath(name).read_text(
            "utf8"
        )
        print(name, sha256(source.encode()).hexdigest())


def test_parallel_root(db, head):
    import psycopg
    from andromeda_db2.catalog_intake import AcademicBinder
    from contextlib import ExitStack

    lab = Lab(db, "parallel")
    initial = lab.install(head)
    reviewed = lab.approve()
    old = lab.reader.program(lab.id)
    previous = lab.bound[0]["direction_version_id"]
    with db.admin() as root:
        direction = root.execute(
            "SELECT entity_id FROM prg.direction_version WHERE version_id=%s",
            (previous,),
        ).fetchone()[0]
    change = deepcopy(lab.rows[0])
    change["direction"] = "An alternative direction"
    change["source"].update(observed_at="2026-03-30T00:00:00Z", sha256="4" * 64)
    with ExitStack() as stack:
        roles = ["importer", "reviewer", "editor"]
        conns = [stack.enter_context(db.connect(r, autocommit=True)) for r in roles]
        tokens = {r: lab.keys[r]["token"] for r in roles}
        binder = AcademicBinder(lab.org, *conns, tokens)
        anchor = binder.evidence(change)
        try:
            conns[-1].execute(
                """SELECT prg.add_direction_version(
                p_token=>%s,p_organization_id=>%s::uuid,p_entity_id=>%s::uuid,
                p_level_code=>'bachelor',p_official_code=>'01.03.02',p_name=>%s,
                p_valid_from=>'2026-01-01',p_valid_to=>'2027-01-01',
                p_observation_id=>%s::uuid,p_decision_id=>%s::uuid,
                p_idempotency_key=>'parallel-direction')""",
                (tokens["editor"], lab.org, direction, change["direction"], *anchor),
            )
        except psycopg.Error as error:
            print("non-superseding revision rejected", error.sqlstate)
            return
    with db.admin() as root:
        assert (
            root.execute(
                "SELECT count(*) FROM prg.direction_version WHERE entity_id=%s",
                (direction,),
            ).fetchone()[0]
            == 2
        )
        selected = root.execute(
            """select state,version_id::text=%s from pub._visible_versions(
                    '2026-07-01'::date,clock_timestamp(),false,'direction',%s)""",
            (previous, direction),
        ).fetchall()
        print("academic selection (state, matches initial)", selected)
    try:
        lab.editor.install(lab.org, reviewed, initial, uuid4())
        print(
            "parallel direction installed stale",
            lab.reader.program(lab.id)["direction"] == old["direction"],
        )
    except PortalError as e:
        print("parallel direction activation rejected", e.status_code)
    try:
        rebind(lab, lab.rows)
        print("parallel rebind accepted")
    except QuarantinedExtract as e:
        print("parallel rebind quarantined", e.receipt["issue"])
    except psycopg.Error as error:
        print("parallel rebind SQL error", error.sqlstate)


def test_direction(db, head):
    lab = Lab(db, "rename")
    initial = lab.install(head)
    reviewed = lab.approve()
    old = lab.reader.program(lab.id)
    previous = lab.bound[0]["direction_version_id"]
    with db.admin() as root:
        direction = root.execute(
            "SELECT entity_id FROM prg.direction_version WHERE version_id=%s",
            (previous,),
        ).fetchone()[0]
    changes = deepcopy(lab.rows)
    for r in changes:
        r["direction"] = "Applied mathematics revised"
        r["source"].update(observed_at="2026-03-30T00:00:00Z", sha256="3" * 64)
    from contextlib import ExitStack
    from andromeda_db2.catalog_intake import AcademicBinder

    with ExitStack() as stack:
        roles = ["importer", "reviewer", "editor"]
        conns = [stack.enter_context(db.connect(r, autocommit=True)) for r in roles]
        tokens = {r: lab.keys[r]["token"] for r in roles}
        binder = AcademicBinder(lab.org, *conns, tokens)
        anchor = binder.evidence(changes[0])
        replacement = (
            conns[-1]
            .execute(
                """SELECT prg.add_direction_version(
             p_token=>%s,p_organization_id=>%s::uuid,p_entity_id=>%s::uuid,
             p_level_code=>'bachelor',p_official_code=>'01.03.02',p_name=>%s,
             p_supersedes_version_id=>%s::uuid,p_observation_id=>%s::uuid,
             p_decision_id=>%s::uuid,p_idempotency_key=>'revised-direction')""",
                (
                    tokens["editor"],
                    lab.org,
                    direction,
                    changes[0]["direction"],
                    previous,
                    *anchor,
                ),
            )
            .fetchone()[0]
        )
    try:
        lab.editor.install(lab.org, reviewed, initial, uuid4())
        raise AssertionError("stale direction activated")
    except PortalError as e:
        assert e.status_code == 422
    assert lab.editor.history(lab.id, initial) == old
    print("stale direction refused and history unchanged")
    try:
        fresh = rebind(lab, changes)
        issue = lab.importer.stage(lab.org, uuid4(), fresh)["issue"]
        print(
            "direction latest",
            fresh[0]["direction_version_id"] == str(replacement["version_id"]),
            "issue",
            issue,
        )
        if not issue:
            lab.bound = fresh
            lab.install(initial)
            assert lab.reader.program(lab.id)["direction"] == changes[0]["direction"]
    except QuarantinedExtract as exc:
        print("fresh direction quarantine", exc.receipt["issue"])
    with db.admin() as root:
        print(
            "direction count",
            root.execute(
                "select count(*) from prg.direction where organization_id=%s",
                (lab.org,),
            ).fetchone()[0],
        )


def test_level(db):
    import psycopg
    from auth_helpers import setup_org_roles
    from types import SimpleNamespace

    owner = str(uuid4())
    lab = SimpleNamespace(db=db, org=owner, keys=setup_org_roles(db, owner, read=True))
    bad = dict(sample("level"), level="baccalaureate")
    try:
        rebind(lab, [bad])
        raise AssertionError("unrecognised level accepted")
    except QuarantinedExtract as exc:
        print("level quarantine", exc.receipt["issue"])
    except psycopg.Error as error:
        print("level SQL error", error.sqlstate)
    with db.admin() as root:
        for table in [
            "portal.delivery",
            "prv.observation",
            "gov.editorial_decision",
            "prg.program_version",
        ]:
            print(
                table,
                root.execute(
                    "select count(*) from " + table + " where organization_id=%s",
                    (owner,),
                ).fetchone()[0],
            )
    fixed = rebind(lab, [dict(bad, level="bachelor")])
    assert len(fixed) == 1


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

    assert stage([row, conflicting]) == "academic_scope"
    assert stage([dict(row, name="Corrected title")]) is None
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
        assert locator == card["source"]["locator"]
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
        assert e.status_code == 422
        print("blank correction rejected", e.code)
    else:
        raise AssertionError("blank accepted")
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
    except QuarantinedExtract as e:
        assert e.receipt["issue"] == "inconsistent_batch"
        print("two scopes rejected", getattr(e, "code", None))
    else:
        raise AssertionError("mixed scope accepted")
    test_level(db)
    test_parallel_root(db, lab.reader.catalog()["release_id"])
    test_direction(db, lab.reader.catalog()["release_id"])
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
            assert exact["total"] == 1 and s.get("items", k) == exact["items"][0]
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
