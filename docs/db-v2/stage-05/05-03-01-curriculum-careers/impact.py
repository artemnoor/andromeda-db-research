"""Measure whole-matrix vs scoped recomputation on actual normalized editions."""
import argparse
from pathlib import Path
from statistics import median
from time import perf_counter

from lab import ROOT, load, read_json, write_json
from model import digest, evaluate, project


def run(pairs, catalog):
    roles = catalog["requirements"]
    rules = catalog["teaching"]
    selected = next(p for p in pairs if p[0]["document"] == "nn-pip-plan-2025")
    changed = next(c for c in rules if c["plan"] == selected[0]["document"] and c["function"] == "В/03.4")
    requirement = next(r for r in roles if digest(r) == changed["requirement_key"])
    updated = [dict(r, outcome=r["outcome"]+" [synthetic late annotation]") if r == changed else r for r in rules]
    initial = project(pairs, rules, roles, "career-skills-v1")
    key = (selected[0]["id"], digest(requirement))
    # Stable row grouping by edition/requirement permits alternative paths to the same requirement.
    index = {(r["edition"], digest(r["requirement"])): [] for r in initial}
    for r in initial:
        index[r["edition"], digest(r["requirement"])].append(r)
    per_trial = []
    for _ in range(25):
        start = perf_counter()
        full = project(pairs, updated, roles, "career-skills-v1")
        bulk_ms = (perf_counter()-start)*1000
        start = perf_counter()
        revised = dict(index)
        revised[key] = evaluate(selected[0], updated, [requirement], "career-skills-v1")
        incremental = [x for group in revised.values() for x in group]
        scoped_ms = (perf_counter()-start)*1000
        assert incremental == full
        per_trial.append((bulk_ms, scoped_ms))
    recalculated_taxonomy = project(pairs, rules, roles, "career-skills-v2")
    old_role = {(r["edition"], r["requirement"]["role"], r["requirement"]["function"])
                for r in initial}
    changed_status = sum(a["state"] != b["state"] for a,b in zip(initial, recalculated_taxonomy, strict=True))
    assert changed_status == 0
    return dict(pairs=len(pairs), requirements=len(roles), baseline_paths=len(initial), indexed_pairs=len(index),
                same_semantics=True, affected_pairs_for_content=1, baseline_pairs=len(old_role),
                full_median_ms=round(median(t[0] for t in per_trial), 4),
                scoped_median_ms=round(median(t[1] for t in per_trial), 4), repetitions=len(per_trial),
                content_paths_changed=sum(a["identity"] != b["identity"] for a,b in zip(initial,full,strict=True)),
                taxonomy_paths_invalidated=sum(a["identity"] != b["identity"] for a,b in zip(initial,recalculated_taxonomy,strict=True)),
                taxonomy_changed_match_status_count=changed_status, old_view_digest=digest(initial),
                new_view_digest=digest(full))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    links = read_json(ROOT / "data/career.json")
    links["teaching"] += read_json(ROOT / "data/control-career.json")
    write_json(args.out, run(load(args.raw, True), links))
