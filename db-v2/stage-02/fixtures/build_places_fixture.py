# -*- coding: utf-8 -*-
"""Build deterministic admission-places semantic fixture (Stage 02.1)."""
from __future__ import annotations

import copy
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
P = {"valid_from": "2026-01-01", "valid_to": "2027-01-01"}
DEFAULT_Q = {"campaign_ref": "C1", "as_of": "2026-06-01"}


def a(id, qty, *, sem="dedicated_allocation", kind=None, targets=("O1",), scope="offering",
      beneficiaries=None, campaign="C1", status="accepted", period=None, **kw):
    rec = {
        "id": id,
        "seat_semantics": sem,
        "quantity": qty,
        "quantity_semantics": "official_asserted",
        "distribution_kind": kind or ("shared_pool" if sem == "pool_capacity" else "independent"),
        "target_scope_type": scope,
        "target_refs": list(targets),
        "campaign_ref": campaign,
        "status": status,
        "valid_from": (period or P)["valid_from"],
        "valid_to": (period or P)["valid_to"],
    }
    if beneficiaries is not None:
        rec["beneficiary_refs"] = list(beneficiaries)
    rec.update(kw)
    return rec


def q(targets, qkind="aggregate_capacity", ctx=None, **expect):
    out = {"query_kind": qkind, "target_ids": list(targets), "context": dict(ctx if ctx is not None else DEFAULT_Q)}
    out.update(expect)
    return out


def rel(aid, bid, kind, **kw):
    r = {
        "id": f"REL:{aid}:{bid}:{kind}",
        "allocation_a_ref": aid,
        "allocation_b_ref": bid,
        "overlap_kind": kind,
        "valid_from": "2026-01-01",
        "valid_to": "2027-01-01",
        "status": "accepted",
    }
    r.update(kw)
    return r


def case(cid, title, allocations, overlaps, queries, note=""):
    out = {"id": cid, "title": title, "allocations": allocations, "overlaps": overlaps, "queries": queries}
    if note:
        out["note"] = note
    return out


cases = []

# AP-01: exact external-audit regression: a shared pool of 100 serving A and B.
a_pool = a("A1", 100, sem="pool_capacity", kind="shared_pool", targets=["P1"], scope="pool",
           beneficiaries=["O1", "O2"])
cases.append(case(
    "AP-01", "Общий пул 100 на два предложения: capacity vs accessible vs dedicated",
    [a_pool], [],
    [
        q(["P1"], "pool_capacity", expected_status="exact", expected_value=100),
        q(["O1"], "accessible_competition_capacity", expected_status="exact", expected_value=100),
        q(["O2"], "accessible_competition_capacity", expected_status="exact", expected_value=100),
        q(["O1"], "dedicated_allocation", expected_status="unknown", expected_value=None,
          expected_reason="dedicated_distribution_not_stated"),
        q(["O2"], "dedicated_allocation", expected_status="unknown", expected_value=None),
        q(["O1", "O2"], "aggregate_capacity", expected_status="exact", expected_value=100),
        q(["O1", "O2"], "sum_dedicated_allocations", expected_status="unknown", expected_value=None),
        q(["O1"], "aggregate_capacity", expected_status="exact", expected_value=100,
          forbidden_value=200),
    ],
    note="100 is pool capacity and accessible capacity, not 100 dedicated to A alone; old AP-01 aggregate=100 is retained only as aggregate_capacity with explicit semantics.",
))

# AP-01b: explicit official distribution 60/40 separate from total capacity.
cases.append(case(
    "AP-01b", "Официальное распределение 60/40 отдельно от общей вместимости 100",
    [
        a("P", 100, sem="pool_capacity", kind="shared_pool", targets=["P1"], scope="pool", beneficiaries=["O1", "O2"]),
        a("D1", 60, sem="dedicated_allocation", targets=["O1"], beneficiaries=["O1"]),
        a("D2", 40, sem="dedicated_allocation", targets=["O2"], beneficiaries=["O2"]),
    ],
    [
        rel("D1", "P", "subset", subset_direction="a_subset_b"),
        rel("D2", "P", "subset", subset_direction="a_subset_b"),
        rel("D1", "D2", "disjoint"),
    ],
    [
        q(["P1"], "pool_capacity", expected_status="exact", expected_value=100),
        q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=60),
        q(["O2"], "dedicated_allocation", expected_status="exact", expected_value=40),
        q(["O1", "O2"], "sum_dedicated_allocations", expected_status="exact", expected_value=100),
        q(["O1"], "aggregate_capacity", expected_status="exact", expected_value=100),
        q(["O1", "O2"], "aggregate_capacity", expected_status="exact", expected_value=100),
    ],
))

