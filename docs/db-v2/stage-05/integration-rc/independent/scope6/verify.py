"""Static scope reconciliation plus installed ORM inspection. Never connects to a DB."""

import csv
import hashlib
import json
import re
import runpy
import sys
from collections import Counter, defaultdict
from pathlib import Path

from andromeda_db2 import models
from andromeda_db2.models import Base

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "scope5"
P = Path(sys.argv[1]).resolve()
SDK = P / "backend/db_v2/andromeda_db2"
F = P / "frontend/src/features/prof-test"
baseline = runpy.run_path(str(OLD / "validate.py"))
R = baseline["RESEARCH"]
read = baseline["source"]
rows = baseline["rows"]
check = baseline["check"]


def sha(path):
    return hashlib.sha256(read(path).encode()).hexdigest()


def link(path):
    for root, code in ((P, "P"), (R, "R")):
        if path.is_relative_to(root):
            return code + "/" + path.relative_to(root).as_posix()
    raise ValueError("outside project")


def verify():
    fields, cases = baseline["check_baseline"](P)
    mandatory = {key[4:]: r for key, r in fields.items() if r["mandatory"] == "true"}
    historical = {
        r["source_attribute_id"][4:]: r["verdict"]
        for name in ("mapping", "cautions")
        for r in rows(OLD / (name + ".csv"))
        if r["mandatory"] == "true"
    }
    rest = {key for key, r in mandatory.items() if r["kind"] == "unmapped"}
    scope = {
        key
        for key, r in mandatory.items()
        if r["logical_id"].startswith(("prv.", "car."))
    }
    requested = scope | historical.keys()
    check(len(rest) == 138 and rest <= requested and len(historical) == 101, "coverage")
    check(
        json.loads(read(SDK / "models/schema-contract.json"))["migration_chain"][-1]
        == "0027_review",
        "head",
    )
    sql_files = re.findall(
        r'run_sql\("(\w+\.sql)"\)', read(SDK / "migrations/versions/0027_review.py")
    )
    tables = set()
    functions = set()
    sources = {}
    for sql in sql_files:
        path = SDK / "sql" / sql
        tables.update(re.findall(r"CREATE TABLE ([\w.]+)", read(path)))
        functions.update(re.findall(r"CREATE FUNCTION ([\w.]+)", read(path)))
        sources[link(path)] = sha(path)
    check(tables <= Base.metadata.tables.keys(), "missing ORM table")
    for path in (
        SDK / "models/review.py",
        SDK / "migrations/versions/0027_review.py",
        SDK / "adm/reference/requirement_engine.py",
        SDK / "adm/details.py",
        *[SDK / "sql" / name for name in sql_files],
    ):
        sources[link(path)] = sha(path)
        if "--installed" in sys.argv:
            installed = Path(models.__file__).resolve().parents[1]
            check(
                installed != SDK.resolve()
                and sha(installed / path.relative_to(SDK)) == sha(path),
                "installed mismatch " + path.name,
            )
    new_tests = {}
    for module in (
        "resolution",
        "registry_approval",
        "curriculum_details",
        "adm_details",
    ):
        path = SDK.parent / f"tests/test_{module}.py"
        tests = re.findall(r"^def (test_\w+)\(", read(path), re.MULTILINE)
        check(tests, "missing test module")
        new_tests[link(path)] = tests
    nullable = defaultdict(list)
    for key, row in mandatory.items():
        if row["kind"] in {"same_name", "related"}:
            for field in row["target"].split(";"):
                table, column = field.rsplit(".", 1)
                if Base.metadata.tables[table].c[column].nullable:
                    nullable[key].append(field)
    paths = {
        "stage": baseline["PARITY"] / "components.csv",
        "adm": SDK / "adm/details.py",
        "routes": SDK / "curriculum/routes.py",
        "model": F / "model.ts",
        "session": F / "session.ts",
        "page": F / "prof-test-page.tsx",
    }
    result = {}
    domains = defaultdict(Counter)
    refs = {}
    with (HERE / "review.psv").open(encoding="utf-8", newline="") as stream:
        for i, r in enumerate(csv.DictReader(stream, delimiter="|", strict=True), 2):
            check(len(r) == 5 and all(r.values()), "bad review row")
            status = r["finding"]
            check(
                status
                in [
                    "scoped",
                    "partial",
                    "runtime",
                    "editor",
                    "gap",
                    "registry",
                    "optional",
                    "deferred",
                    "open",
                ],
                "finding",
            )
            file = paths.get(r["source"], SDK / "sql" / (r["source"] + ".sql"))
            lines = read(file).splitlines()
            start = next((n for n, v in enumerate(lines, 1) if r["anchor"] in v), None)
            if not start and "--print" in sys.argv and r["source"] == "page":
                # The newer questionnaire stores step titles next to the version.
                relocated = F / "questionnaire.ts"
                if relocated.is_file() and r["anchor"] in read(relocated):
                    file = relocated
                    start = next(
                        n
                        for n, v in enumerate(read(file).splitlines(), 1)
                        if r["anchor"] in v
                    )
            check(start or "--print" in sys.argv, f"missing anchor at row {i}")
            refs[i] = f"{link(file)}#L{start}" if start else None
            sources[link(file)] = sha(file)
            for key in r["ids"].split():
                check(key in requested and key not in result, "unexpected " + key)
                domain = mandatory[key]["logical_id"].split(".")[0]
                domains[domain][status] += 1
                result[key] = status
    check(result.keys() == requested, "missing " + str(requested - result.keys()))
    contracts = {}
    folder = baseline["STAGE"] / "contracts"
    with (HERE / "contracts.psv").open(encoding="utf-8", newline="") as stream:
        for r in csv.DictReader(stream, delimiter="|", strict=True):
            name = r["contract"]
            path = folder / (name + ".json")
            req = json.loads(read(path))
            check(
                name not in contracts
                and req["contract_id"] == name
                and req["outputs"]
                and r["limit"],
                name,
            )
            unit = paths.get(r["source"], SDK / "sql" / (r["source"] + ".sql"))
            test = SDK.parent / "tests" / ("test_" + r["test_module"] + ".py")
            refs_for_contract = []
            for file, pattern in (
                (
                    unit,
                    r"^(?:def|CREATE (?:OR REPLACE )?FUNCTION) "
                    + re.escape(r["operation"])
                    + r"\(",
                ),
                (test, r"^def test_" + re.escape(r["test"]) + r"\("),
            ):
                hits = [
                    i
                    for i, line in enumerate(read(file).splitlines(), 1)
                    if re.search(pattern, line)
                ]
                check(len(hits) == 1, name + " " + file.name)
                refs_for_contract.append(f"{link(file)}#L{hits[0]}")
            contracts[name] = refs_for_contract
            sources[link(path)] = sha(path)
            sources[link(unit)] = sha(unit)
    check(set(contracts) == {p.stem for p in folder.glob("*.json")}, "contracts")
    sources[link(HERE / "contracts.psv")] = sha(HERE / "contracts.psv")
    api = re.compile(
        r"andromeda_db2\.(?:resolution|extensions\.registry|adm\.details|curriculum\.details)\b|"
        r"\b(?:"
        + "|".join(re.escape(f) for f in functions)
        + r")\b|\b(?:DetailsClient|evaluate_requirements|aggregate_seats)\b"
    )
    matches = []
    for path in (P / "backend/services").rglob("*.py"):
        if not {"tests", "test", ".venv", "build", "dist", "node_modules"}.intersection(
            path.parts
        ):
            hits = sorted(set(api.findall(read(path))))
            if hits:
                matches.append([link(path), hits])
    before = json.loads(read(HERE / "before.json"))
    after = json.loads(read(HERE / "after.json"))
    tree = json.loads(read(HERE / "tree-before.json"))
    check(
        tree["cases"]["missing_one"]["trace"] == ["B", "A", "X"]
        and tree["cases"]["control"]["trace"] == ["A", "B", "X"]
        and all(c["status"] == "eligible" for c in tree["cases"].values()),
        "tree",
    )
    check(
        before["cases"].keys() == after["cases"].keys()
        and after["control"] == "eligible"
        and Counter(after["cases"].values()) == {"indeterminate": 5, "rejected": 1},
        "after",
    )
    recheck = json.loads(read(HERE / "recheck.json"))
    fixed = json.loads(read(HERE / "tree-after.json"))
    check(
        recheck["cases"] == after["cases"]
        and recheck["control"] == "eligible"
        and fixed["sources"] == recheck["sources"]
        and fixed["cases"].keys() == tree["cases"].keys()
        and fixed["cases"]["control"] == tree["cases"]["control"]
        and all(
            item["status"] == "indeterminate"
            for key, item in fixed["cases"].items()
            if key != "control"
        ),
        "recheck",
    )
    for name in (
        "before.json",
        "after.json",
        "tree-before.json",
        "tree-after.json",
        "recheck.json",
        "probe.py",
    ):
        sources[link(HERE / name)] = sha(HERE / name)
    for target in re.findall(r"\]\(([^)]+)\)", read(HERE / "README.md")):
        dest = (HERE / target).resolve()
        check(dest.is_relative_to(R) and dest.exists(), "reference " + target)
    check(
        len(before["cases"]) == 6
        and set(before["cases"].values()) == {"eligible"}
        and before["control"] == "eligible",
        "before",
    )
    sources[link(HERE / "review.psv")] = sha(HERE / "review.psv")
    return {
        "models": 101,
        "attributes": 1203,
        "mandatory": len(mandatory),
        "prior_cases": cases,
        "reviewed": len(result),
        "contracts": contracts,
        "by_domain": domains,
        "parity_unmapped": Counter(result[k] for k in rest),
        "scope5_gap": Counter(result[k] for k, v in historical.items() if v == "gap"),
        "by_finding": Counter(result.values()),
        "nullable_previous": nullable,
        "installed_tables": len(Base.metadata.tables),
        "new_tables": len(tables),
        "new_functions": len(functions),
        "tests_found": new_tests,
        "service_references": sorted(matches),
        "references": refs,
        "sources": sources,
    }


if __name__ == "__main__":
    data = json.dumps(verify(), indent=2, sort_keys=True, ensure_ascii=False)
    if "--print" in sys.argv:
        observation = json.loads(data)
        if observation != json.loads(read(HERE / "evidence.json")):
            observation["review_required"] = (
                "Source delta. Field verdicts describe the original snapshot only."
            )
        print(json.dumps(observation, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        check(
            json.loads(data) == json.loads(read(HERE / "evidence.json")),
            "snapshot changed, review required",
        )
        print("PASS scope6")
