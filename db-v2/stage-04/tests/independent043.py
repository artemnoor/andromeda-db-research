"""Independent synthetic controls for Stage 04.3 release and delivery boundaries."""

import argparse
import json
from pathlib import Path

import psycopg

from integrated042 import CHANNEL, ORG, STAGE, deploy_runtime, isolated, project, put, Sessions, success
from lab import deploy

PARTNER = "joint-partner"
FOREIGN = "foreign"
PREPARE = "SELECT a041.prepare_release(%s,%s,%s,%s)"
EXTRACT = "SELECT a041.extract_academic(%s,%s,%s,%s,%s,%s,%s,%s)"
KINDS = ("institution", "unit", "direction", "program", "implementation", "plan", "plan_content",
         "taxonomy", "classification", "org_edge")


def failure(conn, statement, params):
    try:
        with conn.transaction():
            conn.execute(statement, params)
    except psycopg.Error as error:
        return {"sqlstate": error.sqlstate, "message": error.diag.message_primary}
    return None


def build_cluster(admin, snapshot):
    if snapshot is None:
        deploy_runtime(admin)
        return
    deploy(admin)
    for path in sorted((snapshot / "runtime").glob("*.sql")):
        admin.execute(path.read_text(encoding="utf-8"))
    admin.commit()


def policy(admin):
    admin.execute("INSERT INTO r041.policy VALUES (%s,%s,'043-core',%s)", (ORG, CHANNEL, list(KINDS)))
    for kind in KINDS:
        admin.execute("INSERT INTO r041.policy_requirement VALUES (%s,%s,'043-core',%s,'typed-042','{}')",
                      (ORG, CHANNEL, kind))
    admin.execute("SELECT r041.seal_policy(%s,%s,'043-core')", (ORG, CHANNEL))
    admin.execute("INSERT INTO r041.policy_head VALUES (%s,%s,'043-core')", (ORG, CHANNEL))
    admin.commit()


def encode(*rows):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")


class Corpus:
    def __init__(self, sessions):
        self.sessions = sessions

    def import_record(self, revision, kind, body, original="reference-input", lines=(1,)):
        with self.sessions.connect("importer") as conn:
            doc = "document-" + revision
            put(conn, doc, "https://example.test/independent043", encode(body))
            if kind in {"program", "plan"}:
                extract = "SELECT a041.extract_typed(%s,%s,%s,%s,1,NULL,'experimental')"
                args = (ORG, revision, kind, doc)
            else:
                extract, args = EXTRACT, (ORG, revision, kind, doc, 1, original, list(lines), "experimental")
            return failure(conn, extract, args)

    def accepted(self, revision, kind, body, deps=(), original="reference-input", lines=(1,)):
        denial = self.import_record(revision, kind, body, original, lines)
        assert not denial, (kind, revision, denial)
        return self.review(revision, deps)

    def review(self, revision, deps):
        with self.sessions.connect("reviewer") as conn:
            digest = success(conn, "SELECT a041.inspect_typed(%s,%s)", (ORG, revision))[0]["digest"]
            conn.execute("SELECT a041.review_typed(%s,%s,%s,'independent experimental control')",
                         (ORG, revision, digest))
        with self.sessions.connect("editor") as conn:
            conn.execute("SELECT a041.accept_typed(%s,%s,%s)", (ORG, revision, digest))
            component = success(conn, "SELECT a041.stage_typed(%s,%s,%s)", (ORG, revision, list(deps)))[0]
        return component

    def prepare(self, version, components, expected=None):
        with self.sessions.connect("editor") as conn:
            keys = (ORG, CHANNEL, version, components)
            if expected is not None:
                result = failure(conn, PREPARE, keys)
                assert result and result["sqlstate"] == "23514" and expected in result["message"], result
                return result["sqlstate"]
            digest = success(conn, PREPARE, keys)[0]
        with self.sessions.connect("reviewer") as conn:
            conn.execute("SELECT a041.review_release(%s,%s,%s,%s)", (ORG, CHANNEL, version, digest))
        return digest


