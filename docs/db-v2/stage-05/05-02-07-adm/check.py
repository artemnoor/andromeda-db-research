"""Compare ADM with checked source facts and independently constructed examples."""

import itertools
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from andromeda_db2 import adm

HERE = Path(__file__).resolve().parent
DB = HERE.parents[1]
from andromeda_db2.adm.reference.place_aggregation import aggregate_places


def exam_id(subject):
    return str(uuid5(NAMESPACE_URL, "adm-document-review:" + subject))


def examine(row):
    versioned = [
        {"exam": exam_id(item["subject"]), "slot": item["priority"],
         "minimum": item["minimum"], "priority": item["priority"]}
        for item in row["items"]
    ]
    n = len(versioned)
    states = ("below", "threshold", "not_taken", "unknown")
    # Keep exhaustive boundaries across supported routes, with a bound on
    # documents containing many alternative subjects.
    explored = itertools.product(states, repeat=n) if n <= 6 else (
        tuple(replacement if j == i else "threshold" for j in range(n))
        for i in range(n) for replacement in states
    )
    trial_count = 0
    outcomes = Counter()
    for markers in explored:
        facts = []
        branches = defaultdict(list)
        for option, marker in zip(versioned, markers, strict=True):
            branches[option["slot"]].append((marker, option["minimum"]))
            if marker == "below":
                facts.append({"exam": option["exam"], "score": option["minimum"] - 1})
            elif marker == "threshold":
                facts.append({"exam": option["exam"], "score": option["minimum"]})
            elif marker == "not_taken":
                facts.append({"exam": option["exam"], "score": None, "state": "not_taken"})
        decisions = [
            "eligible" if any(mark == "threshold" for mark, _ in values)
            else "indeterminate" if any(mark == "unknown" for mark, _ in values)
            else "ineligible"
            for values in branches.values()
        ]
        expected = "ineligible" if "ineligible" in decisions else (
            "indeterminate" if "indeterminate" in decisions else "eligible"
        )
        score = None
        if expected == "eligible":
            best = [max(value for mark, value in items if mark == "threshold")
                    for items in branches.values()]
            if all(
                value == 100 or all(mark != "unknown" for mark, _ in items)
                for value, items in zip(best, branches.values(), strict=True)
            ):
                score = sum(best)
        got = adm.assess(versioned, facts, 0, 10)
        assert (got["status"], got["total"]) == (expected, score), (row["id"], markers, got)
        outcomes[expected] += 1
        trial_count += 1
    return trial_count, outcomes


def seat_trials(rows):
    support = [str(DB / "stage-03/validation"), str(DB / "stage-03/tests")]
    sys.path[:0] = support
    try:
        from stage031_helpers import make_proof
    finally:
        del sys.path[:len(support)]
    results = Counter()
    for row in rows:
        counts = row["counts"]
        observed = counts["budget"]["value"]
        quotas = [counts[q]["value"] for q in ("special_quota", "target_quota", "separate_quota")]
        if observed is None:
            results["budget_missing"] += 1
            continue
        if any(value is not None and value > observed for value in quotas):
            results["held_conflict"] += 1
            continue
        context = {"campaign_ref": row["id"], "as_of": "2026-07-01"}
        refs = ["category-" + str(i) for i, count in enumerate(quotas) if count is not None] or ["general"]
        query = {"query_kind": "aggregate_capacity", "target_ids": refs, "context": context}
        common = {
            "campaign_ref": row["id"], "status": "accepted", "valid_from": "2026-07-01",
            "valid_to": "2026-07-02", "quantity_semantics": "official_asserted",
        }
        allocations = [{
            **common, "id": "total", "seat_semantics": "pool_capacity", "quantity": observed,
            "distribution_kind": "shared_pool", "target_scope_type": "pool",
            "target_refs": ["P"], "beneficiary_refs": refs,
        }]
        relations = []
        for i, count in enumerate(quotas):
            if count is None:
                continue
            key = "category-" + str(i)
            allocations.append({
                **common, "id": key, "seat_semantics": "dedicated_allocation",
                "quantity": count, "distribution_kind": "independent",
                "target_scope_type": "offering", "target_refs": [key], "beneficiary_refs": [key],
            })
            relations.append({
                "id": key + "-subset", "allocation_a_ref": key, "allocation_b_ref": "total",
                "overlap_kind": "subset", "valid_from": "2026-07-01", "valid_to": "2026-07-02",
                "status": "accepted", "subset_direction": "a_subset_b",
            })
        arithmetic = aggregate_places(allocations, query, relations)
        assert arithmetic["status"] == "exact" and arithmetic["value"] == observed, (row["id"], arithmetic)
        guarded = adm.seats(allocations, query, relations, proof=None, corpus_checksum=None, now="2026-07-01T10:00:00Z")
        assert guarded["status"] == "indeterminate" and guarded["value"] is None
        proof = make_proof(scope={
            "campaign_ref": row["id"], "target_refs": refs, "as_of": "2026-07-01",
        })
        test = adm.seats(allocations, query, relations, proof=proof,
                         corpus_checksum=proof["corpus_checksum"], now="2026-07-01T10:00:00Z")
        assert test["status"] == "exact" and test["value"] == observed, (row["id"], test)
        results["observed_totals"] += 1
    return dict(results)


