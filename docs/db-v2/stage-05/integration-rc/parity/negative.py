"""Synthetic SDK counterexamples. No files, DB connections or network required."""

from andromeda_db2.adm import evaluate_rule_set, seats
from andromeda_db2.adm.reference.place_aggregation import AllocationInputError


def capacity(**changes):
    allocation = {
        "id": "x",
        "campaign_ref": "one",
        "status": "accepted",
        "quantity": 11,
        "quantity_semantics": "official_asserted",
        "distribution_kind": "shared_pool",
        "seat_semantics": "pool_capacity",
        "target_scope_type": "pool",
        "target_refs": ["p"],
        "beneficiary_refs": ["a", "b"],
        "valid_from": "2026-01-01",
        "valid_to": "2027-01-01",
    }
    context = {"campaign_ref": "one", "as_of": "2026-06-02"}
    proof = {
        "id": "control",
        "scope": dict(context, target_refs=["p"]),
        "corpus_ref": "sample",
        "corpus_checksum": "a" * 64,
        "source_ref": "s",
        "document_edition_ref": "e",
        "method": "manual",
        "method_version": "1",
        "proof_status": "complete",
        "review_ref": "r",
        "decision_ref": "d",
        "reviewed_at": "2026-05-01T00:00:00Z",
        "confirmed_at": "2026-06-01T00:00:00Z",
        "invalidation_policy": "change",
        "valid_until": "2026-12-01T00:00:00Z",
        "exclusions": [],
    }
    query = {"query_kind": "pool_capacity", "target_ids": ["p"], "context": context}
    return seats(
        [allocation | changes],
        query,
        [],
        proof=proof,
        corpus_checksum="a" * 64,
        now="2026-06-02T00:00:00Z",
    )


def tree(*, minimum=1, orphan=False, exceptions=(), scores=None):
    rule = {
        "id": "r",
        "root_node_ref": "op",
        "status": "published",
        "valid_from": "2026-01-01",
        "valid_to": "2027-01-01",
    }
    nodes = [
        {
            "id": "op",
            "node_kind": "operator",
            "operator": "AT_LEAST",
            "min_count": minimum,
        },
        {
            "id": "e",
            "parent_node_ref": None if orphan else "op",
            "node_kind": "exam",
            "exam_ref": "essay",
            "minimum_score": 50,
            "ordinal": 0,
        },
    ]
    return evaluate_rule_set(
        rule,
        nodes,
        {"exam_scores": scores or {}},
        exceptions=list(exceptions),
        as_of="2026-06-02",
    )


def tie(reverse):
    items = [
        {
            "id": str(n),
            "rule_set_ref": "r",
            "exception_kind": "lower_minimum",
            "priority": 1,
            "target_node_ref": "e",
            "new_minimum_score": n,
        }
        for n in (33, 45)
    ]
    return tree(exceptions=items[::-1] if reverse else items, scores={"essay": 40})


def labels():
    from andromeda_db2.curriculum.routes import evaluate_route

    edition = {
        "id": "edition",
        "plan_key": "p",
        "cohort": 2026,
        "source_key": "source",
        "document_id": "d",
        "document_edition": "v",
        "sha256": "a" * 64,
        "origin": "fixture",
        "coverage": "partial",
        "choices": [],
        "elements": [],
        "claims": [],
        "classifications": [{"review_status": "needs_review", "confidence": 1.0}],
    }
    return evaluate_route(edition, [], None)["classifications"][0]["review_status"]


def price(**changes):
    from datetime import datetime

    from andromeda_db2.adm import quote

    context = {
        "course": 2,
        "year": 2026,
        "pool": "p",
        "payer": "public",
        "form": "full-time",
        "campus": "a",
        "period": "year",
        "currency": "RUB",
        "discount": "none",
        "indexation": "none",
        "bound": "max",
    } | changes
    now = datetime.fromisoformat("2026-03-01T10:00:00Z")
    row = {
        "scope": context,
        "from": now.date(),
        "to": now.replace(year=2027).date(),
        "amount": "100",
        "state": "known",
        "evidence": "fragment",
        "decision": "fixture",
        "recorded": now,
        "retired": None,
    }
    return quote([row], scope=context, valid_on=now.date(), known_at=now)["status"]


