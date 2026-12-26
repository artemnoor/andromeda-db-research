"""Traceability and executable SDK cases. No database or network access."""

import argparse
import ast
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from functools import cache
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

import andromeda_db2
from andromeda_db2.models import Base

HERE = Path(__file__).resolve().parent
RESEARCH = HERE.parents[4] / "db-v2"
SDK = Path(andromeda_db2.__file__).resolve().parent
T = Base.metadata.tables
sys.path.insert(0, str(HERE))
import negative


def need(ok, key):
    if not ok:
        raise ValueError(key)


def csv_rows(file):
    with file.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def upstream(stage, file):
    return csv_rows(RESEARCH / f"stage-0{stage}" / (file + ".csv"))


def unique(rows, key):
    found = {row[key]: row for row in rows}
    need(len(found) == len(rows), key)
    return found


@cache
def code(path):
    return path.read_text("utf8")


@cache
def functions(path):
    return {
        f.name for f in ast.parse(code(path)).body if isinstance(f, ast.FunctionDef)
    }


def verify_install(source):
    need("site-packages" in SDK.parts, "wheel required")
    files = [
        f.relative_to(source)
        for f in source.rglob("*")
        if f.suffix in {".py", ".json", ".sql", ".mjs"}
    ]
    changed = [
        p.as_posix()
        for p in files
        if not (SDK / p).is_file() or code(source / p) != code(SDK / p)
    ]
    need(not changed, "SDK drift " + ",".join(changed))
    return len(files)


def inventory(source):
    chain = json.loads(code(source / "models/schema-contract.json"))["migration_chain"]
    versions = source / "migrations/versions"
    need(
        set(chain) == {p.stem for p in versions.glob("[0-9]*.py")}
        and len(chain) == len(set(chain)),
        "chain",
    )
    need(chain[25:26] == ["0026_compat"], "base")
    sql = []
    previous = None
    for rev in chain:
        body = ast.parse(code(versions / (rev + ".py"))).body
        defined = {
            n.targets[0].id: ast.literal_eval(n.value)
            for n in body
            if isinstance(n, ast.Assign)
            and isinstance(n.targets[0], ast.Name)
            and n.targets[0].id in ("revision", "down_revision")
        }
        need(defined == {"revision": rev, "down_revision": previous}, rev)
        previous = rev
        (upgrade,) = [
            f for f in body if isinstance(f, ast.FunctionDef) and f.name == "upgrade"
        ]
        start = len(sql)
        for node in ast.walk(upgrade):
            if not (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", None) == "run_sql"
            ):
                continue
            (arg,) = node.args
            if isinstance(arg, ast.Constant):
                sql.append(arg.value)
            else:
                # The four admission revisions expand one tuple per upgrade.
                (loop,) = [
                    f
                    for f in upgrade.body
                    if isinstance(f, ast.For) and node in ast.walk(f)
                ]
                a, b, c = arg.values
                need(
                    b.value.id == loop.target.id
                    and not b.format_spec
                    and b.conversion == -1,
                    rev,
                )
                sql.extend(a.value + x + c.value for x in ast.literal_eval(loop.iter))
        need(len(sql) > start, rev)
    need(
        sorted(sql) == sorted(f.name for f in (source / "sql").glob("*.sql")),
        "SQL inventory",
    )
    ddl = {}
    for name in sql:
        for t in re.findall(
            r"(?im)^\s*CREATE\s+TABLE\s+(?:IF NOT EXISTS )?(\w+\.\w+)",
            code(source / "sql" / name),
        ):
            need(t not in ddl, t)
            ddl[t] = name
    need(
        {t for t in ddl if not t.startswith("db2_meta.")} == set(T),
        "CREATE TABLE versus ORM",
    )
    return ddl, len(sql)


def verify_cases(product, inv, links):
    rows = unique(csv_rows(HERE / "invariants.csv"), "invariant_id")
    need(
        set(inv)
        == set(rows)
        == {r["invariant_id"] for r in upstream(4, "invariant-verification")},
        "INV",
    )
    tests = set()
    for key, row in rows.items():
        need(row["evidence"] in {"case", "adjacent", "gap"} and row["scope"], key)
        need(set(row["tables"].split(";")) <= set(T), key)
        for ref in row["tests"].split(";"):
            if ref.startswith("tests/"):
                path, fn = ref.split("::")
                need(
                    fn.startswith("test_")
                    and fn in functions(product / "backend/db_v2" / path),
                    ref,
                )
            else:
                path, fn = ref.split("#")
                if path == "ranking.mjs":
                    need(f"function {fn}(" in code(HERE / path), ref)
                else:
                    need(fn in functions(HERE / path), ref)
            tests.add(ref)
        for component in inv[key]["logical_components"].split(";"):
            links[component].add(key)
    for ref in SUPPLEMENT.values():
        path, fn = ref.split("::")
        need(
            fn.startswith("test_")
            and fn in functions(product / "backend/db_v2" / path),
            ref,
        )
        tests.add(ref)
    return {
        "invariants": dict(Counter(r["evidence"] for r in rows.values())),
        "test_refs": len(tests),
    }


