"""Cross-version restart using a physical SQLite file created by the actual dev7 SDK."""
from contextlib import closing
from pathlib import Path
import sys, sqlite3
from test_adm_delivery import CAMPAIGN, OWNER, STREAM, envelope, group, packet, receiver, uid
from andromeda_db2 import __version__

root = packet(envelope("init", "first"))
choice = packet(envelope("choice", "change", "first", 2, 0))
other = packet(*group(envelope("other","disputed","first",2,1),
                      envelope("other","joint",owner=uid(4))))
stage, directory = sys.argv[1:]
dbfile = Path(directory)/"legacy.sqlite"
def read(box):
    return box.head(OWNER, CAMPAIGN, STREAM)
if stage=="old":
    assert __version__=="0.3.0.dev7" and not dbfile.exists()
    with closing(sqlite3.connect(dbfile)) as db:
        box=receiver(db)
        assert box.accept(*root)=="applied"
        assert box.accept(*choice)=="applied"
        assert box.accept(*other)=="quarantine"
        assert not db.execute("SELECT * FROM part WHERE batch='other'").fetchall()
        assert db.execute("select count(*) from processed").fetchone()==(2,)
        print(__version__, 'actual conflict, missing bodies, 2 receipts')
else:
    assert __version__=="0.3.0.dev8" and dbfile.exists()
    with closing(sqlite3.connect(dbfile)) as db:
        before=db.execute("select batch,manifest from processed order by batch").fetchall()
        box=receiver(db)
        assert read(box)=={"status":"reconciliation_required","head":None}
        assert box.accept(*other[:2],[])=="quarantine"
        assert box.accept(*other[:2],other[2][1:])=="quarantine"
        assert read(box)=={"status":"reconciliation_required","head":None}
    with closing(sqlite3.connect(dbfile)) as db:
        box=receiver(db)
        assert read(box)=={"status":"reconciliation_required","head":None}
        assert box.accept(*other[:2],other[2][:1])=="quarantine"
        assert read(box)=={"status":"reconciliation_required","head":{"sequence":1,"code":"first","seats":1}}
        assert db.execute("select batch,manifest from processed order by batch").fetchall()==before
        print(__version__, 'opaque through partial delivery and restart, recovered prefix, unchanged receipts')