def replacement(**changes):
    shape = {
        "node_kind": "operator",
        "operator": "AT_LEAST",
        "min_count": 1,
        "children": [{"constant": False}],
    } | changes
    return tree(
        exceptions=[
            {
                "id": "x",
                "rule_set_ref": "r",
                "exception_kind": "replace",
                "priority": 1,
                "target_node_ref": "e",
                "replacement": shape,
            }
        ]
    )


def checks():
    # Keep controls and counterexamples separate. A blanket refusal fails the controls.
    result = {}

    def check(key, actual, expected):
        result[key] = (actual, expected)

    for field in (
        "seat_semantics",
        "quantity_semantics",
        "target_scope_type",
        "distribution_kind",
    ):
        for bad in (None, "alien"):
            try:
                status = capacity(**{field: bad})["aggregation_status"]
            except AllocationInputError:
                status = "rejected"
            check(f"{field}_{bad}", status, "rejected")
    check("exact", capacity()["value"], 11)
    check("zero", capacity(quantity=0)["value"], 0)
    check("duplicate", capacity(beneficiary_refs=["a", "b", "a"])["value"], 11)
    for key in ("quantity", "valid_from", "valid_to", "campaign_ref"):
        check(
            f"without_{key}",
            capacity(**{key: None})["aggregation_status"],
            "indeterminate",
        )
    try:
        boolean = capacity(quantity=False)["aggregation_status"]
    except AllocationInputError:
        boolean = "rejected"
    check("boolean_quantity", boolean, "rejected")
    check("two_roots", tree(orphan=True)["reasons"], ["TREE_ROOT_COUNT"])
    check("zero_minimum", tree(minimum=0)["reasons"], ["TREE_AT_LEAST_RANGE"])
    for order in (False, True):
        answer = tie(order)
        check(
            f"tie_{order}",
            (answer["status"], answer["reasons"]),
            ("indeterminate", ["exception_priority_tie"]),
        )
    for score, expected in [
        (None, "indeterminate"),
        (True, "indeterminate"),
        ("NaN", "indeterminate"),
        ("Infinity", "indeterminate"),
        ("49.999999999999999999", "not_eligible"),
        (50, "eligible"),
    ]:
        check(f"score_{score}", tree(scores={"essay": score})["status"], expected)
    for key, changes in (
        ("zero", {"min_count": 0}),
        ("text", {"min_count": "x"}),
        ("empty", {"operator": "AND", "children": [], "min_count": None}),
    ):
        try:
            status = replacement(**changes)["status"]
        except ValueError:
            status = "ValueError"
        check("replacement_" + key, status, "indeterminate")
    # One satisfied child cannot make a malformed sibling acceptable.
    yes = {"constant": True}
    no = {"constant": False}
    for key, child in (
        ("empty", {"node_kind": "operator", "operator": "AND", "children": []}),
        (
            "zero",
            {
                "node_kind": "operator",
                "operator": "AT_LEAST",
                "min_count": 0,
                "children": [no],
            },
        ),
        (
            "boolean",
            {
                "node_kind": "operator",
                "operator": "AT_LEAST",
                "min_count": True,
                "children": [yes],
            },
        ),
        ("unrecognized", {"node_kind": "operator", "operator": "X", "children": [yes]}),
        ("missing_exam", {"node_kind": "exam"}),
        ("null_constant", {"constant": None}),
    ):
        check(
            "nested_" + key,
            replacement(children=[yes, child])["status"],
            "indeterminate",
        )
    check("valid_override", replacement(children=[yes])["status"], "exception_applied")
    check("valid_denial", replacement(children=[no])["status"], "not_eligible")
    check("amount", price(), "known")
    for key, changes in (
        ("blank", {"currency": " "}),
        ("digit", {"currency": "1"}),
        ("false", {"currency": False}),
        ("period", {"period": " "}),
    ):
        check("price_" + key, price(**changes), "invalid_context")
    check("review", labels(), "needs_review")
    return result
