"""Run typed admission and saved guidance through the active PostgreSQL release."""
from integrated042 import (ORG, STAGE, activate, extract, isolated, json, prepare,
                           project, put, rejected, revisions, setup, success)


def exam(key):
    return {"exam": {"exam_key": key, "minimum_score": 50}}


def group(operator, *children, minimum=None):
    item = {"operator": operator, "children": list(children)}
    if minimum is not None:
        item["min_count"] = minimum
    return item


def rules(sessions, rows):
    period = "[2026-01-01,2027-01-01)"
    item = json.loads(revisions(rows)["rule"])
    item.update(applicant_category_text="general", effective_period=period,
                requirement_tree=group("AND", exam("x"), group("OR", exam("y"), exam("z")),
                                       group("AT_LEAST", exam("p"), exam("q"), exam("r"), minimum=2)),
                typed_exceptions=[
                    dict(id="waiver", target=[1], category="general", priority=1, period=period,
                         condition_key="eligible", waiver=True),
                    dict(id="lower", target=[2, 1], category="general", priority=1, period=period,
                         waiver=False, minimum=40),
                    dict(id="alternative", target=[2, 1], category="general", priority=1, period=period,
                         condition_key="disputed", waiver=False, minimum=35)],
                typed_achievements=[{"id": "portfolio", "points": 3}])
    versions = revisions(rows)
    versions["rule"] = json.dumps(item, ensure_ascii=False).encode()
    with sessions.connect("importer") as conn:
        for kind, body in versions.items():
            put(conn, f"rules-{kind}", "https://example.test/typed-controls", body)
            extract(conn, kind, f"{kind}-rules", f"rules-{kind}", 1, None, "experimental")
    prepare(sessions, "rules", "rule-fixture")
    activate(sessions, "rule-fixture", "rules")
    project(sessions, "rules")
    sql = "SELECT a041.evaluate_typed_rule(%s,%s,%s,%s::date,%s,%s::jsonb,%s::jsonb,%s::text[])"
    base = {"x": 44, "y": 45, "z": 20, "p": 60, "q": 60, "r": 30}
    cases = [
        ("waiver_and_lower", {}, {"eligible": True}, "general", "2026-07-01", "pass"),
        ("waiver_does_not_apply", {}, {"eligible": False}, "general", "2026-07-01", "fail"),
        ("unknown_waiver", {}, {}, "general", "2026-07-01", "unknown"),
        ("equal_priority_disagreement", {}, {"eligible": True, "disputed": True}, "general",
         "2026-07-01", "unknown"),
        ("or_alternate", {"x": 50, "y": 1, "z": 60}, {"eligible": False}, "general", "2026-07-01", "pass"),
        ("at_least_failed", {"q": 30}, {"eligible": True}, "general", "2026-07-01", "fail"),
        ("at_least_unknown", {"q": None}, {"eligible": True}, "general", "2026-07-01", "unknown"),
        ("other_category", {}, {}, "different", "2026-07-01", "not_applicable"),
        ("end_exclusive", {}, {}, "general", "2027-01-01", "not_applicable"),
    ]
    outputs = {}
    prefix = (ORG, "rule-fixture", item["external_key"])
    with sessions.connect("reader") as reader:
        snapshot = "SELECT a041.read_typed(%s,'rule-fixture')"
        original = success(reader, snapshot, (ORG,))[0]
        assert len(original["items"]) == 5
        with reader.transaction():
            reader.execute("SET LOCAL DateStyle TO 'SQL, DMY'")
            assert success(reader, snapshot, (ORG,))[0] == original
        outputs["date_style_invariant"] = True
        for name, changes, conditions, category, day, expected in cases:
            answer = success(reader, sql, (*prefix, day, category, json.dumps(base | changes),
                                            json.dumps({"disputed": False} | conditions), ["portfolio", "portfolio"]))[0]
            assert answer["status"] == expected, (name, answer, expected)
            if expected != "not_applicable":
                assert answer["achievement_points"] == 3
            outputs[name] = answer
        outputs["invalid_scores"] = rejected(reader, sql, (*prefix, "2026-07-01", "general",
                                                           '{"x":49.5}', "{}", []))["sqlstate"]
        assert outputs["invalid_scores"] == "22023"
    return outputs