def fields(product):
    keys = (
        "logical_id",
        "logical_attribute",
        "source_attribute_id",
        "source_entity_id",
        "mandatory",
    )

    def index(rows):
        return [tuple(r[k] for k in keys) for r in rows]

    original = upstream(3, "logical-attributes")
    rows = csv_rows(HERE / "fields.csv")
    need(
        index(original) == index(rows) and len(rows) == len(set(index(rows))),
        "attribute identity",
    )
    stats = defaultdict(Counter)
    tables = defaultdict(set)
    for r in rows:
        k, f, kind, target = (
            r[x] for x in ("logical_id", "logical_attribute", "kind", "target")
        )
        if kind in {"same_name", "related"}:
            for col in target.split(";"):
                t, name = col.rsplit(".", 1)
                need(t in T and name in T[t].c, col)
                if kind == "same_name":
                    need(t in {k, k + "_version"} and f == name, col)
                tables[k].add(t)
        elif kind == "runtime":
            file, token = target.split("#")
            need(
                re.search(r"\b" + re.escape(token) + r"\b", code(product / file)),
                target,
            )
        else:
            need(kind == "unmapped" and not target, k)
        stats[k][kind] += 1
    missing = [r for r in rows if r["kind"] == "unmapped" and r["source_attribute_id"]]
    return stats, tables, missing


# Nearby Product checks for components without a listed Stage 03 invariant.
# Explicitly leave unsupported features without a suggested test.
SUPPLEMENT = {
    "adm.achievement_rule": "tests/test_adm_0022.py::test_hse_merit_maximum_precedes_the_total_cap",
    "car.saved_result_event": "tests/test_compat.py::test_revoke_delete_and_tombstone",
    "ing.idempotency_record": "tests/test_m1_provenance.py::test_provenance_chain_idempotency_and_rollback",
    "prg.classifier_entry": "tests/test_m3_academic.py::test_taxonomy_classifier_and_unknown_education_values",
    "prg.education_standard": "tests/test_m3_academic.py::test_known_standard_and_joint_program_implementation",
}


def inspect(product):
    source = product / "backend/db_v2/andromeda_db2"
    ddl, n = inventory(source)
    need(
        {"OB-08", "OB-23"}
        <= {r["obligation_id"] for r in upstream(4, "readiness-obligations042")},
        "OB",
    )
    links = defaultdict(set)
    inv = unique(upstream(3, "invariant-enforcement"), "invariant_id")
    results = verify_cases(product, inv, links)
    stats, tables, missing = fields(product)
    entities = unique(upstream(3, "logical-entities"), "logical_id")
    need(
        set(stats)
        == set(entities)
        == {r["logical_id"] for r in upstream(4, "component-representation")},
        "components",
    )
    need(set(links) <= set(stats), "logical endpoints")
    components = []
    with_columns = sum(bool(v) for v in tables.values())
    for k, row in sorted(entities.items()):
        links[k].update(filter(None, row["invariants"].split(";")))
        need(links[k] <= set(inv), k)
        if k in T:
            tables[k].add(k)
        components.append(
            dict(
                logical_id=k,
                component_class=row["component_class"],
                nearby_test=SUPPLEMENT.get(k, ""),
                invariants=";".join(sorted(links[k])),
                tables=";".join(sorted(tables[k])),
                **{
                    a: str(stats[k][a])
                    for a in ("same_name", "related", "runtime", "unmapped")
                },
            )
        )
    physical = [
        {
            "table": t,
            "create_file": "sql/" + ddl[t],
            "columns": str(len(T[t].c)),
            "logical_ids": ";".join(sorted(k for k in tables if t in tables[k])),
        }
        for t in sorted(T)
    ]
    results.update(
        sdk=version("andromeda-db2"),
        sql=n,
        tables=len(T),
        columns=sum(len(t.c) for t in T.values()),
        components=len(stats),
        components_with_columns=with_columns,
        unmapped_domain=len(missing),
        unmapped_domain_mandatory=sum(r["mandatory"] == "true" for r in missing),
        fields=dict(sum(stats.values(), Counter())),
    )
    return results, components, physical


def refresh(name, rows):
    # Only the two derived indexes are generated. Never modify curated mappings.
    dest = HERE / name
    if dest.exists() and rows == csv_rows(dest):
        return
    with NamedTemporaryFile(
        mode="w", dir=HERE, delete=False, encoding="utf8", newline=""
    ) as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    Path(out.name).replace(dest)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument(
        "--refresh-indexes",
        action="store_true",
        help="Update generated components.csv and tables.csv only",
    )
    args = parser.parse_args()
    product = args.product.resolve()
    results, components, physical = inspect(product)
    results["verified_files"] = verify_install(product / "backend/db_v2/andromeda_db2")
    cases = negative.checks()
    before = json.loads(code(HERE / "before.json"))
    need(len(cases) == before["cases"], "SDK cases")
    for key, (_, expected) in before["mismatch_actual_expected"].items():
        need(cases[key][1] == expected, key)
    failures = [k for k, (a, b) in cases.items() if a != b]
    results.update(
        sdk_cases=len(cases), failures=failures, ob08="partial", ob23="partial"
    )
    if args.refresh_indexes and not failures:
        refresh("components.csv", components)
        refresh("tables.csv", physical)
    need(components == csv_rows(HERE / "components.csv"), "components.csv")
    need(physical == csv_rows(HERE / "tables.csv"), "tables.csv")
    print(json.dumps(results, sort_keys=True))
    return int(bool(failures))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
        sys.exit(1)
