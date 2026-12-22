"""Replay projected source rows with synthetic marks, dates and explicit scope."""

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal
from itertools import product
from pathlib import Path
from uuid import UUID

if not __debug__:
    raise RuntimeError("Enable assertions")
if len(sys.argv) > 1:
    sys.path.insert(0, str(Path(sys.argv[1]) / "backend/db_v2"))
from andromeda_db2.adm import choose_route, deadline, quote

ROOT = Path(__file__).resolve().parents[1] / "05-02-01-admission" / "cross-check"


def rows(table):
    with (ROOT / f"{table}.csv").open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def u(index):
    return str(UUID(int=index))


def run():
    sources = rows("sources")
    assert len(sources) == 48 and all(len(row["sha256"]) == 64 for row in sources)
    groups = defaultdict(list)
    for i, x in enumerate(rows("options"), 1):
        assert x["maximum"] == "100"
        groups[x["roster_row"], x["route"]].append(
            {
                "exam": u(i),
                "priority": int(x["priority"]),
                "slot": int(x["priority"]),
                "minimum": int(x["minimum"]),
            }
        )
    counts = Counter()
    alternatives = positions = 0
    for key, slots in groups.items():
        indexes = sorted({x["slot"] for x in slots})
        positions += len(indexes)
        route = {
            "id": key,
            "decision": "synthetic-only",
            "applicable": True,
            "slots": slots,
            "cap": 0,
            "bonus": 0,
        }
        for states in product([None, -1, 0], repeat=len(indexes)):
            delta = dict(zip(indexes, states, strict=True))
            facts = [
                {"exam": x["exam"], "score": x["minimum"] + delta[x["slot"]]}
                for x in slots
                if delta[x["slot"]] is not None
            ]
            answer = choose_route([route], facts)
            expect = (
                "not_eligible"
                if -1 in states
                else "indeterminate"
                if None in states
                else "eligible"
            )
            assert answer["status"] == expect
            counts[expect] += 1
        for passed in slots:
            facts = [
                {
                    "exam": x["exam"],
                    "score": x["minimum"]
                    - int(x["slot"] == passed["slot"] and x != passed),
                }
                for x in slots
            ]
            assert choose_route([route], facts)["status"] == "eligible"
            alternatives += 1
    assert (len(groups), positions, alternatives, sum(counts.values())) == (
        38,
        78,
        193,
        594,
    )
    prices = rows("profiles")
    t = datetime.fromisoformat("2026-08-01T10:00:00Z")
    for profile in prices:
        scope = {
            "course": 1,
            "year": 2026,
            "pool": profile["roster_row"],
            "payer": "fixture",
            "form": "fixture",
            "campus": "fixture",
            "period": "academic-year",
            "currency": "RUB",
            "discount": "none",
            "indexation": "not_extrapolated",
            "bound": "exact",
        }
        doc = {
            "from": date(2026, 1, 1),
            "to": date(2027, 1, 1),
            "recorded": t,
            "retired": None,
            "scope": scope,
            "amount": profile["tuition"],
            "state": "known",
            "evidence": "i164",
            "decision": "synthetic-only",
        }
        assert quote([doc], scope=scope, valid_on=t.date(), known_at=t)[
            "amount"
        ] == Decimal(profile["tuition"])
        assert (
            quote([doc], scope={**scope, "course": 2}, valid_on=t.date(), known_at=t)[
                "status"
            ]
            == "unknown"
        )
    events = rows("schedule")
    walls = 0
    for row in events:
        if not row["local_time"]:
            continue
        wall = datetime.fromisoformat(row["local_time"])
        assert deadline(t, wall, None, True) == "deadline_unknown"
        walls += 1
    assert len(events) == 171 and len(prices) == 14
    return {
        "manifest_rows": len(sources),
        "routes": len(groups),
        "slots": positions,
        "threshold_trials": dict(counts),
        "single_alternatives": alternatives,
        "prices_and_no_extrapolation": len(prices),
        "schedule_events": len(events),
        "unknown_zone_refusals": walls,
    }


print(json.dumps(run(), indent=2))
