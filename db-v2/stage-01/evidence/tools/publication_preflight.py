"""Public-disclosure preflight for Stage 01 package in db-v2/ research repo.

Portable: run from anywhere with Python 3.11+ (stdlib only).
Checks completeness, relative links, hygiene, and prohibited local/confidential data.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

STAGE = Path(__file__).resolve().parents[2]
DBV2 = Path(__file__).resolve().parents[3]
REPO = Path(__file__).resolve().parents[4]
EVIDENCE = STAGE / "evidence"
OUT = EVIDENCE / "publication-preflight.md"

REQUIRED_STAGE = [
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
    "data-quality/bundle-vs-snapshot.md",
    "data-quality/results/DQ02.csv", "data-quality/results/DQ14.csv", "data-quality/results/DQ50.csv",
    "current-diagnostics/queries.sql", "current-diagnostics/diagnostics-summary.md",
    "current-diagnostics/results-index.json", "current-diagnostics/methodology-review.md",
    "current-diagnostics/sql-control-tests/sql_control_tests.py",
    "current-diagnostics/sql-control-tests/sql-control-test-results.json",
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
    "verifier-negative-tests/README.md", "verifier-negative-tests/results.json",
    "historical/README.md", "historical/snapshot-1183cfc/schema-inventory.csv",
    "historical/snapshot-1183cfc/problem-register.csv",
    "evidence/schema-object-counts.json", "evidence/schema-diff-head-vs-local.csv",
    "evidence/source-locators.csv", "evidence/checksums.sha256",
    "evidence/cluster-runs/README.md", "evidence/research-mapping-summary.json",
    "evidence/pytest-baseline.log", "evidence/vitest-baseline.log", "evidence/web-test-baseline.log",
    "evidence/bundle-validate-current.json", "evidence/bundle-dryrun-current.json",
    "evidence/research-stage07-verify.log",
    "evidence/cluster-runs/failed-attempts.md",
    "evidence/cluster-runs/successful-rerun-20261215-011128.log",
    "evidence/harness-failures/README.md",
    "evidence/verification-report.md",
    "evidence/tools/reproduce_cluster_check.ps1",
    "evidence/tools/verify_artifacts.py",
    "evidence/tools/publication_preflight.py",
]
REQUIRED_DBV2 = ["README.md", "AGENTS.md", "PROJECT_STATE.md", "DECISIONS.md", "OPEN_QUESTIONS.md"]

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
SENSITIVE_LITERALS = [
    "C:\\Users\\", "C:/Users/", "D:\\", "Andromeda_backend_performance",
    "andromeda-prod", "andromeda-bmstu-monorepo", "andromeda-campus", "Andromeda_stud",
    "Andromeda_prod", "STUD-IT-team", "old-version-of-bd", "andromeda-reference",
    "andromeda-live-all", "Парсеры для Андромеды", "бд_андромеда 2",
    "codex/publish-production", "andromeda-public", "andromeda-public-inspect", "opencode", "Артём", "local-only-change-me", "C:\\ProgramData\\opencode",
]
ALLOW_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net", "users.noreply.github.com",
    "github.com", "t.me", "vk.ru", "andromedabmstu.ru", "yandexcloud.net", "localhost",
}


def main() -> int:
    report = ["# Publication preflight (Stage 01, public db-v2)", ""]
    errors: list[str] = []

    report.append("## 1. Полнота")
    for rel in REQUIRED_STAGE:
        p = STAGE / rel
        ok = p.exists() and p.stat().st_size > 0
        report.append(f"- [{'x' if ok else ' '}] `db-v2/stage-01/{rel}`")
        if not ok:
            errors.append(f"missing artifact: db-v2/stage-01/{rel}")
    for rel in REQUIRED_DBV2:
        p = DBV2 / rel
        ok = p.exists() and p.stat().st_size > 0
        report.append(f"- [{'x' if ok else ' '}] `db-v2/{rel}`")
        if not ok:
            errors.append(f"missing db-v2 file: {rel}")
    root_readme = (REPO / "README.md").read_text(encoding="utf-8")
    has_link = "db-v2/README.md" in root_readme or "db-v2/" in root_readme
    report.append(f"- {'[x]' if has_link else '[ ]'} ссылка на `db-v2/` в корневом `README.md`")
    if not has_link:
        errors.append("root README has no link to db-v2/")
    report.append(f"- research stages 01–11 присутствуют: {all((REPO / f'stage-{i:02d}').is_dir() for i in range(1, 12))}")

    report.append("\n## 2. CSV/JSON")
    for name in ["schema-inventory.csv", "schema-columns.csv", "schema-tables.csv", "migrations.csv",
                 "entities.csv", "relationships.csv", "problem-register.csv",
                 "research-mapping.csv", "hypotheses-mapping.csv"]:
        p = STAGE / name
        try:
            with p.open(encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            report.append(f"- `{name}`: {len(rows)} строк — OK")
            if not rows:
                errors.append(f"empty csv {name}")
        except Exception as e:
            errors.append(f"csv parse error {name}: {e}")
    json_count = 0
    for p in DBV2.rglob("*.json"):
        try:
            json.loads(p.read_text(encoding="utf-8"))
            json_count += 1
        except Exception as e:
            errors.append(f"invalid json {p.relative_to(REPO)}: {e}")
    report.append(f"- JSON-файлов валидно: {json_count}")

    report.append("\n## 3. Относительные ссылки")
    md_files = list(DBV2.rglob("*.md"))
    link_count = 0
    broken = []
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
    root_text = (REPO / "README.md").read_text(encoding="utf-8")
    for m in re.finditer(r"\[[^\]]*\]\((db-v2/[^)]+)\)", root_text):
        link_count += 1
        if not (REPO / m.group(1)).exists():
            broken.append(f"README.md -> {m.group(1)}")
    report.append(f"- проверено относительных ссылок: {link_count}; битых: {len(broken)}")
    for b in broken:
        errors.append(f"broken link: {b}")
        report.append(f"  - BROKEN: {b}")

    report.append("\n## 4. Секреты, PII, конфиденциальные литералы, дампы")
    files = [p for p in DBV2.rglob("*") if p.is_file() and p != OUT]
    skip_content = {Path(__file__).resolve(), (EVIDENCE / "tools" / "verify_artifacts.py").resolve(), (EVIDENCE / "tools" / "test_verifier_negative.py").resolve(), (EVIDENCE / "tools" / "generate_checksums.py").resolve(), (EVIDENCE / "verification-report.md").resolve(), (EVIDENCE / "publication-preflight.md").resolve()}
    secret_hits, pii_hits, sensitive_hits, binary_files, forbidden = [], [], [], [], []
    for p in files:
        if p.resolve() in skip_content:
            continue
        size = p.stat().st_size
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".dump", ".db", ".sqlite", ".pyc", ".pem", ".key"}:
            binary_files.append(f"{p.relative_to(REPO)} ({size})")
            continue
        n = p.name.lower()
        if n in {".env", ".env.local", ".env.production"} or n.endswith((".bak", ".p12", ".pfx")):
            forbidden.append(str(p.relative_to(REPO)))
            continue
        if p.suffix.lower() not in {".md", ".csv", ".json", ".txt", ".sql", ".py", ".ps1", ".mmd", ".log", ""}:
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
            if lit in text:
                sensitive_hits.append(f"{p.relative_to(REPO)}: {lit}")
    report.append(f"- файлов проверено: {len(files)}; секретов: {len(secret_hits)}; PII: {len(pii_hits)}; конфиденциальных литералов: {len(sensitive_hits)}")
    report.append(f"- бинарных/дамповых файлов: {len(binary_files)}; запрещённых имён: {len(forbidden)}")
    if secret_hits:
        errors.extend(f"possible secret: {h}" for h in secret_hits[:20])
    if pii_hits:
        errors.extend(f"possible PII: {h}" for h in pii_hits[:20])
    if sensitive_hits:
        errors.extend(f"sensitive literal: {h}" for h in sensitive_hits[:20])
    if binary_files:
        errors.extend(f"binary/dump file included: {h}" for h in binary_files[:20])
    if forbidden:
        errors.extend(f"forbidden file: {h}" for h in forbidden)
    for h in (secret_hits + pii_hits + sensitive_hits + binary_files + forbidden)[:20]:
        report.append(f"  - {h}")

    report.append("\n## Итог")
    report.append(f"- Ошибок: {len(errors)}")
    for e in errors:
        report.append(f"  - ERROR: {e}")
    OUT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report[-14:]))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
