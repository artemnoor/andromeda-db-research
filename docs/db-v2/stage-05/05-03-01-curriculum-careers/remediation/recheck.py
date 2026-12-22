"""Reproduce the original freeze, current user queries, and test-set comparison."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from adapters import extract
from lab import ROOT, documents, load, read_json, source_file, verify, write_json
from model import digest

RUDN_FREEZE = "dec2e92e754961ad223ac2606e04aeadc00ad6b5"
FIRST_TUSUR_FREEZE = "2924704031b9f1405fc8eb581edb689e8a51c89e"


def frozen_extract(research, sha, doc, path, adapters):
    stage = ROOT.relative_to(research)
    with tempfile.TemporaryDirectory(prefix="stage0531-frozen-code-") as directory:
        root = Path(directory)
        for name in ("adapters.py", "model.py", "rudn_adapter.py", "tsu_adapter.py"):
            process = subprocess.run(["git", "-C", str(research), "show", f"{sha}:{stage.as_posix()}/{name}"],
                                     capture_output=True, check=False)
            if process.returncode == 0:
                (root/name).write_bytes(process.stdout)
            elif name in {"adapters.py","model.py"}:
                raise RuntimeError(f"mandatory frozen module missing: {name}")
        code = """
from adapters import extract
from model import digest
from pathlib import Path
from collections import Counter
from time import perf_counter
import json,sys
doc = json.loads(sys.argv[1])
path = Path(sys.argv[2])
output = {}
for adapter in sys.argv[3:]:
    start = perf_counter()
    try:
        rows = extract(path, dict(doc, adapter=adapter))
        result = dict(rows=dict(Counter(r['category'] for r in rows)), digest=digest(rows))
    except Exception as error:
        result = dict(error=type(error).__name__)
    output[adapter] = dict(result, machine_ms=round((perf_counter()-start)*1000,3))