def fixtures(sessions, admin):
    with sessions.connect("importer") as conn:
        put(conn, "reference-input", "https://example.test/independent043/source", encode({"fixture": True}))
        put(conn, "agreement", "https://example.test/independent043/agreement", b"Joint agreement fixture")
        put(conn, "plan-source", "https://example.test/independent043/rows",
            encode({"curriculum_key": "pl", "external_key": "occurrence", "discipline": "Mathematics",
                    "hours": 3, "credits": 1, "semester": 1},
                   {"curriculum_key": "pl", "external_key": "other", "discipline": "Control", "semester": 1}))
    corpus = Corpus(sessions)
    origin = corpus.accepted("lead-inst", "institution", {"external_key": "lead", "label": "Lead"})
    other = corpus.accepted("partner-inst", "institution", {"external_key": "partner", "label": "Partner"})
    if success(admin, "SELECT to_regclass('r043.institution_scope')")[0]:
        admin.execute("INSERT INTO r043.institution_scope VALUES (%s,'lead',%s),(%s,'partner',%s)",
                      (ORG, ORG, ORG, PARTNER))
        admin.commit()
    units = {
        unit: corpus.accepted("unit-" + unit, "unit", {"external_key": unit, "institution": "lead",
                                                      "code": unit, "label": unit}, [origin])
        for unit in ("a", "b", "c")
    }
    direction = corpus.accepted("dir", "direction", {"external_key": "dr", "institution": "lead",
                                                     "code": "01", "label": "Direction"}, [origin])
    program = corpus.accepted("prog", "program", {"external_key": "pg", "direction_key": "dr", "name": "Program"},
                              [direction])
    implementation = {"external_key": "imp", "program": "pg", "agreement_edition": "agreement",
                      "parties": [{"institution": "lead", "access_scope": ORG, "role": "awarding"},
                                  {"institution": "partner", "access_scope": PARTNER, "role": "delivering"}]}
    implementation_deps = [program, origin, other]
    impl = corpus.accepted("implementation", "implementation", implementation, implementation_deps)
    plan = {"external_key": "pl", "program_key": "pg", "status": "observed", "semester_count": 1}
    plan1 = corpus.accepted("plan-old", "plan", plan, [program])
    plan2 = corpus.accepted("plan-new", "plan", plan | {"source_version": "new"}, [program])
    content_body = {"external_key": "pc", "plan_key": "pl", "plan_revision": "plan-old",
                    "implementation": "imp", "plan_document_status": "fixture"}
    content = corpus.accepted("content", "plan_content", content_body, [plan1, impl], "plan-source", (1, 2))
    broken_content = corpus.accepted("content-wrong", "plan_content", content_body, [plan2, impl], "plan-source", (1, 2))
    taxonomy = {"external_key": "tx-v1", "taxonomy": "fixture", "version": "1", "cardinality": 1,
                "categories": [{"code": "math"}]}
    tax = corpus.accepted("tax", "taxonomy", taxonomy)
    score = success(admin, """SELECT r041.digest(jsonb_build_array(source_key,label,hours,credits,control_forms))
                            FROM r043.plan_item WHERE (organization,revision,source_key)=(%s,'content','occurrence')""",
                    (ORG,))[0]
    classification = dict(external_key="class", content_revision="content", plan_source_key="occurrence",
                          taxonomy_revision="tax", taxonomy_subject="tx-v1", category="math", method="fixture",
                          method_version="1", confidence=.99, input_digest=score)
    bad_approval = corpus.import_record("class-fake", "classification", classification | {"approved_category": "math"})
    assert bad_approval and bad_approval["sqlstate"] == "23514", bad_approval
    clazz = corpus.accepted("class-pending", "classification", classification, [content, tax])

    def edge(key, source, target, period):
        body = dict(external_key=key, subject_kind="unit", subject_key=source, target_kind="unit",
                    target_key=target, relation_kind="administrative_subordination", valid_period=period)
        return corpus.accepted(key, "org_edge", body, [units[source], units[target]])

    ab = edge("edge-ab", "a", "b", "[2026-01-01,2026-02-01)")
    bc = edge("edge-bc", "b", "c", "[2026-03-01,2026-04-01)")
    ca = edge("edge-ca", "c", "a", "[2026-01-01,2026-04-01)")
    ba = edge("edge-ba", "b", "a", "[2026-01-15,2026-02-15)")
    complete = [origin, other, *units.values(), direction, program, impl, plan1, content, tax, clazz]
    missing = corpus.prepare("kind-missing", [x for x in complete if x != tax] + [ab], "manifest")
    cycle = corpus.prepare("overlap-cycle", [*complete, ab, ba], "administrative cycle")
    # Keep both dependency kinds present, but pin the newer plan from content referencing the old revision.
    wrong = [x for x in complete if x not in {plan1, content, clazz}] + [plan2, broken_content, ab]
    with sessions.connect("reviewer") as conn:
        assert failure(conn, "SELECT a041.approve_classification(%s,'class-pending','math','late')", (ORG,))["sqlstate"] == "23514"
    wrong_score = success(admin, """SELECT r041.digest(jsonb_build_array(source_key,label,hours,credits,control_forms))
                            FROM r043.plan_item WHERE (organization,revision,source_key)=(%s,'content-wrong','occurrence')""",
                          (ORG,))[0]
    wrong.append(corpus.accepted("class-wrong-content", "classification",
                  classification | {"external_key": "wrong-class", "content_revision": "content-wrong", "input_digest": wrong_score},
                  [broken_content, tax]))
    exact = corpus.prepare("wrong-plan-version", wrong, "required typed dependency")
    valid_manifest = corpus.prepare("valid-joint", [*complete, ab, bc, ca])
    return corpus, implementation, {"kinds_missing_denied": missing, "time_overlap_denied": cycle,
            "nonconcurrent_graph_accepted": bool(valid_manifest), "wrong_exact_revision_denied": exact,
            "importer_cannot_approve": bad_approval["sqlstate"]}


