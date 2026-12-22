"""Verify independent source transcription and all incremental scenarios."""
import argparse
from pathlib import Path

from audit import audit
from impact import run
from lab import load, reviewed, write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pairs = load(args.raw, True)
    ledger = reviewed(args.raw, True)
    checking = audit(pairs, ledger)
    write_json(args.out / "audit.json", checking)
    write_json(args.out / "impact.json", run(pairs, ledger, args.raw))
    if (checking["legacy"]["mismatches"] or checking["blind"]["deviations"]
            or any(m["status"] == "mismatch" for r in checking["totals"] for m in r["metrics"].values())):
        raise SystemExit("Unresolved verification deviations; see audit.json")


if __name__ == "__main__":
    main()
