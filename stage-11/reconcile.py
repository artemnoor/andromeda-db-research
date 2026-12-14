"""Compare a refetched public regional page against the frozen dataset."""
import argparse
import gzip
import json
from pathlib import Path
import sys
from urllib.parse import urljoin

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stage-09"))
from bs4 import BeautifulSoup
from prototype import canonical, digest
from sources import rows

URL = "https://monitoring.miccedu.ru/iam/2025/_vpo/material.php?type=2&id=10501"


def extract(raw):
    dom = BeautifulSoup(raw.decode("utf-8"), "lxml")
    extracted = {}
    cells = dom.select("td.inst[id]")
    labels = [" ".join(cell.stripped_strings).replace("- ", "")
              for cell in cells[0].find_parent("table").select("tr")[1].select("td")]
    for cell in cells:
        anchor = cell.find("a", recursive=False)
        metrics = [field.get_text(strip=True) or None for field in cell.parent.select("td.dkont")]
        key = cell["id"]
        assert key not in extracted and len(metrics) == len(labels) == 9
        extracted[key] = dict(name=anchor.get_text(" ", strip=True), values=metrics,
                              city=cell.get("city"), url=urljoin(URL, anchor["href"]))
    return labels, extracted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    stored = next(row for row in rows(args.archive / "regions2025.jsonl") if row["source"] == URL)
    archived = (args.archive / stored["file"].replace("\\", "/")).read_bytes()
    assert digest(archived) == stored["sha256"]
    fetched = gzip.decompress(args.capture.read_bytes())
    old_labels, old = extract(archived)
    new_labels, new = extract(fetched)
    assert len(old) == stored["count"]
    keys = old.keys() & new.keys()
    differences = [dict(id=key, fields=[k for k in old[key] if old[key][k] != new[key][k]])
                   for key in sorted(keys) if old[key] != new[key]]
    report = dict(url=URL, archive_rows=len(old), fresh_rows=len(new), archive_sha256=digest(archived),
                  fresh_sha256=digest(fetched), labels_equal=old_labels == new_labels,
                  removed=sorted(old.keys()-new.keys()), added=sorted(new.keys()-old.keys()),
                  changed=differences, normalized_archive_sha256=digest(canonical(old)),
                  normalized_fresh_sha256=digest(canonical(new)))
    (HERE / "reconcile.json").write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode()+b"\n")
    print("Regional reconciliation:", len(old), len(new), len(differences), old_labels == new_labels)


if __name__ == "__main__":
    main()