def measure_rights(sessions):
    methods = {
        "typed": ("SELECT a041.read_typed(%s,'valid-joint')", (ORG,)),
        "cache": ("SELECT a041.deliver(%s,%s,'valid-joint','cache')", (ORG, CHANNEL)),
        "search": ("SELECT a041.deliver(%s,%s,'valid-joint','search','implementation')", (ORG, CHANNEL)),
        "export": ("SELECT a041.deliver(%s,%s,'valid-joint','export')", (ORG, CHANNEL)),
        "emit_release": ("SELECT a041.emit_release(%s,%s)", (ORG, CHANNEL)),
    }
    output = {}
    for kind, (statement, args) in methods.items():
        with sessions.connect("lead_only") as conn:
            denial = failure(conn, statement, args)
            if denial:
                output[kind] = {"sqlstate": denial["sqlstate"]}
            else:
                reply = success(conn, statement, args)[0]
                output[kind] = {"status": reply.get("status"), "item_count": len(reply.get("items", []))} if isinstance(reply, dict) else {"version": reply}
    return output


def revocation(admin, sessions, cluster):
    from http_delivery042 import get, pooled, row_token, serve

    known_at = success(admin, "SELECT clock_timestamp()")[0]
    query = "SELECT a041.historical_academic(%s,'valid-joint',%s,NULL)"
    params = (ORG, known_at)
    with sessions.connect("reader") as reader:
        assert success(reader, query, params)[0]["status"] == "ok"
    eligible = row_token(admin, "test041_reader")
    lead_only = row_token(admin, "test041_lead_only")
    pool = pooled(cluster, admin)
    try:
        with serve(pool) as server:
            status, etag, body = get(server, eligible, release="valid-joint")
            assert status == 200 and body["items"] and etag
            assert get(server, lead_only, release="valid-joint")[0] == 403
            admin.execute("DELETE FROM r041.access WHERE actor='test041_reader' AND organization=%s", (PARTNER,))
            admin.commit()
            status, _, body = get(server, eligible, release="valid-joint", etag=etag)
            assert status == 403 and body == {"status": "denied"}
    finally:
        pool.close()
    with sessions.connect("reader") as reader:
        denial = failure(reader, query, params)
        assert denial and denial["sqlstate"] == "42501"
    return {"pre_revoke_http": 200, "lead_only_http": 403, "etag_after_partner_revoke": status,
            "historic_read_after_partner_revoke": denial["sqlstate"]}