# AP-02: independent dedicated allocations with explicit disjoint proof.
cases.append(case(
    "AP-02", "Независимые выделенные распределения 60/60 с доказанной непересекаемостью",
    [a("D1", 60, targets=["O1"]), a("D2", 60, targets=["O2"])],
    [rel("D1", "D2", "disjoint")],
    [
        q(["O1", "O2"], "aggregate_capacity", expected_status="exact", expected_value=120),
        q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=60),
        q(["O1", "O2"], "sum_dedicated_allocations", expected_status="exact", expected_value=120),
    ],
))

# AP-02b: same shape without disjoint proof -> must not become exact 120.
cases.append(case(
    "AP-02b", "Разные target_refs без доказательства непересечения не суммируются точно",
    [a("D1", 60, targets=["O1"]), a("D2", 60, targets=["O2"])],
    [],
    [q(["O1", "O2"], "aggregate_capacity", expected_status="indeterminate", expected_value=None,
       expected_lower_bound=60, expected_upper_bound=120)],
    note="Different target_refs alone do not prove disjointness (C3/C10).",
))

# AP-03: joint competition across two directions.
cases.append(case(
    "AP-03", "Общий конкурс на два направления",
    [a("A1", 100, sem="pool_capacity", kind="shared_pool", targets=["P1"], scope="pool", beneficiaries=["D1", "D2"])],
    [],
    [
        q(["D1", "D2"], "aggregate_capacity", expected_status="exact", expected_value=100),
        q(["D1"], "accessible_competition_capacity", expected_status="exact", expected_value=100),
    ],
))

# AP-04: partial lower bound requires known components to be disjoint.
cases.append(case(
    "AP-04", "50 известно + неизвестное, компоненты доказанно непересекающиеся",
    [a("D1", 50, targets=["O1"]), a("D2", {"status": "unknown"}, targets=["O2"])],
    [rel("D1", "D2", "disjoint")],
    [q(["O1", "O2"], "aggregate_capacity", expected_status="partial_lower_bound", expected_value=None,
       expected_lower_bound=50)],
))

# AP-05: unresolved overlap blocks exact sum and exposes justified bounds.
cases.append(case(
    "AP-05", "Неизвестное пересечение двух пулов",
    [
        a("P1", 100, sem="pool_capacity", kind="shared_pool", targets=["P1"], scope="pool", beneficiaries=["O1", "O2"]),
        a("P2", 50, sem="pool_capacity", kind="shared_pool", targets=["P2"], scope="pool", beneficiaries=["O2", "O3"]),
    ],
    [],
    [q(["O1", "O2", "O3"], "aggregate_capacity", expected_status="indeterminate", expected_value=None,
       expected_lower_bound=100, expected_upper_bound=150)],
    note="No explicit disjoint relation: exact union is impossible; bounds are safe [max, sum].",
))

# AP-06: temporal versioning.
cases.append(case(
    "AP-06", "Период действия: 50 до 1 сентября, 70 после",
    [
        a("D1", 50, targets=["O1"], period={"valid_from": "2026-01-01", "valid_to": "2026-09-01"}),
        a("D2", 70, targets=["O1"], period={"valid_from": "2026-09-01", "valid_to": "2027-01-01"}),
    ],
    [],
    [
        q(["O1"], "dedicated_allocation", ctx={"campaign_ref": "C1", "as_of": "2026-06-01"},
          expected_status="exact", expected_value=50),
        q(["O1"], "dedicated_allocation", ctx={"campaign_ref": "C1", "as_of": "2026-10-01"},
          expected_status="exact", expected_value=70),
    ],
))