print(json.dumps(output,ensure_ascii=False))
"""
        output = subprocess.check_output([sys.executable, "-X", "utf8", "-c", code,
                                          json.dumps(doc), str(path), *adapters], cwd=root)
    return json.loads(output)


def rudn_history(research, raw):
    doc = next(d for d in documents(True) if d["id"] == "rudn-pi-plan-2025")
    path = verify(source_file(raw, doc), doc)
    frozen = frozen_extract(research, RUDN_FREEZE, doc, path, ("plx", "bmstu_pdf", "itmo_grid"))
    extra = read_json(ROOT/"data/extra-check-source.json")
    results = {}
    for d in (doc, extra):
        rows = extract(verify(source_file(raw, d), d), d)
        results[d["id"]] = dict(rows=dict(Counter(r["category"] for r in rows)), sha256=d["sha256"],
                                control_occurrences=sum(bool(t["controls"]) for row in rows for t in row.get("terms", [])),
                                digest=digest(rows))
    if (frozen["plx"].get("error") != "InvalidFileException"
            or frozen["itmo_grid"].get("error") != "InvalidFileException"
            or frozen["bmstu_pdf"].get("rows") != {"excluded_page": 4}
            or [r["rows"]["item"] for r in results.values()] != [85,88]):
        raise RuntimeError("RUDN replay disagrees with primary frozen and current evidence")
    return {"frozen_sha": RUDN_FREEZE, "frozen": frozen, "adapted": results}


def user_queries(raw, new_raw):
    edition, rows = load(raw, True, {"nn-rpis-plan-2025"})[0]
    coordinates = {n: next(r["locator"] for r in rows if r["locator"].startswith(f"План!A{n}:"))
                   for n in (63,66,67,71)}
    groups = {r["choice"]:[r["locator"]] for r in rows if r["locator"] in [coordinates[63], coordinates[71]]}
    routes = {}
    with tempfile.TemporaryDirectory(prefix="stage0531-cli-") as directory:
        path = Path(directory)

        def ask(options, filename, request=None):
            result = path/(filename+".json")
            command = [sys.executable, "-X", "utf8", str(ROOT/"lab.py"), "--raw", str(raw), "--control",
                       "--output", str(result), *options]
            if new_raw:
                command += ["--new-raw", str(new_raw)]
            if request is not None:
                selection = path/(filename+"-selection.json")
                write_json(selection, request)
                command += ["--selection", str(selection)]
            subprocess.run(command, check=True, capture_output=True)
            data = read_json(result)
            return {"career": data["career"], "route_status": [r["status"] for r in data.get("routes", [])],
                    "excluded": [x for r in data.get("routes", []) for x in r["excluded"]]}

        for tag, indices in (("mobile",[66]),("java",[67]),("both",[66,67])):
            request = dict(document=edition["document"], cohort=edition["cohort"], edition=edition["id"],
                           selection=dict(groups, **{"Б1.В.ДВ.02": [coordinates[n] for n in indices]}))
            base = ["--plan", edition["document"], "--cohort", "2025"]
            forward = ask(base+["--program", "nn-rpis"], tag+"-forward", request)
            reverse = ask(base+["--role","system_analyst"], tag+"-reverse", request)
            if ([r for r in forward["career"] if r["requirement"]["role"]=="system_analyst"] != reverse["career"]
                    or forward["route_status"] != reverse["route_status"]):
                raise RuntimeError("reverse and forward route disagree")
            routes[tag] = dict(forward=forward, reverse=reverse)
        historical_roles = {
            "programmer": ("nn-pip-plan-2025", "bm-pe-plan-2026", "rudn-pi-plan-2025"),
            "system_analyst": ("nn-rpis-plan-2025",),
            "chemical_lab": ("nn-chem-plan-2025",),
        }
        roles = {role:ask(["--plan",*plans,"--role",role],role)["career"]
                 for role,plans in historical_roles.items()}
        if new_raw is not None:
            roles["new_tusur"] = ask(["--plan","tusur-pe-2023","--program","tusur-pe"],"tusur")["career"]
    return {"routes":routes,"roles":roles}


def test_set(file):
    rows = [(p.get("classname"),p.get("name"),"skipped" if p.find("skipped") is not None else
             "failed" if p.find("failure") is not None or p.find("error") is not None else "passed")
            for p in ElementTree.parse(file).iter("testcase")]
    return {"tests":len(rows), "modules":len({p[0] for p in rows}), "by_status":dict(Counter(p[2] for p in rows)),
            "identity_digest":digest(sorted((p[0],p[1]) for p in rows)), "items":sorted(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research",type=Path,required=True)
    parser.add_argument("--raw",type=Path,required=True)
    parser.add_argument("--new-raw",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--original-product-xml",type=Path)
    parser.add_argument("--product-xml",type=Path)
    parser.add_argument("--original-research-xml",type=Path)
    parser.add_argument("--research-xml",type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    write_json(args.out/"rudn-freeze.json",rudn_history(args.research.resolve(),args.raw))
    write_json(args.out/"user-queries.json",user_queries(args.raw,args.new_raw))
    if args.new_raw:
        doc = next(d for d in documents(True,True) if d["id"] == "tusur-pe-2023")
        p = verify(source_file(args.new_raw,doc),doc)
        write_json(args.out/"tusur-first-freeze.json",frozen_extract(args.research.resolve(), FIRST_TUSUR_FREEZE,
            doc,p,("plx","itmo_grid","bmstu_pdf","tsu_pdf","rudn_pdf")))
    if args.product_xml and args.original_product_xml and args.research_xml and args.original_research_xml:
        product, original_product = test_set(args.product_xml), test_set(args.original_product_xml)
        research, original_research = test_set(args.research_xml), test_set(args.original_research_xml)
        initial = {tuple(p) for p in original_research["items"]}
        fixed = {tuple(p) for p in research["items"]}
        if (product != original_product or product["by_status"] != {"passed": 338}
                or not initial <= fixed or set(research["by_status"]) != {"passed"}):
            raise RuntimeError("unexpected test-set difference")
        write_json(args.out/"test-identities.json",{
            "product": product, "research": research, "preserved_research": len(initial),
            "new_research": sorted(fixed-initial)})


if __name__ == "__main__":
    main()