def temporal_probe(admin, sessions):
    preactivation = success(admin, "SELECT clock_timestamp()")[0]
    with sessions.connect("publisher") as publisher:
        success(publisher, "SELECT a041.activate(%s,%s,'valid-joint','control-start')", (ORG, CHANNEL))
        during_activation = success(admin, "SELECT clock_timestamp()")[0]
        assert success(admin, "SELECT count(*) FROM r041.release_event WHERE command='control-start'") == (0,)
        publisher.commit()
    query = "SELECT a041.historical_academic(%s,'valid-joint',%s,%s)"
    with sessions.connect("reader") as reader:
        before = success(reader, query, (ORG, preactivation, None))[0]
        observed_during = success(reader, query, (ORG, during_activation, None))[0]
        assert before == {"status": "unknown"}
        first = success(reader, query, (ORG, during_activation, "2026-01-01"))[0]
        boundary = success(reader, query, (ORG, during_activation, "2026-02-01"))[0]
        after = success(reader, query, (ORG, during_activation, "2026-04-01"))[0]
        assert {item["subject"] for item in first["items"]} == {"edge-ab", "edge-ca"}
        assert [item["subject"] for item in boundary["items"]] == ["edge-ca"]
        assert after == {"status": "unknown"}
        assert failure(reader, query, (ORG, None, None))["sqlstate"] == "22023"
    return {"pre_activation_time": before["status"], "prior_to_commit_event_visible": False,
            "at_pre_commit_recorded_time_after_commit": observed_during["status"],
            "null_knowledge_denied": "22023", "valid_on_first_day_edges": 2,
            "valid_on_exclusive_edge_end_edges": 1, "valid_on_outside_edges": 0}


def run(snapshot):
    with isolated() as cluster, cluster.connect() as admin:
        build_cluster(admin, snapshot)
        sessions = Sessions(cluster, admin, [ORG, PARTNER, FOREIGN])
        sessions.grant_actor(admin, "lead_only", "reader", "read", ORG)
        admin.execute("INSERT INTO r041.access(actor,organization,capability) VALUES ('test041_reader',%s,'read')", (PARTNER,))
        policy(admin)
        corpus, implementation, evidence = fixtures(sessions, admin)
        test_substitute = dict(implementation, external_key="substitute")
        test_substitute["parties"] = [dict(p, access_scope=FOREIGN) if p["institution"]=="partner" else p
                                      for p in implementation["parties"]]
        scoped = corpus.import_record("impl-substitute", "implementation", test_substitute)
        evidence["foreign_scope_substitution"] = "accepted" if scoped is None else scoped
        timeline = temporal_probe(admin, sessions)
        project(sessions, "control-start")
        evidence["lead_only_delivery"] = measure_rights(sessions)
        with sessions.connect("reader") as reader:
            visible = success(reader, "SELECT a041.read_typed(%s,'valid-joint',0,100,'')", (ORG,))[0]
            clazz = next(row["canonical"] for row in visible["items"] if row["kind"] == "classification")
            assert clazz["confidence"] == .99 and clazz["review_status"] == "needs_review"
            comparison = success(reader, "SELECT a041.academic_comparison(%s,'valid-joint')", (ORG,))[0]
            assert comparison["statistics"] == []
        return {"postgres": success(admin, "SHOW server_version")[0], "controls": evidence,
                "confidence_did_not_approve": True, "pending_not_counted": True,
                "revocation": revocation(admin, sessions, cluster), "temporal": timeline}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-runtime", type=Path)
    parser.add_argument("--output", type=Path, default=STAGE / "raw-results/independent043.json")
    args = parser.parse_args()
    evidence = run(args.baseline_runtime)
    artifact = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
    artifact["initial" if args.baseline_runtime else "current"] = evidence
    payload = json.dumps(artifact, ensure_ascii=False, indent=2) + "\n"
    args.output.write_text(payload, encoding="utf-8", newline="\n")
    print(payload)
    if args.baseline_runtime is None:
        controls = evidence["controls"]
        if controls["foreign_scope_substitution"] == "accepted" or any(
                item.get("sqlstate") != "42501" for item in controls["lead_only_delivery"].values()):
            raise SystemExit("Expanded release still exposes a joint authorization regression")


if __name__ == "__main__":
    main()
