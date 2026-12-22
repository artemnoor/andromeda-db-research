"""Run a new plan from the control university after adaptation."""
import argparse
from pathlib import Path
from time import perf_counter

from lab import ROOT, fetch, read_json, source_file, summarize, verify, write_json
from model import editions
from rudn_adapter import rudn_pdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    doc = read_json(ROOT / "data/extra-check-source.json")
    if args.fetch and (failures := fetch(args.raw, [doc])):
        raise SystemExit(failures)
    path = verify(source_file(args.raw, doc), doc)
    start = perf_counter()
    rows = rudn_pdf(path, doc)
    program = {"id": doc["program"], "organization": "rudn", "level": "bachelor", "code": "02.03.02"}
    summary = summarize(list(editions(program, doc, rows)))[0]
    summary["extract_ms"] = round((perf_counter()-start)*1000,3)
    write_json(args.out, summary)


if __name__ == "__main__":
    main()
