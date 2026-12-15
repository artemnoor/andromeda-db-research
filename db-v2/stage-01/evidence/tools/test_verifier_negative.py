"""Negative tests for verify_artifacts.py.

Copies the public db-v2 package to a temp workspace, applies one intentional
corruption per scenario, runs verify_artifacts.py and asserts that a specific
error code is reported (exit != 0). Also runs one clean positive control.

Usage:
  python db-v2/stage-01/evidence/tools/test_verifier_negative.py \
      --source-root <andromeda public checkout at 70d780f> \
      --out-dir db-v2/stage-01/verifier-negative-tests
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

STAGE = Path(__file__).resolve().parents[2]
DBV2 = Path(__file__).resolve().parents[3]
REPO = Path(__file__).resolve().parents[4]


def copy_workspace(dst: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(DBV2, dst / "db-v2")
    if (REPO / "README.md").exists():
        shutil.copy2(REPO / "README.md", dst / "README.md")
    for i in range(1, 12):
        (dst / f"stage-{i:02d}").mkdir(exist_ok=True)
    return dst


def run_verifier(workspace: Path, source_root: str) -> tuple[int, str]:
    script = workspace / "db-v2" / "stage-01" / "evidence" / "tools" / "verify_artifacts.py"
    p = subprocess.run([sys.executable, str(script), "--source-root", source_root], capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    rep = workspace / "db-v2" / "stage-01" / "evidence" / "verification-report.md"
    if rep.exists():
        out += "\n" + rep.read_text(encoding="utf-8", errors="replace")
    return p.returncode, out


def mutate_text(path: Path, fn) -> None:
    path.write_text(fn(path.read_text(encoding="utf-8")), encoding="utf-8")


def mutate_csv(path: Path, fn) -> None:
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        fields = list(r.fieldnames or [])
        rows = list(r)
    fields, rows = fn(fields, rows)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in fields})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-root", default=os.environ.get("ANDROMEDA_SOURCE_ROOT", ""))
    ap.add_argument("--out-dir", default=str(STAGE / "verifier-negative-tests"))
    args = ap.parse_args()
    if not args.source_root or not Path(args.source_root).is_dir():
        print("--source-root (or ANDROMEDA_SOURCE_ROOT) must point to public andromeda checkout", file=sys.stderr)
        return 2
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="verifier-neg-"))

    def base() -> Path:
        ws = Path(tempfile.mkdtemp(prefix="case-", dir=tmp))
        return copy_workspace(ws)

    results = []
    def run_case(test_id, description, expected_code, mutate, source_root=None, expect_exit_nonzero=True):
        ws = base()
        try:
            mutate(ws)
            rc, out = run_verifier(ws, source_root or args.source_root)
            codes = sorted(set(re.findall(r"\[([A-Z0-9_]+)\]", out)))
            detected = expected_code in codes
            passed = (detected and (rc != 0 if expect_exit_nonzero else rc == 0))
            results.append({"test_id": test_id, "description": description, "expected_code": expected_code,
                            "exit_code": rc, "detected_codes": codes, "passed": passed})
        finally:
            shutil.rmtree(ws, ignore_errors=True)

    # positive control
    ws = base()
    rc, out = run_verifier(ws, args.source_root)
    results.append({"test_id": "CTRL-POS", "description": "clean copy passes verifier", "expected_code": "NO_ERRORS",
                    "exit_code": rc, "detected_codes": sorted(set(re.findall(r"\[([A-Z0-9_]+)\]", out))),
                    "passed": rc == 0})
    shutil.rmtree(ws, ignore_errors=True)

    def m_deleted(ws):
        (ws / "db-v2/stage-01/entities.csv").unlink()
    run_case("N01", "deleted required file", "MISSING_ARTIFACT", m_deleted)

    def m_format(ws):
        (ws / "db-v2/stage-01/evidence/schema-object-counts.json").write_text("{broken json", encoding="utf-8")
    run_case("N02", "invalid JSON format", "CSV_SCHEMA", m_format)

    def m_field(ws):
        def fn(fields, rows):
            fields = [f for f in fields if f != "severity"]
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/problem-register.csv", fn)
    run_case("N03", "missing required field/column", "CSV_SCHEMA", m_field)

    def m_empty_id(ws):
        def fn(fields, rows):
            rows[0]["entity_id"] = ""
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/entities.csv", fn)
    run_case("N04", "empty ID", "EMPTY_ID", m_empty_id)

    def m_dup_id(ws):
        def fn(fields, rows):
            rows.append(dict(rows[0]))
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/entities.csv", fn)
    run_case("N05", "duplicate ID", "DUPLICATE_ID", m_dup_id)

    def m_broken_link(ws):
        mutate_text(ws / "db-v2/stage-01/README.md", lambda s: s + "\n[broken](missing-target-xyz.md)\n")
    run_case("N06", "broken relative link", "BROKEN_LINK", m_broken_link)

    def m_table(ws):
        def fn(fields, rows):
            for r in rows:
                if r.get("relation_kind") == "explicit_fk":
                    r["target_entity"] = "table_that_does_not_exist_xyz"
                    break
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/relationships.csv", fn)
    run_case("N07", "wrong table name / unknown FK target", "UNKNOWN_TABLE", m_table)

    def m_symbol(ws):
        def fn(fields, rows):
            for r in rows:
                if r.get("symbol") == "create_app":
                    r["symbol"] = "function_that_does_not_exist_xyz"
                    break
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/evidence/source-locators.csv", fn)
    run_case("N08", "nonexistent function/symbol in source locator", "SOURCE_SYMBOL_MISSING", m_symbol)

    def m_pct(ws):
        def fn(fields, rows):
            for r in rows:
                if r.get("claim_id") == "QC-031":
                    r["actual_value"] = "225/311 (72.35%); filled 86"
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/quantitative-claims.csv", fn)
    run_case("N09", "wrong percentage in quantitative claim", "CLAIM_MISMATCH", m_pct)

    def m_sql(ws):
        def fn(fields, rows):
            rows[0]["sum_over_links"] = "9999"
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/current-diagnostics/results/DQ50.csv", fn)
    run_case("N10", "substituted SQL result row", "SQL_RESULT_MISMATCH", m_sql)

    def m_rev(ws):
        def fn(d):
            d["head_revision"] = "a419d3e81b7c"
            return d
        p = ws / "db-v2/stage-01/evidence/schema-object-counts.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        p.write_text(json.dumps(fn(d), ensure_ascii=False, indent=2), encoding="utf-8")
    run_case("N11", "wrong schema revision", "REVISION_MISMATCH", m_rev)

    def m_mermaid(ws):
        mutate_text(ws / "db-v2/stage-01/as-is-erd.mmd", lambda s: s.replace("}\n", "", 1).replace("erDiagram\n", "erDiagram\nBROKEN LINE WITHOUT GRAMMAR\n", 1))
    run_case("N12", "corrupted Mermaid ER diagram", "MERMAID_SYNTAX", m_mermaid)

    def m_checksum(ws):
        p = ws / "db-v2/stage-01/evidence/checksums.sha256"
        lines = p.read_text(encoding="utf-8").splitlines()
        # flip first hash character of an artifact not under mutation elsewhere
        h, target = lines[0].split("  ", 1)
        new = ("0" if h[0] != "0" else "1") + h[1:]
        lines[0] = new + "  " + target
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    run_case("N13", "wrong checksum in manifest", "CHECKSUM_MISMATCH", m_checksum)

    def m_sensitive(ws):
        mutate_text(ws / "db-v2/stage-01/README.md", lambda s: s + "\nC:\\Users\\TestUser\\private\\path\n")
    run_case("N14", "local path / sensitive literal", "SENSITIVE_LITERAL", m_sensitive)

    def m_secret(ws):
        mutate_text(ws / "db-v2/stage-01/README.md", lambda s: s + "\nghp_" + "A" * 36 + "\n")
    run_case("N15", "GitHub token pattern", "SECRET", m_secret)

    def m_binary(ws):
        (ws / "db-v2/stage-01/dump.sqlite").write_bytes(b"SQLite format 3\x00" + b"0" * 100)
    run_case("N16", "binary/dump file included", "BINARY_FILE", m_binary)

    def m_p0(ws):
        def fn(fields, rows):
            for r in rows:
                if r.get("problem_id") == "P-06":
                    r["severity"] = "P0"
                    r["classification"] = "UNVERIFIED_HYPOTHESIS"
                    r["reproducibility"] = ""
                    r["confidence"] = "гипотеза"
                    break
            return fields, rows
        mutate_csv(ws / "db-v2/stage-01/problem-register.csv", fn)
    run_case("N17", "unconfirmed critical P0 claim", "UNCONFIRMED_P0", m_p0)

    # baseline result
    rc0, out0 = (None, "")
    summary = {
        "script": "evidence/tools/test_verifier_negative.py",
        "source_root_provided": True,
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "results": results,
    }
    (out_dir / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md = ["# Негативные тесты verify_artifacts.py", "",
          f"Сценариев: {summary['total']}; пройдено: {summary['passed']}/{summary['total']}. Каждый сценарий намеренно повреждает отдельную копию `db-v2/` и проверяет, что верификатор возвращает ненулевой код и ожидаемый код ошибки.",
          "", "| Тест | Повреждение | Ожидаемый код | Exit | Коды в отчёте | Результат |", "| --- | --- | --- | --- | --- | --- |"]
    for r in results:
        md.append(f"| {r['test_id']} | {r['description']} | `{r['expected_code']}` | {r['exit_code']} | {', '.join(r['detected_codes'])} | **{'PASS' if r['passed'] else 'FAIL'}** |")
    md += ["", "Примечание: после первого изменения любой файл также может вызывать CHECKSUM_MISMATCH — это ожидаемо; тест требует наличия специфического кода для своего типа повреждения. Позитивный контроль CTRL-POS проверяет чистую копию (exit 0)."]
    (out_dir / "README.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"negative tests: {summary['passed']}/{summary['total']}")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
