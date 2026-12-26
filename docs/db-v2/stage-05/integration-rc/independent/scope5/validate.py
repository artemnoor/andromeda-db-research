"""Static verification. Uses the standard library only and imports no Product code."""
import argparse
import ast
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parents[5]
PARITY = HERE.parents[1] / "parity"
STAGE = RESEARCH / "db-v2/stage-03"
KEY = "source_attribute_id source_entity_id logical_id logical_attribute mandatory".split()
HEADER = KEY + "verdict target rationale evidence nearby_case".split()
CAUTIONS = {"ATT-" + x for x in "028-13 034-01 034-04 035-01 035-02 045-05 045-13 048-02 053-01 053-02 053-04 085-04 086-02".split()}
BOUNDARIES = {
    "cur.educational_resource": "optional",
    "gov.analytics_event": "optional",
    "gov.analytics_metric": "open",
    "deferred.event": "deferred",
}


class Invalid(Exception):
    pass


def check(ok, code):
    if not ok:
        raise Invalid(code)


@lru_cache(None)
def source(path):
    return path.read_text(encoding="utf-8-sig")


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def index(records, key):
    result = {r[key]: r for r in records}
    check(len(records) == len(result) and "" not in result, "duplicate_" + key)
    return result


def orm_columns(folder):
    """Read both declarative classes and direct Table calls without installing the SDK."""
    names = set()
    for path in folder.glob("*.py"):
        tree = ast.parse(source(path))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                fields = {}
                for stmt in node.body:
                    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                        key = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
                        fields[getattr(key, "id", None)] = stmt.value
                if "__tablename__" not in fields:
                    continue
                table = ast.literal_eval(fields["__tablename__"])
                options = fields["__table_args__"]
                schema = ast.literal_eval(options.elts[-1] if isinstance(options, ast.Tuple) else options)["schema"]
                for key, value in fields.items():
                    if isinstance(value, ast.Call) and getattr(value.func, "id", "") == "Column":
                        names.add(f"{schema}.{table}.{key}")
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                call = node.value
                if getattr(call.func, "id", "") == "Table":
                    table = ast.literal_eval(call.args[0])
                    schema = next(ast.literal_eval(k.value) for k in call.keywords if k.arg == "schema")
                    for arg in call.args:
                        if isinstance(arg, ast.Call) and getattr(arg.func, "id", "") == "Column":
                            names.add(f"{schema}.{table}.{ast.literal_eval(arg.args[0])}")
    return names


def check_baseline(product):
    components = index(rows(PARITY / "components.csv"), "logical_id")
    entities = index(rows(STAGE / "logical-entities.csv"), "logical_id")
    check(components.keys() == entities.keys() and len(entities) == 101, "entities")
    inv = index(rows(PARITY / "invariants.csv"), "invariant_id")
    expected = index(rows(STAGE / "invariant-enforcement.csv"), "invariant_id")
    check(inv.keys() == expected.keys() and len(inv) == 50, "invariants")
    cases = {s for r in inv.values() for s in r["tests"].split(";")}
    cases.update(c["nearby_test"] for c in components.values() if c["nearby_test"])
    for case in cases:
        if "::" in case:
            path, name = case.split("::")
            file = product / "backend/db_v2" / path
        else:
            path, name = case.split("#")
            file = PARITY / path
        check(re.search(r"(?m)^\s*(?:def|function)\s+" + re.escape(name) + r"\(", source(file)), "case")
    fields = rows(PARITY / "fields.csv")
    original = rows(STAGE / "logical-attributes.csv")

    def signatures(data):
        return {tuple(row[k] for k in KEY) for row in data}

    check(len(fields) == len(original) == len(signatures(fields)) == 1203, "field_count")
    check(signatures(fields) == signatures(original), "lineage")
    columns = orm_columns(product / "backend/db_v2/andromeda_db2/models")
    counts = defaultdict(Counter)
    tables = defaultdict(set)
    for r in fields:
        model, kind, target = r["logical_id"], r["kind"], r["target"]
        counts[model][kind] += 1
        if kind in {"related", "same_name"}:
            for column in target.split(";"):
                check(column in columns, "orm_" + column)
                tables[model].add(column.rsplit(".", 1)[0])
        elif kind == "runtime":
            file, name = target.split("#")
            check(re.search(r"\b" + re.escape(name) + r"\b", source(product / file)), "symbol")
        else:
            check(kind == "unmapped" and not target, "kind")
    # Restrict the historical crosswalk to tables from the reviewed parity snapshot.
    physical = set(index(rows(PARITY / "tables.csv"), "table"))
    check(physical <= {name.rsplit(".", 1)[0] for name in columns}, "orm_tables")
    for model, row in components.items():
        if model in physical:
            tables[model].add(model)
        check(row["component_class"] == entities[model]["component_class"], "component_class")
        check(tables[model] == set(filter(None, row["tables"].split(";"))), "table_set")
        for kind in ("related", "same_name", "runtime", "unmapped"):
            check(int(row[kind]) == counts[model][kind], "component_counts")
    subjects = index([r for r in fields if r["source_attribute_id"]], "source_attribute_id")
    return subjects, len(cases)


