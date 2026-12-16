"""Exercise all explicitly represented proof states and the seven guarded request kinds."""
import importlib.util
from pathlib import Path
import sys

from integrated042 import STAGE, Sessions, deploy_runtime, isolated, json, rejected

UPSTREAM = STAGE.parent / "stage-03"
sys.path.extend(str(UPSTREAM / folder) for folder in ("validation", "tests"))
from logical_guards import GuardError, validate_seat_aggregate_result
from stage031_helpers import make_exact_v3, make_proof

spec = importlib.util.spec_from_file_location("runtime_contract", Path(__file__).with_name("runtime041.py"))
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)

STATES = ("complete", "partial", "unknown", "contradictory", "expired", "superseded", "not_applicable")
PROOF_SQL = """INSERT INTO proto.completeness_proof
 (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
  review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy,valid_until,superseded_by_ref,
  contradiction_refs,missing_targets,reason)
 VALUES (%s,%s,%s::jsonb,'source','edition','corpus',%s,'enumeration','1','review','2026-06-01Z',
         'decision','2026-06-01Z','policy',%s,%s,%s,%s,%s)"""
EXACT_SQL = """INSERT INTO proto.seat_aggregate_result
 (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,
  campaign_ref,as_of,rule_version,completeness_proof_ref,completeness_proof_digest,corpus_checksum,computed_at)
 VALUES (%s,'pool_capacity',ARRAY['P1'],'exact',2,'complete','complete','complete','C1','2026-06-01',
         'seat-aggregation-v3',%s,%s,%s,'2026-06-02Z')"""


def main():
    matrix = {}
    scope = json.dumps({"campaign_ref": "C1", "target_refs": ["P1"], "as_of": "2026-06-01"})
    with isolated() as cluster, cluster.connect() as admin:
        deploy_runtime(admin)
        sessions = Sessions(cluster, admin, [runtime.ORG, runtime.OTHER])
        values = runtime.seats(admin, sessions)
        assert tuple(values["cases"]) == runtime.KINDS
        for state in STATES:
            passed = state == "complete"
            proof = make_proof(proof_status=state)
            python = "accepted"
            try:
                validate_seat_aggregate_result(make_exact_v3(proof), now="2026-06-02T00:00:00Z")
            except GuardError as exc:
                python = exc.code
            assert (python == "accepted") == passed
            expiry = "2026-06-01Z" if state == "expired" else "2026-07-01Z"
            args = (state, state, scope, proof["corpus_checksum"], expiry,
                    "complete" if state == "superseded" else None,
                    ["conflict"] if state == "contradictory" else [],
                    ["P2"] if state == "partial" else [],
                    "source scope" if state in ("unknown", "not_applicable") else None)
            admin.execute(PROOF_SQL, args)
            exact = (state, state, "1"*64, proof["corpus_checksum"])
            if passed:
                admin.execute(EXACT_SQL, exact)
                pg = "accepted"
            else:
                pg = rejected(admin, EXACT_SQL, exact)["sqlstate"]
                assert pg != "accepted"
            matrix[state] = {"normative_python": python, "prototype_sql": pg}
        assert admin.execute("SELECT id,value FROM proto.seat_aggregate_result").fetchall() == [("complete",2)]
    result = {"proof_state_matrix": matrix, "guarded_runtime_seven_kinds": values["cases"],
              "prototype_checks_quantity_independently": False,
              "narrow_official_result": "raw-results/integrated042.json"}
    (STAGE / "raw-results/proofs042.json").write_text(json.dumps(result, indent=2) + "\n",
                                                     encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
