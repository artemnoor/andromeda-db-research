# -*- coding: utf-8 -*-
"""Fixture-to-official-source checks for expanded ITMO and UrFU validation.

These tests run when ANDROMEDA_UNIVERSITY_DOCS points to locally downloaded
official documents (not committed to the repository).  Without that variable
they are skipped, not reported as PASS.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from conftest import load_fixture, issues_for

DOCS = os.environ.get("ANDROMEDA_UNIVERSITY_DOCS", "")
ITMO_XLSX = Path(DOCS) / "itmo_ai360_plan.xlsx" if DOCS else None
URFU_PDF = Path(DOCS) / "urfu_biology_plan_00113713.pdf" if DOCS else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@pytest.mark.skipif(not ITMO_XLSX or not ITMO_XLSX.exists(), reason="official ITMO curriculum xlsx not provided")
def test_itmo_curriculum_fixture_matches_official_spreadsheet():
    assert _sha256(ITMO_XLSX) == "1fd89e716670c319ddbf9473c2236588dbba7d0b03bedf4113b67d9befc52bad"
    import openpyxl
    wb = openpyxl.load_workbook(ITMO_XLSX, data_only=True)
    ws = wb.worksheets[0]
    assert str(ws.cell(1, 1).value).strip() == "1 семестр"
    assert str(ws.cell(1, 8).value).strip() == "8 семестр"
    data = load_fixture("real_itmo_slice.json")
    assert issues_for(data) == []
    disciplines = {e["instance_id"]: e["properties"]["canonical_name"]
                   for e in data["entities"] if e["entity_id"] == "CUR-005"}
    items = [e for e in data["entities"] if e["entity_id"] == "CUR-007"]
    by_sem = {}
    for e in items:
        p = e["properties"]
        name = disciplines[p["discipline_ref"]]
        by_sem[(p["semester"], name)] = e
        assert p["assessment_forms"] == {"status": "unknown"}
        assert "credits" not in p  # absent in official sheet; not invented
    # Verify each fixture item's semester and title against the actual cell in
    # the official spreadsheet (column = semester).
    for (sem, name), _ in by_sem.items():
        col = sem
        assert any(str(ws.cell(r, col).value or "").replace("\n", " ").strip() == name
                   for r in range(1, ws.max_row + 1)), (sem, name)
    assert len(items) == 5
    assert any("Преддипломная практика" == n for n in disciplines.values())


@pytest.mark.skipif(not URFU_PDF or not URFU_PDF.exists(), reason="official UrFU curriculum pdf not provided")
def test_urfu_curriculum_fixture_matches_official_pdf():
    assert _sha256(URFU_PDF) == "e105426f8c9591c6c099937186b904714fc6477d1792cd4e7329bbacb206ffe7"
    import fitz
    import re
    doc = fitz.open(URFU_PDF)
    full = "\n".join(page.get_text() for page in doc)
    norm = re.sub(r"\s+", " ", full)
    assert "Номер учебного плана:  9285" in full
    assert "Номер версии учебного плана:  1" in full
    assert "30\" июля 2026" in full
    assert "Нормативный срок освоения ООП: 5 лет" in full
    assert "Форма обучения: Очная" in full
    assert "06.03.01" in full and "Биология" in full
    assert "Общая трудоемкость основной образовательной программы 11104" in norm
    assert "11104" in full
    data = load_fixture("real_urfu_slice.json")
    assert issues_for(data) == []
    plan = next(e for e in data["entities"] if e["instance_id"] == "plan:urfu:biology-basic:2026")
    assert "9285" in plan["properties"]["title"] and "версия 1" in plan["properties"]["title"]
    disciplines = {e["instance_id"]: e["properties"]["canonical_name"]
                   for e in data["entities"] if e["entity_id"] == "CUR-005"}
    items = [e for e in data["entities"] if e["entity_id"] == "CUR-007" and e["instance_id"].startswith("item:urfu:")]
    assert len(items) >= 3
    for e in items:
        name = disciplines[e["properties"]["discipline_ref"]]
        assert name in full
        assert e["properties"]["assessment_forms"] == {"status": "unknown"}
    # Spot-check official row workload values present in the PDF text.
    assert all(x in full for x in ["144", "64", "80", "216", "128", "88", "108", "48", "60"])
