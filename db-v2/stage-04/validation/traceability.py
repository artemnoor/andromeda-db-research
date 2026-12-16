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
RUNTIME041 = "raw-results/runtime041.json"
BMSTU041 = "raw-results/bmstu041.json"
RECOVERY041 = "raw-results/recovery041.json"
ACADEMIC041 = "raw-results/academic041.json"
SEARCH041 = "raw-results/search041.json"
UNIVERSITIES041 = "raw-results/universities041.json"
EXCEPTIONS041 = "raw-results/requirements-exceptions041.txt"

REMEDIATION = {
    20: ("Runtime refuses forged metadata and direct receipt writes; digest, rollback, replay, and retrospective predecessor exercised.",
         "Real canonical owners and full structured value coverage pending."),
    21: ("All seven kinds called through SCRAM API; accepted checksum anchored, conflicting set evidence refused, complex containment abstains.",
         "General subset consistency, all proof states and official trusted acquisition pending."),
    22: ("Trusted versioned policy, immutable manifests, review races, rollback, stale projection and revoke exercised through real roles.",
         "Full academic policy registry and concurrent activation matrix pending."),
    26: ("Range exclusion, stale replacement, rollback to a new version, direct writes and replay checked.",
         "Additional units, relation extensions and multiple definition contexts still partial."),
}
SC041 = {
    10: (BMSTU041,"All pool links and real Stage 02 oracle replay; v3 fixture shares one pool across two targets."),
    11: (BMSTU041,"Joint all-pools estimate stays indeterminate with lower bound 173."),
    13: (EXCEPTIONS041,"Five Stage 02 reference checks passed; integrated exception interpreter pending."),
    26: (RECOVERY041,"A real guarded release survives PITR; SCRAM rights, manifest and projection rebuild checked."),
    23: (SEARCH041,"Pinned E5 prepared vectors and revoked-reader gate tested; stale-token distributed case pending."),
    29: (ACADEMIC041,"Two eligible organizations required for synthetic joint agreement; official agreement missing."),
    32: (RUNTIME041,"Runtime rejects digest mismatch and direct writes; canonical history read returns the referenced value."),
    33: (RUNTIME041,"Trusted source anchor, census, scope, contradiction, and revocation tests; full v3 proof state matrix pending."),
    34: (RUNTIME041,"Database policy is required; cross-version and inconsistent activation refused; rollback replay tested."),
    40: (RUNTIME041,"Single-property typed replacement is serialized; overlap, stale and wrong-context correction rejected."),
}
COMP041 = {
    "core.joint_agreement":("r041.joint_program",ACADEMIC041),
    "prg.implementation":("r041.program_variant",ACADEMIC041),
    "prg.program":("r041.academic_program and lab.program",ACADEMIC041),
    "car.saved_result":("r041.saved_guidance",ACADEMIC041),
    "cur.curriculum_plan":("r041.curriculum_version and lab.plan",ACADEMIC041),
    "cur.plan_component":("r041.curriculum_item and lab.plan_item",ACADEMIC041),
    "prg.direction":("bm041.direction",BMSTU041),
    "adm.entrance_exam":("bm041.exam",BMSTU041),
    "adm.requirement_rule_set":("bm041.requirement",BMSTU041),
    "adm.requirement_node":("bm041.requirement_node",BMSTU041),
    "adm.requirement_evaluation":("bm041.evaluate_requirement on 81 reconstructed trees",BMSTU041),
    "adm.achievement_rule":("bm041.achievement",BMSTU041),
    "cur.discipline":("bm041.course",BMSTU041),
    "cur.curriculum_revision":("bm041.plan_identity_evidence",BMSTU041),
    "cur.cohort":("r041.curriculum_version.cohort_year read control",UNIVERSITIES041),
    "prv.observation":("bm041.source_row; original edition bytes",BMSTU041),
    "prv.document_edition":("r041.evidence immutable edition and verified content digest",RUNTIME041),
    "prv.source":("r041.evidence.source_uri plus corpus anchor",RUNTIME041),
    "prv.accepted_fact":("r041.fact_version and r041.receipt",RUNTIME041),
    "prv.completeness_proof":("r041.proof_anchor and r041.seat_approval",RUNTIME041),
    "adm.seat_allocation":("r041.distribution",RUNTIME041),
    "adm.allocation_relation":("r041.distribution_relation",RUNTIME041),
    "adm.seat_aggregate":("a041.calculate_seats",RUNTIME041),
    "pub.release":("r041.release and r041.policy",RUNTIME041),
    "pub.release_manifest_entry":("r041.publication_component",RUNTIME041),
    "pub.release_validation":("r041.release_review",RUNTIME041),
    "pub.release_activation":("r041.release_head and r041.release_event",RUNTIME041),
    "pub.publication_event":("r041.release_event and r041.projected_event",RUNTIME041),
    "gov.permission_grant":("r041.access and a041.deliver",RUNTIME041),
    "gov.editorial_proposal":("r041.proposal and a041.propose_fact",RUNTIME041),
    "gov.editorial_review":("r041.proposal_decision reviewer boundary",RUNTIME041),
    "gov.editorial_decision":("r041.proposal_decision append-only decision",RUNTIME041),
    "gov.proposal_event":("r041.proposal_application append-only effect",RUNTIME041),
    "gov.actor":("SCRAM session_user demonstrator; canonical identity registry still pending",RUNTIME041),
    "gov.role":("Non-login PostgreSQL role groups",RUNTIME041),
    "gov.permission":("r041.access.capability controlled names",RUNTIME041),
    "search.embedding":("Prepared normalized E5 vectors",SEARCH041),
    "ext.typed_extension_value":("r041.extension_value",RUNTIME041),
    "ext.extension_definition":("r041.extension_definition",RUNTIME041),
}
VERIFY041 = {
    "REQ-PRG-04":("PARTIAL",ACADEMIC041,"Synthetic same-code variants and dual-agreement permission; real joint program absent."),
    "REQ-CUR-02":("PARTIAL",ACADEMIC041,"Explicit cohort read via app role with known zero distinct from unknown."),
    "REQ-CAR-04":("PARTIAL",ACADEMIC041,"Versioned saved outcome with owner, expiry and revoke; retention schedule and physical purge pending."),
    "INV-ADM-001":("PARTIAL",RUNTIME041,"Twelve-dimension scope equality and campaign fixture checked."),
    "INV-ADM-002":("PARTIAL",RUNTIME041,"Disjoint union, equality contradiction and unsupported containment tested."),
    "INV-ADM-003":("PARTIAL",BMSTU041,"81 real trees round-trip including leaves and OR count. Exception evaluator pending."),
    "INV-ADM-006":("PASS",BMSTU041,"SQL and Stage 02 agree on physical pool rows and link cardinality without multiplying places."),
    "INV-ADM-007":("PASS",BMSTU041,"32 stated zeros and 50 unknown quantities preserved and separately observed."),
    "INV-PRV-001":("PARTIAL",RUNTIME041,"Canonical digest and immutable receipt under independent runtime grants."),
    "INV-TMP-002":("PARTIAL",RUNTIME041,"Historical and current values differ correctly for a verified one-predecessor correction."),
    "INV-PUB-001":("PARTIAL",RUNTIME041,"Runtime primary-key head and immutable manifest; multi-organization fixture incomplete."),
    "INV-PUB-002":("PARTIAL",RECOVERY041,"Historical release restored with verified authorization and immutable artifact digest."),
    "INV-EXT-001":("PARTIAL",RUNTIME041,"Single numeric property with explicit context version and range exclusion."),
    "INV-EXT-002":("PARTIAL",RUNTIME041,"Closed historical range preserved after concurrent replacement and restore-as-new."),
    "REQ-ADM-04":("PARTIAL",BMSTU041,"Source trees and ranks round-trip; exception application incomplete."),
    "REQ-ADM-06":("PARTIAL",RUNTIME041,"Pools/dedicated/observed scoped fixtures and role boundary tested."),
    "REQ-ADM-07":("PARTIAL",RUNTIME041+";"+BMSTU041,"Seven query inputs, safe indeterminate for unsupported corpus, BMSTU conservative oracle."),
    "REQ-PRV-04":("PASS",RUNTIME041+";"+BMSTU041,"Unanchored, revoked, missing-corpus coverage and real unknown union return no exact value."),
    "REQ-UNC-02":("PASS",RUNTIME041+";"+BMSTU041,"Explicit partial bounds and indeterminate output, persisted evidence kept separate."),
    "REQ-PUB-01":("PARTIAL",RUNTIME041,"Separate prepare/review/activate, policy versions and replay exercised."),
    "REQ-PUB-03":("PARTIAL",RECOVERY041,"Publication event and manifest retained across restored history; formal decisions incomplete."),
}
COMPONENT_DEPENDENCY = {
    "core":"Needs a canonical organization/campus registry and versioned identity/relationship rules.",
    "prg":"Needs a versioned classifier/standard and program identity or explicit program relation evidence.",
    "adm":"Needs a normalized admission offer/rule boundary plus verified dates, applicant categories and exception semantics.",
    "cur":"Needs a retrieved versioned original plan and deterministic mapping of levels/blocks/workload/choice.",
    "cls":"Needs permissions to obtain historical input records and their classification/review provenance.",
    "prv":"Needs source editions, section/locator provenance and editorial priority on authoritative documents.",
    "idn":"Needs adjudicated identity candidates and real linkage history, not identifier similarity alone.",
    "ing":"Needs ingestion command attribution, checkpoint stages and re-run coupling to canonical writes.",
    "gov":"Needs typed proposal/review lifecycle and separate organizational/editorial roles and policies.",
    "car":"Needs versioned questionnaire/algorithm evidence and production-grade consent/retention context.",
    "ext":"Needs explicit semantic approval, typed registry/endpoint definitions and period-valid conflict checks.",
}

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
OB041 = {
    1:(UNIVERSITIES041,"Independent blind annotators and another held-out corpus.","adapters/universities041.py"),
    2:("raw-results/benchmark-stage041-full-100.json","A dedicated host and remaining 20/500 qps, stress and three full repeat slots per profile.","benchmarks/pilot.py --stage041-size 100 --stage041-repeats 3"),
    3:("cost-model.md","Dated provider storage/network/compute price inputs and editorial labor observation.","benchmarks/pilot.py --stage041-size 100"),
    4:(TX,"Five real consenting participants and recorded editorial time, errors and usability outcomes.","tests/transactions.py"),
    5:(UNIVERSITIES041,"Original ITMO XLSX with Stage 02 SHA and full institutional plans/sources.","adapters/universities041.py"),
    6:(ACADEMIC041,"An officially published or authorized real joint-program agreement with roles and terms.","tests/academic041.py"),
    7:(TAX,"A verified purpose and independently annotated crosswalk for the two taxonomies.","adapters/taxonomy.py"),
    8:("invariant-verification.csv","Uncovered canonical endpoints and specific negative fixture for each remaining invariant.","validation/traceability.py"),
    9:("","Explicitly authorized production-parity clone. Production is outside Stage 04 scope.","validation/baseline.py"),
    10:(RECOVERY041,"Authorized isolated representative backup and measured archive/retention operations.","tests/recovery041.py"),
    11:(RECOVERY041,"Dedicated failure corpus, workload repetitions and agreed RPO/RTO targets.","tests/recovery041.py"),
    12:("","Permitted isolated Directus runtime and effective role/field configuration.","tests/runtime041.py"),
    13:("","Permitted application/Playwright sandbox and captured policy fixtures.","tests/runtime041.py"),
    14:(TAX,"Authorized row-level export at the historical 14915-row snapshot.","adapters/taxonomy.py"),
    15:(RUNTIME041,"Independent access boundary and ownership matrix for every deployable process.","tests/runtime041.py"),
    16:("","Runnable application POST endpoint with stated identity and quota policy.","tests/academic041.py"),
    17:(ACADEMIC041,"Approved legal retention basis, physical erasure workflow and independent verification.","tests/academic041.py"),
    18:(BMSTU041,"Authoritative source hierarchy and accepted conflict resolution examples.","adapters/bmstu041.py"),
    19:(SEARCH041,"A larger blind query set, trusted evidence policy, multilingual negative cases and serving integration.","tests/search041.py"),
    20:(BMSTU041,"Dated edition/subject evidence and curator labels for absent historical periods.","adapters/bmstu041.py"),
    21:("","Authorized runtime/UI assets, role definitions, and deployment defaults.","tests/runtime041.py"),
    22:(ACADEMIC041,"Real candidate agreement and typed feature intake/compatibility assessment.","tests/academic041.py"),
    23:(RUNTIME041,"Full logical component/field coverage and realistic PostgreSQL connection matrix.","tests/runtime041.py"),
    24:("cost-model.md","Real rates and resource dimensions for vectors and archive, full workload matrix.","benchmarks/pilot.py --stage041-size 100"),
}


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
        body["baseline_stage04_status"]=status
        if number in REMEDIATION and (STAGE/RUNTIME041).exists():
            trial,residual=REMEDIATION[number]
            body.update(status="PARTIAL",actual=trial,limitations=residual,
                        command="python db-v2/stage-04/tests/runtime041.py")
            body["raw"] += ";"+RUNTIME041
        if number in (2,3,4,21) and (STAGE/BMSTU041).exists():
            body["raw"] += ";"+BMSTU041
        if number in (4,18) and (STAGE/UNIVERSITIES041).exists():
            body["raw"] += ";"+UNIVERSITIES041
        if number==11 and (STAGE/RECOVERY041).exists():
            body.update(actual="Second recovery of guarded release verified SCRAM rights, manifest and projection.",
                        limitations="Independent production archive and full source-loss matrix pending.",
                        command="python db-v2/stage-04/tests/recovery041.py")
            body["raw"] += ";"+RECOVERY041
        if number==12 and (STAGE/SEARCH041).exists():
            body.update(actual="Pinned E5, lexical and FTS ranked a frozen Russian set after gated PostgreSQL read.",
                        limitations="Small labeled fixture, caller-supplied scope; no broad recall/precision or vector deployment study.",
                        command="python db-v2/stage-04/tests/search041.py")
            body["raw"] += ";"+SEARCH041
        if number==16:
            for f in ("raw-results/benchmark-stage041-full-100.json","raw-results/benchmark-stage041-full-30.json",
                      "raw-results/benchmark-stage041-paired.json","raw-results/benchmark-stage041-burst.json"):
                if (STAGE/f).is_file():
                    body["raw"] += ";"+f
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
            observed=VERIFY041.get(row[key])
            if observed and not all((STAGE/path).exists() for path in observed[1].split(";")):
                observed=None
            result.append({key:row[key],"upstream_record":f"../stage-03/{source}",
                           "candidate_components":";".join(candidates),
                           "stage04_evidence":observed[1] if observed else "component-representation.csv" if candidates else "",
                           "status":observed[0] if observed else "PARTIAL" if candidates else "BLOCKED",
                           "limitations":observed[2] if observed else (
                               "Criterion not separately executed: "+(row.get("verification_method")
                                   or row.get("stage04_validation") or row.get("required_stage04_validation")
                                   or row.get("required_stage04_test") or row.get("description") or row.get("title",""))
                           )})
        assert len({r[key] for r in result})==size
        write(output,result,size)


