# -*- coding: utf-8 -*-
"""Write Stage 03 formal contract JSON files and contracts/README.md index."""
from __future__ import annotations
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
STAGE03 = HERE.parent
sys.path.insert(0, str(HERE))
from contracts_defs import CONTRACTS  # noqa: E402

OUT = STAGE03 / "contracts"
OUT.mkdir(exist_ok=True)
REQUIRED = ["contract_id", "version", "status", "mechanism", "inputs", "outputs", "preconditions",
            "postconditions", "invariants", "allowed_errors", "idempotency", "concurrency",
            "provenance_evidence", "required_tests", "references", "notes"]
for cid, c in CONTRACTS.items():
    missing = [k for k in REQUIRED if k not in c]
    if missing:
        raise SystemExit(f"contract {cid} missing {missing}")
    if c["contract_id"] != cid:
        raise SystemExit(f"contract id mismatch {cid}")
    (OUT / f"{cid}.json").write_text(json.dumps(c, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

lines = ["# Stage 03 — формальные логические контракты", "",
         "> 13 контрактов критических механизмов. Формат — JSON (`contracts/<id>.json`); семантика не зависит от конкретной библиотеки/фреймворка. Это логические контракты Stage 03, не готовность production; для каждого предусмотрены Stage 04 тесты и негативные сценарии.", "",
         "| Контракт | Версия | Статус | Инварианты | Обязательные тесты (кратко) |", "|---|---|---|---|---|"]
for cid, c in CONTRACTS.items():
    lines.append(f"| [{cid}]({cid}.json) | {c['version']} | {c['status']} | {', '.join(c['invariants'])} | {c['required_tests'][0]} |")
lines += ["", "## Общие правила", "",
          "- Любая команда изменения имеет идемпотентность: `idempotency_key + canonical payload digest`; тот же ключ с иным payload — конфликт, не повтор. Локальные команды используют атомарную модель effect+result+idempotency row; длительные/внешние — state machine; outbox effect и processed_event фиксируются в одной транзакции.",
          "- Канонические данные меняются только через решение/принятие; опубликованное состояние — только через выпуск/валидацию/активацию. `prv.accepted_fact` — квитанция canonical refs+digest, без независимого `accepted_value`.",
          "- Устаревшие/неполные/неизвестные данные не подменяются значениями по умолчанию; unknown ≠ infinity/0/false; исходная история и свидетельства сохраняются.",
          "- Права проверяются fail-closed до выдачи данных, включая производные представления, поиск, кеш/чанки/экспорт: explicit/unrestricted/not_applicable/unknown/omitted scope, valid_period, server identity; отзыв координируется epoch shared/exclusive emit-gate; остаточное сетевое окно документировано.",
          "- Ни один контракт не обещает распределённую exactly-once или атомарность между независимыми системами без протокола; наблюдаемое поведение при повторе задаётся явно.",
          "- Ссылки на нормативную семантику Stage 02: `seat-aggregation` → `validation/place_aggregation.py` (`seat-aggregation-v2`, сохранён как legacy; `seat-aggregation-v3` — нормативная надстройка formal completeness proof в `completeness-contract.md`); `requirement-evaluation` → `validation/requirement_engine.py`; `temporal-query` → `validation/temporal_identity.py`.", ""]
(OUT / "README.md").write_text("\n".join(lines), encoding="utf-8")
print(f"wrote {len(CONTRACTS)} contracts")
