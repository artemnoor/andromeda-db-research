"""Read-only count of direct program links to general competition pools."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main(product):
    data = product / "backend/data/bmstu-2026/data"

    def read(name):
        with (data / (name + ".jsonl")).open(encoding="utf-8-sig") as src:
            for line in src:
                yield json.loads(line)

    pools = {p["external_key"]: p for p in read("competition_pools")
             if p["quota_type"] == "general_competition"}
    offers = {o["external_key"]: o["educational_program_key"]
              for o in read("program_offerings") if o["educational_program_key"]}
    seen = defaultdict(set)
    for edge in read("relationships"):
        if edge["relation_type"] != "offering_competes_in_pool":
            continue
        key = edge["target_key"]
        program = offers.get(edge["source_key"])
        if program and key in pools:
            seen[program, pools[key]["funding_type"]].add(key)
    counts = {
        "general_pools": len(pools),
        "zero": sum(p["places"] == 0 for p in pools.values()),
        "null": sum(p["places"] is None for p in pools.values()),
        "offers_with_program": len(offers),
        "distinct_pools_per_program_and_funding": dict(Counter(map(len, seen.values()))),
        "direct_zero_by_funding": dict(Counter(f for (_, f), keys in seen.items()
                                                for key in keys if pools[key]["places"] == 0)),
    }
    print(json.dumps(counts, sort_keys=True))
    expected = (254, 24, 0, 106, {1: 212}, {"budget": 2, "paid": 14})
    if tuple(counts.values()) != expected:
        raise SystemExit("Recheck the release and source coverage")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
