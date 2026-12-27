"""Record the exact table manifest for every comparison in the frozen SDK stress test."""

import json
import sys
from hashlib import sha256
from pathlib import Path
from runpy import run_path

RELEASE = run_path(str(Path(__file__).resolve().parent / "release_contract.py"))[
    "RELEASE"
]
HERE = Path(__file__).resolve().parent
LAB = HERE.parent / "05-03-01-curriculum-careers"
HASH = "914b72b544c2ceedda70b119e5e57bf8acf9bca76a06724ab6dd3103d4909f13"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def main():
    source = LAB / "product_validation.py"
    require(
        sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == HASH,
        "Stress script changed",
    )
    sys.path.insert(0, str(LAB))
    import product_validation as original

    require(
        Path(original.__file__).resolve() == source and "--stress" in sys.argv,
        "Wrong stress runner",
    )
    out = Path(sys.argv[sys.argv.index("--out") + 1])
    target = out.with_name("table-comparisons.json")
    require(not out.exists() and not target.exists(), "Use a clean output directory")
    names = json.loads((HERE / "tables.json").read_bytes())
    require(len(names) == len(set(names)) == RELEASE.tables, "Table list changed")
    observe = original.table_state
    snapshots = []

    def trace(db):
        # Observe the returned value only. The original code compares the full
        # materialized dicts including counts and sorted row checksums.
        state = observe(db)
        require(sorted(state) == names, "Unexpected table identity")
        snapshots.append(sha256(json.dumps(state, sort_keys=True).encode()).hexdigest())
        return state

    original.table_state = trace
    try:
        original.main()
    finally:
        original.table_state = observe
    run = json.loads(out.read_bytes())
    order = []
    for owner, entry in sorted(run["organizations"].items()):
        order.extend((owner, case["document"]) for case in entry["supplies"])
        order.append((owner, None))
    require(
        len(order) == 27 and len(snapshots) == 2 * len(order) + 1,
        "Incomplete stress checkpoints",
    )
    proof = []
    for position, (owner, key) in enumerate(order):
        a, b = snapshots[2 * position : 2 * position + 2]
        require(a == b, "Unexpected rollback/replay mismatch")
        proof.append(
            {
                "organization": owner,
                "document": key,
                "action": "rollback" if key else "restart and concurrent replay",
                "before": a,
                "after": b,
            }
        )
    target.write_text(
        json.dumps(
            {
                "script_sha256": HASH,
                "tables": names,
                "comparisons": proof,
                "tail": snapshots[-1],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
