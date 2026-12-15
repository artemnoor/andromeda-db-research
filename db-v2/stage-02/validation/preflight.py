# -*- coding: utf-8 -*-
"""Publication preflight: validity, links, hygiene, checksums.

Does not contact production or external services.  Writes a machine-readable
report to raw-results/preflight.json.
"""
from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".pytest_cache", "__pycache__", ".venv", "node_modules"}
SECRET_PATTERNS = [
    ("password_assignment", re.compile(r"(?i)\b(password|passwd|pwd)\s*[:=]\s*['\"][^'\"]+")),
    ("bearer", re.compile(r"(?i)bearer\s+[A-Za-z0-9_\-\.]{20,}")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("api_key_assignment", re.compile(r"(?i)\b(api[_-]?key|secret|token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}")),
]
LOCAL_PATH = re.compile(r"(?i)([A-Z]:\\Users\\|/home/[^/\s]+/|/Users/[^/\s]+/)")
REQUIRED = ["README.md", "PROGRESS.md", "domain-model.json", "domain-model.schema.json", "entities.csv", "attributes.csv", "relationships.csv", "business-invariants.csv", "conceptual-erd.mmd", "as-is-to-to-be.csv", "problem-traceability.csv", "requirements-traceability.csv", "research-scenario-mapping.csv", "evidence-register.csv", "semantic-contract.md", "entity-justification.csv", "invariant-coverage.csv", "test-coverage.csv", "counterexamples.csv", "defects-and-fixes.csv", "independent-review-response.md", "model-complexity-review.md", "t45-limited-validation.md", "FINAL_REVIEW.md", "acceptance.md", "GO-NO-GO.md", "REPRODUCE.md", "raw-results/mutation-testing/summary.json"]


def issue(code, path, detail=""):
    return {"code": code, "path": path, "detail": detail}


def main():
    issues = []
    for name in REQUIRED:
        if not (STAGE / name).exists():
            issues.append(issue("MISSING_ARTIFACT", name))
    # parse JSON/CSV
    for p in STAGE.rglob("*.json"):
        if any(x in p.parts for x in SKIP_DIRS):
            continue
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            issues.append(issue("INVALID_JSON", p.relative_to(STAGE).as_posix(), str(e)))
    for p in STAGE.rglob("*.csv"):
        if any(x in p.parts for x in SKIP_DIRS):
            continue
        try:
            with open(p, encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
            if not rows:
                issues.append(issue("EMPTY_CSV", p.relative_to(STAGE).as_posix()))
        except Exception as e:
            issues.append(issue("INVALID_CSV", p.relative_to(STAGE).as_posix(), str(e)))
    # schema + model validator
    from jsonschema import Draft202012Validator
    from validate_model import validate_model, load
    model = load()
    schema = json.loads((STAGE / "domain-model.schema.json").read_text(encoding="utf-8"))
    for err in Draft202012Validator(schema).iter_errors(model):
        issues.append(issue("SCHEMA", "/".join(map(str, err.absolute_path)), err.message))
    for e in validate_model(model):
        issues.append(issue(e["code"], e["path"], e["message"]))
    # Mermaid: simple grammar
    mmd = (STAGE / "conceptual-erd.mmd").read_text(encoding="utf-8")
    if not mmd.startswith("erDiagram"):
        issues.append(issue("MERMAID", "conceptual-erd.mmd", "must start with erDiagram"))
    for line in mmd.splitlines()[1:]:
        if line.strip() and not line.startswith("  "):
            issues.append(issue("MERMAID", "conceptual-erd.mmd", f"bad indentation: {line[:60]}"))
    # markdown relative links
    link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
    for p in STAGE.rglob("*.md"):
        if any(x in p.parts for x in SKIP_DIRS):
            continue
        text = p.read_text(encoding="utf-8")
        for target in link_re.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target = target.split("#", 1)[0]
            if not target:
                continue
            if not (p.parent / target).exists():
                issues.append(issue("BROKEN_LINK", p.relative_to(STAGE).as_posix(), target))
    # hygiene
    for p in STAGE.rglob("*"):
        if not p.is_file() or any(x in p.parts for x in SKIP_DIRS):
            continue
        if p.name == "preflight.py" or (p.parent.name == "raw-results" and p.name == "preflight.json"):
            continue  # detector regexes / prior detector output, not a real local path
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".pdf", ".zip", ".db", ".sqlite", ".xlsx", ".docx"}:
            issues.append(issue("BINARY_ARTIFACT", p.relative_to(STAGE).as_posix()))
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for code, rx in SECRET_PATTERNS:
            if rx.search(text):
                issues.append(issue("SECRET_PATTERN", p.relative_to(STAGE).as_posix(), code))
        for m in LOCAL_PATH.finditer(text):
            issues.append(issue("LOCAL_PATH", p.relative_to(STAGE).as_posix(), m.group(0)))
    # checksums
    from checksums import verify_manifest
    for e in verify_manifest():
        issues.append(issue(e["code"], e["path"]))
    report = {"ok": not issues, "issues": issues, "required_artifacts": len(REQUIRED)}
    out = STAGE / "raw-results" / "preflight.json"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({"ok": report["ok"], "issues": len(issues)}, ensure_ascii=False))
    for i in issues[:40]:
        print(f"  {i['code']} {i['path']}: {i['detail'][:120]}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
