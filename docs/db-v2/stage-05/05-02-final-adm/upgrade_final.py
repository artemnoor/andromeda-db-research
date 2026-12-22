"""Exercise physical queues made by the installed ADM dev7, dev8 and dev9 SDKs."""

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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "05-02-12-adm"))
import upgrade as probes


def dev9(path):
    assert __version__ == "0.3.0.dev9" and not path.exists()
    parent = packet(envelope("ancestor", "P"))
    child = packet(
        *group(
            envelope("child", "next", "P", 2),
            envelope("child", "other-next", "P", 2, stream=uid(4)),
        )
    )
    with closing(sqlite3.connect(path)) as db:
        box = receiver(db)
        assert (
            box.accept(*packet(envelope("independent", "prior", stream=uid(5))))
            == "applied"
        )
        assert probes.retry(box, parent) == "pending"
        assert box.accept(*child) == "pending"
        assert db.execute("SELECT COUNT(*) FROM quarantine").fetchone() == (0,)
        assert len(probes.receipts(db)) == 1


def dev10(directory):
    assert __version__ == "0.3.0.dev10"
    for version in (7, 8, 9):
        path = directory / f"dev{version}.sqlite"
        with closing(sqlite3.connect(path)) as db:
            historical = probes.receipts(db)
            box = receiver(db)
            assert probes.receipts(db) == historical
            if version == 7:
                value = probes.competing()
                assert probes.read(box)["head"] is None
                assert (
                    probes.retry(box, value)
                    == probes.partial(box, value, 1)
                    == "quarantine"
                )
                assert probes.read(box)["head"] is None
                assert probes.partial(box, value) == "quarantine"
                assert probes.read(box)["head"]["code"] == "first"
                assert probes.receipts(db) == historical
            elif version == 8:
                reasons = dict(db.execute("SELECT batch,reason FROM quarantine"))
                assert reasons == {"a": "causal_cycle", "b": "causal_cycle"}
                assert probes.read(box, uid(5))["head"]["code"] == "independent"
                assert probes.partial(box, probes.recovery(), 1) == "applied"
                assert all(row in probes.receipts(db) for row in historical)
            else:
                assert dict(db.execute("SELECT batch,reason FROM quarantine")) == {
                    "child": "invalid_chain"
                }
                assert (
                    box.head(OWNER, CAMPAIGN, STREAM)["status"]
                    == "reconciliation_required"
                )
                assert probes.read(box, uid(5))["head"]["code"] == "prior"
                assert box.accept(*packet(envelope("ancestor", "P"))) == "applied"
                assert probes.read(box)["head"]["code"] == "P"
                assert all(row in probes.receipts(db) for row in historical)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            receiver(db)
            assert db.execute(
                "SELECT MAX(version) FROM adm_inbox_schema"
            ).fetchone() == (3,)
    print(
        json.dumps(
            {
                "sdk": __version__,
                "physical_upgrade": [7, 8, 9],
                "historical_receipts_preserved": True,
                "read_only_restart": True,
            }
        )
    )


if __name__ == "__main__":
    phase, dirname = sys.argv[1:]
    root = Path(dirname).resolve()
    match phase:
        case "create-dev7":
            probes.dev7(root / "dev7.sqlite")
        case "create-dev8":
            probes.dev8(root / "dev8.sqlite")
        case "create-dev9":
            dev9(root / "dev9.sqlite")
        case "verify-dev10":
            dev10(root)
        case _:
            raise ValueError(f"unknown phase {phase}")
