"""Generate traceability with explicit observed scope and verify its integrity."""
from collections import Counter
import csv
import json
from pathlib import Path
import re

STAGE = Path(__file__).resolve().parents[1]
UPSTREAM = STAGE.parent / "stage-03"
BASE = "4c4bc7c90c3bf6fa4ac1e79b2e3e80deb35a031f"
SMOKE = "raw-results/stage03-smoke/pg-smoke-results.json"
LAB = "raw-results/lab.json"
BMSTU = "raw-results/bmstu.json"
UNIS = "raw-results/universities.json"
TX = "raw-results/transactions.json"
CONTRACT = "raw-results/contract-controls.json"
TAX = "raw-results/taxonomy.json"
BENCH = "raw-results/benchmark-pilot.json"
RECOVERY = "raw-results/recovery.json"
DERIVED = "raw-results/derived.json"
AUDITOR = "raw-results/auditor-baseline.json"
EXTENSIONS = "raw-results/extensions.json"

# Status is assigned to the original criterion, not to the evidence file or test process.
EX = [
    ("PARTIAL", "Fresh PG 16.12 deployed prototype + typed candidate.", LAB, "Full component parity incomplete.", "validation/lab.py"),
    ("PARTIAL", "18,186 typed input rows; fields outside subset recorded.", BMSTU, "Full 96/671/190 round-trip pending.", "adapters/bmstu.py"),
    ("PARTIAL", "Typed FKs and checks admitted BMSTU; rejected 20 census cases.", BMSTU+";"+LAB, "22,024 inventoried; full invalid matrix unavailable.", "adapters/bmstu.py"),
    ("PARTIAL", "All 22,024 JSONL rows inventoried; ITMO, UrFU and ETU document slices checked.", BMSTU+";"+UNIS, "Some fields and all raw-page structural round trips remain open.", "adapters/universities.py"),
    ("PARTIAL", "Concurrent same/different key, single committed effect, retries before/after commit.", TX+";"+SMOKE, "Real duplicate file and cross-publisher case pending.", "tests/transactions.py"),
    ("PARTIAL", "Prototype bitemporal reads; historical boundary tested with explicit knowledge time.", SMOKE+";"+CONTRACT, "600+ matrix and real effective dates pending.", "validation/contract_checks.py"),
    ("PARTIAL", "Both claims retained, merge/split/unmerge and reciprocal cycle rejection.", SMOKE, "Full conflict workflow and real merge adjudication pending.", "validation/baseline.py"),
    ("PARTIAL", "One active state, rollback/guards and concurrent activation reproduced.", SMOKE+";"+CONTRACT, "Python activation policy optional; end-to-end path incomplete.", "validation/contract_checks.py"),
    ("PARTIAL", "Five independent CAS participants, one change committed and four stale.", TX, "Human usability study unavailable.", "tests/transactions.py"),
    ("PARTIAL", "Role isolation and fresh gate succeeded; older snapshot still sees original row.", TX+";"+SMOKE, "Export, true cache/search invalidation and eight channels unfinished.", "tests/transactions.py"),
    ("PARTIAL", "Logical backup restore and named PITR; missing WAL fails, projection rebuilt.", RECOVERY, "One synthetic recovery, no independent cluster role provisioning or production archive.", "validation/recovery.py"),
    ("PARTIAL", "Exact-term substring and FTS have independent 20-row controls.", BENCH, "E5 weights, paraphrases, evidence abstention and ACL integration pending.", "benchmarks/pilot.py"),
    ("PARTIAL", "Scoped vs full totals match; recursive query matches BFS.", DERIVED, "Concurrent invalidation/full stale release and auth cases pending.", "benchmarks/derived.py"),
    ("PARTIAL", "500 changes isolated to one organization at four scales.", DERIVED, "Global manifest and repeated concurrent series pending.", "benchmarks/derived.py"),
    ("PARTIAL", "Typed value guards and public 16/22 category coexistence.", SMOKE+";"+TAX, "All extension types/admin/API and effort incomplete.", "adapters/taxonomy.py"),
    ("PARTIAL", "Scale pilot and one diagnostic full window if present.", BENCH, "Formal S15/S16 matrix, retries and fault profile pending.", "benchmarks/pilot.py"),
    ("PARTIAL", "Measured small-stand DB, derived WAL and recovery inputs.", BENCH+";"+DERIVED+";"+RECOVERY, "No actual rates, artifact/vector capacity, or observed labor.", "benchmarks/derived.py"),
    ("PARTIAL", "ETU holdout tested for listed plans and tuition metadata.", UNIS, "Single analyst and bounded documents; independent blind gate open.", "adapters/universities.py"),
    ("PARTIAL", "PG16.12 unknown/open smoke and future knowledge counterexample.", SMOKE+";"+CONTRACT, "Historical and latest callers must be separated; full property matrix pending.", "validation/contract_checks.py"),
    ("FAIL", "Optional canonical reader accepts fabricated refs; strict fixture rejects.", SMOKE+";"+CONTRACT, "No enforced integration for every public write or real receipt types.", "validation/contract_checks.py"),
    ("FAIL", "Accepted design admits cross-scope proof, wrong digest/value and v2; candidate synthetic subset rejects.", AUDITOR+";"+LAB, "Authoritative cross-corpus coverage and reviewer trust unresolved.", "tests/auditor.py"),
    ("FAIL", "Accepted Python activation allows incomplete manifest without policy; candidate wrapper rejects.", SMOKE+";"+CONTRACT, "Runtime policy must be mandatory through every publish entry point.", "validation/contract_checks.py"),
    ("PARTIAL", "RR emit forbidden, committed revoke checked; aged snapshot row remains until gate.", TX+";"+SMOKE, "No server-side gate proved for full network export and distributed consumers.", "tests/transactions.py"),
    ("PASS", "One committed effect under same/different payload; retries and long FSM; transactional outbox checks reproduced.", TX+";"+SMOKE, "Synthetic PostgreSQL acceptance; duplicate real files assessed separately in EX-05.", "tests/transactions.py"),
    ("PARTIAL", "Reciprocal merge serialized; prototype overlap classification and registration.", SMOKE, "Actual external-ID period labels unresolved.", "validation/baseline.py"),
    ("FAIL", "Prototype supersedes link permits two accepted values with cardinality one; candidate requires closed same-scope predecessor.", SMOKE+";"+EXTENSIONS, "Concurrent replacements, real extensions and relation fixtures unfinished.", "tests/extensions.py"),
    ("PARTIAL", "PG 16.12 clean deploy and upstream 18 smoke independently reproduced.", LAB+";"+SMOKE, "101-component parity and 50/100/200 connection matrix pending.", "validation/lab.py"),
    ("PARTIAL", "Protocol predated measurement; compact capacity and WAL recorded.", BENCH+";"+DERIVED, "Full repetitions and rates unavailable.", "benchmarks/pilot.py"),
]