def excerpt(ref, product):
    match = re.fullmatch(r"([RP])/([A-Za-z0-9_./-]+)#L([1-9]\d*)(?:-L([1-9]\d*))?", ref)
    check(match, "reference_format")
    repo, file, start, end = match.groups()
    root = RESEARCH if repo == "R" else product
    path = (root / file).resolve()
    check(path.is_relative_to(root) and path.is_file(), "reference_file")
    lines = source(path).splitlines()
    a, b = int(start), int(end or start)
    check(a <= b <= len(lines) and any(t.strip() for t in lines[a - 1:b]), "line_range")
    return "\n".join(lines[a - 1:b])


def validate(product):
    subjects, ncases = check_baseline(product)
    scope = {k: v for k, v in subjects.items() if not v["logical_id"].startswith(("car.", "prv."))}
    missing = {k for k, v in scope.items() if v["kind"] == "unmapped"}
    check(len(missing) == 170 and CAUTIONS <= scope.keys() - missing, "scope")
    result = {"models": 101, "attributes": 1203, "invariants": 50, "case_symbols": ncases,
              "mandatory_subject_fields_outside_car_prv": sum(r["mandatory"] == "true" for r in scope.values())}
    hashes = {}
    for filename, required in (("mapping", missing), ("cautions", CAUTIONS)):
        data = index(rows(HERE / (filename + ".csv")), "source_attribute_id")
        check(data.keys() == required, filename + "_coverage")
        for key, row in data.items():
            check(list(row) == HEADER and all(v is not None for v in row.values()), "shape_" + key)
            check(all(row[k] == scope[key][k] for k in KEY), "identity_" + key)
            kind = row["verdict"]
            boundary = BOUNDARIES.get(row["logical_id"])
            check(kind == boundary if boundary else kind in {"scoped", "runtime", "partial", "gap"}, "kind_" + key)
            check(bool(row["target"].strip()) == (kind in {"scoped", "partial", "runtime"}), "target_" + key)
            check(row["rationale"].strip() and row["evidence"].strip(), "explanation_" + key)
            check(bool(row["nearby_case"]) == (not boundary), "case_" + key)
            links = row["evidence"].split(";")
            if not boundary:
                check(any(v.startswith("P/backend/db_v2/andromeda_db2/") for v in links), "source_" + key)
                links.append(row["nearby_case"])
            content = [*row.values(), *[excerpt(ref, product) for ref in links]]
            hashes[key] = hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()
        result[filename] = dict(Counter(r["verdict"] for r in data.values()))
        result[filename + "_mandatory"] = dict(Counter(r["verdict"] for r in data.values() if r["mandatory"] == "true"))
    pinned = json.loads(source(HERE / "evidence.json"))
    check(pinned.keys() == hashes.keys(), "pin_set")
    for k in hashes:
        check(pinned[k] == hashes[k], "review_required_" + k)
    return {"ok": True, **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", required=True, type=Path)
    try:
        print(json.dumps(validate(parser.parse_args().product.resolve()), sort_keys=True))
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error) if isinstance(error, Invalid) else type(error).__name__}))
        sys.exit(1)
