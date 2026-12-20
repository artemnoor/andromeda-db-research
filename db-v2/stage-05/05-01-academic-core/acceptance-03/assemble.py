"""Join already checked comparisons without editing a checkout or re-running a DB.

See the verification guide. The main and repeat inputs are separate two-job
reductions. Keeping main outside balanced.json avoids two independently editable
copies of the benchmark in one report.
"""

import argparse
import json
from pathlib import Path

from inventory import BASE, PUBLISHED_12, REVISION
from run import SEED, private_directory
from verify_pack import BASE_RESEARCH, baseline_metadata, read


def subset(path, names):
    return {name: read(path / f"{name}.json") for name in names}


def assemble(base1, main, repeat, base2, registry_old, registry_new):
    left, right = read(base1), read(base2)
    a, b = [subset(p, ("benchmark", "large", "run")) for p in (main, repeat)]
    if base1.samefile(base2) or main.samefile(repeat):
        raise ValueError("use distinct samples")
    run = a["run"]
    assert left["run"] == right["run"] == baseline_metadata(run["research"])
    assert run == b["run"] and run["working"] is False
    assert run["jobs"] == ["bench", "large"] and run["seed"] == SEED
    for series, schema in (
        (left, "0011_hardening"),
        (a, REVISION),
        (b, REVISION),
        (right, "0011_hardening"),
    ):
        bench = series["benchmark"]
        assert bench["schema"] == schema and bench["postgres"] == "16.12"
        assert bench["digest"] == left["benchmark"]["digest"]
        assert series["large"]["validations"] == left["large"]["validations"]
    balanced = {
        "order": ["base1", "main", "repeat", "base2"],
        "product_0011": BASE,
        "research_0011": BASE_RESEARCH,
        "base1": left,
        "base2": right,
        "repeat": b,
    }
    registry = {}
    for folder, version, product in (
        (registry_old, "0012", PUBLISHED_12),
        (registry_new, "0017", run["product"]),
    ):
        record = subset(folder, ("run", "checks", "registry"))
        assert record["run"] == {**run, "jobs": ["registry"], "product": product}
        assert record["checks"]["registry"]["tests"] == ["test_paired_registry"]
        samples = record["registry"]["samples"]
        assert [s["kinds"] for s in samples] == [1, 32, 64, 128, 256]
        assert all(s["verified"] == 128 for s in samples)
        registry[version] = record
    return {"balanced": balanced, "registry-alone": registry}


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    for name in (
        "base1",
        "main",
        "repeat",
        "base2",
        "registry_old",
        "registry_new",
        "output",
    ):
        cli.add_argument(name, type=Path)
    args = vars(cli.parse_args())
    output = private_directory(args.pop("output").resolve())
    results = assemble(**args)
    files = {
        output / f"{name}.json": json.dumps(value, indent=2, allow_nan=False) + "\n"
        for name, value in results.items()
    }
    if any(f.exists() for f in files):
        raise FileExistsError("Choose new output files")
    for path, contents in files.items():
        with path.open("x", encoding="utf-8", newline="\n") as dest:
            dest.write(contents)
        print(path.name)


if __name__ == "__main__":
    main()
