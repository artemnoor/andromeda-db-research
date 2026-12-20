"""Generate linked source tables in isolated workspaces, entirely offline.

Exercise the installed SDK. Never call a database command. Explicit UUIDs are
test-only envelopes for inspecting the resolved in-memory objects.
"""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from andromeda_db2.extensions import Bundle, ContractError, Ref, scaffold_bundle

DEPTHS = (2, 5, 10, 20)
WIDTHS = (1, 2, 3)
CODES = ("001", '["A","001"]', 'a,#: "Б"', "а\nб", " @id ")
SEED = 513


def generate(folder, levels, width, *, shuffle=False, broken=False):
    """Emit the same logical dataset in two orders, plus one unresolved edge."""
    folder.mkdir()
    randomizer = random.Random(SEED + width * 100 + levels)
    headings = ["Код", "Корпус", "Зона"][:width]
    keys = [list((code, "юг", str(index))[:width]) for index, code in enumerate(CODES)]
    tables, paths, expected = [], [], {}
    prior = {}
    for i in range(levels):
        file = f"Группа {i}.csv"
        kind = f"ext_set_{levels}_{width}_{i}"
        namespace = f"owner_{i % 3}"
        fields = {
            "status": {
                "column": "Статус",
                "type": "enum",
                "values": ["выбран", "отложен"],
            }
        }
        spec = {"file": file, "kind": kind, "namespace": namespace, "fields": fields}
        if width == 1:
            spec.update(key=headings[0], key_field="code")
        else:
            spec["key"] = headings
            for j, column in enumerate(headings):
                fields[f"segment_{j}"] = {"column": column, "type": "text"}
        if i:
            fields["parent"] = {"column": headings, "source": tables[-1]["file"]}
        tables.append(spec)
        rows, current = [], {}
        for j, parts in enumerate(keys):
            # Independent oracle for the documented external binding format.
            suffix = (
                ":" + parts[0]
                if width == 1
                else "#" + json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
            )
            key = namespace + "." + kind + suffix
            assert key not in expected
            current[j] = key
            expected[key] = prior.get(j)
            row = dict(zip(headings, parts, strict=True))
            row["Статус"] = "выбран" if j % 2 else "отложен"
            rows.append(row)
        prior = current
        if broken and i == levels - 1:
            rows[0][headings[-1]] = "missing"
        order = [*headings, "Статус"]
        if shuffle:
            randomizer.shuffle(order)
            randomizer.shuffle(rows)
        path = folder / file
        paths.append(path)
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=order)
            writer.writeheader()
            writer.writerows(rows)
    if shuffle:
        randomizer.shuffle(tables)
        randomizer.shuffle(paths)
    definition = folder / "bundle.json"
    definition.write_text(
        json.dumps({"channel": "collections", "tables": tables}, ensure_ascii=False),
        encoding="utf-8",
    )
    return definition, paths, expected


def check(root, levels, width):
    baseline = None
    for attempt in ("ordered", "permuted", "missing"):
        folder = root / attempt
        definition, paths, expected = generate(
            folder,
            levels,
            width,
            shuffle=attempt != "ordered",
            broken=attempt == "missing",
        )
        before = {p: p.read_bytes() for p in (definition, *paths)}
        target = folder / "draft"
        if attempt == "missing":
            try:
                scaffold_bundle(definition, target, strict=True)
            except ContractError as e:
                assert "unresolved local reference" in str(e) and not target.exists()
            else:
                raise AssertionError("an absent target must reject the entire draft")
        else:
            report = scaffold_bundle(definition, target, strict=True)
            assert report["rows"] == len(expected)
            assert not report["generated_fields"] and not report["prerequisites"]
            assert report["missing"] == {
                "observation_id": len(expected),
                "decision_id": len(expected),
            }
            package = Bundle.load(target / "contracts")
            items = package.read(
                *paths,
                layout=target / "layout.json",
                observation_id=UUID(int=1),
                decision_id=UUID(int=2),
            )
            seen = set()
            for item in items:
                parent = expected[item.key]
                if parent is None:
                    assert "parent" not in item.fields
                else:
                    assert parent in seen and item.fields["parent"] == Ref(parent)
                seen.add(item.key)
            assert len(items) == len(seen) == len(expected)
            result = (
                {
                    p.relative_to(target): p.read_bytes()
                    for p in target.rglob("*")
                    if p.is_file()
                },
                [contract.sql() for contract in package.contracts],
                {row.key: row.fields for row in items},
            )
            if baseline is None:
                baseline = result
            else:
                assert result == baseline
        assert all(path.read_bytes() == content for path, content in before.items())


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    rows, links, packages, types = 0, 0, 0, 0
    with TemporaryDirectory() as work:
        for depth in DEPTHS:
            for width in WIDTHS:
                root = Path(work) / f"test-{depth}-{width}"
                root.mkdir()
                check(root, depth, width)
                packages += 1
                types += depth
                rows += depth * len(CODES)
                links += (depth - 1) * len(CODES)
    print(
        json.dumps(
            {
                "depths": DEPTHS,
                "widths": WIDTHS,
                "seed": SEED,
                "packages": packages,
                "types": types,
                "rows_per_order": rows,
                "links_per_order": links,
                "no_partial_draft": packages,
                "orders": 2,
            }
        )
    )


if __name__ == "__main__":
    main()