SC = {
    1: ("PARTIAL",UNIS,"ETU program/plan projection retained; connector still manual."),
    2: ("PARTIAL",SMOKE,"Typed registry precedent; new unit runtime missing."),
    3: ("PARTIAL",UNIS,"Same-code per-organization representation exists; targeted same-name collision not run."),
    4: ("PARTIAL",SMOKE,"Both claims and required decision exercised in prototype."),
    5: ("PARTIAL",TX,"Committed command effect replay; no real-file claim ingestion replay."),
    6: ("PARTIAL",TX,"Precommit failure permitted retry; no partial ingest quarantine lifecycle."),
    7: ("PARTIAL",SMOKE,"Known-at bitemporal checks in prototype; full retro matrix pending."),
    8: ("PARTIAL",CONTRACT,"Explicit knowledge time excludes future assertion; latest mode needs contract."),
    9: ("PARTIAL",BMSTU,"50 unknown quantities and 32 zeros preserved; remaining epistemic statuses pending."),
    10: ("PARTIAL",BMSTU+";"+LAB,"All pool links and set-union oracle exercised; full query kinds pending."),
    11: ("PARTIAL",BMSTU,"Missing relations prevent exact; full bound suite remains upstream."),
    12: ("PARTIAL",LAB,"Scope targets and census required; public corpus proof pending."),
    13: ("BLOCKED","","Typed admission-rule evaluator not yet wired into stand."),
    14: ("PARTIAL",TAX,"16/22 FKs and synthetic review state preserved; actual row migration pending."),
    15: ("BLOCKED","","Historical recommendation read entry point not implemented in candidate."),
    16: ("PARTIAL",TX,"One edit committed and other writers stale; complete proposal workflow/human test pending."),
    17: ("PARTIAL",TX,"Stale CAS denied; no release-level proposal carried forward."),
    18: ("PARTIAL",SMOKE,"Parallel activation from prototype; full catalog readers not wired."),
    19: ("PARTIAL",SMOKE,"Rollback leaves no partial pointer in prototype; distributed failures pending."),
    20: ("PARTIAL",SMOKE,"Duplicate event reproduced; test does not model complete consumer chain."),
    21: ("PARTIAL",SMOKE+";"+DERIVED,"Positive and stale view controls; no real consumer cache."),
    22: ("PARTIAL",TX,"Fresh role denied after revoke; long snapshot requires gate."),
    23: ("BLOCKED","","No E5 runtime/cached embedding integration in current lab."),
    24: ("PARTIAL",DERIVED,"500 changes affect one head; all org totals match."),
    25: ("PASS",SMOKE,"Prototype controlled reactivation as new record, immutable releases and one active pointer."),
    26: ("PARTIAL",RECOVERY,"WAL/backup restore and synthetic view rebuild; search rebuild not run."),
    27: ("PARTIAL",SMOKE,"Typed registration and approved value, full API change surface pending."),
    28: ("PARTIAL",SMOKE,"Wrong type/unit/scope and core conflict rejected, full extension workflows pending."),
    29: ("BLOCKED","","Real agreement absent and cross-organizational authorization matrix incomplete."),
    30: ("PARTIAL",TX,"Fresh scope gate works; stale old snapshot observed; editor authorization not end-to-end."),
    31: ("PARTIAL",SMOKE+";"+CONTRACT,"Unknown/open checks and explicit knowledge control, full event history matrix pending."),
    32: ("FAIL",CONTRACT+";"+SMOKE,"Upstream optional canonical evidence gives an incorrect acceptance."),
    33: ("FAIL",AUDITOR+";"+LAB,"Baseline wrongly commits exact; correction passes only closed-synthetic gate."),
    34: ("FAIL",CONTRACT+";"+SMOKE,"Runtime Python activation permits omitted completeness policy."),
    35: ("PARTIAL",SMOKE+";"+TX,"Most prototype scope controls reproduced, caller identity integration pending."),
    36: ("PASS",TX+";"+SMOKE,"Independent RR gate denied; RC after committed revoke denied; advisory lock reproduced."),
    37: ("PASS",TX+";"+SMOKE,"Atomic local races, rollback and long state controls reproduced."),
    38: ("PASS",SMOKE,"Failure leaves neither effect nor processed receipt; replay is duplicate."),
    39: ("PARTIAL",SMOKE,"Reciprocal concurrent merge and overlap classification reproduced; real IDs pending."),
    40: ("FAIL",SMOKE+";"+EXTENSIONS,"Two active single-values in baseline via supersedes; fixed transaction checked only in candidate."),
    41: ("PARTIAL",SMOKE,"T14 passes on PG16.12; catalog read visibility not separately verified."),
    42: ("PARTIAL",TX+";"+SMOKE,"Owner bypass and RLS field controls observed; full server delivery audit open."),
}