# AP-07: total + quota components.
cases.append(case(
    "AP-07", "Общий итог 100 и квотные компоненты 20/30 не суммируются с родителем",
    [
        a("TOTAL", 100, sem="pool_capacity", kind="shared_pool", targets=["P1"], scope="pool", beneficiaries=["O1"]),
        a("Q1", 20, sem="quota_component", kind="child_allocation", targets=["P1"], scope="pool",
          beneficiaries=["O1"], parent_allocation_ref="TOTAL"),
        a("Q2", 30, sem="quota_component", kind="child_allocation", targets=["P1"], scope="pool",
          beneficiaries=["O1"], parent_allocation_ref="TOTAL"),
    ],
    [],
    [q(["P1"], "pool_capacity", expected_status="exact", expected_value=100)],
))

# AP-08: disputed conflicting official value preserved but excluded from accepted.
cases.append(case(
    "AP-08", "Конфликт официальных документов: disputed не принят",
    [
        a("A1", 100, targets=["O1"]),
        a("A2", 120, targets=["O1"], status="disputed"),
    ],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=100)],
    note="disputed value preserved but not accepted",
))

# AP-09: unknown only.
cases.append(case(
    "AP-09", "Только неизвестное количество",
    [a("A1", {"status": "unknown"}, targets=["O1"])],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="indeterminate", expected_value=None)],
))

# AP-10: known zero.
cases.append(case(
    "AP-10", "Нулевое количество — известный ноль",
    [a("A1", 0, targets=["O1"])],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=0)],
))

# AP-11: intersecting allocations proven disjoint.
cases.append(case(
    "AP-11", "Пересечение по target_refs, но доказано disjoint",
    [
        a("A1", 40, sem="pool_capacity", kind="intersecting", targets=["P1"], scope="pool", beneficiaries=["O1", "O2"]),
        a("A2", 30, sem="pool_capacity", kind="intersecting", targets=["P2"], scope="pool", beneficiaries=["O2", "O3"]),
    ],
    [rel("A1", "A2", "disjoint")],
    [q(["O1", "O2", "O3"], "aggregate_capacity", expected_status="exact", expected_value=70)],
))

# AP-12: no allocations.
cases.append(case("AP-12", "Нет распределений", [], [],
                  [q(["O9"], "aggregate_capacity", expected_status="not_applicable", expected_value=None)]))

# AP-13: equal overlap 100/100 -> 100 not 200.
cases.append(case(
    "AP-13", "Равенство наборов мест: 100 и 100 дают 100, не 200",
    [a("A", 100, targets=["O1"]), a("B", 100, targets=["O1"])],
    [rel("A", "B", "equal")],
    [q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=100)],
))

# AP-13b: equal overlap with different values is conflict.
cases.append(case(
    "AP-13b", "Равенство наборов с разными количествами — конфликт",
    [a("A", 100, targets=["O1"]), a("B", 120, targets=["O1"])],
    [rel("A", "B", "equal")],
    [q(["O1"], "dedicated_allocation", expected_status="conflict", expected_value=None)],
))

# AP-14: partial overlap.
cases.append(case(
    "AP-14", "Частичное пересечение не даёт точной суммы",
    [a("A", 100, targets=["O1"]), a("B", 80, targets=["O1"])],
    [rel("A", "B", "partial")],
    [q(["O1"], "dedicated_allocation", expected_status="indeterminate", expected_value=None,
       expected_lower_bound=100, expected_upper_bound=180)],
))

# AP-15: subset parent/child and monotonicity.
cases.append(case(
    "AP-15", "Подмножество: ребёнок 60 внутри родителя 100",
    [
        a("P", 100, sem="dedicated_allocation", targets=["O1"]),
        a("C", 60, sem="dedicated_allocation", targets=["O1"], parent_allocation_ref="P"),
    ],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=100)],
))

cases.append(case(
    "AP-15b", "Подмножество не может быть больше надмножества",
    [
        a("P", 100, targets=["O1"]),
        a("C", 120, targets=["O1"], parent_allocation_ref="P"),
    ],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="conflict", expected_value=None)],
))

# AP-16: contradictory relation evidence; both orders in test.
cases.append(case(
    "AP-16", "Противоречащие отношения disjoint + equal",
    [a("A", 100, targets=["O1"]), a("B", 100, targets=["O1"])],
    [rel("A", "B", "disjoint"), rel("A", "B", "equal", id="REL:A:B:equal")],
    [q(["O1"], "dedicated_allocation", expected_status="conflict", expected_value=None)],
))

# AP-17: duplicate ID with conflicting campaign/funding/validity/parent.
cases.append(case(
    "AP-17", "Повтор ID с несовместимым контекстом — конфликт",
    [a("A", 100, targets=["O1"], campaign_ref="C1"), a("A", 100, targets=["O1"], campaign_ref="C2")],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="conflict", expected_value=None)],
))

