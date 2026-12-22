"""Compare deferred acceptance with exhaustive stable matchings on small inputs."""

import json
import os
import sys
from itertools import product
from pathlib import Path
from random import Random

backend = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
sys.path.insert(0, str(backend))
from andromeda_db2.adm.selection import deferred


def preference(choices, pool):
    return len(choices) if pool is None else choices.index(pool)


def check():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    random = Random(260021)
    cases, stable_total, several_stable = 180, 0, 0
    for _ in range(cases):
        people = list(range(4))
        pools = list(range(3))
        capacities = {pool: random.randrange(3) for pool in pools}
        preferences = {
            person: random.sample(pools, random.randrange(4)) for person in people
        }
        university_orders = {pool: random.sample(people, len(people)) for pool in pools}

        rows = [
            [person, pool, pool, pool, None, random.randrange(100, 301), priority]
            for person, choices in preferences.items()
            for priority, pool in enumerate(choices, 1)
        ]
        rules = {pool: [{"key": "exam", "exam": 1, "direction": "asc"}] for pool in pools}
        marks = {
            (person, pool, 1): order.index(person)
            for pool, order in university_orders.items() for person in people
        }
        selected = deferred(rows, rules, marks, capacities)
        assert selected["status"] == "candidate"
        plans = {person: pool for person, pool, _ in selected["plan"]}
        winner = tuple(plans.get(person) for person in people)
        stable = []
        for assignment in product(*[[None, *preferences[person]] for person in people]):
            holders = {pool: [person for person in people if assignment[person] == pool] for pool in pools}
            if any(len(holders[pool]) > capacities[pool] for pool in pools):
                continue
            for person in people:
                preferred = preferences[person][:preference(preferences[person], assignment[person])]
                if any(
                    len(holders[pool]) < capacities[pool]
                    or any(marks[person, pool, 1] < marks[other, pool, 1] for other in holders[pool])
                    for pool in preferred
                ):
                    break
            else:
                stable.append(assignment)
        assert winner in stable
        assert all(
            preference(preferences[person], winner[person]) <= preference(preferences[person], alternative[person])
            for alternative in stable for person in people
        )
        stable_total += len(stable)
        several_stable += len(stable) > 1
    return {"synthetic_cases": cases, "stable_maps": stable_total,
            "multiple_stable_cases": several_stable, "all_proposer_optimal": True}


if __name__ == "__main__":
    print(json.dumps(check()))
