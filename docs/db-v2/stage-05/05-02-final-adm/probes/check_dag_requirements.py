"""Compare the R2b classifier with independent transitive closure on 2,048 DAGs.

Put backend/db_v2 and backend/db_v2/tests on PYTHONPATH before running.
"""
from itertools import combinations

from andromeda_db2.adm.delivery import _delivery_order
from test_adm_delivery import envelope, group, packet, uid

nodes = range(4)
edges = list(combinations(nodes, 2))
count = 0
for mask in range(1 << len(edges)):
    links = [(i, j, k) for k, (i, j) in enumerate(edges) if mask & (1 << k)]
    closure = {i: {i} for i in nodes}
    for i in reversed(nodes):
        for x, y, _ in links:
            if x == i:
                closure[i].update(closure[y])

    for mask2 in range(1 << len(nodes)):
        marked = {i for i in nodes if mask2 & (1 << i)}
        expected = {
            str(i): "invalid_chain" for i in nodes if len(marked & closure[i]) >= 2
        }
        claims = [
            [envelope(str(i), f"extra{i}", stream=uid(20 + i))] for i in nodes
        ]
        for i in marked:
            claims[i].append(
                envelope(str(i), f"claim{i}", "P", 2, stream=uid(100 + i))
            )
        for i, j, k in links:
            claims[j].append(envelope(str(j), f"ancestor{k}", stream=uid(30 + k)))
            claims[i].append(
                envelope(str(i), f"later{k}", f"ancestor{k}", 2, stream=uid(30 + k))
            )

        packets = [packet(*group(*rows)) for rows in claims]
        manifests = {key: {"index": index} for key, index, _ in packets}
        for partial in (True, False):
            bodies = {
                key: [row for row in rows if not partial or row["sequence"] == 2]
                for key, _, rows in packets
            }
            problems = {}
            _delivery_order(bodies, manifests, problems)
            assert problems == expected, (mask, mask2, partial, expected, problems)
            count += 1

print(f"PASS {count} independent DAG variants including independently applicable branches")
