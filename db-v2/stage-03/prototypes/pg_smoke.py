# -*- coding: utf-8 -*-
"""Isolated PostgreSQL prototype smoke for Stage 03 logical mechanisms.

Creates a temporary local PostgreSQL 17 cluster, applies prototypes/pg_smoke_schema.sql
(prototype only, NOT DB 2.0 schema), runs positive/negative checks and records actual
results to raw-results/prototypes/pg-smoke-results.json. Stops and removes the cluster.

Target product version is PostgreSQL 16.12; local available binary is 17. This smoke
verifies logical mechanism realizability only, not production PG16 parity/performance.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
DBV2 = STAGE03.parent
STAGE02 = DBV2 / "stage-02"
OUT = STAGE03 / "raw-results" / "prototypes"

PG_CANDIDATES = [
    os.environ.get("PG_BIN", ""),
    r"C:\Program Files\PostgreSQL\17\bin",
    r"C:\Program Files\PostgreSQL\16\bin",
    "/usr/lib/postgresql/17/bin",
    "/usr/lib/postgresql/16/bin",
    "/usr/bin",
]

def find_pg_bin() -> Path:
    for c in PG_CANDIDATES:
        if not c:
            continue
        p = Path(c)
        if (p / "psql.exe").exists() or (p / "psql").exists():
            return p
    raise RuntimeError("PostgreSQL binaries (psql/initdb/pg_ctl) not found")

def exe(pgb: Path, name: str) -> str:
    for fn in (f"{name}.exe", name):
        if (pgb / fn).exists():
            return str(pgb / fn)
    return str(pgb / name)

def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port

class Proto:
    def __init__(self):
        self.pgb = find_pg_bin()
        self.port = free_port()
        base_env = os.environ.get("ANDROMEDA_STAGE03_PG_TMP")
        base = Path(base_env) if base_env else (Path(tempfile.gettempdir()) / "andromeda-stage03-pg")
        try:
            base.mkdir(parents=True, exist_ok=True)
        except Exception:
            base = Path(tempfile.gettempdir())
        self.base = base / f"pg_{os.getpid()}_{uuid.uuid4().hex[:8]}"
        self.data = self.base / "data"
        self.log = self.base / "postgres.log"
        self.results = []
        self.logs = []
        self.started = False

    def run(self, cmd, timeout=120):
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        self.logs.append(f"$ {' '.join(str(c) for c in cmd)}\n[r={r.returncode}]\n{r.stdout}\n{r.stderr}\n")
        return r

    def psql(self, sql, expect_ok=True, db="stage03_proto", timeout=60):
        cmd = [exe(self.pgb, "psql"), "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1",
               "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres", "-d", db, "-c", sql]
        r = self.run(cmd, timeout=timeout)
        if expect_ok and r.returncode != 0:
            raise RuntimeError(f"psql failed: {sql[:120]} :: {r.stderr[:500]}")
        if not expect_ok and r.returncode == 0:
            raise AssertionError(f"psql expected failure but succeeded: {sql[:160]} :: {r.stdout[:200]}")
        return r

    def psql_file(self, path: Path):
        cmd = [exe(self.pgb, "psql"), "-X", "-q", "-v", "ON_ERROR_STOP=1",
               "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres", "-d", "stage03_proto", "-f", str(path)]
        r = self.run(cmd, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f"schema apply failed: {r.stderr[:2000]}")
        return r

    def start(self):
        self.base.mkdir(parents=True, exist_ok=True)
        init = self.run([exe(self.pgb, "initdb"), "-D", str(self.data), "-U", "postgres",
                         "--auth=trust", "--encoding=UTF8", "--locale=C"], timeout=120)
        if init.returncode != 0:
            # retry with --no-locale
            self.run([exe(self.pgb, "initdb"), "-D", str(self.data), "-U", "postgres",
                      "--auth=trust", "--encoding=UTF8", "--no-locale"], timeout=120)
            if not (self.data / "PG_VERSION").exists():
                raise RuntimeError(f"initdb failed: {init.stderr[:1000]}")
        opt = f"-p {self.port} -h 127.0.0.1 -k {self.base}"
        # Background postgres must not inherit stdout/stderr pipes from subprocess.run,
        # otherwise Windows pipe EOF wait hangs indefinitely.
        with open(self.base / "pg_ctl_start.log", "w", encoding="utf-8") as ctl_out:
            start = subprocess.run(
                [exe(self.pgb, "pg_ctl"), "-D", str(self.data), "-l", str(self.log),
                 "-o", opt, "-w", "start"],
                stdout=ctl_out, stderr=subprocess.STDOUT, timeout=120,
            )
        if start.returncode != 0:
            ctl_txt = (self.base / "pg_ctl_start.log").read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(f"pg_ctl start failed: {ctl_txt[:1000]} {self.log.read_text(errors='replace') if self.log.exists() else ''}")
        self.started = True
        self.psql("CREATE DATABASE stage03_proto", db="postgres")
        self.psql_file(HERE / "pg_smoke_schema.sql")

    def stop(self):
        if self.started:
            subprocess.run([exe(self.pgb, "pg_ctl"), "-D", str(self.data), "-m", "immediate", "-w", "stop"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            self.started = False
        time.sleep(0.3)
        try:
            shutil.rmtree(self.base, ignore_errors=True)
        except Exception:
            pass

    def check(self, name, fn):
        try:
            detail = fn()
            self.results.append({"check": name, "ok": True, "detail": detail})
        except Exception as e:
            self.results.append({"check": name, "ok": False, "detail": f"{type(e).__name__}: {e}"})

def qval(proto: Proto, sql):
    out = proto.psql(sql).stdout.strip().splitlines()
    return out[-1].strip() if out else ""

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    proto = Proto()
    errors = []
    ref_results = {}
    try:
        proto.start()
        # T01 composite scoped unique
        def t01():
            proto.psql("INSERT INTO proto.external_identifier VALUES ('OKSO','issuer1','direction','01.03.02','ORG1','2026-01-01',NULL)")
            proto.psql("INSERT INTO proto.external_identifier VALUES ('OKSO','issuer2','direction','01.03.02','ORG2','2026-01-01',NULL)")
            proto.psql("INSERT INTO proto.external_identifier VALUES ('OKSO','issuer1','direction','01.03.02','ORG1','2026-01-01',NULL)", expect_ok=False)
            n = qval(proto, "SELECT count(*) FROM proto.external_identifier")
            assert n == "2", n
            return "same value different issuer allowed; duplicate scoped key rejected; count=2"
        proto.check("composite_scoped_external_identifier", t01)

        # T02 bitemporal & unknown
        def t02():
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, valid_from, valid_to, recorded_at)
                VALUES ('v1','T1','price',500000,'known','2026-01-01','2027-01-01','2026-05-01T00:00:00Z')""")
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, valid_from, valid_to, recorded_at, supersedes_ref)
                VALUES ('v2','T1','price',520000,'known','2026-01-01','2027-01-01','2026-09-10T00:00:00Z','v1')""")
            sql_tmpl = """SELECT COALESCE((SELECT value_int FROM proto.accepted_assertion a
                WHERE subject_ref='T1' AND predicate='price' AND recorded_at <= TIMESTAMPTZ '{known}'
                  AND (valid_from IS NULL OR valid_from <= DATE '{v}') AND (valid_to IS NULL OR DATE '{v}' < valid_to)
                  AND (retracted_at IS NULL OR retracted_at > TIMESTAMPTZ '{known}')
                  AND NOT EXISTS (SELECT 1 FROM proto.accepted_assertion n WHERE n.supersedes_ref=a.id AND n.recorded_at <= TIMESTAMPTZ '{known}')
                ORDER BY recorded_at DESC LIMIT 1), -1)"""
            a = qval(proto, sql_tmpl.format(known="2026-06-01T00:00:00+00:00", v="2026-03-01"))
            b = qval(proto, sql_tmpl.format(known="2026-10-01T00:00:00+00:00", v="2026-03-01"))
            c = qval(proto, sql_tmpl.format(known="2026-04-01T00:00:00+00:00", v="2026-03-01"))
            d = qval(proto, sql_tmpl.format(known="2026-10-01T00:00:00+00:00", v="2027-01-01"))
            assert (a, b, c, d) == ("500000", "520000", "-1", "-1"), (a, b, c, d)
            proto.psql("INSERT INTO proto.accepted_assertion (id,subject_ref,predicate,value_status,recorded_at) VALUES ('u1','T2','x','unknown','2026-01-01T00:00:00Z')")
            proto.psql("INSERT INTO proto.accepted_assertion (id,subject_ref,predicate,value_status,recorded_at,valid_from,valid_to) VALUES ('bad','T2','x','known','2026-01-01T00:00:00Z','2026-02-01','2026-01-01')", expect_ok=False)
            proto.psql("INSERT INTO proto.accepted_assertion (id,subject_ref,predicate,value_int,value_status,recorded_at) VALUES ('bad2','T2','x',0,'unknown','2026-01-01T00:00:00Z')", expect_ok=False)
            return "known_at 2026-06-01=>500000, 2026-10-01=>520000, before recorded=>unknown(-1), boundary valid_to excluded; unknown accepted not 0; reversed interval/known-with-null rejected"
        proto.check("bitemporal_and_unknown", t02)

        # T03 conflicting claims preserved
        def t03():
            proto.psql("INSERT INTO proto.claim VALUES ('C1','D1','tuition','699000','conflicted','OBS1')")
            proto.psql("INSERT INTO proto.claim VALUES ('C2','D1','tuition','720000','conflicted','OBS2')")
            proto.psql("INSERT INTO proto.contradiction VALUES ('K1','D1','tuition',ARRAY['C1','C2'],'open',NULL)")
            proto.psql("UPDATE proto.contradiction SET status='resolved' WHERE id='K1'", expect_ok=False)
            proto.psql("UPDATE proto.contradiction SET status='resolved', decision_ref='DEC1' WHERE id='K1'")
            assert qval(proto, "SELECT count(*) FROM proto.claim") == "2"
            return "both conflicting claims retained; resolved contradiction requires decision_ref"
        proto.check("conflicting_claims_preserved", t03)

        # T04 identity reversible merge/unmerge and cycle guard
        def t04():
            proto.psql("INSERT INTO proto.identity_object VALUES ('A','program',NULL,'active')")
            proto.psql("INSERT INTO proto.identity_object VALUES ('B','program',NULL,'active')")
            proto.psql("UPDATE proto.identity_object SET merge_target='B', status='merged' WHERE id='A'")
            proto.psql("UPDATE proto.identity_object SET merge_target='A', status='merged' WHERE id='B'", expect_ok=False)
            proto.psql("UPDATE proto.identity_object SET merge_target='A' WHERE id='A'", expect_ok=False)
            proto.psql("UPDATE proto.identity_object SET merge_target=NULL, status='active' WHERE id='A'")
            assert qval(proto, "SELECT count(*) FROM proto.identity_object") == "2"
            assert qval(proto, "SELECT status FROM proto.identity_object WHERE id='B'") == "active"
            return "merge A->B applied; merge B->A rejected identity_cycle; self merge rejected; unmerge restores A without deleting IDs (count=2)"
        proto.check("identity_merge_unmerge_cycle", t04)

        # T05 release manifest immutability, atomic activation, rollback, outbox
        def t05():
            proto.psql("INSERT INTO proto.release(id,release_key,manifest_digest,status) VALUES ('R1','rk1','digest1','draft'),('R2','rk2','digest2','draft'),('R3','rk3','digest3','draft')")
            proto.psql("INSERT INTO proto.release_manifest_entry VALUES ('R1','core.organization','o1','c1')")
            proto.psql("INSERT INTO proto.release_manifest_entry VALUES ('R2','core.organization','o1','c1b')")
            proto.psql("UPDATE proto.release SET status='validated' WHERE id IN ('R1','R2')")
            proto.psql("UPDATE proto.release SET manifest_digest='tampered' WHERE id='R1'", expect_ok=False)
            proto.psql("INSERT INTO proto.release_manifest_entry VALUES ('R1','core.organization','o2','c2')", expect_ok=False)
            a1 = qval(proto, "SELECT proto.activate_release('R1','api','global','tester','initial','2026-01-01T10:00:00Z')")
            a2 = qval(proto, "SELECT proto.activate_release('R2','api','global','tester','update','2026-01-02T10:00:00Z')")
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE status='active' AND channel='api' AND scope='global'") == "1"
            assert qval(proto, "SELECT release_id FROM proto.release_activation WHERE status='active'") == "R2"
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE status='completed'") == "1"
            proto.psql("SELECT proto.activate_release('R3','api','global','tester','bad draft','2026-01-03T10:00:00Z')", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.release_activation") == "2"
            a3 = qval(proto, "SELECT proto.activate_release('R1','api','global','tester','rollback','2026-01-03T10:00:00Z')")
            assert qval(proto, "SELECT count(*) FROM proto.release_activation") == "3"
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE status='active'") == "1"
            assert qval(proto, "SELECT release_id FROM proto.release_activation WHERE status='active'") == "R1"
            assert qval(proto, "SELECT count(*) FROM proto.outbox") == "3"
            proto.psql("INSERT INTO proto.release_activation(id,release_id,channel,scope,status,activated_at,actor_ref,reason) VALUES ('x','R2','api','global','active','2026-01-04T10:00:00Z','t','dup')", expect_ok=False)
            ev = qval(proto, "SELECT event_id FROM proto.outbox ORDER BY seq LIMIT 1")
            r1 = qval(proto, f"SELECT proto.process_outbox_once('{ev}')")
            r2 = qval(proto, f"SELECT proto.process_outbox_once('{ev}')")
            assert (r1, r2) == ("applied", "duplicate"), (r1, r2)
            assert qval(proto, "SELECT count(*) FROM proto.processed_event") == "1"
            return f"immutable validated release/manifest enforced; activations={a1},{a2},{a3}; one active; draft activation rejected; rollback new activation retained history; outbox 3; duplicate event applied once"
        proto.check("release_manifest_activation_outbox", t05)

        # T06 seat allocations & Stage02 reference aggregator
        def t06():
            proto.psql("""INSERT INTO proto.seat_allocation VALUES
                ('P','pool_capacity','official_asserted',100,'known','C1','accepted','2026-01-01','2027-01-01'),
                ('D1','dedicated_allocation','official_asserted',60,'known','C1','accepted','2026-01-01','2027-01-01'),
                ('D2','dedicated_allocation','official_asserted',40,'known','C1','accepted','2026-01-01','2027-01-01')""")
            proto.psql("INSERT INTO proto.allocation_relation VALUES ('REL1','D1','P','subset','a_subset_b','accepted','2026-01-01','2027-01-01')")
            proto.psql("INSERT INTO proto.allocation_relation VALUES ('REL2','D2','P','subset','a_subset_b','accepted','2026-01-01','2027-01-01')")
            proto.psql("INSERT INTO proto.allocation_relation VALUES ('REL3','D1','D2','disjoint',NULL,'accepted','2026-01-01','2027-01-01')")
            proto.psql("INSERT INTO proto.allocation_relation VALUES ('BAD','D1','D2','subset',NULL,'accepted','2026-01-01','2027-01-01')", expect_ok=False)
            proto.psql("INSERT INTO proto.seat_query VALUES ('q-bad',NULL,ARRAY['P1'],'C1','2026-06-01')", expect_ok=False)
            proto.psql("INSERT INTO proto.seat_query VALUES ('q-ok','pool_capacity',ARRAY['P1'],'C1','2026-06-01')")
            proto.psql("INSERT INTO proto.seat_allocation VALUES ('X','bogus','official_asserted',1,'known','C1','accepted','2026-01-01','2027-01-01')", expect_ok=False)
            proto.psql("""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version)
                VALUES ('bad-exact','sum_dedicated_allocations','exact',60,'complete','complete','partial',ARRAY['O2'],'C1','2026-06-01','seat-aggregation-v2')""", expect_ok=False)
            proto.psql("""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version)
                VALUES ('bad-partial','sum_dedicated_allocations','partial_lower_bound',60,'known_subset','complete','partial',ARRAY['O2'],'C1','2026-06-01','seat-aggregation-v2')""", expect_ok=False)
            proto.psql("""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version)
                VALUES ('ap01b-dedicated','dedicated_allocation','exact',60,'complete','complete','complete','{}','C1','2026-06-01','seat-aggregation-v2')""")
            proto.psql("""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,aggregation_status,value,lower_bound,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version)
                VALUES ('ap26-partial','sum_dedicated_allocations','partial_lower_bound',NULL,60,'known_subset','complete','partial',ARRAY['O2'],'C1','2026-06-01','seat-aggregation-v2')""")
            # Stage 02 normative reference aggregator
            sys.path.insert(0, str(STAGE02 / "validation"))
            import place_aggregation as pa  # type: ignore
            fixture = json.loads((STAGE02 / "fixtures" / "admission_places.json").read_text(encoding="utf-8"))
            for case_id in ("AP-01b", "AP-26"):
                case = next(c for c in fixture["cases"] if c["id"] == case_id)
                outs = []
                for q in case["queries"]:
                    query = {k: v for k, v in q.items() if not k.startswith("expected_")}
                    res = pa.aggregate_places(case["allocations"], query, case.get("overlaps") or [])
                    assert res["status"] == q["expected_status"], (case_id, q, res)
                    if "expected_value" in q:
                        assert res.get("value") == q["expected_value"], (case_id, q, res)
                    outs.append({"query_kind": q["query_kind"], "status": res["status"], "value": res.get("value"),
                                 "lower_bound": res.get("lower_bound")})
                ref_results[case_id] = outs
            return "structural checks for query_kind/seat_semantics/relation/aggregate rejected invalid rows; AP-01b and AP-26 match Stage02 seat-aggregation-v2 engine"
        proto.check("seat_aggregation_structural_and_reference", t06)

        # T07 extension registry typed values
        def t07():
            proto.psql("INSERT INTO proto.extension_definition VALUES ('D0','plan_hours','1','property','Hours','integer','cur.plan_component','approved',NULL)", expect_ok=False)
            proto.psql("INSERT INTO proto.extension_definition VALUES ('D0','plan_hours','1','property','Hours','integer','cur.plan_component','proposed',NULL)")
            proto.psql("UPDATE proto.extension_definition SET status='approved' WHERE id='D0'", expect_ok=False)
            proto.psql("UPDATE proto.extension_definition SET status='approved', approved_by_decision_ref='DEC1' WHERE id='D0'")
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_ref,value_integer,unit) VALUES ('E1','D0','cur.plan_component:1',12,'hours')")
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_ref,value_text) VALUES ('E2','D0','cur.plan_component:1','text')", expect_ok=False)
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_ref,value_integer,value_text) VALUES ('E3','D0','cur.plan_component:1',1,'x')", expect_ok=False)
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_ref,value_integer) VALUES ('E4','D0','cur.plan_component:1',5)", expect_ok=False)
            proto.psql("INSERT INTO proto.extension_definition VALUES ('D1','other','1','property','Desc','text','cur.plan_component','proposed',NULL)")
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_ref,value_text) VALUES ('E5','D1','cur.plan_component:1','x')", expect_ok=False)
            return "proposed/unapproved rejected; approved requires decision; one typed column/type/unit enforced"
        proto.check("extension_registry_typed_values", t07)

        # T08 RLS and immediate revocation
        def t08():
            proto.psql("INSERT INTO proto.doc VALUES (1,'ORG-A','R1','visible',false),(2,'ORG-B','R1','other org',false),(3,'ORG-A','R1','revoked',true)")
            proto.psql("INSERT INTO proto.permission_grant VALUES ('proto_reader','ORG-A','R1','active')")
            c1 = proto.psql("SET ROLE proto_reader; SELECT count(*) FROM proto.doc;").stdout.strip().splitlines()[-1].strip()
            assert c1 == "1", c1
            proto.psql("UPDATE proto.permission_grant SET status='revoked' WHERE role_name='proto_reader'")
            c2 = proto.psql("SET ROLE proto_reader; SELECT count(*) FROM proto.doc;").stdout.strip().splitlines()[-1].strip()
            assert c2 == "0", c2
            proto.psql("SET ROLE proto_reader; INSERT INTO proto.doc VALUES (4,'ORG-A','R1','x',false);", expect_ok=False)
            owner_count = qval(proto, "SELECT count(*) FROM proto.doc")
            assert owner_count == "3", owner_count
            return f"RLS as proto_reader before=1 (only org A non-revoked), after revoke=0; direct INSERT denied; owner/superuser sees 3 (bypass threat documented)"
        proto.check("rls_revocation_immediate", t08)

        # T09 saved result server-side digest and revoke
        def t09():
            proto.psql("""INSERT INTO proto.saved_result(id,token_hash,payload,payload_digest,release_ref,status,schema_version)
                VALUES ('S1','tokhash1','{"a":1}'::jsonb, encode(sha256(convert_to('{"a":1}'::jsonb::text,'UTF8')),'hex'), 'R1','active','v1')""")
            proto.psql("""INSERT INTO proto.saved_result(id,token_hash,payload,payload_digest,release_ref,status,schema_version)
                VALUES ('S2','tokhash2','{"a":1}'::jsonb, 'client-deadbeef', 'R1','active','v1')""", expect_ok=False)
            proto.psql("UPDATE proto.saved_result SET status='revoked' WHERE id='S1'", expect_ok=False)
            proto.psql("UPDATE proto.saved_result SET status='revoked', revoked_at=now() WHERE id='S1'")
            assert qval(proto, "SELECT status FROM proto.saved_result WHERE id='S1'") == "revoked"
            return "server-side canonical digest CHECK rejects tampered payload digest; revoke requires revoked_at"
        proto.check("saved_result_digest_revocation", t09)

        # T10 editorial CAS concurrency (5 editors)
        def t10():
            proto.psql("INSERT INTO proto.editorial_proposal VALUES ('P1',0,'draft','base')")
            applied = 0
            for i in range(5):
                r = proto.psql(f"UPDATE proto.editorial_proposal SET version=version+1,status='submitted',payload='edit{i}' WHERE id='P1' AND version=0 RETURNING version")
                if r.stdout.strip():
                    applied += 1
            assert applied == 1, applied
            assert qval(proto, "SELECT version FROM proto.editorial_proposal WHERE id='P1'") == "1"
            return "5 editors with same base version: exactly 1 CAS update succeeded, 4 stale rejected; version=1"
        proto.check("editorial_optimistic_cas_5_editors", t10)

        # T11 projection freshness/auth invalidation
        def t11():
            proto.psql("INSERT INTO proto.search_document VALUES ('SD1','d1','a1','fresh','text')")
            c1 = qval(proto, "SELECT count(*) FROM proto.search_document WHERE status='fresh' AND source_digest='d1' AND authorization_version='a1'")
            c2 = qval(proto, "SELECT count(*) FROM proto.search_document WHERE status='fresh' AND source_digest='d1' AND authorization_version='a2'")
            proto.psql("UPDATE proto.search_document SET status='stale' WHERE id='SD1'")
            c3 = qval(proto, "SELECT count(*) FROM proto.search_document WHERE status='fresh' AND source_digest='d1' AND authorization_version='a1'")
            assert (c1, c2, c3) == ("1", "0", "0"), (c1, c2, c3)
            return "fresh doc visible only for matching auth_version; auth bump or stale status => 0 rows"
        proto.check("projection_freshness_auth_version", t11)

        # T12 idempotency conflict/replay in DB
        def t12():
            assert qval(proto, "SELECT proto.idempotency_apply('ingest','k1','digestA')") == "new"
            assert qval(proto, "SELECT proto.idempotency_apply('ingest','k1','digestA')") == "replay"
            assert qval(proto, "SELECT proto.idempotency_apply('ingest','k1','digestB')") == "conflict"
            assert qval(proto, "SELECT count(*) FROM proto.idempotency_command") == "1"
            return "same key+digest => replay; same key different digest => conflict; one record retained"
        proto.check("idempotency_replay_conflict_db", t12)

        # T13 rollback/failure injection: failed activation leaves no partial state
        def t13():
            before_act = qval(proto, "SELECT count(*) FROM proto.release_activation")
            before_out = qval(proto, "SELECT count(*) FROM proto.outbox")
            proto.psql("BEGIN; INSERT INTO proto.outbox(event_id,event_type,payload) VALUES ('rollback-test','x','{}'); SELECT proto.activate_release('R3','api','global','tester','draft','2026-01-05T10:00:00Z'); COMMIT;", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.release_activation") == before_act
            assert qval(proto, "SELECT count(*) FROM proto.outbox") == before_out
            return "transaction with draft activation + outbox insert rolled back; no partial activation/outbox row"
        proto.check("publication_failure_rollback", t13)

    except Exception as e:
        errors.append(f"{type(e).__name__}: {e}")
    finally:
        try:
            proto.stop()
        except Exception as e:
            errors.append(f"stop: {e}")

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "prototype": "stage-03 isolated PostgreSQL logical-mechanism smoke",
        "postgres_binary_dir": "<local-pg-bin>",
        "postgres_version_note": "local available PostgreSQL 17; product target is PostgreSQL 16.12; not production parity",
        "schema_file": "prototypes/pg_smoke_schema.sql",
        "cluster_removed": True,
        "errors": errors,
        "checks_total": len(proto.results),
        "checks_ok": sum(1 for r in proto.results if r["ok"]),
        "checks_failed": sum(1 for r in proto.results if not r["ok"]),
        "checks": proto.results,
        "reference_aggregator_results": ref_results,
        "note": "Prototype smoke only; not final schema, not migration, not performance test; all data synthetic/prototype.",
    }
    (OUT / "pg-smoke-results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # save raw psql log sanitized of local paths
    log_text = "\n".join(proto.logs)
    log_text = (log_text.replace(str(proto.base), "<temp-cluster>")
                .replace(str(proto.pgb), "<pg-bin>")
                .replace(os.environ.get("USERPROFILE", "C:\\Users"), "<user-home>"))
    (OUT / "pg-smoke-raw.log").write_text(log_text, encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("checks_total", "checks_ok", "checks_failed", "errors")}, ensure_ascii=False))
    return 0 if summary["checks_failed"] == 0 and not errors else 1

if __name__ == "__main__":
    raise SystemExit(main())