def guidance(sessions, admin):
    def config(statement, *values):
        with admin.transaction():
            cursor = admin.execute(statement, values)
            return cursor.fetchone() if cursor.description else None

    config("INSERT INTO r042.test_version VALUES (%s,'test-1',2)", ORG)
    config("INSERT INTO r042.test_option VALUES (%s,'test-1',1,'a',2),(%s,'test-1',2,'b',3)", ORG, ORG)
    config("INSERT INTO r042.sealed_test_version VALUES (%s,'test-1')", ORG)
    assert rejected(admin, "INSERT INTO r042.test_option VALUES (%s,'test-1',1,'x',9)",
                    (ORG,))["sqlstate"] == "23514"
    config("INSERT INTO r042.algorithm_version VALUES (%s,'algorithm-1',4)", ORG)
    cfg = "INSERT INTO r042.classification VALUES (%s,'algorithm-1','academic',%s,'technical',%s)"
    assert rejected(admin, cfg, (ORG, "official-slice", "typed/program-control"))["sqlstate"] == "23514"
    config(cfg, ORG, "official-slice", "typed/program-real")
    config(cfg, ORG, "changed-fixture", "typed/program-control")
    sessions.grant_actor(admin, "second", "reader", "read", ORG)
    admin.commit()
    valid = config("SELECT r041.digest(to_jsonb(%s::text[]))", ["a", "b"])[0]
    invalid_options = config("SELECT r041.digest(to_jsonb(%s::text[]))", ["a", "x"])[0]
    take = "SELECT a041.take_guidance(%s,'attempt','test-1','algorithm-1',%s,%s,%s)"
    read = "SELECT a041.read_guidance(%s,'attempt')"
    remove = "SELECT a041.remove_guidance(%s,'attempt',%s)"
    activate(sessions, "official-slice", "guidance-base")
    project(sessions, "guidance-base")
    with sessions.connect("reader") as member:
        assert rejected(member, take, (ORG, "official-slice", ["a", "x"], valid))["sqlstate"] == "23514"
        assert rejected(member, take, (ORG, "official-slice", ["a", "x"], invalid_options))["sqlstate"] == "23514"
        response = success(member, take, (ORG, "official-slice", ["a", "b"], valid))[0]
        assert response == {"classification": "technical", "version": "official-slice", "score": 5}
        historical = success(member, read, (ORG,))[0]
        assert historical["recommendation"] == "typed/program-real"
    activate(sessions, "changed-fixture", "guidance-revised")
    project(sessions, "guidance-revised")
    with sessions.connect("second") as other:
        assert success(other, read, (ORG,))[0] is None
        assert success(other, remove, (ORG, True))[0] is False
    with sessions.connect("reader") as member:
        assert success(member, read, (ORG,))[0] == historical
        assert success(member, remove, (ORG, False))[0] is True
        assert success(member, read, (ORG,))[0] is None
        assert success(member, remove, (ORG, True))[0] is True
    assert config("SELECT count(*) FROM r042.guidance_attempt WHERE organization=%s", ORG)[0] == 0
    return {"historical": historical, "tampered_digest_rejected": True, "unknown_option_rejected": True,
            "sealed_test_options": True, "foreign_component_rejected": True, "foreign_actor_denied": True, "revoked": True, "deleted": True}


def main():
    with isolated() as cluster, cluster.connect() as admin:
        sessions, rows, _, _ = setup(cluster, admin)
        result = {"rule_controls": rules(sessions, rows), "guidance": guidance(sessions, admin)}
    (STAGE / "raw-results/domain042.json").write_text(json.dumps(result, indent=2) + "\n",
                                                     encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