COMPONENTS = {
    "core.organization":"lab.organization","core.org_unit":"lab.unit","prg.program":"lab.program",
    "adm.campaign":"lab.campaign","adm.offering":"lab.offering","adm.competition_pool":"lab.pool",
    "adm.offering_pool_participation":"lab.pool_offering","cur.curriculum_plan":"lab.plan",
    "cur.plan_component":"lab.plan_item","prv.source_artifact":"lab.asset",
    "prv.completeness_proof":"lab.seat_proof + proto.completeness_proof","adm.seat_aggregate":"lab.seat_api",
    "adm.seat_allocation":"proto.seat_allocation","adm.allocation_relation":"proto.allocation_relation",
    "prv.claim":"proto.claim","prv.contradiction":"proto.contradiction",
    "prv.accepted_fact":"proto.accepted_fact_receipt + proto.accepted_fact_derived_read",
    "idn.external_identifier":"proto.external_identifier","idn.identity_change":"proto.identity_change",
    "ing.idempotency_record":"proto.idempotency_record","gov.editorial_proposal":"proto.editorial_proposal",
    "pub.release":"proto.release","pub.release_manifest_entry":"proto.release_manifest_entry",
    "pub.release_activation":"proto.release_activation","pub.release_validation":"proto.release_validation",
    "pub.publication_event":"proto.outbox","gov.permission_grant":"proto.permission_grant",
    "search.search_document":"proto.search_document","car.saved_result":"proto.saved_result",
    "ext.extension_definition":"proto.extension_definition","ext.typed_extension_value":"proto.typed_extension_value",
    "cls.taxonomy":"isolated adapters/taxonomy.py taxonomy","cls.taxonomy_category":"isolated adapters/taxonomy.py category",
    "cls.taxonomy_version":"isolated adapters/taxonomy.py taxonomy composite identity",
    "cls.classification_result":"isolated adapters/taxonomy.py result",
}

