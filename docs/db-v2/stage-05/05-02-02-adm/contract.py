"""Executable fragments of the ADM contract. No database or product dependencies."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from jsonschema import Draft202012Validator

SCHEMA = json.loads(
    Path(__file__).with_name("outcome.schema.json").read_text(encoding="utf8")
)
Draft202012Validator.check_schema(SCHEMA)
OUTCOME = Draft202012Validator(SCHEMA)


def checksum(fields):
    payload = {k: v for k, v in fields.items() if k != "checksum"}
    return sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def validate_event(row):
    if (
        not OUTCOME.is_valid(row)
        or type(row["seats"]) is not int
        or UUID(row["university"]).int == 0
        or checksum(row) != row["checksum"]
        or row["predecessor"] == row["release_code"]
    ):
        raise ValueError("invalid_event")


def terminal(rows, owner, expected_codes):
    """One trusted complete SDK manifest, possibly delivered out of order."""
    expected_codes = frozenset(expected_codes)
    seen, following = {}, {}
    for row in rows:
        validate_event(row)
        code, parent = row["release_code"], row["predecessor"]
        if row["university"] != owner or code not in expected_codes:
            raise ValueError("wrong_scope")
        if seen.setdefault(code, row) != row:
            raise ValueError("key_conflict")
        if parent != "root":
            if parent not in expected_codes:
                raise ValueError("unbound_parent")
            if following.setdefault(parent, code) != code:
                raise ValueError("fork")
    if seen.keys() != expected_codes:
        return "pending", {}
    reached, heads = set(), {}
    for root, row in seen.items():
        if row["predecessor"] == "root":
            code = root
            while True:
                reached.add(code)
                if code not in following:
                    heads[code] = seen[code]["seats"]
                    break
                code = following[code]
    if not reached or reached != set(seen):
        raise ValueError("incomplete_chain_or_cycle")
    return "ready", heads


def closure(start, dependencies):
    """Dependencies are sets of contests per resource, right or preference group."""
    found = set(start)
    dependencies = tuple(map(frozenset, dependencies))
    while True:
        expanded = found.union(
            *(group for group in dependencies if found.intersection(group))
        )
        if expanded == found:
            return found
        found = expanded


def check_projection(facts, proposed):
    """Small, independent oracle for one fixed three-exam test policy.

    Each fact is (person, contest, basis, seat, right, consent, scores).
    IDs in this oracle are positive integers. Resources are needed only
    for eligible rows, and a known refusal needs no exam evidence.
    It deliberately does not read the solver's eligible relation.
    """
    required = []
    for fact in facts:
        if not isinstance(fact, (tuple, list)) or len(fact) != 7:
            return "input_gap"
        person, contest, basis, seat, right, consent, scores = fact
        if not all(map(_id, (person, contest, basis))):
            return "input_gap"
        if consent is False:
            continue
        if (
            consent is not True
            or not isinstance(scores, (list, tuple))
            or len(scores) != 3
            or any(type(x) is not int or not 0 <= x <= 100 for x in scores)
        ):
            return "input_gap"
        if min(scores) < 46:
            continue
        if not _id(seat) or not _id(right):
            return "input_gap"
        required.append((person, contest, basis, seat, right, sum(scores)))
    if len({row[:3] for row in required}) != len(required):
        return "scope_conflict"
    rows = Counter()
    for row in proposed:
        if (
            not isinstance(row, (tuple, list))
            or len(row) != 6
            or not all(map(_id, row[:5]))
            or type(row[5]) is not int
        ):
            return "projection_mismatch"
        rows[tuple(row)] += 1
    return "verified" if Counter(required) == rows else "projection_mismatch"


def _id(value):
    return type(value) is int and value > 0


def field_heads(events):
    """One field of one application. Caller resolves identity and authenticates roles.

    Tuples are (canonical event, channel, local number, parents, value, arbiter).
    Transport order and cross-channel number comparisons carry no causality.
    """
    graph, local = {}, {}
    for key, channel, n, parents, value, arbiter in events:
        if len(set(parents)) != len(parents):
            return "conflict"
        if local.setdefault((channel, n), key) != key:
            return "conflict"
        # Mirror delivery is not a second decision.
        body = frozenset(parents), json.dumps(value, sort_keys=True)
        if len(parents) > 1 and arbiter is not True:
            return "denied"
        if graph.setdefault(key, body) != body:
            return "conflict"
    waiting = {k: v[0] for k, v in graph.items()}
    parents = set().union(*waiting.values())
    if not graph or parents - graph.keys():
        return "input_gap"
    while waiting:
        ready = {k for k, pp in waiting.items() if not pp.intersection(waiting)}
        if not ready:
            return "cycle"
        for k in ready:
            del waiting[k]
    return "ready" if len(graph.keys() - parents) == 1 else "dispute"