def manifest_tables():
    data=[]
    for row in read(UPSTREAM,"logical-entities.csv"):
        key=row["logical_id"]
        physical=COMPONENTS.get(key,"")
        added=COMP041.get(key)
        if added and (STAGE/added[1]).exists():
            physical=added[0]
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
            }.get(kind,COMPONENT_DEPENDENCY.get(key.split(".")[0],
                         "Requires separately verified source and runtime contract."))
        data.append({"logical_id":key,"representation_kind":kind,"storage_responsibility":row["storage_responsibility"],
                     "candidate_object":physical,"status":"PARTIAL" if physical else "BLOCKED","scope":reason,
                     "stage041_evidence":added[1] if added and (STAGE/added[1]).exists() else ""})
    write("component-representation.csv",data,101)
    out=[]
    for row in read(UPSTREAM,"stage04-scenarios.csv"):
        n=int(row["scenario_id"].split("-")[1])
        status,evidence,actual=SC[n]
        row["baseline_stage04_status"]=status
        added=SC041.get(n)
        if added and (STAGE/added[0]).exists():
            status="PARTIAL"
            evidence=";".join(filter(None,(evidence,added[0])))
            actual=added[1]
        row.update(status=status,evidence=evidence,actual_result=actual,verification_level="Stage 04 score applies to stated scope")
        out.append(row)
    write("scenario-results.csv",out,42)
    out=[]
    for number,row in enumerate(read(UPSTREAM,"open-obligations.csv"),1):
        row["upstream_current_status"]=row.pop("current_status")
        row["stage04_status"]="PARTIAL" if number in OB_EVIDENCE else "BLOCKED"
        row["evidence"]=OB_EVIDENCE.get(number,"")
        observed,resource,command=OB041[number]
        if observed and (STAGE/observed).is_file():
            row["stage04_status"]="PARTIAL"
            row["evidence"]=observed
        row["remaining_resource"]=resource
        row["continuation_control"]=f"python db-v2/stage-04/{command}"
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
    print(json.dumps({"experiments":counts,"scenarios":dict(Counter(
        r["status"] for r in read(STAGE,"scenario-results.csv")))},indent=2))
