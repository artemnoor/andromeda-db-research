"""Two owners, six separate deliveries, all 6! orders. Real SQLite, synthetic facts."""
from contextlib import closing
from itertools import permutations
import sqlite3
from test_adm_delivery import CAMPAIGN, OWNER, STREAM, envelope, group, packet, receiver, uid
def partial(batch, a, b):
    key, manifest, rows = packet(*group(a,b))
    return [(key,manifest,[row]) for row in rows]
second=uid(4)
roots=partial("roots",envelope("roots","A1"),envelope("roots","B1",owner=second))
joint=partial("joint",envelope("joint","A2","A1",2,0),envelope("joint","B2","B1",2,0,owner=second))
fork=packet(envelope("alternative","A2-OTHER","A1",2,1))
child=packet(envelope("child","B3","B2",3,1,owner=second))
inputs=[*roots,*joint,fork,child]
for count,order in enumerate(permutations(range(6)),1):
    with closing(sqlite3.connect(":memory:")) as db:
        box=receiver(db)
        for i in order:
            box.accept(*inputs[i])
        for owner,code in [(OWNER,"A1"),(second,"B1")]:
            result=box.head(owner,CAMPAIGN,STREAM)
            assert result=={"status":"reconciliation_required","head":{"sequence":1,"code":code,"seats":1}},(order,result)
        reasons=dict(db.execute("SELECT batch,reason FROM quarantine"))
        assert reasons=={"joint":"fork","alternative":"fork","child":"disputed_predecessor"},(order,reasons)
        assert db.execute("SELECT COUNT(*) FROM processed WHERE batch='roots'").fetchone()==(1,)
print(count, "orders with partial delivery across owners: identical safe prefix and quarantine")
