"""Cross-check partial multi-stream batch ordering against an independent reachability table."""
from itertools import permutations
from andromeda_db2.adm.delivery import _delivery_order
from test_adm_delivery import envelope, group, packet, uid

edges = list(permutations(range(4),2))
def check(mask):
    reach = [[False]*4 for _ in range(4)]
    claims = [[envelope(str(i), f"extra{i}", stream=uid(20+i))] for i in range(4)]
    for k,(i,j) in enumerate(edges):
        if not (mask & 1<<k): continue
        reach[i][j] = True
        claims[j].append(envelope(str(j), f"ancestor{k}",stream=uid(30+k)))
        claims[i].append(envelope(str(i), f"later{k}", f"ancestor{k}", 2, stream=uid(30+k)))
    for k in range(4):
        for i,j in [(i,j) for i in range(4) for j in range(4)]:
            reach[i][j] |= reach[i][k] and reach[k][j]
    expected = {}
    for i in range(4):
        if reach[i][i]: expected[str(i)] = "causal_cycle"
        elif any(reach[i][j] and reach[j][j] for j in range(4)):
            expected[str(i)] = "disputed_predecessor"
    packets=[packet(*group(*rows)) for rows in claims]
    manifests={key:{"index":index} for key,index,_ in packets}
    for partial in (True,False):
        bodies={key:[row for row in rows if not partial or row["sequence"] == 2] for key,_,rows in packets}
        problems={}
        order=_delivery_order(bodies,manifests,problems)
        assert problems==expected,(mask,partial,expected,problems)
        for i,j in edges:
            if reach[i][j] and str(i) not in expected:
                assert order.index(str(j)) < order.index(str(i))

for mask in range(2**len(edges)):
    check(mask)
print('PASS: 4096 directed graphs without self-loops, both partial and complete = 8192 checks')