# AP-18: two independent same-scope allocations are distinct, not merged.
cases.append(case(
    "AP-18", "Два разных независимых распределения с одинаковой областью не склеиваются",
    [a("A", 50, targets=["O1"]), a("B", 50, targets=["O1"])],
    [],
    [q(["O1"], "aggregate_capacity", expected_status="indeterminate", expected_value=None,
       expected_lower_bound=50, expected_upper_bound=100)],
    note="Distinct allocation IDs with identical scope/key are distinct assertions; without relation their union is not exact.",
))

# AP-19: campaigns isolated.
cases.append(case(
    "AP-19", "Разные кампании не смешиваются",
    [a("A", 50, targets=["O1"], campaign_ref="C1"), a("B", 70, targets=["O1"], campaign_ref="C2")],
    [],
    [
        q(["O1"], "dedicated_allocation", ctx={"campaign_ref": "C1", "as_of": "2026-06-01"},
          expected_status="exact", expected_value=50),
        q(["O1"], "dedicated_allocation", ctx={"campaign_ref": "C2", "as_of": "2026-06-01"},
          expected_status="exact", expected_value=70),
        q(["O1"], "dedicated_allocation", ctx={"as_of": "2026-06-01"}, expected_status="invalid_context",
          expected_value=None),
    ],
))

# AP-20: unknown applicability.
case20_alloc = a("A", 50, targets=["O1"])
case20_alloc.pop("valid_from")
case20_alloc.pop("valid_to")
cases.append(case(
    "AP-20", "Неизвестный период не включается в exact",
    [a("K", 30, targets=["O2"]), case20_alloc],
    [],
    [q(["O1", "O2"], "aggregate_capacity", expected_status="partial_lower_bound", expected_value=None,
       expected_lower_bound=30)],
    note="Known O2=30 is a lower bound; unknown-period O1 allocation is reported in uncertain_scope.",
))

# AP-21: observed enrollment is separate from capacity.
cases.append(case(
    "AP-21", "Фактически занятые места не смешиваются с вместимостью",
    [
        a("CAP", 100, sem="pool_capacity", kind="shared_pool", targets=["P1"], scope="pool", beneficiaries=["O1"]),
        a("OBS", 73, sem="observed_enrollment", targets=["O1"], beneficiaries=["O1"]),
    ],
    [],
    [
        q(["O1"], "aggregate_capacity", expected_status="exact", expected_value=100),
        q(["O1"], "observed_enrollment", expected_status="exact", expected_value=73),
    ],
))

# AP-22: subset chain / equality cycle and unknown-direction relation.
cases.append(case(
    "AP-22", "Цепочка A⊆B⊆C: union = C",
    [
        a("A", 10, targets=["O1"]),
        a("B", 30, targets=["O1"]),
        a("C", 100, targets=["O1"]),
    ],
    [
        rel("A", "B", "subset", subset_direction="a_subset_b", id="r1"),
        rel("B", "C", "subset", subset_direction="a_subset_b", id="r2"),
    ],
    [q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=100)],
))

# AP-23: parent unknown, child known: child not silently suppressed; union unknown.
cases.append(case(
    "AP-23", "Неизвестный родитель не подавляет известного ребёнка",
    [
        a("P", {"status": "unknown"}, targets=["O1"]),
        a("C", 60, targets=["O1"], parent_allocation_ref="P"),
    ],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="indeterminate", expected_value=None)],
))

# AP-24: relation with unknown period blocks exact.
cases.append(case(
    "AP-24", "Отношение с неизвестным периодом не доказывает disjoint",
    [a("A", 60, targets=["O1"]), a("B", 40, targets=["O2"])],
    [{"id": "r-unknown-period", "allocation_a_ref": "A", "allocation_b_ref": "B",
      "overlap_kind": "disjoint", "status": "accepted"}],
    [q(["O1", "O2"], "aggregate_capacity", expected_status="indeterminate", expected_value=None)],
))

# AP-25: duplicate identical ID is idempotent.
cases.append(case(
    "AP-25", "Повтор идентичной записи не меняет результат",
    [a("A", 60, targets=["O1"]), copy.deepcopy(a("A", 60, targets=["O1"]))],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="exact", expected_value=60)],
))

