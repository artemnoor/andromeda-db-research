"""Verify Stage 01 public artifacts: completeness, counts, links, hygiene.

Portable: run from anywhere with Python 3.11+ (stdlib only).
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

STAGE = Path(__file__).resolve().parents[2]          # .../db-v2/stage-01
DBV2 = Path(__file__).resolve().parents[3]           # .../db-v2
REPO = Path(__file__).resolve().parents[4]           # repository root
EVIDENCE = STAGE / "evidence"
OUT = EVIDENCE / "verification-report.md"

REQUIRED = [
    "README.md", "PROVENANCE.md", "EXCLUDED_MATERIALS.md", "REPRODUCE.md",
    "acceptance.md", "coverage.md", "PROGRESS.md",
    "schema-inventory.csv", "schema-columns.csv", "schema-tables.csv", "migrations.csv",
    "entities.csv", "relationships.csv", "problem-register.csv",
    "research-mapping.csv", "hypotheses-mapping.csv",
    "data-flows.md", "business-rules.md", "dependency-map.md",
    "as-is-erd.mmd", "implicit-relationships.mmd",
    "data-quality/queries.sql", "data-quality/diagnostics-summary.md",
    "data-quality/bundle-vs-snapshot.md",
    "evidence/schema-object-counts.json", "evidence/schema-diff-head-vs-local.csv",
    "evidence/cluster-runs/README.md",
    "evidence/cluster-runs/successful-rerun-20261215-011128.log",
    "evidence/harness-failures/README.md",
    "evidence/verification-report.md", "evidence/publication-preflight.md",
    "evidence/tools/verify_artifacts.py", "evidence/tools/publication_preflight.py",
]
STATE_FILES = ["README.md", "AGENTS.md", "PROJECT_STATE.md", "DECISIONS.md", "OPEN_QUESTIONS.md"]

EXPECTED_ROWS = {
    "schema-inventory.csv": 1887,
    "schema-columns.csv": 727,
    "schema-tables.csv": 196,
    "entities.csv": 32,
    "relationships.csv": 211,
    "problem-register.csv": 21,
    "research-mapping.csv": 87,
    "hypotheses-mapping.csv": 48,
    "migrations.csv": 16,
}

SECRET_PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b")),
    ("api_key_sk", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b")),
    ("dsn_with_password", re.compile(r"(?i)postgresql(?:\+\w+)?://[^/\s:@]+:[^@\s]+@")),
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
    "codex/publish-production", "andromeda-public", "Артём",
]
ALLOW_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net", "users.noreply.github.com",
    "github.com", "t.me", "vk.ru", "andromedabmstu.ru", "yandexcloud.net", "localhost",
}


def main() -> int:
    report = ["# Отчёт о проверке публичных артефактов Stage 01", ""]
    errors: list[str] = []

    report.append("## 1. Полнота")
    for rel in REQUIRED:
        p = STAGE / rel
        ok = p.exists() and p.stat().st_size > 0
        report.append(f"- [{'x' if ok else ' '}] `stage-01/{rel}`")
        if not ok:
            errors.append(f"missing artifact: stage-01/{rel}")
    for rel in STATE_FILES:
        p = DBV2 / rel
        ok = p.exists() and p.stat().st_size > 0
        report.append(f"- [{'x' if ok else ' '}] `db-v2/{rel}`")
        if not ok:
            errors.append(f"missing db-v2 file: {rel}")

    # 2 CSV parse + row counts + IDs
    report.append("\n## 2. CSV и JSON")
    tables: dict[str, list[dict]] = {}
    for name, expected in EXPECTED_ROWS.items():
        p = STAGE / name
        try:
            with p.open(encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            tables[name] = rows
            ok = len(rows) == expected
            report.append(f"- `{name}`: {len(rows)} строк (ожидается {expected}) {'OK' if ok else 'MISMATCH'}")
            if not ok:
                errors.append(f"row count mismatch {name}: {len(rows)} != {expected}")
        except Exception as e:
            errors.append(f"csv parse error {name}: {e}")
    for name, field in [("schema-inventory.csv", "object_id"), ("entities.csv", "entity_id"),
                        ("relationships.csv", "rel_id"), ("problem-register.csv", "problem_id"),
                        ("research-mapping.csv", "scenario_id"), ("hypotheses-mapping.csv", "hypothesis_id")]:
        ids = [r.get(field) for r in tables.get(name, [])]
        dup = len(ids) - len(set(ids))
        if dup:
            errors.append(f"duplicate ids in {name}: {dup}")
    json_count = 0
    for p in (STAGE / "data-quality").rglob("*.json"):
        try:
            json.loads(p.read_text(encoding="utf-8"))
            json_count += 1
        except Exception as e:
            errors.append(f"invalid json {p.name}: {e}")
    for p in EVIDENCE.rglob("*.json"):
        try:
            json.loads(p.read_text(encoding="utf-8"))
            json_count += 1
        except Exception as e:
            errors.append(f"invalid json {p.name}: {e}")
    report.append(f"- JSON-файлов валидно: {json_count}")

    # 3 schema counts
    report.append("\n## 3. Сверка счётчиков схемы")
    counts = json.loads((EVIDENCE / "schema-object-counts.json").read_text(encoding="utf-8"))
    mapping = {
        "schema-inventory.csv:table": counts.get("public_tables"),
        "schema-inventory.csv:column": counts.get("public_columns"),
        "schema-inventory.csv:constraint": counts.get("constraints_public"),
        "schema-inventory.csv:index": counts.get("indexes_public"),
        "schema-inventory.csv:trigger": counts.get("triggers_public"),
        "schema-inventory.csv:function": counts.get("custom_functions_public"),
        "schema-inventory.csv:role": counts.get("app_roles"),
        "schema-inventory.csv:migration": counts.get("migrations"),
        "schema-inventory.csv:view": counts.get("academic_read_views"),
        "schema-inventory.csv:read_model_table": counts.get("directus_read_tables"),
        "schema-inventory.csv:schema": counts.get("schemas"),
    }
    inv_counts = Counter(r["object_type"] for r in tables.get("schema-inventory.csv", []))
    for key, expected in mapping.items():
        obj_type = key.split(":", 1)[1]
        actual = inv_counts.get(obj_type, 0)
        ok = actual == expected
        report.append(f"- `{obj_type}`: inventory={actual}, counts={expected} {'OK' if ok else 'MISMATCH'}")
        if not ok:
            errors.append(f"schema count mismatch {obj_type}: {actual} vs {expected}")

    # 4 research mapping + problem references
    report.append("\n## 4. Сопоставление и ссылки на проблемы")
    rm = tables.get("research-mapping.csv", [])
    hm = tables.get("hypotheses-mapping.csv", [])
    pr = tables.get("problem-register.csv", [])
    problem_ids = {r["problem_id"] for r in pr}
    known_classes = {f"К{i:02d}" for i in range(1, 22)}
    for r in pr:
        if r["class_code"] not in known_classes:
            errors.append(f"unknown class {r['class_code']} in {r['problem_id']}")
    for r in pr:
        for hid in [x.strip() for x in r.get("related_hypotheses", "").split(";") if x.strip()]:
            if hid not in {h["hypothesis_id"] for h in hm}:
                errors.append(f"unknown hypothesis {hid} in {r['problem_id']}")
    for fname, rows in [("problem-register.csv", pr), ("research-mapping.csv", rm), ("hypotheses-mapping.csv", hm)]:
        for r in rows:
            for pid in [x.strip() for x in re.split(r"[;,]", r.get("related_problem_ids", "")) if x.strip()]:
                if pid not in problem_ids:
                    errors.append(f"{fname} references unknown {pid}")
    report.append(f"- проблем: {len(pr)}; сценариев: {len(rm)}; гипотез: {len(hm)}")
    if len(rm) != 87 or len(hm) != 48:
        errors.append("research mapping counts mismatch")

    # 5 internal relative links
    report.append("\n## 5. Относительные ссылки")
    md_files = [p for p in DBV2.rglob("*.md")]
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
    report.append(f"- проверено ссылок: {link_count}; битых: {len(broken)}")
    for b in broken:
        errors.append(f"broken link: {b}")
        report.append(f"  - BROKEN: {b}")

    # 6 Mermaid
    report.append("\n## 6. Mermaid")
    for mmd in ["as-is-erd.mmd", "implicit-relationships.mmd"]:
        text = (STAGE / mmd).read_text(encoding="utf-8")
        ok = text.strip().startswith("%%") and "erDiagram" in text and ("--" in text or ".." in text)
        report.append(f"- `{mmd}`: базовая проверка {'OK' if ok else 'FAIL'}")
        if not ok:
            errors.append(f"mermaid basic check failed: {mmd}")

    # 7 hygiene
    report.append("\n## 7. Гигиена публичной поставки")
    files = [p for p in DBV2.rglob("*") if p.is_file() and p != OUT]
    files.append(REPO / "AGENTS.md") if (REPO / "AGENTS.md").exists() else None
    skip_content_scan = {Path(__file__).resolve(), (EVIDENCE / "tools" / "publication_preflight.py").resolve()}
    secret_hits, pii_hits, sensitive_hits = [], [], []
    binary_files = []
    for p in files:
        if p.resolve() in skip_content_scan:
            continue
        size = p.stat().st_size
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".dump", ".db", ".sqlite", ".pyc"}:
            binary_files.append(f"{p.relative_to(REPO)} ({size})")
            continue
        if p.suffix.lower() not in {".md", ".csv", ".json", ".txt", ".sql", ".py", ".ps1", ".mmd", ".log", ""}:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for name, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                secret_hits.append(f"{p.relative_to(REPO)} [{name}]: {m.group(0)[:60]}")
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
    if secret_hits:
        errors.extend(f"possible secret: {h}" for h in secret_hits[:20])
    if pii_hits:
        errors.extend(f"possible PII: {h}" for h in pii_hits[:20])
    if sensitive_hits:
        errors.extend(f"sensitive literal: {h}" for h in sensitive_hits[:20])
    if binary_files:
        errors.extend(f"binary/dump file included: {b}" for b in binary_files)
        report.append(f"- бинарных/дамповых файлов: {len(binary_files)}")
    for h in secret_hits[:10] + pii_hits[:10] + sensitive_hits[:10]:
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
