"""Substantive Stage 01 artifact verifier (public package).

Usage (from anywhere, Python 3.11+, stdlib only):
  python db-v2/stage-01/evidence/tools/verify_artifacts.py [--source-root <andromeda repo>] [--strict-source]

Checks:
  * required public files and directories;
  * CSV schemas, required fields, empty/duplicate IDs, allowed values, row counts;
  * referential integrity: tables/columns/FK constraints/problems/hypotheses/scenarios;
  * schema counters vs inventory/columns/tables/migrations and revision chain;
  * quantitative-claims against published CSV/JSON/SQL-result artifacts;
  * results-index.json vs actual CSV files and SQL known values;
  * relative Markdown links and root README link;
  * strict Mermaid ER syntax parser (entities, attributes, cardinalities, references);
  * optional source-locator verification against a local andromeda checkout;
  * checksums.sha256 manifest;
  * public-disclosure hygiene: secrets/tokens/PII/local paths/sensitive literals/dumps;
  * unconfirmed critical (P0) claims prohibition.

Exit 0 only when zero errors. Without --source-root source checks are reported
as BLOCKED_SOURCE_NOT_INCLUDED (not silently passed); pass --source-root for
full locator/symbol verification.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

STAGE = Path(__file__).resolve().parents[2]       # .../db-v2/stage-01
DBV2 = Path(__file__).resolve().parents[3]        # .../db-v2
REPO = Path(__file__).resolve().parents[4]        # repository root
EVIDENCE = STAGE / "evidence"
OUT = EVIDENCE / "verification-report.md"
REPORT_EXCLUDE = {
    (EVIDENCE / "verification-report.md").resolve(),
    (EVIDENCE / "publication-preflight.md").resolve(),
    (EVIDENCE / "checksums.sha256").resolve(),
    Path(__file__).resolve(),
    (EVIDENCE / "tools" / "publication_preflight.py").resolve(),
    (EVIDENCE / "tools" / "test_verifier_negative.py").resolve(),
    (EVIDENCE / "tools" / "generate_checksums.py").resolve(),
}

REQUIRED = [
    "README.md", "PROVENANCE.md", "EXCLUDED_MATERIALS.md", "REPRODUCE.md",
    "acceptance.md", "coverage.md", "PROGRESS.md", "FINAL_REVIEW.md", "GO-NO-GO.md",
    "current-version-delta.md", "quantitative-claims.csv", "problem-status-delta.csv",
    "evidence-coverage.csv", "defects-and-fixes.csv",
    "schema-inventory.csv", "schema-columns.csv", "schema-tables.csv", "migrations.csv",
    "entities.csv", "relationships.csv", "problem-register.csv",
    "research-mapping.csv", "hypotheses-mapping.csv",
    "data-flows.md", "business-rules.md", "dependency-map.md",
    "as-is-erd.mmd", "implicit-relationships.mmd",
    "data-quality/queries.sql", "data-quality/diagnostics-summary.md",
    "data-quality/bundle-vs-snapshot.md", "data-quality/results-index.json",
    "current-diagnostics/queries.sql", "current-diagnostics/diagnostics-summary.md",
    "current-diagnostics/results-index.json", "current-diagnostics/methodology-review.md",
    "current-diagnostics/sql-control-tests/sql_control_tests.py",
    "current-diagnostics/sql-control-tests/sql-control-test-results.json",
    "current-diagnostics/sql-control-tests/README.md",
    "current-diagnostics/reproductions/prof-test-reproductions.txt",
    "current-test-results/README.md",
    "current-test-results/bundle-validate-current.json",
    "current-test-results/bundle-dryrun-current.json",
    "current-test-results/bundle-import-commit-report.json",
    "current-test-results/bundle-counts.json",
    "current-test-results/prof-test-snapshot-header.json",
    "current-test-results/pytest-pg16.log",
    "current-test-results/vitest-current.log",
    "current-test-results/legacy-test-current.log",
    "verifier-negative-tests/README.md",
    "verifier-negative-tests/results.json",
    "historical/README.md",
    "historical/snapshot-1183cfc/schema-inventory.csv",
    "historical/snapshot-1183cfc/problem-register.csv",
    "evidence/schema-object-counts.json", "evidence/schema-diff-head-vs-local.csv",
    "evidence/source-locators.csv", "evidence/checksums.sha256",
    "evidence/cluster-runs/README.md",
    "evidence/research-mapping-summary.json",
    "evidence/verification-report.md", "evidence/publication-preflight.md",
    "evidence/tools/verify_artifacts.py", "evidence/tools/publication_preflight.py",
    "evidence/tools/reproduce_cluster_check.ps1",
]
STATE_FILES = ["README.md", "AGENTS.md", "PROJECT_STATE.md", "DECISIONS.md", "OPEN_QUESTIONS.md"]

EXPECTED_ROWS = {
    "schema-inventory.csv": 1905,
    "schema-columns.csv": 733,
    "schema-tables.csv": 197,
    "migrations.csv": 17,
    "entities.csv": 35,
    "relationships.csv": 215,
    "problem-register.csv": 29,
    "research-mapping.csv": 87,
    "hypotheses-mapping.csv": 48,
    "quantitative-claims.csv": 75,
    "problem-status-delta.csv": 33,
    "evidence-coverage.csv": 40,
    "defects-and-fixes.csv": 18,
}
CSV_REQUIRED = {
    "schema-inventory.csv": ["object_id", "object_type", "schema_name", "object_name", "head_status"],
    "schema-columns.csv": ["table_name", "ordinal_position", "column_name", "data_type", "nullable"],
    "schema-tables.csv": ["table_name", "kind", "columns", "pk", "fk", "check", "indexes", "triggers", "in_orm"],
    "migrations.csv": ["order", "revision", "down_revision", "file", "purpose"],
    "entities.csv": ["entity_id", "entity_name_ru", "entity_name_logical", "physical_tables", "presence", "source_evidence"],
    "relationships.csv": ["rel_id", "relation_kind", "source_entity", "target_entity", "cardinality", "identification_basis", "physical_constraint", "constraint_name"],
    "problem-register.csv": ["problem_id", "title", "class_code", "class_name", "classification", "severity", "status", "summary", "evidence", "affected_revision", "actual_impact", "potential_consequences", "reproducibility", "likelihood", "scope", "confidence", "direction", "criticality_rationale", "status_history"],
    "research-mapping.csv": ["scenario_id", "class_code", "acceptance_criterion", "research_status", "current_system_status", "current_version_assessed", "assessment_type"],
    "hypotheses-mapping.csv": ["hypothesis_id", "class_code", "research_status", "first_series_status", "current_system_assessed"] if False else ["hypothesis_id", "class_code", "research_status", "first_series_status", "current_system_fit", "first_series_status"],
    "quantitative-claims.csv": ["claim_id", "version", "claim_text", "metric", "declared_value", "actual_value", "formula", "source_files", "status"],
    "problem-status-delta.csv": ["problem_id", "old_severity", "old_status", "new_classification", "new_severity", "new_status", "change", "reason"],
    "evidence-coverage.csv": ["coverage_id", "object", "purpose", "business_process", "evidence_source", "related_problem_ids", "verification", "result", "public_verification"],
    "defects-and-fixes.csv": ["defect_id", "area", "initial_statement", "finding", "fix", "evidence", "status"],
}
ID_FIELD = {
    "schema-inventory.csv": "object_id", "entities.csv": "entity_id", "relationships.csv": "rel_id",
    "problem-register.csv": "problem_id", "research-mapping.csv": "scenario_id",
    "hypotheses-mapping.csv": "hypothesis_id", "quantitative-claims.csv": "claim_id",
    "evidence-coverage.csv": "coverage_id", "defects-and-fixes.csv": "defect_id",
    "problem-status-delta.csv": "problem_id",
}
ALLOWED_CLASSIFICATIONS = {
    "CONFIRMED_DEFECT", "CONFIRMED_DATA_QUALITY_ISSUE", "CONFIRMED_RISK",
    "ARCHITECTURAL_LIMITATION", "AUDIT_LIMITATION", "UNVERIFIED_HYPOTHESIS", "DOMAIN_PROPERTY",
}
ALLOWED_SEVERITIES = {"P0", "P1", "P2", "P3"}
SECRET_PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b")),
    ("api_key_sk", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("dsn_with_password", re.compile(r"(?i)postgresql(?:\+\w+)?://[^/\s:@]+:[^@\s]+@")),
    ("password_assignment", re.compile(r"(?i)\b(?:password|passwd|secret|client_secret|api_key|access_token|refresh_token)\s*[:=]\s*['\"]?[^\s'\"<>`]{6,}")),
    ("bearer_header", re.compile(r"(?i)\bAuthorization\s*:\s*Bearer\s+[A-Za-z0-9._\-]{10,}")),
]
PII_PATTERNS = [
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("phone_ru", re.compile(r"(?<!\d)(?:\+7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}(?!\d)")),
    ("snils", re.compile(r"(?<!\d)\d{3}-\d{3}-\d{3}[ \-]?\d{2}(?!\d)")),
]
ALLOW_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net", "example.invalid", "users.noreply.github.com",
    "github.com", "t.me", "vk.ru", "andromedabmstu.ru", "yandexcloud.net", "localhost",
}
SENSITIVE_LITERALS = [
    "C:\\Users\\", "C:/Users/", "D:\\", "Andromeda_backend_performance",
    "andromeda-prod", "andromeda-bmstu-monorepo", "andromeda-campus", "Andromeda_stud",
    "Andromeda_prod", "STUD-IT-team", "old-version-of-bd", "andromeda-reference",
    "andromeda-live-all", "Парсеры для Андромеды", "бд_андромеда 2",
    "codex/publish-production", "andromeda-public-inspect", "opencode",
    "Артём", "local-only-change-me", "C:\\ProgramData\\opencode",
]
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".dump", ".db", ".sqlite", ".pyc", ".pem", ".key", ".p12", ".pfx"}
TEXT_SUFFIXES = {".md", ".csv", ".json", ".txt", ".sql", ".py", ".ps1", ".mmd", ".log", ""}


def read_csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader), (reader.fieldnames or [])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", default="")
    args = parser.parse_args()
    source_root = Path(args.source_root).resolve() if args.source_root else None
    errors: list[str] = []

    def err(code: str, msg: str) -> None:
        errors.append(f"[{code}] {msg}")

    report = ["# Отчёт о проверке публичных артефактов Stage 01", "",
              "- Система: `andromeda-academic@70d780f` / `d1f4c7a92b60`; исторический снимок `1183cfc` / `a419d3e81b7c`.",
              f"- Источник исходного кода для проверки локаторов: {'`<source-root>`' if source_root else 'не передан (BLOCKED_SOURCE_NOT_INCLUDED)'}.", ""]

    # ---------- 1. completeness ----------
    report.append("## 1. Полнота")
    for rel in REQUIRED:
        p = STAGE / rel
        ok = p.exists() and p.stat().st_size > 0
        report.append(f"- [{'x' if ok else ' '}] `stage-01/{rel}`")
        if not ok:
            err("MISSING_ARTIFACT", f"missing/empty stage-01/{rel}")
    for rel in STATE_FILES:
        p = DBV2 / rel
        ok = p.exists() and p.stat().st_size > 0
        report.append(f"- [{'x' if ok else ' '}] `db-v2/{rel}`")
        if not ok:
            err("MISSING_ARTIFACT", f"missing/empty db-v2/{rel}")
    for i in range(1, 12):
        if not (REPO / f"stage-{i:02d}").is_dir():
            err("MISSING_ARTIFACT", f"research stage-{i:02d} missing")
    root_readme = (REPO / "README.md").read_text(encoding="utf-8") if (REPO / "README.md").exists() else ""
    if "db-v2/" not in root_readme:
        err("BROKEN_LINK", "root README has no link to db-v2/")

    # ---------- 2. CSV schemas / IDs / row counts ----------
    report.append("\n## 2. CSV/JSON: схемы, ID, строки")
    tables: dict[str, list[dict]] = {}
    for name in EXPECTED_ROWS:
        p = STAGE / name
        try:
            rows, fields = read_csv(p)
            tables[name] = rows
            missing = [c for c in CSV_REQUIRED[name] if c not in fields]
            if missing:
                err("CSV_SCHEMA", f"{name}: missing columns {missing}")
            exp = EXPECTED_ROWS[name]
            if len(rows) != exp:
                err("CSV_SCHEMA", f"{name}: expected {exp} rows, got {len(rows)}")
            id_field = ID_FIELD.get(name)
            if id_field:
                if id_field not in fields:
                    err("CSV_SCHEMA", f"{name}: ID column {id_field} missing")
                else:
                    ids = [r.get(id_field, "").strip() for r in rows]
                    if any(not x for x in ids):
                        err("EMPTY_ID", f"{name}: empty {id_field}")
                    dup = [k for k, v in Counter(ids).items() if v > 1]
                    if dup:
                        err("DUPLICATE_ID", f"{name}: duplicate {id_field}: {dup[:5]}")
            report.append(f"- `{name}`: {len(rows)} строк, колонок {len(fields)} — OK" if not (missing or len(rows) != EXPECTED_ROWS[name]) else f"- `{name}`: ПРОБЛЕМА")
        except Exception as exc:
            err("CSV_SCHEMA", f"{name}: {exc}")
    for p in list((STAGE / "current-diagnostics").rglob("*.json")) + list((STAGE / "current-test-results").rglob("*.json")) + list((STAGE / "evidence").rglob("*.json")):
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            err("CSV_SCHEMA", f"invalid JSON {p.relative_to(REPO)}: {exc}")

    # ---------- 3. schema / revision integrity ----------
    report.append("\n## 3. Схема, счётчики и ревизии")
    try:
        counts = json.loads((EVIDENCE / "schema-object-counts.json").read_text(encoding="utf-8"))
    except Exception:
        counts = {}
        err("REVISION_MISMATCH", "schema-object-counts.json unreadable")
    inv = tables.get("schema-inventory.csv", [])
    cols = tables.get("schema-columns.csv", [])
    tbls = tables.get("schema-tables.csv", [])
    migs = tables.get("migrations.csv", [])
    rels = tables.get("relationships.csv", [])
    ents = tables.get("entities.csv", [])
    inv_counts = Counter(r.get("object_type", "") for r in inv)
    mappings = {
        "schema": "schemas", "table": "public_tables", "column": "public_columns",
        "constraint": "constraints_public", "index": "indexes_public", "trigger": "triggers_public",
        "function": "custom_functions_public", "role": "app_roles", "migration": "migrations",
        "view": "academic_read_views", "read_model_table": "directus_read_tables",
    }
    for otype, key in mappings.items():
        actual = inv_counts.get(otype, 0)
        expected = counts.get(key)
        if actual != expected:
            err("REVISION_MISMATCH", f"inventory {otype}={actual} != counts {key}={expected}")
    if counts.get("head_revision") != "d1f4c7a92b60":
        err("REVISION_MISMATCH", f"head_revision is not d1f4c7a92b60: {counts.get('head_revision')}")
    if counts.get("head_commit") != "70d780f3d0c59f3ca2b6b8428136d039af93cfd7":
        err("REVISION_MISMATCH", "head_commit mismatch")
    if len(cols) != counts.get("public_columns") or len(tbls) != counts.get("table_summary_rows") or len(inv) != counts.get("inventory_rows"):
        err("REVISION_MISMATCH", "row counts vs schema-object-counts mismatch")
    # migration chain
    revs = {r.get("revision"): r.get("down_revision", "") for r in migs}
    if len(migs) != 17 or "d1f4c7a92b60" not in revs or revs.get("d1f4c7a92b60") != "a419d3e81b7c":
        err("REVISION_MISMATCH", "migration head/down_revision mismatch (expected d1f4c7a92b60 <- a419d3e81b7c)")
    for r in migs:
        if not str(r.get("file", "")).startswith("backend/packages/db/migrations/versions/") or "/" not in r.get("file", ""):
            err("REVISION_MISMATCH", f"migration file path not current: {r.get('file')}")
    base_tables = {r["table_name"] for r in tbls if r.get("kind") == "base_table"}
    all_tables = {r["table_name"] for r in tbls}
    cols_by_table: dict[str, set[str]] = {}
    for c in cols:
        cols_by_table.setdefault(c.get("table_name", ""), set()).add(c.get("column_name", ""))
        if c.get("table_name") not in base_tables:
            err("UNKNOWN_TABLE", f"schema-columns table not in base tables: {c.get('table_name')}")
    # expected new objects
    if "prof_test_saved_results" not in base_tables or len(cols_by_table.get("prof_test_saved_results", set())) != 6:
        err("UNKNOWN_TABLE", "prof_test_saved_results/6 columns missing from current inventory")
    funcs = {r["object_name"] for r in inv if r.get("object_type") == "function"}
    for fn in ("prof_test_saved_result_create", "prof_test_saved_result_resolve"):
        if fn not in funcs:
            err("SOURCE_SYMBOL_MISSING", f"function {fn} missing from schema-inventory")
    constr_names = {r["object_name"] for r in inv if r.get("object_type") == "constraint"}
    explicit = [r for r in rels if r.get("relation_kind") == "explicit_fk"]
    implicit = [r for r in rels if r.get("relation_kind") != "explicit_fk"]
    if len(rels) != 215 or len(explicit) != 192 or len(implicit) != 23:
        err("CSV_SCHEMA", f"relationships counts: total={len(rels)} explicit={len(explicit)} implicit={len(implicit)}")
    for r in explicit:
        for side in ("source_entity", "target_entity"):
            t = r.get(side, "")
            if t not in base_tables:
                err("UNKNOWN_TABLE", f"{r.get('rel_id')}: {side} unknown table {t}")
        cname = r.get("constraint_name", "")
        if cname and cname not in constr_names:
            err("UNKNOWN_COLUMN", f"{r.get('rel_id')}: unknown constraint {cname}")
        if r.get("physical_constraint") != "да":
            err("CSV_SCHEMA", f"{r.get('rel_id')}: explicit FK without physical constraint")
    report.append(f"- таблиц/колонок/связей: {len(base_tables)}/{len(cols)}/{len(rels)}; ревизия {counts.get('head_revision')}")

    # ---------- 4. problems, research, quantitative claims, SQL results ----------
    report.append("\n## 4. Проблемы, сопоставление, количественные утверждения")
    probs = tables.get("problem-register.csv", [])
    problem_ids = {r.get("problem_id") for r in probs}
    valid_classes = {f"К{i:02d}" for i in range(1, 22)}
    hist_ids = {"P-02", "P-12", "P-23", "P-24"}
    for r in probs:
        pid = r.get("problem_id", "")
        if r.get("severity") not in ALLOWED_SEVERITIES:
            err("CSV_SCHEMA", f"{pid}: invalid severity {r.get('severity')}")
        if r.get("classification") not in ALLOWED_CLASSIFICATIONS:
            err("CSV_SCHEMA", f"{pid}: invalid classification {r.get('classification')}")
        if r.get("class_code") not in valid_classes:
            err("CSV_SCHEMA", f"{pid}: invalid class_code {r.get('class_code')}")
        if not str(r.get("evidence", "")).strip() or not str(r.get("criteria" if False else "criticality_rationale", "")).strip():
            err("CSV_SCHEMA", f"{pid}: empty evidence/criticality_rationale")
        if r.get("severity") == "P0":
            if r.get("classification") not in {"CONFIRMED_DEFECT", "CONFIRMED_DATA_QUALITY_ISSUE", "CONFIRMED_RISK"}:
                err("UNCONFIRMED_P0", f"{pid}: P0 cannot be {r.get('classification')}")
            if not str(r.get("reproducibility", "")).strip() or "подтвержд" not in str(r.get("confidence", "")):
                err("UNCONFIRMED_P0", f"{pid}: P0 lacks reproducibility/confidence evidence")
    if any(r.get("severity") == "P0" for r in probs):
        report.append("- P0-проблемы: есть (требуют отдельного обоснования)")
    else:
        report.append("- P0-проблемы: 0 (обосновано: нет доказанного сценария немедленной потери production)")
    for name in ("research-mapping.csv", "hypotheses-mapping.csv"):
        for r in tables.get(name, []):
            if r.get("class_code") not in valid_classes:
                err("CSV_SCHEMA", f"{name}: invalid class {r.get('class_code')}")
            for pid in [x.strip() for x in re.split(r"[;,]", r.get("related_problem_ids", "")) if x.strip()]:
                if pid not in problem_ids:
                    err("UNKNOWN_PROBLEM", f"{name}: references unknown problem {pid}")
    # hypotheses/research status/counts
    hm = tables.get("hypotheses-mapping.csv", [])
    rm = tables.get("research-mapping.csv", [])
    fs = Counter(r.get("first_series_status") for r in hm)
    fin = Counter(r.get("research_status") for r in hm)
    if len(hm) != 48 or fin.get("Подтверждена на наборе") != 25 or fin.get("Опровергнута на наборе") != 13 or fin.get("Недостаточно данных") != 10:
        err("CSV_SCHEMA", f"hypotheses final statuses mismatch: {dict(fin)}")
    if fs.get("Подтверждена на наборе") != 19 or fs.get("Опровергнута на наборе") != 7 or fs.get("Недостаточно данных") != 22:
        err("CSV_SCHEMA", f"hypotheses first-series statuses mismatch: {dict(fs)}")
    if len(rm) != 87 or len({r.get("scenario_id") for r in rm}) != 87:
        err("CSV_SCHEMA", "research-mapping must contain 87 unique scenarios")
    if any("analytical" not in str(r.get("assessment_type", "")) or "70d780f" not in str(r.get("current_version_assessed", "")) for r in rm):
        err("CSV_SCHEMA", "research-mapping assessment_type/current_version_assessed missing")
    # quantitative claims validation
    qc = tables.get("quantitative-claims.csv", [])
    if len(qc) != 75:
        err("CSV_SCHEMA", f"quantitative-claims expected 75 rows, got {len(qc)}")
    claim_by = {r.get("claim_id"): r for r in qc}
    # expected actual values for key claims (independently derived from artifacts)
    def dq_first(qid):
        rows, _ = read_csv(STAGE / "current-diagnostics" / "results" / f"{qid}.csv")
        return rows[0] if rows else {}
    # recompute key current result checks
    try:
        d22 = read_csv(STAGE / "current-diagnostics" / "results" / "DQ22.csv")[0]
        by22 = {r["entity"]: r for r in d22}
        if by22["admission_statistics"]["null_values"] != "93" or by22["admission_statistics"]["total"] != "318":
            err("SQL_RESULT_MISMATCH", "DQ22 admission_statistics expected NULL 93/318")
        if by22["historical_admission_statistics"]["null_values"] != "136" or by22["historical_admission_statistics"]["total"] != "889":
            err("SQL_RESULT_MISMATCH", "DQ22 historical expected NULL 136/889")
        h22 = read_csv(STAGE / "data-quality" / "results" / "DQ22.csv")[0]
        byh = {r["entity"]: r for r in h22}
        if byh["admission_statistics"]["null_values"] != "86" or byh["admission_statistics"]["total"] != "311":
            err("SQL_RESULT_MISMATCH", "historical DQ22 expected NULL 86/311")
        d50 = dq_first("DQ50")
        if (d50.get("sum_pool_places"), d50.get("sum_over_links"), d50.get("pools_with_multiple_offerings"), d50.get("max_offerings_per_pool"), d50.get("total_links")) != ("7356", "10758", "450", "10", "2571"):
            err("SQL_RESULT_MISMATCH", "DQ50 expected 7356/10758/450/10/2571")
        d14 = read_csv(STAGE / "current-diagnostics" / "results" / "DQ14.csv")[0]
        rows14, _ = read_csv(STAGE / "current-diagnostics" / "results" / "DQ14.csv")
        if sum(int(r["items"]) for r in rows14) != 560:
            err("SQL_RESULT_MISMATCH", "DQ14 open items sum expected 560")
        d13 = {r["entity"]: r for r in read_csv(STAGE / "current-diagnostics" / "results" / "DQ13.csv")[0]}
        if d13["curriculum_items"]["with_evidence"] != "14165" or d13["competition_pools"]["with_evidence"] != "836":
            err("SQL_RESULT_MISMATCH", "DQ13 coverage expected 14165/836")
        d61 = read_csv(STAGE / "current-diagnostics" / "results" / "DQ61.csv")[0]
        if sum(int(r["evidence"]) for r in d61) != 19266 or sum(int(r["no_quote"]) for r in d61) != 19266:
            err("SQL_RESULT_MISMATCH", "DQ61 expected 19266 evidence/no_quote")
        d60 = read_csv(STAGE / "current-diagnostics" / "results" / "DQ60.csv")[0]
        if sum(int(r["artifacts"]) for r in d60) != 551:
            err("SQL_RESULT_MISMATCH", "DQ60 expected 551 artifacts")
    except Exception as exc:
        err("SQL_RESULT_MISMATCH", f"cannot validate diagnostics results: {exc}")
    # key claim assertions
    key_expected = {
        "QC-029": "93/318 (29.25%)",
        "QC-030": "136/889 (15.30%)",
        "QC-031": "86/311 (27.65%); filled 225",
        "QC-032": "96/783 (12.26%)",
        "QC-ERR-01": "86/311 (27.65% NULL); filled 225/311 (72.35%)",
        "QC-ERR-02": "86",
        "QC-ERR-03": "22 024 data JSONL records / 551 source artifacts",
        "QC-ERR-04": "57 of 67 release_id tables",
        "QC-050": "final 25/13/10; first 19/7/22",
    }
    for cid, needle in key_expected.items():
        c = claim_by.get(cid)
        if not c or needle not in c.get("actual_value", ""):
            err("CLAIM_MISMATCH", f"{cid}: actual_value must contain {needle!r}")
    # claims referencing files must have source files present where relative paths exist
    for r in qc:
        cid = r.get("claim_id", "")
        for tok in re.findall(r"(?:evidence|current-diagnostics|current-test-results|data-quality|historical)/[A-Za-z0-9_./-]+", r.get("source_files", "")):
            if "$" in tok or "*" in tok:
                continue
            if not (STAGE / tok).exists() and not tok.endswith("/"):
                err("CLAIM_MISMATCH", f"{cid}: source file not found: {tok}")
    # bundle/snapshot facts
    try:
        bv = json.loads((STAGE / "current-test-results" / "bundle-validate-current.json").read_text(encoding="utf-8"))
        bc = json.loads((STAGE / "current-test-results" / "bundle-counts.json").read_text(encoding="utf-8"))
        sh = json.loads((STAGE / "current-test-results" / "prof-test-snapshot-header.json").read_text(encoding="utf-8"))
        if bv["counts"]["normalized_records"] != 22024 or bv["counts"]["source_artifacts"] != 551 or bv["counts"]["manual_review"] != 560:
            err("SQL_RESULT_MISMATCH", "bundle validate counts mismatch")
        if bc["data_jsonl_sum"] != 22024 or bc["source_artifacts_jsonl_lines"] != 551:
            err("SQL_RESULT_MISMATCH", "bundle-counts mismatch")
        if bc["validation_report_json"]["validation"]["normalized_records"] != 21918 or bc["validation_report_json"]["validation"]["source_artifacts"] != 498:
            err("SQL_RESULT_MISMATCH", "validation_report stale counts expected 21918/498")
        if sh.get("program_count") != 152 or sh.get("selected_plan_count") != 130 or sh.get("unavailable_program_count") != 22 or sh.get("total_curriculum_rows") != 14916:
            err("SQL_RESULT_MISMATCH", "snapshot header counts mismatch")
        rb = json.dumps(sh.get("release", {}), ensure_ascii=False)
        if "8431e244" not in rb:
            err("SQL_RESULT_MISMATCH", "snapshot digest expected 8431e244")
        dry = json.loads((STAGE / "current-test-results" / "bundle-dryrun-current.json").read_text(encoding="utf-8"))
        if "296d966d" not in str(dry.get("release_key", "")):
            err("SQL_RESULT_MISMATCH", "bundle dry-run release_key expected 296d966d")
    except Exception as exc:
        err("SQL_RESULT_MISMATCH", f"bundle/snapshot facts: {exc}")
    # results-index consistency
    for scope, base in [("current", STAGE / "current-diagnostics"), ("historical", STAGE / "data-quality")]:
        try:
            idx = json.loads((base / "results-index.json").read_text(encoding="utf-8"))
            if len(idx) != 39:
                err("SQL_RESULT_MISMATCH", f"{scope} results-index expected 39, got {len(idx)}")
            for item in idx:
                f = base / "results" / item.get("file", "")
                if not f.exists():
                    err("SQL_RESULT_MISMATCH", f"{scope} missing result file {item.get('file')}")
                    continue
                rows, fields = read_csv(f)
                if item.get("file") == "README.md":
                    continue
                if "columns" in item and fields != item["columns"]:
                    err("SQL_RESULT_MISMATCH", f"{scope} {item.get('file')} columns mismatch results-index")
                if "rows" in item and len(rows) != item["rows"]:
                    err("SQL_RESULT_MISMATCH", f"{scope} {item.get('file')} rows mismatch results-index")
        except Exception as exc:
            err("SQL_RESULT_MISMATCH", f"{scope} results-index: {exc}")
    report.append(f"- проблем: {len(probs)}; сценариев: {len(rm)}; гипотез: {len(hm)}; количественных утверждений: {len(qc)}")

    # ---------- 5. relative links ----------
    report.append("\n## 5. Относительные ссылки")
    link_count = 0
    broken = []
    md_files = list(DBV2.rglob("*.md"))
    for p in md_files:
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target = target.split("#", 1)[0].strip("<>")
            if not target:
                continue
            link_count += 1
            if not (p.parent / target).resolve().exists():
                broken.append(f"{p.relative_to(REPO)} -> {target}")
        for m in re.finditer(r"`(db-v2/[^`\s]+)`", text):
            target = m.group(1).rstrip(".,;:)")
            if any(ch in target for ch in "*?") or "stage-NN" in target or target == "db-v2/stage-01-audit":
                continue
            link_count += 1
            if not (REPO / target).exists():
                broken.append(f"{p.relative_to(REPO)} -> `{target}`")
        for m in re.finditer(r"`(stage-01/[^`\s]+)`", text):
            target = m.group(1).rstrip(".,;:)")
            if any(ch in target for ch in "*?"):
                continue
            link_count += 1
            if not (DBV2 / target).exists():
                broken.append(f"{p.relative_to(REPO)} -> `{target}`")
    for b in broken:
        err("BROKEN_LINK", b)
    report.append(f"- проверено ссылок: {link_count}; битых: {len(broken)}")

    # ---------- 6. Mermaid parser ----------
    report.append("\n## 6. Mermaid ER (строгий парсер)")
    def parse_er(text: str) -> list[str]:
        errs: list[str] = []
        lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
        meaningful = [ln for ln in lines if ln.strip() and not ln.strip().startswith("%%")]
        if not meaningful or meaningful[0].strip() != "erDiagram":
            return ["missing erDiagram header"]
        entities: set[str] = set()
        i = 1
        entity_re = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\{\s*$")
        attr_re = re.compile(r'^\s*[A-Za-z][A-Za-z0-9_]*(?:\([^)]*\))?\s+[A-Za-z][A-Za-z0-9_]*(?:\s+(?:PK|FK|UK)(?:\s*,\s*(?:PK|FK|UK))*)?(?:\s+"[^"]*")?\s*$')
        rel_re = re.compile(r'^\s*([A-Za-z][A-Za-z0-9_]*)\s+([|}][o|{])(--|\.\.)([o|][|{])\s+([A-Za-z][A-Za-z0-9_]*)\s*:\s*"[^"]*"\s*$')
        while i < len(meaningful):
            ln = meaningful[i]
            m = entity_re.match(ln)
            if m:
                name = m.group(1)
                if name in entities:
                    errs.append(f"duplicate entity {name}")
                entities.add(name)
                i += 1
                closed = False
                while i < len(meaningful):
                    inner = meaningful[i]
                    if re.match(r"^\s*\}\s*$", inner):
                        closed = True
                        i += 1
                        break
                    if entity_re.match(inner) or rel_re.match(inner):
                        errs.append(f"unclosed entity block {name}")
                        break
                    if not attr_re.match(inner):
                        errs.append(f"invalid attribute in {name}: {inner.strip()[:80]}")
                    i += 1
                if not closed:
                    errs.append(f"unclosed entity block {name}")
                continue
            m = rel_re.match(ln)
            if m:
                if m.group(1) not in entities:
                    errs.append(f"relationship source undefined: {m.group(1)}")
                if m.group(5) not in entities:
                    errs.append(f"relationship target undefined: {m.group(5)}")
                i += 1
                continue
            errs.append(f"unparsed line: {ln.strip()[:100]}")
            i += 1
        if len(entities) < 2:
            errs.append("too few entities")
        return errs
    for mmd in ("as-is-erd.mmd", "implicit-relationships.mmd"):
        perrs = parse_er((STAGE / mmd).read_text(encoding="utf-8"))
        report.append(f"- `{mmd}`: {'OK' if not perrs else 'FAIL'}")
        for e in perrs[:10]:
            err("MERMAID_SYNTAX", f"{mmd}: {e}")

    # ---------- 7. source locators ----------
    report.append("\n## 7. Локаторы исходного кода")
    try:
        locs, _ = read_csv(EVIDENCE / "source-locators.csv")
        if len(locs) < 15:
            err("CSV_SCHEMA", "source-locators.csv: too few locators")
        if source_root is None:
            report.append(f"- BLOCKED_SOURCE_NOT_INCLUDED: {len(locs)} локаторов не проверены без --source-root (не PASS)")
        else:
            checked = 0
            for r in locs:
                rel = r.get("path", "")
                fp = source_root / rel
                if not fp.is_file():
                    err("SOURCE_FILE_MISSING", f"{r.get('locator_id')}: {rel}")
                    continue
                checked += 1
                try:
                    line_no = int(r.get("line", "0"))
                except ValueError:
                    line_no = 0
                lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
                frag = r.get("text_fragment", "")
                if line_no < 1 or line_no > len(lines):
                    err("SOURCE_SYMBOL_MISSING", f"{r.get('locator_id')}: line {line_no} out of range for {rel}")
                elif frag and frag not in lines[line_no - 1]:
                    err("SOURCE_SYMBOL_MISSING", f"{r.get('locator_id')}: fragment not at {rel}:{line_no}")
                sym = r.get("symbol", "").strip()
                if sym:
                    if rel.endswith(".py"):
                        try:
                            tree = ast.parse("\n".join(lines))
                            names = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
                            names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
                            # module-level assignments / constants
                            for n in tree.body:
                                if isinstance(n, ast.Assign):
                                    for t in n.targets:
                                        if isinstance(t, ast.Name): names.add(t.id)
                        except SyntaxError:
                            names = set()
                        if sym not in names:
                            err("SOURCE_SYMBOL_MISSING", f"{r.get('locator_id')}: Python symbol {sym} not found in {rel}")
                    elif rel.endswith((".py", ".md", ".ts", ".tsx", ".js", ".mjs", ".sql", ".json", ".yml")):
                        if sym not in fp.read_text(encoding="utf-8", errors="ignore"):
                            err("SOURCE_SYMBOL_MISSING", f"{r.get('locator_id')}: symbol {sym} not found in {rel}")
            report.append(f"- source-root: проверено локаторов {checked}/{len(locs)}")
    except Exception as exc:
        err("SOURCE_SYMBOL_MISSING", f"source-locators.csv: {exc}")

    # ---------- 8. checksums ----------
    report.append("\n## 8. Контрольные суммы")
    manifest_path = EVIDENCE / "checksums.sha256"
    try:
        manifest_entries: dict[str, str] = {}
        for ln in manifest_path.read_text(encoding="utf-8").splitlines():
            if not ln.strip() or ln.startswith("#"):
                continue
            m = re.match(r"^([0-9a-f]{64})\s+\*?(.+)$", ln.strip())
            if not m:
                err("CHECKSUM_MISMATCH", f"invalid manifest line: {ln[:80]}")
                continue
            manifest_entries[m.group(2).strip()] = m.group(1)
        actual_files = []
        for p in DBV2.rglob("*"):
            if p.is_file() and p.resolve() not in REPORT_EXCLUDE:
                rel = p.relative_to(REPO).as_posix()
                actual_files.append(rel)
                if rel not in manifest_entries:
                    err("CHECKSUM_MISMATCH", f"file not listed in checksums.sha256: {rel}")
                    continue
                digest = hashlib.sha256(p.read_bytes()).hexdigest()
                if digest != manifest_entries[rel]:
                    err("CHECKSUM_MISMATCH", f"checksum mismatch: {rel}")
        for rel in manifest_entries:
            if rel not in actual_files:
                err("CHECKSUM_MISMATCH", f"manifest file missing: {rel}")
        report.append(f"- файлов в манифесте: {len(manifest_entries)}; проверено: {len(actual_files)}")
    except Exception as exc:
        err("CHECKSUM_MISMATCH", f"checksums.sha256 unreadable: {exc}")

    # ---------- 9. hygiene ----------
    report.append("\n## 9. Гигиена публичной поставки")
    files = [p for p in DBV2.rglob("*") if p.is_file() and p.resolve() not in REPORT_EXCLUDE]
    secret_hits, pii_hits, sensitive_hits, binary_files = [], [], [], []
    for p in files:
        if p.suffix.lower() in BINARY_SUFFIXES:
            binary_files.append(f"{p.relative_to(REPO)} ({p.stat().st_size})")
            continue
        if p.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for name, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                frag = m.group(0)
                if name == "password_assignment" and any(x in frag.lower() for x in ("password_hash", "password_min", "password_null", "password_present", "password-verifier", "password_digest", "password_policy", "password_encryption", "password text")):
                    continue
                secret_hits.append(f"{p.relative_to(REPO)} [{name}]: {frag[:60]}")
        for name, pat in PII_PATTERNS:
            for m in pat.finditer(text):
                frag = m.group(0)
                if name == "email":
                    dom = frag.rsplit("@", 1)[-1].lower()
                    if dom in ALLOW_EMAIL_DOMAINS:
                        continue
                pii_hits.append(f"{p.relative_to(REPO)} [{name}]: {frag[:50]}")
        for lit in SENSITIVE_LITERALS:
            if lit and lit in text:
                sensitive_hits.append(f"{p.relative_to(REPO)}: {lit}")
    report.append(f"- файлов проверено: {len(files)}; секретов: {len(secret_hits)}; PII: {len(pii_hits)}; чувствительных литералов: {len(sensitive_hits)}; бинарных/дамповых: {len(binary_files)}")
    for h in secret_hits[:20]:
        err("SECRET", h)
    for h in pii_hits[:20]:
        err("PII", h)
    for h in sensitive_hits[:20]:
        err("SENSITIVE_LITERAL", h)
    for h in binary_files[:20]:
        err("BINARY_FILE", h)

    # ---------- result ----------
    report.append("\n## Итог")
    report.append(f"- Ошибок: {len(errors)}")
    for e in errors:
        report.append(f"- ERROR: {e}")
    OUT.write_text("\n".join(report) + "\n", encoding="utf-8")
    for e in errors[:40]:
        print(f"ERROR {e}")
    print(f"ERRORS={len(errors)}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
