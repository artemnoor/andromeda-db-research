"""Run each DB 2.0 test module once and reconcile previously accepted test identities."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET


def run_group(product, out, number, modules):
    group = out/f"group-{number}"
    group.mkdir()
    with (group/"pytest.log").open("wb") as stream:
        return subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
             f"--junitxml={group/'pytest.xml'}", *(str(path) for path in modules)],
            cwd=product, env=dict(os.environ, ANDROMEDA_DB2_TMP=str(group/"pg"), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
            stdout=stream, stderr=subprocess.STDOUT, check=False,
        ).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db2", required=True, type=Path)
    parser.add_argument("--identities", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--groups", type=int, default=4)
    args = parser.parse_args()
    product = args.db2.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    tests = sorted((product/"tests").glob("test_*.py"))
    groups = [tests[i::args.groups] for i in range(args.groups)]
    if not groups or not tests or not all(groups):
        raise SystemExit("test groups must be nonempty")
    with ThreadPoolExecutor(max_workers=args.groups) as pool:
        status = list(pool.map(lambda job: run_group(product,out,*job), enumerate(groups)))
    actual = {}
    module_set = set()
    for i, files in enumerate(groups):
        document = out/f"group-{i}/pytest.xml"
        if not document.exists():
            continue
        module_set.update(p.name for p in files)
        for test in ET.parse(document).iter("testcase"):
            name = tuple(test.get(key) for key in ("classname", "name"))
            if name in actual:
                raise RuntimeError(f"duplicate test identity {name}")
            actual[name] = next((key for key in ("failure","error","skipped") if test.find(key) is not None),"passed")
    accepted = {tuple(test) for test in json.loads(args.identities.read_bytes())["product"]["items"]}
    present = {(*key, result) for key, result in actual.items()}
    missing = sorted(accepted-present)
    failures = sorted((*key,val) for key,val in actual.items() if val!="passed")
    subset = sorted(filename for filename in module_set
                    if re.match("^test_(0513|sdk|m6_provenance_publication|remediation_publication)",filename))
    summary = {"modules": len(module_set), "previous_modules": len(subset), "test_count": len(actual),
               "previous_tests": len(accepted), "preserved_tests": len(accepted)-len(missing),
               "unmatched": missing, "failures": failures, "process_status": status}
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    if missing or failures or any(status) or len(module_set)!=len(tests):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
