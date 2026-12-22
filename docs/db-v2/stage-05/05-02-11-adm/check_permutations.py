"""Acceptance checks for delivery order, using the product's synthetic fixtures."""

import sqlite3
from contextlib import closing
from itertools import permutations

from test_adm_delivery import (
    CAMPAIGN,
    OWNER,
    STREAM,
    envelope,
    group,
    packet,
    receiver,
    uid,
)


def check(values, scopes, expected, reasons):
    count = 0
    for order in permutations(values):
        with closing(sqlite3.connect(":memory:")) as db:
            box = receiver(db)
            for value in order:
                box.accept(*value)
            actual = tuple(box.head(OWNER, CAMPAIGN, scope) for scope in scopes)
            assert actual == expected, (tuple(item[0] for item in order), actual)
            assert dict(db.execute("SELECT batch,reason FROM quarantine")) == reasons
            count += 1
    return count


def head(sequence, code, seats, status="reconciliation_required"):
    return {
        "status": status,
        "head": {"sequence": sequence, "code": code, "seats": seats},
    }


def main():
    one = packet(envelope("one", "one"))
    two = packet(envelope("two", "two", "one", 2))
    three = packet(envelope("three", "three", "two", 3, 0))
    left = packet(envelope("left", "left", "three", 4, 0))
    right = packet(envelope("right", "right", "three", 4))
    print(
        "single stream",
        check(
            (one, two, three, left, right),
            (STREAM,),
            (head(3, "three", 0),),
            {"left": "fork", "right": "fork"},
        ),
    )

    b, c = uid(4), uid(5)
    roots = packet(*group(envelope("roots", "a1"), envelope("roots", "b1", stream=b)))
    left = packet(
        *group(
            envelope("left", "a2", "a1", 2, 0),
            envelope("left", "b2", "b1", 2, 0, stream=b),
        )
    )
    right = packet(envelope("right", "a2-alt", "a1", 2))
    suffix = packet(envelope("suffix", "b3", "b2", 3, 0, stream=b))
    independent = packet(envelope("independent", "c1", stream=c))
    print(
        "atomic groups",
        check(
            (roots, left, right, suffix, independent),
            (STREAM, b, c),
            (head(1, "a1", 1), head(1, "b1", 1), head(1, "c1", 1, "ready")),
            {"left": "fork", "right": "fork", "suffix": "disputed_predecessor"},
        ),
    )


if __name__ == "__main__":
    main()