OB_EVIDENCE = {
    1:UNIS, 2:BENCH, 3:DERIVED, 4:TX, 5:UNIS, 7:TAX, 8:"invariant-verification.csv",
    10:RECOVERY,11:RECOVERY,14:TAX,15:TX,19:BENCH,20:BMSTU,22:SMOKE,23:LAB,24:DERIVED,
}
# Physical, data migration, operations, production impacts in the context of this decision.
OB_IMPACT = ("0001","1011","0011","0011","0101","0101","0101","1111","0011","0011","0011","0011",
             "0011","0101","1011","0011","0111","1101","0011","0101","0011","0101","1111","0011")


def read(directory, filename):
    with (directory / filename).open(encoding="utf-8-sig",newline="") as file:
        return list(csv.DictReader(file))


def write(filename, rows, expected):
    assert len(rows) == expected
    with (STAGE / filename).open("w",encoding="utf-8",newline="") as file:
        writer=csv.DictWriter(file,list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def experiments():
    path=UPSTREAM/"stage04-test-plan.md"
    contract={}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("| EX-"):
            cells=[item.strip().replace("**","") for item in line.split("|")[1:-1]]
            contract[cells[0]]=cells
    runs=[]
    for number,(status,actual,evidence,limit,cmd) in enumerate(EX,1):
        key=f"EX-{number:02d}"
        fields=contract[key]
        body=dict(id=key,hypothesis=fields[1],baseline=fields[2],designed_trial=fields[3],source_data=fields[4],
                  independent_oracle=fields[5],parameters=fields[6],expected=fields[8],base_sha=BASE,
                  environment="environment.md; PostgreSQL 16.12 for DB trials", command=f"python db-v2/stage-04/{cmd}",
                  actual=actual,raw=evidence,metrics=evidence,limitations=limit,status=status)
        long=STAGE/"raw-results/benchmark-one-long-window.json"
        if number in (16,28) and long.exists():
            body["raw"] += ";raw-results/benchmark-one-long-window.json"
            body["metrics"]=body["raw"]
        body["defects"]={19:"D04-06",20:"D04-04",21:"D04-01;D04-02;D04-03;D04-08",
                         22:"D04-05",23:"D04-10",26:"D04-12"}.get(number,"")
        runs.append(body)
    write("experiment-results.csv",runs,28)
    return dict(Counter(r["status"] for r in runs))


def matrices():
    for source, output, size, key in (
        ("invariant-enforcement.csv","invariant-verification.csv",50,"invariant_id"),
        ("hypothesis-adoption.csv","hypothesis-validation.csv",48,"hypothesis_id"),
        ("requirements-traceability.csv","requirements-traceability.csv",66,"requirement_id"),
        ("problem-traceability.csv","problem-traceability.csv",29,"problem_id"),
        ("research-scenario-mapping.csv","research-scenario-verification.csv",87,"scenario_id"),
        ("conceptual-to-logical.csv","concept-verification.csv",96,"conceptual_entity_id"),
    ):
        result=[]
        for row in read(UPSTREAM,source):
            candidates=sorted(c for c in COMPONENTS
                              if re.search(r"(?<![\w.])"+re.escape(c)+r"(?!\w)",row.get("logical_components")
                                           or row.get("logical_component","")))
            result.append({key:row[key],"upstream_record":f"../stage-03/{source}",
                           "candidate_components":";".join(candidates),
                           "stage04_evidence":"component-representation.csv" if candidates else "",
                           "status":"PARTIAL" if candidates else "BLOCKED",
                           "limitations":"Shared component evidence only; criterion is not individually verified."
                           if candidates else "No individually verified Stage 04 result; consult the upstream criterion."})
        assert len({r[key] for r in result})==size
        write(output,result,size)


def manifest_tables():
    data=[]
    for row in read(UPSTREAM,"logical-entities.csv"):
        key=row["logical_id"]
        physical=COMPONENTS.get(key,"")
        kind=row["representation_kind"]
        reason = "Subset represented with PostgreSQL objects; full attribute parity unverified."
        if physical.startswith("isolated "):
            reason="Represented in an independent taxonomy slice; integrated schema not wired."
        elif not physical:
            reason={
                "external_reference":"External source identity governed upstream; local adapter stores only artifact metadata.",
                "derived_view":"Can be derived from its Stage 03 source dependencies; candidate algorithm unimplemented.",
                "deferred_component":"Explicitly deferred in the accepted architecture.",
                "optional_extension":"Optional typed boundary; no specific component instance or contract tested.",
            }.get(kind,"Storage or mechanism omitted from the current experimental implementation; needs a dedicated trial.")
        data.append({"logical_id":key,"representation_kind":kind,"storage_responsibility":row["storage_responsibility"],
                     "candidate_object":physical,"status":"PARTIAL" if physical else "BLOCKED","scope":reason})
    write("component-representation.csv",data,101)
    out=[]
    for row in read(UPSTREAM,"stage04-scenarios.csv"):
        n=int(row["scenario_id"].split("-")[1])
        status,evidence,actual=SC[n]
        row.update(status=status,evidence=evidence,actual_result=actual,verification_level="Stage 04 score applies to stated scope")
        out.append(row)
    write("scenario-results.csv",out,42)
    out=[]
    for number,row in enumerate(read(UPSTREAM,"open-obligations.csv"),1):
        row["upstream_current_status"]=row.pop("current_status")
        row["stage04_status"]="PARTIAL" if number in OB_EVIDENCE else "BLOCKED"
        row["evidence"]=OB_EVIDENCE.get(number,"")
        for field,value in zip(("physical_implementation","data_migration","operations","production"),
                               OB_IMPACT[number-1],strict=True):
            row[f"stage04_blocks_{field}"]="yes" if value=="1" else "no"
        out.append(row)
    write("obligation-verification.csv",out,24)


def verify():
    for filename, col in (("scenario-results.csv","evidence"),("experiment-results.csv","raw"),
                          ("obligation-verification.csv","evidence")):
        for row in read(STAGE,filename):
            for file in row[col].split(";"):
                if file:
                    assert (STAGE/file).is_file(), (filename,file)
    smoke=json.loads((STAGE/SMOKE).read_text(encoding="utf-8"))
    assert smoke["is_pg16_12"] and smoke["checks_ok"]==18


if __name__=="__main__":
    counts=experiments()
    matrices()
    manifest_tables()
    verify()
    print(json.dumps({"experiments":counts,"scenarios":dict(Counter(r[0] for r in SC.values()))},indent=2))
