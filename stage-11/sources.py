"""Read the preserved monitoring pages and capture a fresh public catalog."""
from collections import Counter
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup
import requests

from prototype import canonical, digest

CATALOG = "https://open.bmstu.ru/courses/"
MONITOR = "Минобрнауки России · Мониторинг ВО"


def rows(path):
    with path.open(encoding="utf-8-sig") as file:
        return [json.loads(line) for line in file]


def monitoring(archive, year):
    records, manifest, skipped = {}, [], []
    for page in rows(archive / f"regions{year}.jsonl"):
        if "count" not in page:
            skipped.append({"region": page["region"], "url": page["source"]})
            continue
        path = (archive / page["file"].replace("\\", "/")).resolve()
        assert path.is_relative_to(archive.resolve())
        raw = path.read_bytes()
        assert digest(raw) == page["sha256"]
        region = parse_qs(urlsplit(page["source"]).query)["id"][0]
        soup = BeautifulSoup(raw.decode("utf-8"), "lxml")
        cells = soup.select("td.inst[id]")
        assert len(cells) == page["count"]
        labels = [" ".join(cell.stripped_strings).replace("- ", "")
                  for cell in cells[0].find_parent("table").select("tr")[1].select("td")]
        assert labels == page["labels"] and len(labels) == 9
        for cell in cells:
            eid = cell["id"]
            anchor = cell.find("a", recursive=False)
            values = [value.get_text(strip=True) or None for value in cell.parent.select("td.dkont")]
            assert len(values) == 9 and eid not in records
            assert anchor and anchor["href"] == f"inst.php?id={eid}"
            org = {"year": year, "id": eid, "name": anchor.get_text(" ", strip=True),
                   "city": cell.get("city"), "region": page["region"], "region_id": region,
                   "values": values, "labels": labels,
                   "organization_url": urljoin(page["source"], anchor["href"])}
            records[eid] = fact(f"monitor:{eid}", org, org["name"], MONITOR, page["source"],
                                page["sha256"], f"td.inst[id='{eid}']", year)
        manifest.append({"url": page["source"], "sha256": page["sha256"], "rows": len(cells)})
    return records, manifest, skipped


def fact(key, payload, title, issuer, url, original, locator, year):
    evidence = {"issuer": issuer, "url": url, "original_sha256": original,
                "locator": locator, "observation": payload}
    return dict(key=key, title=title, value=payload, valid=[f"{year}-01-01", f"{year+1}-01-01"],
                document=canonical(evidence).decode(), publisher=issuer, document_no=url, locator=locator, scope="")


def catalog(raw, year):
    soup = BeautifulSoup(raw.decode("utf-8"), "lxml")
    records, quarantined = {}, []
    source_sha = digest(raw)
    direction = code = None
    remaining = 0
    tables = [table for table in soup.select("table") if "Шифр" in table.get_text(" ", strip=True)]
    assert len(tables) == 1
    for ordinal, tr in enumerate(tables[0].find_all("tr"), 1):
        cells = tr.find_all("td", recursive=False)
        if not cells:
            continue
        if len(cells) == 4:
            assert remaining == 0
            direction, code = [cell.get_text(" ", strip=True) for cell in cells[:2]]
            remaining = int(cells[0].get("rowspan", 1))
            assert remaining == int(cells[1].get("rowspan", 1))
        assert remaining and len(cells) in (2, 4)
        remaining -= 1
        dept, href = (cell.find("a", href=True) for cell in cells[-2:])
        if not dept or not href:
            quarantined.append({"row": ordinal, "reason": "missing link"})
            continue
        profile = href.get_text(" ", strip=True)
        resource = urljoin(CATALOG, href["href"])
        if not re.fullmatch(r"https://open\.bmstu\.ru/courses/by_direction/\d+/?", resource):
            quarantined.append({"row": ordinal, "reason": "unknown link"})
            continue
        key = "bmstu:" + urlsplit(resource).path.rstrip("/").rsplit("/", 1)[-1]
        assert key not in records, key
        value = {"direction": direction, "code": code, "department": dept.get_text(" ", strip=True),
                 "profile": profile, "resource_url": resource}
        title = " ".join((direction, code, value["department"], profile))
        records[key] = fact(key, value, title, "МГТУ им. Н. Э. Баумана", CATALOG,
                            source_sha, f"table/tr[{ordinal}]", year)
    assert remaining == 0
    return records, quarantined


def live(url):
    response = requests.get(url, timeout=(10, 30))
    response.raise_for_status()
    assert urlsplit(response.url).hostname == urlsplit(url).hostname
    assert "html" in response.headers["Content-Type"]
    return response.content