# AP-26: incomplete coverage of requested targets must not yield exact=60.
cases.append(case(
    "AP-26", "Неполное покрытие запрошенных целей: A=60 известно, B не заявлено",
    [a("A", 60, targets=["O1"])],
    [],
    [
        q(["O1", "O2"], "sum_dedicated_allocations",
          expected_status="partial_lower_bound", expected_value=None,
          expected_lower_bound=60, expected_reason="incomplete_target_coverage"),
        q(["O1", "O2"], "aggregate_capacity",
          expected_status="partial_lower_bound", expected_value=None,
          expected_lower_bound=60, expected_reason="incomplete_target_coverage"),
    ],
    note="Union completeness of known allocations is complete (single set 60), while coverage completeness of requested targets O1+O2 is partial; total is partial_lower_bound, not exact=60.",
))

# AP-27: incomplete context / unknown query context must not yield exact.
cases.append(case(
    "AP-27", "Неполный или неизвестный контекст запроса не даёт exact",
    [a("A", 60, targets=["O1"])],
    [],
    [
        q(["O1"], "dedicated_allocation", ctx={"as_of": "2026-06-01"},
          expected_status="invalid_context", expected_value=None,
          expected_reason="missing_query_context:campaign_ref"),
        q(["O1"], "dedicated_allocation", ctx={"campaign_ref": "C1"},
          expected_status="invalid_context", expected_value=None,
          expected_reason="missing_query_context:as_of"),
        q(["O1"], "dedicated_allocation",
          ctx={"campaign_ref": "C1", "as_of": "2026-06-01",
               "funding_type_ref": {"status": "unknown"}},
          expected_status="invalid_context", expected_value=None,
          expected_reason="unknown_query_context:funding_type_ref"),
        q(["O1"], "dedicated_allocation", ctx={"campaign_ref": "C1", "as_of": "bad-date"},
          expected_status="invalid_context", expected_value=None,
          expected_reason="invalid_query_context:as_of"),
    ],
    note="campaign_ref and as_of are mandatory known query context parameters; unknown optional filters and invalid dates also produce invalid_context.",
))

# AP-28: missing/unknown allocation campaign blocks exact.
case28_alloc = a("A", 60, targets=["O1"])
case28_alloc["campaign_ref"] = {"status": "unknown"}
cases.append(case(
    "AP-28", "Неизвестная кампания распределения блокирует exact",
    [case28_alloc],
    [],
    [q(["O1"], "dedicated_allocation", expected_status="indeterminate", expected_value=None)],
    note="Allocation campaign wrapper unknown -> uncertain_scope context_unknown:campaign_ref; no exact.",
))

# AP-29: ambiguous optional scope dimension requires explicit query filter.
cases.append(case(
    "AP-29", "Неоднозначное измерение контекста (stage_ref) требует явного фильтра",
    [a("A", 60, targets=["O1"], stage_ref="S1"), a("B", 40, targets=["O1"], stage_ref="S2")],
    [rel("A", "B", "disjoint")],
    [
        q(["O1"], "aggregate_capacity", expected_status="invalid_context", expected_value=None,
          expected_reason="ambiguous_context:stage_ref"),
        q(["O1"], "aggregate_capacity",
          ctx={"campaign_ref": "C1", "as_of": "2026-06-01", "stage_ref": "S1"},
          expected_status="exact", expected_value=60),
    ],
    note="Stage/organization/level/study_form are scope dimensions; mixed values without an explicit filter are invalid_context.",
))

fixture = {
    "fixture_id": "admission-places-cases-v2",
    "synthetic": True,
    "semantics_version": "seat-aggregation-v2",
    "note": (
        "Synthetic formal cases. Query kinds distinguish pool_capacity, "
        "accessible_competition_capacity, dedicated_allocation, aggregate_capacity "
        "and observed_enrollment. Absence of an explicit disjoint/subset proof is "
        "never converted to an exact sum. Real BMSTU figures 940/2571/7356/10758 are "
        "analyzed separately with validation/analyze_real_bundle.py."
    ),
    "cases": cases,
}

with open(os.path.join(HERE, "admission_places.json"), "w", encoding="utf-8", newline="\n") as f:
    json.dump(fixture, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("cases", len(cases), "queries", sum(len(c["queries"]) for c in cases))
