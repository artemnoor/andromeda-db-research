"""Reproduce the successor reservation in the unmodified revision 8 lab."""

import sys
from pathlib import Path

PG = Path(__file__).resolve().parent.parent / "05-02-01-admission" / "postgres"
sys.path.insert(0, str(PG))
import release as lab
import run
import shared


def reproduce():
    with run.laboratory() as (_, connect), connect() as db, connect() as client:
        for c in (db, client):
            c.execute("set jit=off")
            c.execute("set search_path=allocation,pg_catalog")
        shared.setup(db)
        for name in ("constraints", "debit", "ledger", "release"):
            db.execute((PG / (name + ".sql")).read_text(encoding="utf8"))
        lab.seed(db, 920, (0, 1, 0))
        lab.l.roles(client, "intake6")
        lab.d.send(
            client,
            lab.d.packet(920, "portal", 1, "X", "E", {"consent": False, "vc": 0}),
            "applied",
        )
        lab.l.roles(client, "release8")
        assert lab.submit(client, lab.l.prepare(db, 920)) == "published"
        lab.l.roles(client, "correction7")
        assert lab.move(client, 920, 921) == "prepared"
        lab.l.roles(client, "intake6")
        lab.d.send(
            client,
            lab.d.packet(920, "portal", 2, "X", "F", {"consent": False, "vc": 0}),
            "review_after_close",
        )
        lab.l.roles(client, "release8")
        assert lab.submit(client, lab.l.prepare(db, 921)) == "source_changed"
        lab.l.roles(client, "registrar7")
        result = run.scalar(
            client,
            """select allocation.withdraw8(
            920,922,1,'2026-08-01 11:00Z','signed test')""",
        )
        assert result == "conflict" and lab.active(db, 920) == [(1, 2)]
        print("revision 8: source_changed -> withdrawal conflict, occupied=1")


if __name__ == "__main__":
    reproduce()