def price_trials(rows):
    out = Counter()
    known_at = datetime(2026, 8, 1, tzinfo=UTC)
    for row in rows:
        # The day scopes this extraction experiment. The document supplies
        # an annual listed rate, not a calendar history of changing tariffs.
        scope = {
            "course": "published_annual_rate", "year": 2026, "payer": "published_list",
            "form": row["form"] or "not_stated", "campus": "Moscow", "period": "academic_year",
            "currency": "RUB", "pool": row["id"], "discount": "not_stated",
            "indexation": "not_stated", "bound": "published_amount",
        }
        published = {
            "scope": scope, "from": date(2026, 8, 1), "to": date(2026, 8, 2),
            "recorded": known_at, "retired": None, "amount": row["amount_rub"],
            "evidence": row["location"], "decision": "fixture",
            "state": "known" if row["amount_rub"] is not None else "unknown",
        }
        got = adm.quote([published], scope=scope, valid_on=known_at.date(), known_at=known_at)
        if row["amount_rub"] is None:
            assert got["status"] == "unknown", row["id"]
        else:
            assert got["amount"] == Decimal(row["amount_rub"])
        out[got["status"]] += 1
        for substitute in ({**scope, "campus": "elsewhere"}, {**scope, "period": "whole_degree"}):
            got = adm.quote([published], scope=substitute, valid_on=known_at.date(), known_at=known_at)
            assert got["status"] == "unknown"
            out["scope_refused"] += 1
    return dict(out)


def deadline_trials(rows):
    out = Counter()
    for row in rows:
        wall = datetime.fromisoformat(row["local_day"] + "T" + row["local_time"]) if row["local_time"] else None
        z = row["zone"]
        if wall is None or z is None:
            assert adm.deadline(datetime(2026, 7, 1, tzinfo=UTC), wall, z, False) == "deadline_unknown"
            out["missing_precision"] += 1
            continue
        instant = wall.replace(tzinfo=ZoneInfo(z)).astimezone(UTC)
        assert adm.deadline(instant, wall, z, row["inclusive"]) == "deadline_unknown"
        for inclusive in (True, False):
            values = [adm.deadline(
                instant + timedelta(seconds=seconds), wall, z, inclusive
            ) for seconds in (-1, 0, 1)]
            assert values == ["on_time", "on_time" if inclusive else "late", "late"]
            out["boundary_assertions"] += 3
        out["scoped_instants"] += 1
    return dict(out)


def version_trials(revisions):
    results = {}
    for row in revisions:
        versions = [row["initial_slots"], row["standalone_slots"]]
        outcomes = []
        for definition in versions:
            parts = [
                {"exam": exam_id(label), "slot": number, "priority": number, "minimum": minimum}
                for number, choices in enumerate(definition, 1)
                for label, minimum in choices
            ]
            facts = [
                {"exam": exam_id(label), "score": 40}
                if label in {"химия", "физика", "русский язык"}
                else {"exam": exam_id(label), "score": None, "state": "not_taken"}
                for choices in definition for label, _ in choices
            ]
            outcomes.append(adm.assess(parts, facts, 0, 10)["status"])
        assert outcomes == ["eligible", "ineligible"], row["code"]
        if row["status"] == "superseded_by_order":
            assert row["valid_from"] == "2026-03-01"
            for day, expected in ((date(2026, 2, 28), "eligible"), (date(2026, 3, 1), "ineligible")):
                selected = outcomes[int(day >= date.fromisoformat(row["valid_from"]))]
                assert selected == expected
            results[row["code"]] = {"physics_40_before": outcomes[0], "physics_40_after": outcomes[1],
                                    "valid_from": row["valid_from"]}
        else:
            hold = adm.choose_route([{"id": row["code"], "applicable": None, "decision": None}], [])
            assert hold["status"] == "indeterminate"
            results[row["code"]] = {"physics_40_status": hold["status"], "source_variants": outcomes}
    return results


def run():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    corpus = json.loads((HERE / "corpus.json").read_text("utf8"))
    counts = Counter()
    cases = 0
    for route in corpus["routes"]:
        total, outcomes = examine(route)
        counts.update(outcomes)
        cases += total
    policy = corpus["merits"][0]
    facts = {rule["code"]: True for rule in policy["rules"]}
    facts["national_final"] = False
    merit = adm.achievement_points(policy["rules"], facts, cap=policy["cap"])
    assert merit["value"] == 7
    unresolved = adm.achievement_points(policy["rules"], {**facts, "national_final": None}, cap=policy["cap"])
    assert unresolved["status"] == "indeterminate" and unresolved["upper_bound"] == 10
    return {
        "routes": len(corpus["routes"]), "published_slots_and_options": sum(len(r["items"]) for r in corpus["routes"]),
        "unmapped_routes": len(corpus["unmapped_routes"]), "threshold_cases": cases, "outcomes": dict(counts),
        "price": price_trials(corpus["tuition"]), "deadline": deadline_trials(corpus["deadlines"]),
        "seats": seat_trials(corpus["seats"]), "merit_sample": merit["value"],
        "version_trials": version_trials(corpus["source_revisions"]),
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
