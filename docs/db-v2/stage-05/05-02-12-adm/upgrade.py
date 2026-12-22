"""Create and reopen SQLite files with the actual installed SDK versions."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from andromeda_db2 import __version__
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


def partial(box, value, index=0):
    return box.accept(value[0], value[1], value[2][index : index + 1])


def retry(box, value):
    return box.accept(*value[:2], [])


def receipts(db):
    return db.execute(
        "SELECT recipient,batch,manifest FROM processed ORDER BY 1,2"
    ).fetchall()


def read(box, stream=STREAM):
    return box.head(OWNER, CAMPAIGN, stream)


def dev7(path):
    assert __version__ == "0.3.0.dev7" and not path.exists()
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        assert [
            box.accept(*packet(event))
            for event in (
                envelope("root", "first"),
                envelope("back", "change", "first", 2, 0),
            )
        ] == ["applied", "applied"]
        assert box.accept(*competing()) == "quarantine"
        assert not db.execute("SELECT * FROM part WHERE batch='other'").fetchall()
        assert len(receipts(db)) == 2


def competing():
    return packet(
        *group(
            envelope("other", "disputed", "first", 2),
            envelope("other", "joint", owner=uid(4)),
        )
    )


def dev8(path):
    assert __version__ == "0.3.0.dev8" and not path.exists()
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        assert (
            box.accept(*packet(envelope("idle", "independent", stream=uid(5))))
            == "applied"
        )
        assert partial(box, cycle()[0]) == partial(box, cycle()[1]) == "pending"
        part = recovery()
        damaged = {OWNER: {**part[1][OWNER], "restoreB": "not-a-digest"}}
        assert box.accept(part[0], damaged, part[2][:1]) == "pending"
        assert (
            retry(box, ("spurious", {OWNER: {"independent": "not-a-digest"}}, []))
            == "quarantine"
        )
        assert read(box, uid(5))["head"] is None
        assert len(receipts(db)) == 1


def cycle():
    return (
        packet(
            *group(envelope("a", "X2", "X1", 2), envelope("a", "Y1", stream=uid(4)))
        ),
        packet(
            *group(envelope("b", "Y2", "Y1", 2, stream=uid(4)), envelope("b", "X1"))
        ),
    )


def recovery():
    return packet(
        *group(
            envelope("restore", "restoreA", stream=uid(6)),
            envelope("restore", "restoreB", stream=uid(7)),
        )
    )


def upgrade(v7, v8):
    assert __version__ == "0.3.0.dev9"
    for path in (v7, v8):
        with closing(sqlite3.connect(path)) as db:
            prior = receipts(db)
            box = receiver(db)
            assert receipts(db) == prior
            if path == v7:
                value = competing()
                assert read(box) == {"status": "reconciliation_required", "head": None}
                assert retry(box, value) == partial(box, value, 1) == "quarantine"
                assert read(box)["head"] is None
                assert partial(box, value) == "quarantine"
                assert read(box)["head"]["code"] == "first"
                assert receipts(db) == prior
            else:
                assert dict(db.execute("SELECT batch,reason FROM quarantine")) == {
                    "a": "causal_cycle",
                    "b": "causal_cycle",
                }
                assert read(box, uid(5))["head"]["code"] == "independent"
                assert db.execute(
                    "SELECT verified FROM part WHERE batch='restore'"
                ).fetchone() == (0,)
                assert partial(box, recovery(), 1) == "applied"
                assert read(box, uid(6))["head"]["code"] == "restoreA"
                assert read(box, uid(7))["head"]["code"] == "restoreB"
                assert all(row in receipts(db) for row in prior)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            receiver(db)
    print(
        json.dumps(
            {
                "sdk": __version__,
                "dev7": "two receipts and unresolved partial dispute",
                "dev8": "partial cycle, invalid index, restored ready and reverified archived bytes",
                "read_only_restart": True,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    phase, directory = sys.argv[1:]
    paths = [Path(directory).resolve() / f"dev{version}.sqlite" for version in (7, 8)]
    if phase == "create-dev7":
        dev7(paths[0])
    elif phase == "create-dev8":
        dev8(paths[1])
    else:
        assert phase == "verify-dev9"
        upgrade(*paths)
