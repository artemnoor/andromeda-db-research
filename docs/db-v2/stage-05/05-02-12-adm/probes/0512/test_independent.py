"""Independent regression probes, using only synthetic aggregate events."""
from contextlib import closing
from itertools import permutations
import sqlite3

import pytest
from test_adm_delivery import (
    CAMPAIGN, OWNER, STREAM, envelope, group, packet, receiver, uid
)

def state(box):
    return box.head(OWNER, CAMPAIGN, STREAM)

def test_manifest_with_misdelivered_body(tmp_path):
    """The independently trusted manifest is identical in both deliveries."""
    first = packet(envelope("first", "first"))
    renew = group(envelope("renew", "first", seats=0),
                  envelope("renew", "another", owner=uid(4)))
    batch, trusted, _ = packet(*renew)
    path = tmp_path / "conflict.db"
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        assert box.accept(*first) == "applied"
        assert box.accept(batch, trusted, [{**renew[1], "stream": uid(5)}]) == "quarantine"
        before = state(box)
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        assert state(box) == before
        repeat = box.accept(batch, trusted, [])
        after = state(box)
        print("R1 before/after an empty replay", before, after, repeat)
        assert before == after == {"status": "reconciliation_required", "head": None}

@pytest.mark.parametrize("order", [(0,1),(1,0)])
def test_partial_manifest_dependency_cycle(order):
    """A contains X2 and Y1. B contains Y2 and X1. Only X2 and Y2 arrive."""
    a = group(envelope("A", "X2", "X1", 2), envelope("A", "Y1", stream=uid(4)))
    b = group(envelope("B", "Y2", "Y1", 2, stream=uid(4)), envelope("B", "X1"))
    parts = [a,b]
    with closing(sqlite3.connect(":memory:")) as db:
        box = receiver(db)
        for i in order:
            batch, manifest, rows = packet(*parts[i])
            box.accept(batch, manifest, rows[:1])
        for i in order:
            batch, manifest, _ = packet(*parts[i])
            box.accept(batch, manifest, [])
        before = dict(db.execute("SELECT batch,reason FROM quarantine"))
        assert not db.execute("SELECT * FROM current_head").fetchall()
        for i in order:
            batch, manifest, rows = packet(*parts[i])
            box.accept(batch, manifest, rows[1:])
        after = dict(db.execute("SELECT batch,reason FROM quarantine"))
        print("R2 partial/complete", order, before, after)
        assert before == after == {"A":"causal_cycle", "B":"causal_cycle"}

def test_non_cyclic_partial_manifest_control():
    a = group(envelope("A", "X2", "X1", 2), envelope("A", "Y1", stream=uid(4)))
    b = group(envelope("B", "Z1", stream=uid(5)), envelope("B", "X1"))
    for order in permutations([(0,0), (0,1), (1,0), (1,1)]):
        with closing(sqlite3.connect(":memory:")) as db:
            box = receiver(db)
            for i,j in order:
                batch, manifest, rows = packet(*[a,b][i])
                assert box.accept(batch, manifest, [rows[j]]) in ("pending","applied")
            assert state(box)["head"]["code"] == "X2"
            assert not db.execute("select * from quarantine").fetchall()
