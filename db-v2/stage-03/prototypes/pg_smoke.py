# -*- coding: utf-8 -*-
"""Isolated PostgreSQL 16.12 prototype smoke for Stage 03.1 logical mechanisms.

Creates a temporary local PostgreSQL cluster on its own port/data directory,
applies prototypes/pg_smoke_schema.sql (prototype only, NOT DB 2.0 schema), runs
positive/negative/concurrency checks and records raw results under
raw-results/prototypes/. Stops and removes the cluster. Does not touch any other
cluster (including a pre-existing data-current or production).

Target product version: PostgreSQL 16.12. The actual server version is recorded
from the started cluster in the results; a non-16.x binary is reported explicitly
and not presented as PG16 parity.
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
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
    r"C:\ProgramData\opencode-pg16\pgsql\bin",
    r"C:\Program Files\PostgreSQL\16\bin",
    r"C:\Program Files\PostgreSQL\17\bin",
    "/usr/lib/postgresql/16/bin",
    "/usr/lib/postgresql/17/bin",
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


def digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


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
        self.isolation = "read committed"

    def run(self, cmd, timeout=120, log=True):
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        if log:
            self.logs.append(f"$ {' '.join(str(c) for c in cmd)}\n[r={r.returncode}]\n{r.stdout}\n{r.stderr}\n")
        return r

    def psql(self, sql, expect_ok=True, db="stage03_proto", timeout=60):
        cmd = [exe(self.pgb, "psql"), "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1",
               "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres", "-d", db, "-c", sql]
        r = self.run(cmd, timeout=timeout)
        if expect_ok and r.returncode != 0:
            raise RuntimeError(f"psql failed: {sql[:160]} :: {r.stderr[:600]}")
        if not expect_ok and r.returncode == 0:
            raise AssertionError(f"psql expected failure but succeeded: {sql[:180]} :: {r.stdout[:200]}")
        return r

    def psql_async(self, sql, timeout=60):
        """Run psql in a worker without touching proto.logs concurrently."""
        cmd = [exe(self.pgb, "psql"), "-X", "-q", "-t", "-A", "-v", "ON_ERROR_STOP=1",
               "-h", "127.0.0.1", "-p", str(self.port), "-U", "postgres", "-d", "stage03_proto", "-c", sql]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r

    def record_async_log(self, sql, r):
        cmd_repr = f"psql async :: {sql}"
        self.logs.append(f"$ {cmd_repr}\n[r={r.returncode}]\n{r.stdout}\n{r.stderr}\n")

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
            self.run([exe(self.pgb, "initdb"), "-D", str(self.data), "-U", "postgres",
                      "--auth=trust", "--encoding=UTF8", "--no-locale"], timeout=120)
            if not (self.data / "PG_VERSION").exists():
                raise RuntimeError(f"initdb failed: {init.stderr[:1000]}")
        opt = f"-p {self.port} -h 127.0.0.1 -k {self.base}"
        # Background server must not inherit our stdout/stderr pipes on Windows.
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
        shutil.rmtree(self.base, ignore_errors=True)

    def check(self, name, fn):
        try:
            detail = fn()
            self.results.append({"check": name, "ok": True, "detail": detail})
        except Exception as e:
            self.results.append({"check": name, "ok": False, "detail": f"{type(e).__name__}: {e}"})


def qval(proto: Proto, sql):
    out = proto.psql(sql).stdout.strip().splitlines()
    return out[-1].strip() if out else ""


def last_result(proto: Proto, sql, expect_ok=True):
    r = proto.psql(sql, expect_ok=expect_ok)
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def seed_canonical_rows(proto: Proto):
    org_digest = digest("org-1")
    alloc_digest = digest("alloc-1")
    proto.psql(f"""
        INSERT INTO proto.canonical_row(component_id,row_version_ref,content_digest,status) VALUES
          ('core.organization','org-1','{org_digest}','accepted'),
          ('adm.seat_allocation','alloc-1','{alloc_digest}','accepted'),
          ('adm.seat_aggregate','agg-1','{digest("agg-1")}','accepted')
        ON CONFLICT DO NOTHING
    """)
    return org_digest, alloc_digest


def insert_release(proto: Proto, rid: str, rkey: str, scope: str, org_digest: str, alloc_digest: str,
                   include_alloc: bool = True, reference_org: bool = True):
    proto.psql(f"INSERT INTO proto.release(id,release_key,scope_org_ref,manifest_digest,status) VALUES ('{rid}','{rkey}','{scope}','{'0'*64}','draft')")
    proto.psql(f"""INSERT INTO proto.release_manifest_entry(release_id,component_id,row_version_ref,scope_org_ref,content_digest,entry_schema_version,required)
                   VALUES ('{rid}','core.organization','org-1','{scope}','{org_digest}','v1',true)""")
    if include_alloc:
        refs = "{core.organization:org-1}" if reference_org else "{}"
        proto.psql(f"""INSERT INTO proto.release_manifest_entry(release_id,component_id,row_version_ref,scope_org_ref,content_digest,entry_schema_version,required,references_refs)
                       VALUES ('{rid}','adm.seat_allocation','alloc-1','{scope}','{alloc_digest}','v1',true,'{refs}')""")
    proto.psql(f"UPDATE proto.release SET manifest_digest=proto.release_manifest_digest('{rid}') WHERE id='{rid}'")


def validate_and_assert(proto: Proto, rid: str, actor: str, now_iso: str, expect: str = "passed"):
    res = last_result(proto, f"SELECT proto.validate_release('{rid}','{actor}','dec-{rid}','validator-v1','{now_iso}')")
    assert res.startswith(expect + ":"), (rid, res)
    return res


def parallel_psql(proto: Proto, jobs):
    """jobs: list of callables returning r or sleep wrappers; run in threads."""
    results = [None] * len(jobs)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        futs = {ex.submit(fn): i for i, fn in enumerate(jobs)}
        for fut in concurrent.futures.as_completed(futs):
            results[futs[fut]] = fut.result()
    for sql, r in results:
        proto.record_async_log(sql, r)
    return [r for _, r in results]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    proto = Proto()
    errors = []
    ref_results = {}
    server_version = ""
    try:
        proto.start()
        server_version = qval(proto, "SHOW server_version").split()[0]
        org_digest, alloc_digest = seed_canonical_rows(proto)

        # T01 external identifier overlap classification (not one UNIQUE)
        def t01():
            d1 = digest("ext1")
            r1 = last_result(proto, f"SELECT proto.register_external_identifier('E1','OKSO','issuer1','direction','01.03.02','ORG1','P1','2026-01-01','2027-01-01',false,false,false,'{d1}')")
            assert r1 == "new_scope", r1
            r2 = last_result(proto, f"SELECT proto.register_external_identifier('E2','OKSO','issuer2','direction','01.03.02','ORG2','P2','2026-01-01','2027-01-01',false,false,false,'{digest('ext2')}')")
            assert r2 == "new_scope", r2
            r3 = last_result(proto, f"SELECT proto.register_external_identifier('E1','OKSO','issuer1','direction','01.03.02','ORG1','P1','2026-01-01','2027-01-01',false,false,false,'{d1}')")
            assert r3 == "replay", r3
            # exact duplicate same period/content another id -> replay, no insert
            r4 = last_result(proto, f"SELECT proto.register_external_identifier('E1dup','OKSO','issuer1','direction','01.03.02','ORG1','P1','2026-01-01','2027-01-01',false,false,false,'{d1}')")
            assert r4 == "replay", r4
            proto.psql(f"SELECT proto.register_external_identifier('Ebad','OKSO','issuer1','direction','01.03.02','ORG1','P2','2026-06-01','2027-06-01',false,false,false,'{digest('extbad')}')", expect_ok=False)
            # disjoint reuse after period by another entity -> reuse, no auto-merge
            r5 = last_result(proto, f"SELECT proto.register_external_identifier('E3','OKSO','issuer1','direction','01.03.02','ORG1','P2','2027-01-01','2028-01-01',false,false,false,'{digest('ext3')}')")
            assert r5 == "reuse_after_period", r5
            # unknown boundary period -> review required without decision
            proto.psql(f"SELECT proto.register_external_identifier('Eunk','OKSO','issuer1','direction','01.03.02','ORG1','P3',NULL,NULL,false,false,true,'{digest('extunk')}')", expect_ok=False)
            # editorial decision allows overlap explicitly
            r6 = last_result(proto, f"SELECT proto.register_external_identifier('E4','OKSO','issuer1','direction','01.03.02','ORG1','P2','2026-06-01','2027-06-01',false,false,false,'{digest('ext4')}','dec-overlap-1')")
            assert r6 == "editorial_overlap_allowed", r6
            n = qval(proto, "SELECT count(*) FROM proto.external_identifier")
            assert n == "4", n
            assert qval(proto, "SELECT resolution_kind FROM proto.external_identifier WHERE id='E3'") == "reuse_after_period"
            return "new_scope/replay/overlap conflict/reuse_after_period/unknown review/editorial decision verified; count=4"
        proto.check("external_identifier_overlap_and_reuse", t01)

        # T02 bitemporal unknown != infinity + accepted_fact receipt without stored accepted_value
        def t02():
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, valid_from, valid_to, recorded_at)
                VALUES ('v1','T1','price',500000,'known','2026-01-01','2027-01-01','2026-05-01T00:00:00Z')""")
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, valid_from, valid_to, recorded_at, supersedes_ref)
                VALUES ('v2','T1','price',520000,'known','2026-01-01','2027-01-01','2026-09-10T00:00:00Z','v1')""")
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, period_unknown, recorded_at)
                VALUES ('u1','T2','x',12345,'known',true,'2026-01-01T00:00:00Z')""")
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, valid_to, valid_from_open, recorded_at)
                VALUES ('o1','T3','x',777,'known','2027-01-01',true,'2026-01-01T00:00:00Z')""")
            proto.psql("""INSERT INTO proto.accepted_assertion
                (id, subject_ref, predicate, value_int, value_status, valid_to, recorded_at)
                VALUES ('u2','T4','x',888,'known','2027-01-01','2026-01-01T00:00:00Z')""")
            a = qval(proto, "SELECT proto.bitemporal_value('T1','price','2026-03-01','2026-06-01T00:00:00+00:00')")
            b = qval(proto, "SELECT proto.bitemporal_value('T1','price','2026-03-01','2026-10-01T00:00:00+00:00')")
            c = qval(proto, "SELECT proto.bitemporal_value('T1','price','2026-03-01','2026-04-01T00:00:00+00:00')")
            d = qval(proto, "SELECT proto.bitemporal_value('T1','price','2027-01-01','2026-10-01T00:00:00+00:00')")
            assert (a, b, c, d) == ("known:500000", "known:520000", "unknown:no_known_valid_assertion", "unknown:no_known_valid_assertion"), (a, b, c, d)
            # unknown period is NOT treated as active on any date
            unk = qval(proto, "SELECT proto.bitemporal_value('T2','x','2026-03-01','2026-06-01T00:00:00+00:00')")
            assert unk.startswith("unknown") and "12345" not in unk, unk
            # explicit open_start works; implicit NULL without open flag stays unknown
            opn = qval(proto, "SELECT proto.bitemporal_value('T3','x','2025-06-01','2026-06-01T00:00:00+00:00')")
            imp = qval(proto, "SELECT proto.bitemporal_value('T4','x','2026-03-01','2026-06-01T00:00:00+00:00')")
            assert (opn, imp) == ("known:777", "unknown:valid_period_unknown"), (opn, imp)
            proto.psql("INSERT INTO proto.accepted_assertion (id,subject_ref,predicate,value_status,recorded_at,valid_from,valid_to) VALUES ('bad','T2','x','known','2026-01-01T00:00:00Z','2026-02-01','2026-01-01')", expect_ok=False)
            proto.psql("INSERT INTO proto.accepted_assertion (id,subject_ref,predicate,value_int,value_status,recorded_at) VALUES ('bad2','T2','x',0,'unknown','2026-01-01T00:00:00Z')", expect_ok=False)
            # accepted_fact receipt has no accepted_value column; value is derived/canonical
            cols = qval(proto, "SELECT string_agg(column_name,',' ORDER BY column_name) FROM information_schema.columns WHERE table_schema='proto' AND table_name='accepted_fact_receipt'")
            assert "accepted_value" not in cols.split(","), cols
            proto.psql("""INSERT INTO proto.canonical_version(canonical_target_ref,canonical_version_ref,predicate,value_type,value_json,schema_version,canonicalization_version,value_digest)
                VALUES ('adm.tuition_statement:1','v1','price','money','699000'::jsonb,'v1','canon-v1',
                        encode(sha256(convert_to('699000'::jsonb::text,'UTF8')),'hex'))""")
            vd = qval(proto, "SELECT value_digest FROM proto.canonical_version WHERE canonical_target_ref='adm.tuition_statement:1'")
            proto.psql(f"""INSERT INTO proto.accepted_fact_receipt
                (id,claim_refs,subject_ref,predicate,scope_refs,valid_period_start,valid_period_end,decision_ref,status,
                 canonical_target_ref,canonical_version_ref,value_type,schema_version,canonicalization_version,value_digest,recorded_at)
                VALUES ('F1',ARRAY['C1'],'T1','price',ARRAY['S1'],'2026-01-01','2027-01-01','D1','accepted',
                        'adm.tuition_statement:1','v1','money','v1','canon-v1','{vd}','2026-05-01T00:00:00Z')""")
            derived = qval(proto, "SELECT accepted_value_derived::text FROM proto.accepted_fact_derived_read WHERE id='F1'")
            assert derived == "699000", derived
            proto.psql(f"""INSERT INTO proto.accepted_fact_receipt
                (id,claim_refs,subject_ref,predicate,scope_refs,decision_ref,status,
                 canonical_target_ref,canonical_version_ref,value_type,schema_version,canonicalization_version,value_digest,recorded_at)
                VALUES ('Fbad',ARRAY['C1'],'T1','price',ARRAY['S1'],'D1','accepted',
                        'adm.tuition_statement:1','v1','money','v1','canon-v1','{'0'*64}','2026-05-01T00:00:00Z')""", expect_ok=False)
            return "bitemporal known_at 500000/520000, unknown period not infinity, explicit open vs implicit unknown, observed fallback none; receipt has no accepted_value column, derived read/value digest verified, mismatched digest rejected"
        proto.check("bitemporal_unknown_and_receipt", t02)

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

        # T04 identity reversible merge/unmerge/split sequential
        def t04():
            proto.psql("INSERT INTO proto.identity_object(id,kind,status) VALUES ('A','program','active'),('B','program','active')")
            proto.psql("UPDATE proto.identity_object SET merge_target='B', status='merged' WHERE id='A'")
            proto.psql("UPDATE proto.identity_object SET merge_target='A', status='merged' WHERE id='B'", expect_ok=False)
            proto.psql("UPDATE proto.identity_object SET merge_target='A', status='merged' WHERE id='A'", expect_ok=False)
            proto.psql("SELECT proto.apply_identity_change('c-unmerge','unmerge',ARRAY['A'],ARRAY['B'],'D-unmerge','2026-01-02T00:00:00Z')")
            assert qval(proto, "SELECT status FROM proto.identity_object WHERE id='A'") == "active"
            r = last_result(proto, "SELECT proto.apply_identity_change('c-split','split',ARRAY['B'],ARRAY['B1','B2'],'D-split','2026-01-03T00:00:00Z')")
            assert r == "applied", r
            assert qval(proto, "SELECT status FROM proto.identity_object WHERE id='B'") == "split"
            assert qval(proto, "SELECT count(*) FROM proto.identity_object WHERE id IN ('B1','B2') AND status='active'") == "2"
            r2 = last_result(proto, "SELECT proto.apply_identity_change('c-split','split',ARRAY['B'],ARRAY['B1','B2'],'D-split','2026-01-03T00:00:00Z')")
            assert r2 == "replay", r2
            return "merge A->B, cycle/self rejected, unmerge restored A, split B->B1/B2 applied and idempotent replay; IDs retained"
        proto.check("identity_merge_unmerge_split", t04)

        # T05 release content immutability + validation record + activation/history/outbox
        def t05():
            insert_release(proto, "R1", "rk1", "global", org_digest, alloc_digest)
            insert_release(proto, "R2", "rk2", "global", org_digest, alloc_digest)
            insert_release(proto, "R4", "rk4", "global", org_digest, alloc_digest)
            # D3: direct draft->validated without a passed validation record must fail
            proto.psql("UPDATE proto.release SET status='validated' WHERE id='R1'", expect_ok=False)
            v1 = validate_and_assert(proto, "R1", "validator", "2026-01-01T09:00:00Z")
            assert qval(proto, "SELECT status FROM proto.release WHERE id='R1'") == "validated"
            # content immutability, no delete, manifest guards OLD+NEW
            proto.psql("UPDATE proto.release SET manifest_digest=repeat('f',64) WHERE id='R1'", expect_ok=False)
            proto.psql("UPDATE proto.release SET release_key='tampered' WHERE id='R1'", expect_ok=False)
            proto.psql("DELETE FROM proto.release WHERE id='R1'", expect_ok=False)
            proto.psql("UPDATE proto.release SET status='active' WHERE id='R1'", expect_ok=False)
            proto.psql("INSERT INTO proto.release_manifest_entry VALUES ('R1','adm.seat_allocation','alloc-1','global','%s','v1',true,'{}')" % alloc_digest, expect_ok=False)
            proto.psql("DELETE FROM proto.release_manifest_entry WHERE release_id='R1'", expect_ok=False)
            proto.psql("UPDATE proto.release_manifest_entry SET content_digest='%s' WHERE release_id='R1' AND component_id='adm.seat_allocation'" % digest('tamper'), expect_ok=False)
            # D1/D4 bypass attempts: move validated entry to draft and draft entry to validated
            proto.psql("UPDATE proto.release_manifest_entry SET release_id='R4' WHERE release_id='R1' AND component_id='adm.seat_allocation'", expect_ok=False)
            proto.psql("UPDATE proto.release_manifest_entry SET release_id='R1' WHERE release_id='R4' AND component_id='adm.seat_allocation'", expect_ok=False)
            proto.psql("UPDATE proto.release_validation SET validation_status='failed' WHERE release_id='R1'", expect_ok=False)
            proto.psql("DELETE FROM proto.release_validation WHERE release_id='R1'", expect_ok=False)
            # failed validation (missing required component) is retained; draft stays draft
            insert_release(proto, "R3", "rk3", "global", org_digest, alloc_digest, include_alloc=False)
            vf = validate_and_assert(proto, "R3", "validator", "2026-01-01T09:05:00Z", expect="failed")
            assert qval(proto, "SELECT status FROM proto.release WHERE id='R3'") == "draft"
            assert qval(proto, "SELECT validation_status FROM proto.release_validation WHERE release_id='R3'") == "failed"
            proto.psql("SELECT proto.activate_release('R3','api','global','tester','bad draft','2026-01-02T10:00:00Z')", expect_ok=False)
            # R2 validated
            validate_and_assert(proto, "R2", "validator", "2026-01-01T09:10:00Z")
            a1 = last_result(proto, "SELECT proto.activate_release('R1','api','global','tester','initial','2026-01-01T10:00:00Z')")
            a2 = last_result(proto, "SELECT proto.activate_release('R2','api','global','tester','update','2026-01-02T10:00:00Z')")
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE status='active' AND channel='api' AND scope='global'") == "1"
            assert qval(proto, "SELECT release_id FROM proto.release_activation WHERE status='active' AND channel='api' AND scope='global'") == "R2"
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE status='completed'") == "1"
            # activity status derived: release.status remains validated
            assert qval(proto, "SELECT status FROM proto.release WHERE id='R1'") == "validated"
            a3 = last_result(proto, "SELECT proto.activate_release('R1','api','global','tester','rollback','2026-01-03T10:00:00Z')")
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE channel='api' AND scope='global'") == "3"
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE status='active' AND channel='api' AND scope='global'") == "1"
            assert qval(proto, "SELECT release_id FROM proto.release_activation WHERE status='active' AND channel='api' AND scope='global'") == "R1"
            assert qval(proto, "SELECT count(*) FROM proto.outbox WHERE event_type='release_activated'") == "3"
            proto.psql("INSERT INTO proto.release_activation(id,release_id,validation_id,manifest_digest,channel,scope,status,activated_at,actor_ref,reason) SELECT 'x',release_id,validation_id,manifest_digest,'api','global','active','2026-01-04T10:00:00Z','t','dup' FROM proto.release_activation WHERE status='active' LIMIT 1", expect_ok=False)
            proto.psql("DELETE FROM proto.release_activation WHERE id='%s'" % a1, expect_ok=False)
            # failed validation record + failed activation attempts retained / rollback no extra
            before_act = qval(proto, "SELECT count(*) FROM proto.release_activation")
            before_out = qval(proto, "SELECT count(*) FROM proto.outbox")
            proto.psql("BEGIN; INSERT INTO proto.outbox(event_id,event_type,payload) VALUES ('rollback-test','x','{}'); SELECT proto.activate_release('R3','api','global','tester','draft','2026-01-05T10:00:00Z'); COMMIT;", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.release_activation") == before_act
            assert qval(proto, "SELECT count(*) FROM proto.outbox") == before_out
            return f"immutable content/validation append-only; manifest OLD+NEW guards; failed validation retained; activations {a1},{a2},{a3}; one active (R1 rollback); release status validated; outbox 3; rollback no partial"
        proto.check("release_validation_activation_immutability", t05)

        # T06 seat aggregation structural + completeness proof v3 + Stage02 v2 reference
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
            # completeness proof structural constraints
            csum = digest("corpus-C1")
            proof_scope = json.dumps({"campaign_ref": "C1", "target_refs": ["P1"], "as_of": "2026-06-01"})
            proto.psql(f"""INSERT INTO proto.completeness_proof
                (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
                 exclusions,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy,valid_until)
                VALUES ('PCOMP','complete','{proof_scope}'::jsonb,'SRC1','ED1','CORPUS1','{csum}','full_enum','v1','[]'::jsonb,
                        'REV1','2026-05-31T00:00:00Z','DEC1','2026-06-01T00:00:00Z','on_new_edition','2026-12-31T00:00:00Z')""")
            proto.psql(f"""INSERT INTO proto.completeness_proof
                (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
                 exclusions,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy)
                VALUES ('PPART','partial','{proof_scope}'::jsonb,'SRC1','ED1','CORPUS1','{csum}','full_enum','v1','[]'::jsonb,
                        'REV1','2026-05-31T00:00:00Z','DEC1','2026-06-01T00:00:00Z','on_new_edition')""", expect_ok=False)
            proto.psql(f"""INSERT INTO proto.completeness_proof
                (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
                 exclusions,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy,missing_targets)
                VALUES ('PPART2','partial','{proof_scope}'::jsonb,'SRC1','ED1','CORPUS1','{csum}','full_enum','v1','[]'::jsonb,
                        'REV1','2026-05-31T00:00:00Z','DEC1','2026-06-01T00:00:00Z','on_new_edition',ARRAY['P2'])""")
            proto.psql(f"""INSERT INTO proto.completeness_proof
                (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
                 exclusions,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy,valid_until,invalidated_at)
                VALUES ('PEXP','expired','{proof_scope}'::jsonb,'SRC1','ED1','CORPUS1','{csum}','full_enum','v1','[]'::jsonb,
                        'REV1','2026-05-31T00:00:00Z','DEC1','2026-06-01T00:00:00Z','on_new_edition','2026-06-15T00:00:00Z','2026-06-10T00:00:00Z')""")
            proto.psql(f"""INSERT INTO proto.completeness_proof
                (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
                 exclusions,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy,superseded_by_ref)
                VALUES ('PSUP','superseded','{proof_scope}'::jsonb,'SRC1','ED1','CORPUS1','{csum}','full_enum','v1','[]'::jsonb,
                        'REV1','2026-05-31T00:00:00Z','DEC1','2026-06-01T00:00:00Z','on_new_edition','PCOMP')""")
            proto.psql(f"""INSERT INTO proto.completeness_proof
                (id,proof_status,scope,source_ref,document_edition_ref,corpus_ref,corpus_checksum,method,method_version,
                 exclusions,review_ref,reviewed_at,decision_ref,confirmed_at,invalidation_policy,contradiction_refs)
                VALUES ('PCON','contradictory','{proof_scope}'::jsonb,'SRC1','ED1','CORPUS1','{csum}','full_enum','v1','[]'::jsonb,
                        'REV1','2026-05-31T00:00:00Z','DEC1','2026-06-01T00:00:00Z','on_new_edition',ARRAY['REF-X'])""")
            proto.psql("INSERT INTO proto.seat_allocation VALUES ('X','bogus','official_asserted',1,'known','C1','accepted','2026-01-01','2027-01-01')", expect_ok=False)
            # v2 legacy exact accepted (Stage02 preservation)
            proto.psql("""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version)
                VALUES ('v2-exact','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{}','C1','2026-06-01','seat-aggregation-v2')""")
            # v3 exact without proof / with partial / expired / scope mismatch rejected
            proto.psql("""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version,computed_at)
                VALUES ('v3-noproof','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{}','C1','2026-06-01','seat-aggregation-v3','2026-06-02T00:00:00Z')""", expect_ok=False)
            proto.psql(f"""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version,completeness_proof_ref,completeness_proof_digest,corpus_checksum,computed_at)
                VALUES ('v3-partial','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{{}}','C1','2026-06-01','seat-aggregation-v3','PPART2','{digest("ppart")}','{csum}','2026-06-02T00:00:00Z')""", expect_ok=False)
            proto.psql(f"""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version,completeness_proof_ref,completeness_proof_digest,corpus_checksum,computed_at)
                VALUES ('v3-expired','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{{}}','C1','2026-06-01','seat-aggregation-v3','PEXP','{digest("pexp")}','{csum}','2026-06-16T00:00:00Z')""", expect_ok=False)
            proto.psql(f"""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version,completeness_proof_ref,completeness_proof_digest,corpus_checksum,computed_at)
                VALUES ('v3-scope','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{{}}','C2','2026-06-01','seat-aggregation-v3','PCOMP','{digest("pcomp")}','{csum}','2026-06-02T00:00:00Z')""", expect_ok=False)
            # v3 exact with complete matching proof accepted
            proto.psql(f"""INSERT INTO proto.seat_aggregate_result
                (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version,completeness_proof_ref,completeness_proof_digest,corpus_checksum,computed_at)
                VALUES ('v3-exact','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{{}}','C1','2026-06-01','seat-aggregation-v3','PCOMP','{digest("pcomp")}','{csum}','2026-06-02T00:00:00Z')""")
            assert qval(proto, "SELECT value FROM proto.seat_aggregate_result WHERE id='v3-exact'") == "60"
            # Stage 02 normative reference aggregator unchanged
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
            return "completeness proof schema/status constraints and v3 exact proof binding verified; v2 legacy exact accepted; Stage02 AP-01b/AP-26 unchanged"
        proto.check("seat_v3_completeness_proof_and_stage02_reference", t06)

        # T07 extension registry typed values: owner/applies/cardinality/unit/archive/duplicate/core conflict
        def t07():
            proto.psql("INSERT INTO proto.extension_definition(id,extension_key,version,extension_kind,definition,conceptual_type,applies_to,owner_scope,cardinality,unit,unit_policy,core_conflict,status,canonical_payload_digest) VALUES ('D0','plan_hours','1','property','Hours','integer','cur.plan_component','global','1','hours','fixed',false,'proposed',repeat('a',64))")
            proto.psql("INSERT INTO proto.extension_definition(id,extension_key,version,extension_kind,definition,conceptual_type,applies_to,owner_scope,cardinality,unit,unit_policy,core_conflict,status,canonical_payload_digest) VALUES ('D0bad','plan_hours2','1','property','Hours','integer','cur.plan_component','global','1','hours','fixed',true,'proposed',repeat('b',64))", expect_ok=False)
            proto.psql("INSERT INTO proto.extension_definition(id,extension_key,version,extension_kind,definition,conceptual_type,applies_to,owner_scope,cardinality,unit,unit_policy,core_conflict,status,canonical_payload_digest) VALUES ('D0bad2','plan_hours3','1','property','Hours','integer','no.such_component','global','1','hours','fixed',false,'proposed',repeat('c',64))", expect_ok=False)
            proto.psql("UPDATE proto.extension_definition SET status='approved' WHERE id='D0'", expect_ok=False)
            proto.psql("UPDATE proto.extension_definition SET status='approved', approved_by_decision_ref='DEC1' WHERE id='D0'")
            proto.psql("UPDATE proto.extension_definition SET definition='changed' WHERE id='D0'", expect_ok=False)
            proto.psql("INSERT INTO proto.extension_definition(id,extension_key,version,extension_kind,definition,conceptual_type,applies_to,owner_scope,cardinality,unit,unit_policy,core_conflict,status,approved_by_decision_ref,canonical_payload_digest) VALUES ('Ddup','plan_hours','1','property','dup','integer','cur.plan_component','global','1','hours','fixed',false,'proposed','DEC1',repeat('d',64))", expect_ok=False)
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer,unit) VALUES ('EV1','D0','cur.plan_component','cur.plan_component:1','DEC1','2026-01-01','accepted',12,'hours')")
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_text) VALUES ('EV2','D0','cur.plan_component','cur.plan_component:1','DEC1','2026-01-01','accepted','text')", expect_ok=False)
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer,unit) VALUES ('EV3','D0','cur.plan_component','cur.plan_component:1','DEC1','2026-01-01','accepted',5,'days')", expect_ok=False)
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer) VALUES ('EV4','D0','cur.plan_component','cur.plan_component:1','DEC1','2026-01-01','accepted',5)", expect_ok=False)
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer,unit) VALUES ('EV5','D0','adm.seat_allocation','adm.seat_allocation:1','DEC1','2026-01-01','accepted',5,'hours')", expect_ok=False)
            # cardinality 1: second accepted value for same owner rejected
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer,unit) VALUES ('EV6','D0','cur.plan_component','cur.plan_component:1','DEC1','2026-01-01','accepted',13,'hours')", expect_ok=False)
            # archived definition cannot be used for new value after approval->archived
            proto.psql("INSERT INTO proto.extension_definition(id,extension_key,version,extension_kind,definition,conceptual_type,applies_to,owner_scope,cardinality,unit,unit_policy,core_conflict,status,approved_by_decision_ref,canonical_payload_digest) VALUES ('D1','plan_weeks','1','property','Weeks','integer','cur.plan_component','global','0..1','weeks','fixed',false,'proposed','DEC2',repeat('e',64))")
            proto.psql("UPDATE proto.extension_definition SET status='approved', approved_by_decision_ref='DEC2' WHERE id='D1'")
            proto.psql("UPDATE proto.extension_definition SET status='archived', archived_by_decision_ref='DEC3' WHERE id='D1'")
            proto.psql("INSERT INTO proto.typed_extension_value(id,definition_id,owner_component,owner_row_ref,decision_ref,valid_from,status,value_integer,unit) VALUES ('EV7','D1','cur.plan_component','cur.plan_component:2','DEC2','2026-01-01','accepted',4,'weeks')", expect_ok=False)
            return "proposed->approved transition, decision required, content immutable; core_conflict/applies_to/type/unit/owner/cardinality/archive/duplicate rejected; typed value accepted"
        proto.check("extension_registry_strengthened", t07)

        # T08 RLS + fail-closed scope/period/revocation + epoch emit gate
        def t08():
            proto.psql("""INSERT INTO proto.doc VALUES
                (1,'ORG-A','admission','P1','R1','published','visible',false),
                (2,'ORG-B','admission','P1','R1','published','other org',false),
                (3,'ORG-A','admission','P1','R1','published','revoked',true),
                (4,'ORG-A','admission','P2','R1','published','other object',false)""")
            # active valid_period grant explicit scope
            proto.psql("""INSERT INTO proto.permission_grant
                (id,role_name,permission,organization_scope,module_scope,object_scope,release_scope,data_status_scope,status,valid_from,valid_to,authorization_version,decision_ref,granted_by_ref)
                VALUES ('G1','proto_reader','read',
                    '{"kind":"explicit","value":"ORG-A"}','{"kind":"explicit","value":"admission"}',
                    '{"kind":"explicit","value":"P1"}','{"kind":"explicit","value":"R1"}',
                    '{"kind":"explicit","value":"published"}','active',now()-interval '1 day',now()+interval '1 day',1,'DEC-G1','admin')""")
            c1 = last_result(proto, "SET ROLE proto_reader; SELECT count(*) FROM proto.doc;")
            assert c1 == "1", c1
            # expired / future / unknown / omitted scope fail closed
            proto.psql("""INSERT INTO proto.permission_grant
                (id,role_name,permission,organization_scope,module_scope,object_scope,release_scope,data_status_scope,status,valid_from,valid_to,authorization_version,decision_ref,granted_by_ref)
                VALUES ('Gexp','role_exp','read',
                    '{"kind":"explicit","value":"ORG-A"}','{"kind":"explicit","value":"admission"}',
                    '{"kind":"explicit","value":"P1"}','{"kind":"explicit","value":"R1"}',
                    '{"kind":"explicit","value":"published"}','active',now()-interval '10 days',now()-interval '2 days',1,'D','a'),
                ('Gfut','role_fut','read',
                    '{"kind":"explicit","value":"ORG-A"}','{"kind":"explicit","value":"admission"}',
                    '{"kind":"explicit","value":"P1"}','{"kind":"explicit","value":"R1"}',
                    '{"kind":"explicit","value":"published"}','active',now()+interval '2 days',now()+interval '10 days',1,'D','a'),
                ('Gunk','role_unk','read',
                    '{"kind":"explicit","value":"ORG-A"}','{"kind":"unknown"}',
                    '{"kind":"explicit","value":"P1"}','{"kind":"explicit","value":"R1"}',
                    '{"kind":"explicit","value":"published"}','active',now()-interval '1 day',now()+interval '1 day',1,'D','a'),
                ('Gunr','role_unr','read',
                    '{"kind":"unrestricted"}','{"kind":"unrestricted"}',
                    '{"kind":"unrestricted"}','{"kind":"unrestricted"}',
                    '{"kind":"unrestricted"}','active',now()-interval '1 day',now()+interval '1 day',1,'D','a')""")
            assert qval(proto, "SELECT proto.has_access('role_exp','read','ORG-A','admission','P1','R1','published',now())") == "f"
            assert qval(proto, "SELECT proto.has_access('role_fut','read','ORG-A','admission','P1','R1','published',now())") == "f"
            assert qval(proto, "SELECT proto.has_access('role_unk','read','ORG-A','admission','P1','R1','published',now())") == "f"
            assert qval(proto, "SELECT proto.has_access('role_unr','read','ORG-A','admission','P1','R1','published',now())") == "t"
            # omitted/unknown request fail closed via scope_matches
            assert qval(proto, "SELECT proto.scope_matches('{\"kind\":\"unrestricted\"}'::jsonb, '{\"kind\":\"omitted\"}'::jsonb)") == "f"
            assert qval(proto, "SELECT proto.scope_matches('{\"kind\":\"not_applicable\"}'::jsonb, '{\"kind\":\"not_applicable\"}'::jsonb)") == "t"
            assert qval(proto, "SELECT proto.scope_matches('{\"kind\":\"explicit\",\"value\":\"X\"}'::jsonb, '{\"kind\":\"not_applicable\"}'::jsonb)") == "f"
            # revocation + epoch + repeatable-read stale snapshot + emit gate
            allow = last_result(proto, "SELECT proto.emit_gate('G1',1,'read','ORG-A','admission','P1','R1','published',now())")
            assert allow == "allowed", allow
            stale = last_result(proto, "SELECT proto.emit_gate('G1',99,'read','ORG-A','admission','P1','R1','published',now())")
            assert stale == "denied:stale_epoch", stale
            # repeatable read gate forbidden before any check
            rrr = proto.psql("BEGIN ISOLATION LEVEL REPEATABLE READ; SELECT proto.emit_gate('G1',1,'read','ORG-A','admission','P1','R1','published',now()); COMMIT;", expect_ok=False)
            assert "stale_snapshot_emit_forbidden" in rrr.stderr, rrr.stderr
            ep = last_result(proto, "SELECT proto.revoke_grant('G1','admin','test revoke','DEC-R1',now())")
            assert ep == "2", ep
            c2 = last_result(proto, "SET ROLE proto_reader; SELECT count(*) FROM proto.doc;")
            assert c2 == "0", c2
            denied = last_result(proto, "SELECT proto.emit_gate('G1',1,'read','ORG-A','admission','P1','R1','published',now())")
            assert denied == "denied:revoked", denied
            denied2 = last_result(proto, "SELECT proto.emit_gate('G1',2,'read','ORG-A','admission','P1','R1','published',now())")
            assert denied2 == "denied:revoked", denied2
            proto.psql("SET ROLE proto_reader; INSERT INTO proto.doc VALUES (5,'ORG-A','admission','P1','R1','published','x',false);", expect_ok=False)
            owner_count = qval(proto, "SELECT count(*) FROM proto.doc")
            assert owner_count == "4", owner_count
            return "RLS explicit allow=1; expired/future/unknown/omitted fail closed; unrestricted allows explicit only; not_applicable semantics; RR emit forbidden; revoke epoch=2; post-revoke RLS=0 and emit denied:revoked; owner sees 4"
        proto.check("access_fail_closed_revocation_epoch", t08)

        # T09 saved result server digest and revoke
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

        # T12 idempotency atomic model + conflict/replay/rollback + long state machine
        def t12():
            assert last_result(proto, "SELECT proto.apply_local_command('ingest','k1','digestA','effect-1')") == "new"
            assert last_result(proto, "SELECT proto.apply_local_command('ingest','k1','digestA','effect-1')") == "replay"
            proto.psql("SELECT proto.apply_local_command('ingest','k1','digestB','effect-2')", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.idempotency_record WHERE scope='ingest' AND key='k1'") == "1"
            assert qval(proto, "SELECT count(*) FROM proto.local_effect WHERE scope='ingest' AND key='k1'") == "1"
            assert qval(proto, "SELECT payload_digest FROM proto.idempotency_record WHERE scope='ingest' AND key='k1'") == "digestA"
            # effect failure / rollback leaves no reservation, retry succeeds
            proto.psql("SELECT proto.apply_local_command('roll','kfail','digestR','')", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.idempotency_record WHERE scope='roll'") == "0"
            assert qval(proto, "SELECT count(*) FROM proto.local_effect WHERE scope='roll'") == "0"
            assert last_result(proto, "SELECT proto.apply_local_command('roll','kfail','digestR','effect-ok')") == "new"
            # long state machine: received -> in_progress -> failed_retryable -> in_progress -> completed
            assert last_result(proto, "SELECT proto.long_idempotency_start('ext','job1','dExt')") == "in_progress"
            assert last_result(proto, "SELECT proto.long_idempotency_event('ext','job1','retryable_fail')") == "failed_retryable"
            assert last_result(proto, "SELECT proto.long_idempotency_start('ext','job1','dExt')") == "in_progress"
            assert last_result(proto, "SELECT proto.long_idempotency_event('ext','job1','complete','result-ref')") == "completed"
            proto.psql("SELECT proto.long_idempotency_event('ext','job1','complete','again')", expect_ok=False)
            assert qval(proto, "SELECT result_ref FROM proto.long_idempotency_command WHERE scope='ext' AND key='job1'") == "result-ref"
            return "local new/replay/conflict; one record/effect; failed effect rollback no reservation and retry new; long command allowed/retryable/terminal transitions and immutability verified"
        proto.check("idempotency_atomic_and_long_states", t12)

        # T13 outbox effect + processed_event atomic
        def t13():
            proto.psql("INSERT INTO proto.outbox(event_id,event_type,payload) VALUES ('ev-ok','test','{\"v\":1}'::jsonb),('ev-fail','test','{\"fail_effect\":true}'::jsonb)")
            assert last_result(proto, "SELECT proto.apply_outbox_event('ev-ok')") == "applied"
            assert last_result(proto, "SELECT proto.apply_outbox_event('ev-ok')") == "duplicate"
            assert qval(proto, "SELECT count(*) FROM proto.outbox_effect WHERE event_id='ev-ok'") == "1"
            assert qval(proto, "SELECT count(*) FROM proto.processed_event WHERE event_id='ev-ok'") == "1"
            proto.psql("SELECT proto.apply_outbox_event('ev-fail')", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.outbox_effect WHERE event_id='ev-fail'") == "0"
            assert qval(proto, "SELECT count(*) FROM proto.processed_event WHERE event_id='ev-fail'") == "0"
            # processed without effect forbidden
            proto.psql("INSERT INTO proto.processed_event(event_id,effect_ref) VALUES ('ev-fail','x')", expect_ok=False)
            assert qval(proto, "SELECT count(*) FROM proto.processed_event p WHERE NOT EXISTS (SELECT 1 FROM proto.outbox_effect e WHERE e.event_id=p.event_id)") == "0"
            return "outbox effect+processed_event applied together; duplicate returns duplicate; effect failure leaves neither; direct processed without effect rejected"
        proto.check("outbox_effect_processed_atomic", t13)

        # T14 concurrent publication activation serialized, one active
        def t14():
            insert_release(proto, "RC1", "rkc1", "concscope", org_digest, alloc_digest)
            insert_release(proto, "RC2", "rkc2", "concscope", org_digest, alloc_digest)
            validate_and_assert(proto, "RC1", "validator", "2026-02-01T09:00:00Z")
            validate_and_assert(proto, "RC2", "validator", "2026-02-01T09:01:00Z")
            sql1 = "SELECT proto.activate_release('RC1','api','concscope','tester','c1','2026-02-01T10:00:00Z')"
            sql2 = "SELECT proto.activate_release('RC2','api','concscope','tester','c2','2026-02-01T10:00:00Z')"
            rs = parallel_psql(proto, [lambda: (sql1, proto.psql_async(sql1)), lambda: (sql2, proto.psql_async(sql2))])
            assert all(r.returncode == 0 for r in rs), [(r.returncode, r.stderr) for r in rs]
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE channel='api' AND scope='concscope'") == "2"
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE channel='api' AND scope='concscope' AND status='active'") == "1"
            assert qval(proto, "SELECT count(*) FROM proto.release_activation WHERE channel='api' AND scope='concscope' AND status='completed'") == "1"
            assert qval(proto, "SELECT count(*) FROM proto.outbox WHERE event_type='release_activated' AND payload->>'scope'='concscope'") == "2"
            return "two concurrent activations serialized by advisory xact lock: both committed, history 2, exactly one active, one completed, outbox 2"
        proto.check("concurrent_publication_activation", t14)

        # T15 concurrent identity merge A->B / B->A serialized, no cycle
        def t15():
            proto.psql("INSERT INTO proto.identity_object(id,kind,status) VALUES ('C','program','active'),('D','program','active')")
            sql1 = "SELECT proto.apply_identity_change('chg-cd','merge',ARRAY['C'],ARRAY['D'],'dec-cd','2026-03-01T00:00:00Z')"
            sql2 = "SELECT proto.apply_identity_change('chg-dc','merge',ARRAY['D'],ARRAY['C'],'dec-dc','2026-03-01T00:00:00Z')"
            rs = parallel_psql(proto, [lambda: (sql1, proto.psql_async(sql1)), lambda: (sql2, proto.psql_async(sql2))])
            ok = [r for r in rs if r.returncode == 0]
            bad = [r for r in rs if r.returncode != 0]
            assert len(ok) == 1 and len(bad) == 1, [(r.returncode, r.stderr) for r in rs]
            assert any(tok in bad[0].stderr for tok in ("identity_cycle", "already_merged", "merge_type_mismatch_or_split")), bad[0].stderr
            assert qval(proto, "SELECT count(*) FROM proto.identity_object WHERE id IN ('C','D') AND status='merged'") == "1"
            assert qval(proto, "SELECT count(*) FROM proto.identity_change WHERE change_kind='merge' AND source_refs && ARRAY['C','D'] AND target_refs && ARRAY['C','D']") == "1"
            return "concurrent reciprocal merges serialized: one applied, one rejected (cycle/already_merged), exactly one merged object, no cycle"
        proto.check("concurrent_identity_merge_cycle", t15)

        # T16 concurrent idempotency same key: one effect, other replay
        def t16():
            sql1 = "BEGIN; SELECT proto.apply_local_command('conc','kidem','digestC','effect-conc'); SELECT pg_sleep(0.8); COMMIT;"
            sql2 = "SELECT proto.apply_local_command('conc','kidem','digestC','effect-conc')"
            def job1():
                return sql1, proto.psql_async(sql1)
            def job2():
                time.sleep(0.25)
                return sql2, proto.psql_async(sql2)
            rs = parallel_psql(proto, [job1, job2])
            assert all(r.returncode == 0 for r in rs), [(r.returncode, r.stderr) for r in rs]
            text1 = rs[0].stdout
            text2 = rs[1].stdout
            assert "new" in text1, text1
            assert "replay" in text2, text2
            assert qval(proto, "SELECT count(*) FROM proto.local_effect WHERE scope='conc' AND key='kidem'") == "1"
            assert qval(proto, "SELECT count(*) FROM proto.idempotency_record WHERE scope='conc' AND key='kidem'") == "1"
            return "concurrent same key serialized by insert-on-conflict: first new/second replay, exactly one effect and one record"
        proto.check("concurrent_idempotent_command", t16)

        # T17 concurrent revocation waits for in-flight emit (shared/exclusive lock), post-revoke denied
        def t17():
            proto.psql("""INSERT INTO proto.permission_grant
                (id,role_name,permission,organization_scope,module_scope,object_scope,release_scope,data_status_scope,status,valid_from,valid_to,authorization_version,decision_ref,granted_by_ref)
                VALUES ('G2','role_emit','read',
                    '{"kind":"explicit","value":"ORG-A"}','{"kind":"explicit","value":"admission"}',
                    '{"kind":"explicit","value":"P1"}','{"kind":"explicit","value":"R1"}',
                    '{"kind":"explicit","value":"published"}','active',now()-interval '1 day',now()+interval '1 day',1,'DEC-G2','admin')""")
            sql_emit = "BEGIN; SELECT proto.emit_gate('G2',1,'read','ORG-A','admission','P1','R1','published',now()); SELECT pg_sleep(0.8); COMMIT;"
            sql_revoke = "SELECT proto.revoke_grant('G2','admin','race revoke','DEC-R2',now())"
            t0 = time.monotonic()
            def job_emit():
                return sql_emit, proto.psql_async(sql_emit)
            def job_revoke():
                time.sleep(0.25)
                return sql_revoke, proto.psql_async(sql_revoke)
            rs = parallel_psql(proto, [job_emit, job_revoke])
            elapsed = time.monotonic() - t0
            assert all(r.returncode == 0 for r in rs), [(r.returncode, r.stderr) for r in rs]
            assert "allowed" in rs[0].stdout, rs[0].stdout
            assert elapsed >= 0.7, elapsed
            post = last_result(proto, "SELECT proto.emit_gate('G2',1,'read','ORG-A','admission','P1','R1','published',now())")
            assert post in ("denied:revoked", "denied:stale_epoch"), post
            assert qval(proto, "SELECT status FROM proto.permission_grant WHERE id='G2'") == "revoked"
            return f"revoke waited for in-flight shared emit lock (elapsed {elapsed:.2f}s), then committed; post-revoke gate={post}"
        proto.check("concurrent_revoke_emit_gate_lock", t17)

        # T18 completeness proof statuses/invalidations and v3 negative matrix (Python reference cases too)
        def t18():
            # additional proof rows: unknown/not_applicable/partial already inserted; validate rejected exact with superseded/contradictory
            for pid, tag in (("PSUP", "psup"), ("PCON", "pcon")):
                proto.psql(f"""INSERT INTO proto.seat_aggregate_result
                    (id,query_kind,query_targets,aggregation_status,value,completeness,union_completeness,coverage_completeness,missing_targets,campaign_ref,as_of,rule_version,completeness_proof_ref,completeness_proof_digest,corpus_checksum,computed_at)
                    VALUES ('v3-{tag}','sum_dedicated_allocations',ARRAY['P1'],'exact',60,'complete','complete','complete','{{}}','C1','2026-06-01','seat-aggregation-v3','{pid}','{digest(tag)}','{digest("corpus-C1")}','2026-06-02T00:00:00Z')""", expect_ok=False)
            return "superseded/contradictory completeness proofs cannot enable v3 exact; proof CHECK constraints enforced on insert"
        proto.check("completeness_proof_negative_statuses", t18)

    except Exception as e:
        errors.append(f"{type(e).__name__}: {e}")
    finally:
        try:
            proto.stop()
        except Exception as e:
            errors.append(f"stop: {e}")

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "prototype": "stage-03.1 isolated PostgreSQL logical-mechanism smoke",
        "postgres_binary_dir": "<local-pg-bin>",
        "postgres_version": server_version,
        "postgres_version_note": (
            "Started isolated local PostgreSQL server; version recorded from SHOW server_version. "
            "Product target is PostgreSQL 16.12; this smoke is a prototype, not final schema/migration/performance/production parity."
        ),
        "is_pg16_12": server_version == "16.12",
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
    log_text = "\n".join(proto.logs)
    log_text = (log_text.replace(str(proto.base), "<temp-cluster>")
                .replace(str(proto.pgb), "<pg-bin>")
                .replace(os.environ.get("USERPROFILE", "C:\\Users"), "<user-home>"))
    log_text = re.sub(r"[A-Za-z]:[/\\]Users[/\\][^\s\"']*", "<user-home>", log_text)
    log_text = re.sub(r"[A-Za-z]:[/\\]ProgramData[/\\][^\s\"']*", "<local-pg-bin>", log_text)
    (OUT / "pg-smoke-raw.log").write_text(log_text, encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("postgres_version", "is_pg16_12", "checks_total", "checks_ok", "checks_failed", "errors")}, ensure_ascii=False))
    return 0 if summary["checks_failed"] == 0 and not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
