"""Additional independent synthetic delivery probes. Run on DB2 source or installed dev9."""
from contextlib import closing
import gzip
import io
import json
import sqlite3

import pytest
from test_adm_delivery import CAMPAIGN, OWNER, STREAM, envelope, group, packet, receiver, uid


def inspect(box):
    return box.head(OWNER, CAMPAIGN, STREAM)


@pytest.mark.parametrize("decoder", ["json", "gzip"])
def test_failed_decoder_persists_trusted_conflict(tmp_path, decoder):
    first = packet(envelope("init", "first"))
    renew = packet(*group(envelope("renew", "first", seats=0),
                          envelope("renew", "peer", owner=uid(4))))
    def read_rows():
        yield renew[2][1]
        if decoder == "json":
            json.loads("[")
        else:
            gzip.decompress(gzip.compress(b"[]")[:-1])

    path = tmp_path / "conflict.db"
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        assert box.accept(*first) == "applied"
        try:
            status = box.accept(*renew[:2], read_rows())
        except EOFError as exc:
            status = type(exc).__name__

    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        before = inspect(box)
        retained = db.execute("SELECT COUNT(*) FROM received WHERE batch='renew'").fetchone()[0]
        valid_part = db.execute("SELECT COUNT(*) FROM part WHERE batch='renew' AND verified").fetchone()[0]
        assert box.accept(*renew[:2], []) == "quarantine"
        after = inspect(box)
        print(decoder, status, "manifest and valid part", retained, valid_part, before, after)
        assert before == after == {"status":"reconciliation_required", "head":None}
        assert retained == valid_part == 1
        assert db.execute("SELECT COUNT(*) FROM processed").fetchone()[0] == 1


@pytest.mark.parametrize("index_first", [False, True])
def test_one_atomic_batch_cannot_use_same_parent_in_two_streams(tmp_path, index_first):
    parent = packet(envelope("parent", "P"))
    child = packet(*group(envelope("child", "X2", "P", 2),
                          envelope("child", "Y2", "P", 2, stream=uid(4))))
    path = tmp_path / "two-scopes.db"
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        index = (*parent[:2], [])
        for value in ([index,child] if index_first else [child,index]):
            box.accept(*value)
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        status = box.accept(*child[:2], [])
        before = dict(db.execute("SELECT batch,reason FROM quarantine"))
        assert not db.execute("SELECT 1 FROM current_head").fetchall()
        box.accept(*parent)
        after = dict(db.execute("SELECT batch,reason FROM quarantine"))
        print("same owner", index_first, status, before, after)
        assert "child" in before and status == "quarantine"
        assert not db.execute("SELECT 1 FROM processed WHERE batch='child'").fetchall()


def test_parent_codes_can_repeat_across_owners():
    parent = packet(*group(envelope("parent","P"),envelope("parent","P",owner=uid(4))))
    child = packet(*group(envelope("child","X2","P",2),
                          envelope("child","Y2","P",2,owner=uid(4))))
    with closing(sqlite3.connect(":memory:")) as db:
        box = receiver(db)
        assert box.accept(*parent[:2], []) == "pending"
        assert box.accept(*child) == "pending"
        assert box.accept(*parent) == "applied"
        assert db.execute("SELECT COUNT(*) FROM current_head WHERE seq=2").fetchone()[0] == 2
        assert not db.execute("SELECT 1 FROM quarantine").fetchall()
