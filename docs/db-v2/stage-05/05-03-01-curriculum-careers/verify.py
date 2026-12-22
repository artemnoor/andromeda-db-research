"""Run corpus checks and recomputation checks in one deterministic extraction."""
import argparse
from pathlib import Path

from audit import audit
from impact import run
from lab import ROOT, load, read_json, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pairs = load(args.raw, True)
    checking = audit(pairs)
    write_json(args.out / "audit.json", checking)
    links = read_json(ROOT / "data/career.json")
    links["teaching"] += read_json(ROOT / "data/control-career.json")
    write_json(args.out / "impact.json", run(pairs, links))
    if checking["mismatches"] or any(not r["match"] or r["term_errors"] for r in checking["totals"]):
        raise SystemExit("Unresolved verification deviations; see audit.json")


if __name__ == "__main__":
    main()
