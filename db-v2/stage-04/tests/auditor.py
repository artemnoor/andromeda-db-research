"""Run Stage 03.1 counterexamples on immutable upstream code and fresh PG."""
from copy import deepcopy
import json
from pathlib import Path
import sys

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE.parent / "stage-03"
sys.path[:0] = [str(STAGE / "validation"), str(UPSTREAM / "validation"), str(UPSTREAM / "tests")]
from cluster import isolated
import logical_guards as guards
from stage031_helpers import make_exact_v3, make_proof

NOW = "2026-06-02T00:00:00Z"


def accepted(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except guards.GuardError:
        return False
    return True


def run():
    proof = make_proof()
    extra_target = deepcopy(proof)
    extra_target["scope"]["target_refs"] += ["P2"]
    budget = deepcopy(proof)
    budget["scope"]["funding_type_ref"] = "budget"
    paid = make_exact_v3(budget)
    paid["context"]["funding_type_ref"] = "paid"
    legacy = make_exact_v3(proof, rule_version="seat-aggregation-v2")
    for field in ("completeness_proof", "completeness_proof_ref", "completeness_proof_digest"):
        legacy.pop(field, None)
    cases = {
        "scope_budget_proves_paid_python": accepted(guards.validate_seat_aggregate_result, paid, now=NOW),
        "wrong_number_python": accepted(guards.validate_seat_aggregate_result, make_exact_v3(proof, value=999), now=NOW),
        "legacy_as_new_python": accepted(guards.validate_seat_aggregate_result, legacy, now=NOW),
        "broader_targets_python": accepted(guards.validate_seat_aggregate_result, make_exact_v3(extra_target), now=NOW),
    }
    checksum = proof["corpus_checksum"]
    with isolated() as cluster, cluster.connect() as conn:
        conn.execute((UPSTREAM / "prototypes/pg_smoke_schema.sql").read_text(encoding="utf-8"))
        conn.execute("""INSERT INTO proto.completeness_proof
            (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,
             method,method_version,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy)
            VALUES ('P','complete',%s::jsonb,'S','D','C',%s,'M','1','R','2026-06-01Z',
                    'D','2026-06-01Z','policy')""",
            (json.dumps({"campaign_ref": "C1", "target_refs": ["P1", "P2"],
                         "as_of": "2026-06-01", "funding_type_ref": "budget"}), checksum))
        conn.execute("""INSERT INTO proto.seat_aggregate_result
             (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,
              coverage_completeness,campaign_ref,as_of,rule_version,completeness_proof_ref,
              completeness_proof_digest,corpus_checksum,computed_at)
             VALUES ('wrong-digest','pool_capacity',ARRAY['P1','P2'],'exact',60,
                     'complete','complete','complete','C1','2026-06-01','seat-aggregation-v3',
                     'P',%s,%s,%s),
                    ('wrong-value','pool_capacity',ARRAY['P1','P2'],'exact',999,
                     'complete','complete','complete','C1','2026-06-01','seat-aggregation-v3',
                     'P',%s,%s,%s),
                    ('target-subset','pool_capacity',ARRAY['P1'],'exact',60,
                     'complete','complete','complete','C1','2026-06-01','seat-aggregation-v3',
                     'P',%s,%s,%s),
                    ('empty-targets','pool_capacity',ARRAY[]::text[],'exact',999,
                     'complete','complete','complete','C1','2026-06-01','seat-aggregation-v3',
                     'P',%s,%s,%s),
                    ('legacy','pool_capacity',ARRAY['P1'],'exact',999,
                     'complete','complete','complete','C1','2026-06-01','seat-aggregation-v2',
                     null,null,null,%s)""",
            ("0"*64, checksum, NOW,
             guards.completeness_proof_digest(extra_target), checksum, NOW,
             "0"*64, checksum, NOW, "0"*64, checksum, NOW, NOW))
        conn.commit()
        cases["committed_sql_rows"] = conn.execute(
            "SELECT id, value FROM proto.seat_aggregate_result ORDER BY id").fetchall()
    return cases


if __name__ == "__main__":
    results = run()
    path = STAGE / "raw-results/auditor-baseline.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
