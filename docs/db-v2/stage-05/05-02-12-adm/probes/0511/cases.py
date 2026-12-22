"""Additional independent synthetic checks for the 05.2.2 examples and ADM 0023."""
from contextlib import closing
from itertools import permutations, product
import sqlite3
from uuid import UUID
from contract import check_projection, closure, checksum, terminal
from andromeda_db2.adm import Inbox, delivery_manifest, outcome_items

def uid(n):
    return str(UUID(int=n))

owner = uid(1)

def notice(code, parent="root", kind="initial", n=1):
    event = dict(release_code=code, seats=n, predecessor=parent,
                 operation=kind, university=owner)
    return dict(event, checksum=checksum(event))

def envelope(event, seq, batch):
    return dict(batch=uid(batch), campaign=uid(2), stream=uid(3),
                sequence=seq, parts=1, event=event,
                manifest={event['release_code']: event['checksum']})

def delivery(parts, replay=(0,1,2)):
    with closing(sqlite3.connect(":memory:")) as db:
        receiver = Inbox(db, "reader", lambda who, owners: owners == {owner})
        batches = [(part["batch"], delivery_manifest([part])) for part in parts]
        status = [receiver.accept(k, m, [part])
                  for (k, m), part in zip(batches, parts)]
        status += [receiver.accept(*batches[i], []) for i in replay if i < len(batches)]
        counts = {table: db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                  for table in ("current_head", "processed", "quarantine")}
        return status, counts, db.execute("SELECT seq,code,seats FROM current_head").fetchall()

root = notice("first")
back = notice("back", "first", "withdrawal", 0)
baseline = delivery([envelope(back, 2, 20), envelope(root, 1, 10)])
assert baseline[0] == ["pending", "applied", "applied", "duplicate"]
print("ordered recovery control", baseline)
x, y = notice("X", "Y", "event"), notice("Y", "X", "event")
for rows in permutations([envelope(x, 2, 30), envelope(y, 3, 40)]):
    print("cycle in two pending batches", delivery(rows))
try:
    terminal([x, y], owner, {"X", "Y"})
except ValueError as exc:
    print("complete cycle reference", exc)
else:
    raise AssertionError("complete cycle unexpectedly accepted")
alternative = notice("alt", "first", "application")
for order in ((0,1,2),(1,0,2)):
    print("two successors before predecessor", order, delivery([envelope(back, 2, 20),
        envelope(alternative, 2, 50), envelope(root, 1, 10)],order))
for shape in (list, iter):
    items = outcome_items(shape([root, back]), owner, uid(7), uid(8), {"first","back"})
    print("SDK items",shape.__name__,len(items))
    edges = [{1,2},{2,3},{3,4},{5,6}]
    wrong = sum(closure({4}, shape(order)) != {1,2,3,4} for order in permutations(edges))
    print("closure", shape.__name__, wrong, "errors out of 24")
    print("codes",shape.__name__,terminal([root],owner,shape(["first"])))
count = 0
for scores in product((0,45,46,47,100,None), repeat=3):
    for consent in [False,True,None]:
        facts = [(1,1,1,10,20,consent,scores)]
        plan = []
        expected = "verified"
        if consent is None or (consent and None in scores):
            expected = "input_gap"
        elif consent and all(score >= 46 for score in scores):
            plan = [(1,1,1,10,20,sum(scores))]
        assert check_projection(facts,plan) == expected
        count += 1
print("fixed policy controls", count)
facts = [(1,1,1,10,20,True,(46,46,46))]
print("wrong ID type",check_projection(facts,[(True,1,1,10,20,138)]))
print("missing basis",check_projection([(1,1,None,10,20,True,(46,46,46))],
                                        [(1,1,None,10,20,138)]))
