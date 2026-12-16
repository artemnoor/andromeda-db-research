"""Validate type/version isolation against public taxonomies and a scaled control."""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import time

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE / "validation"))
from cluster import isolated
from lab import rejected, success

PUBLIC = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"])
SCHEMA = """
CREATE TABLE taxonomy (key text, version text, PRIMARY KEY(key,version));
CREATE TABLE category (
    key text, version text, code text, PRIMARY KEY(key,version,code),
    FOREIGN KEY(key,version) REFERENCES taxonomy
);
CREATE TABLE result (
    id int PRIMARY KEY, key text NOT NULL, version text NOT NULL, code text NOT NULL,
    review_status text NOT NULL CHECK(review_status IN ('classified','needs_review','approved')),
    decision text, CHECK(review_status<>'approved' OR decision IS NOT NULL),
    FOREIGN KEY (key,version,code) REFERENCES category
);
"""


def sources():
    sha = subprocess.check_output(["git","rev-parse","HEAD"], cwd=PUBLIC,text=True).strip()
    assert sha == "70d780f3d0c59f3ca2b6b8428136d039af93cfd7"
    primary = PUBLIC / "backend/services/api/src/andromeda_api/application/classification/taxonomy.py"
    secondary = PUBLIC / "backend/domain/src/andromeda_ontology/ontology/discipline.py"
    body = ast.parse(primary.read_text(encoding="utf-8")).body
    choices = next(ast.literal_eval(n.value) for n in body
                   if isinstance(n,ast.AnnAssign) and n.target.id=="CATEGORIES")
    areas = next(n for n in ast.parse(secondary.read_text(encoding="utf-8")).body
                 if isinstance(n,ast.ClassDef) and n.name=="DisciplineAreaCode")
    code_sets = {("bmstu-subject-domain-16","v1"):[r[0] for r in choices],
                 ("taxonomy-22","taxonomy-22.v1"):[ast.literal_eval(n.value) for n in areas.body
                                                  if isinstance(n,ast.Assign)]}
    assert [len(v) for v in code_sets.values()] == [16,22]
    data = json.loads((PUBLIC / "frontend/public/data/prof-test-profile-snapshot.json").read_bytes())
    summary = {k:data[k] for k in ("taxonomy","program_count","selected_plan_count","total_curriculum_rows",
                                   "classified_rows","assigned_rows","review_rows")}
    return code_sets, summary


def main():
    categories, snapshot = sources()
    with isolated() as cluster, cluster.connect() as conn:
        conn.execute(SCHEMA)
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO taxonomy VALUES (%s,%s)", list(categories))
            cur.executemany("INSERT INTO category VALUES (%s,%s,%s)",
                            [(*identity,code) for identity,codes in categories.items() for code in codes])
        classes = list(categories.values())
        start = time.perf_counter()
        conn.execute("""INSERT INTO result
              SELECT i,'bmstu-subject-domain-16','v1',(%s::text[])[1+(i%%16)],
                CASE WHEN i<=4240 THEN 'needs_review' ELSE 'classified' END,NULL
              FROM generate_series(1,14915) i""", (classes[0],))
        elapsed = time.perf_counter()-start
        counts = success(conn,"SELECT count(*),count(*) FILTER(WHERE review_status='needs_review') FROM result")
        assert counts == (14915,4240)
        mismatch = next(code for code in classes[1] if code not in classes[0])
        cross = rejected(conn,"INSERT INTO result VALUES (20000,'bmstu-subject-domain-16','v1',%s,'classified',NULL)",
                         (mismatch,))
        approval = rejected(conn,"UPDATE result SET review_status='approved' WHERE id=1")
        assert cross["sqlstate"]=="23503" and approval["sqlstate"]=="23514"
        conn.commit()
    data = {"category_counts": [len(v) for v in classes], "overlapping_literal_codes": len(set(classes[0])&set(classes[1])),
            "public_profile_projection": snapshot, "synthetic_rows": counts[0],
            "synthetic_needs_review": counts[1], "insert_seconds": elapsed,
            "cross_taxonomy_rejected": True, "silent_review_promotion_rejected": True,
            "historical_row_level_migration": "blocked: identified 14915-row source not furnished"}
    (STAGE / "raw-results/taxonomy.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(data,indent=2))


if __name__=="__main__":
    main()
