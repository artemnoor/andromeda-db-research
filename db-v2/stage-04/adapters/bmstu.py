"""Inventory every public BMSTU data record; round-trip the typed subset on PG."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "validation"))
from cluster import isolated
from lab import deploy

EXPECTED = "70d780f3d0c59f3ca2b6b8428136d039af93cfd7"
SPECS = {
    "universities": ("organization", ("external_key", "name")),
    "departments": ("unit", ("external_key", "university_key", "code", "name")),
    "educational_programs": ("program", ("external_key", None, "department_key", "direction_code", "name")),
    "admission_campaigns": ("campaign", ("external_key", "university_key", "year")),
    "program_offerings": ("offering", ("external_key", "campaign_key", "educational_program_key",
                                       "study_form", "language", "source_artifact_key")),
    "competition_pools": ("pool", ("external_key", "linked_campaign_key", "funding_type", "quota_type",
                                   "places", "source_artifact_key", "source_locator")),
    "pool_links": ("pool_offering", ("external_key", "target_key", "source_key",
                                    "source_artifact_key", "evidence_kind")),
    "study_plans": ("plan", ("external_key", "program_key", "semester_count", "status",
                           "source_version", "source_artifact_key")),
    "curriculum_items": ("plan_item", ("external_key", "curriculum_key", "discipline", "semester",
                                      "hours", "credits", "assessment_type", "source_artifact_key")),
}


def canonical_value(value):
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return value


def rows_for(records, columns, org):
    return [tuple(org if field is None else canonical_value(record.get(field)) for field in columns)
            for record in records]


def bundle():
    root = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])
    version = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if version != EXPECTED:
        raise SystemExit("Wrong public bundle revision")
    source = root / "backend/data/bmstu-2026/data"
    data = {}
    files = {}
    for path in sorted(source.glob("*.jsonl")):
        content = path.read_bytes().replace(b"\r\n", b"\n")
        rows = [json.loads(line) for line in content.decode("utf-8-sig").splitlines() if line.strip()]
        data[path.stem] = rows
        files[path.stem] = {"rows": len(rows), "lf_sha256": hashlib.sha256(content).hexdigest(),
                            "field_names": sorted({key for row in rows for key in row})}
    data["pool_links"] = [row for row in data["relationships"]
                          if row["relation_type"] == "offering_competes_in_pool"]
    return data, files


def copy_rows(conn, table, rows):
    with conn.cursor().copy(f"COPY lab.{table} FROM STDIN") as copy:
        for record in rows:
            copy.write_row(record)


def roundtrip(conn, data):
    org = data["universities"][0]["external_key"]
    asset_records = {(r["source_artifact_key"], r.get("source_sha256"), r.get("source_url"))
                     for rows in data.values() for r in rows if r.get("source_artifact_key")}
    by_asset = {}
    for key, sha, url in sorted(asset_records, key=lambda x: (x[0], x[1] or "", x[2] or "")):
        by_asset.setdefault(key, []).append((sha, url))
    # Preserve only identity in the typed FK when source variants disagree.
    copy_rows(conn, "asset", [(key, *alts[0]) if len(alts) == 1 else (key, None, None)
                              for key, alts in by_asset.items()])
    output = {"asset_keys": len(by_asset), "asset_keys_with_multiple_source_pairs":
              sum(len(v) > 1 for v in by_asset.values()), "tables": {}}
    for key, (table, columns) in SPECS.items():
        source = data[key]
        rows = rows_for(source, columns, org)
        allowed = {"program": {r["external_key"] for r in data["educational_programs"]},
                   "plan": {r["external_key"] for r in data["study_plans"]},
                   "unit": {r["external_key"] for r in data["departments"]}}
        checks = {"program": (2, "unit"), "offering": (2, "program"),
                  "plan": (1, "program"), "plan_item": (1, "plan")}
        omissions = []
        if table in checks:
            idx, parent = checks[table]
            omissions = [(record[0], record[idx]) for record in rows
                         if record[idx] is not None and record[idx] not in allowed[parent]]
            rows = [record if record[idx] is None or record[idx] in allowed[parent]
                    else (*record[:idx], None, *record[idx+1:]) for record in rows]
        copy_rows(conn, table, rows)
        actual = conn.execute(f"SELECT * FROM lab.{table}").fetchall()
        assert Counter(rows) == Counter(actual), f"Round-trip mismatch for {key}"
        omitted_fields = sorted({f for r in source for f in r} - set(columns))
        output["tables"][key] = {"rows": len(rows), "fields": columns,
                                 "excluded_source_fields": omitted_fields,
                                 "unresolved_foreign_keys": len(omissions)}
    conn.commit()
    observed = conn.execute("""SELECT count(*),count(places),count(*) FILTER(WHERE places=0),sum(places),
        (SELECT count(*) FROM lab.pool_offering),
        (SELECT sum(p.places) FROM lab.pool p JOIN lab.pool_offering l ON l.pool=p.id)
        FROM lab.pool""").fetchone()
    places = {row["external_key"]: row.get("places") for row in data["competition_pools"]}
    links = data["pool_links"]
    oracle = (len(places), sum(v is not None for v in places.values()),
              sum(v == 0 for v in places.values()), sum(v or 0 for v in places.values()),
              len(links), sum(places[r["target_key"]] or 0 for r in links))
    assert observed == oracle == (940, 890, 32, 7356, 2571, 10758)
    output["pool_control"] = dict(zip(("pools", "known_quantities", "zero", "sum_of_rows",
                                      "links", "naive_link_sum"), oracle, strict=True))
    output["total_capacity"] = {"status": "indeterminate", "value": None,
                                "reason": "missing inter-pool set relations and corpus completeness"}
    return output


def main():
    data, files = bundle()
    start = time.perf_counter()
    with isolated() as cluster, cluster.connect() as conn:
        deploy(conn)
        output = roundtrip(conn, data)
    output.update({"product_sha": EXPECTED, "all_files": files, "wall_seconds": time.perf_counter()-start,
                   "source_rows": sum(f["rows"] for f in files.values()),
                   "typed_input_rows": sum(t["rows"] for t in output["tables"].values())})
    (STAGE / "raw-results/bmstu.json").write_text(json.dumps(output, ensure_ascii=False, indent=2)+"\n",
                                                encoding="utf-8")
    print(output["pool_control"], "total:", output["total_capacity"]["status"])


if __name__ == "__main__":
    main()
