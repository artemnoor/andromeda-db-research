"""Pin public documents and extract their layout into a private work directory."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile
from urllib.parse import urlparse
import fitz
from lxml import etree
import requests

ROOT = Path(__file__).resolve().parent


def read_word(path):
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"),
                                etree.XMLParser(resolve_entities=False, no_network=True))
    def tx(e):
        return " ".join("".join(e.itertext()).split())
    tables = []
    lines = []
    for e in root.find("{*}body"):
        if e.tag.endswith("}p"):
            lines.append(tx(e))
        if e.tag.endswith("}tbl"):
            rows = [[tx(cell) for cell in row.findall("{*}tc")] for row in e.findall("{*}tr")]
            tables.append(rows)
            lines.extend(" | ".join(row) for row in rows)
    return tables, "\n".join(lines)


def read_pdf(path):
    with fitz.open(path) as doc:
        pages = [" ".join(p.get_text().split()) for p in doc]
        selected = {"b5.1","b5.2","b5.3","b6","b7","b8.1","b8.2","b8.3",
                    "i112","i113","i114","i116","i164","iedu"}
        tables = []
        for page in doc:
            use = path.stem in selected or (path.stem == "i108" and page.number == 60)
            tables.append([[[re.sub(r"\s+", " ", cell).strip() if cell else cell for cell in row]
                            for row in table.extract()] for table in page.find_tables().tables] if use else [])
        return tables, pages


def run(folder, fetch):
    folder.mkdir(exist_ok=True, parents=True)
    records = list(csv.DictReader((ROOT/"sources.csv").open(encoding="utf8")))
    assert len(records) == len({r["file"] for r in records}) == 48
    for row in records:
        name = row["file"]
        assert Path(name).name == name
        path = folder / name
        url = urlparse(row["url"])
        assert url.scheme == "https" and url.hostname in ("api.www.bmstu.ru", "innopolis.university")
        if fetch and not path.exists():
            reply = requests.get(row["url"], timeout=45)
            reply.raise_for_status()
            assert hashlib.sha256(reply.content).hexdigest() == row["sha256"], name
            with path.open("xb") as f:
                f.write(reply.content)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"], name
        if row["scope"] == "excluded_2024":
            continue
        if path.suffix == ".pdf":
            tables, pages = read_pdf(path)
            assert len(pages) == int(row["pages"]) and all(pages), name
        else:
            tables, text = read_word(path)
            pages = [text]
        # Never publish the working text or the PDFs.
        out = {"sha256":row["sha256"], "pages":pages, "tables":tables}
        (folder/(name+".layout")).write_text(json.dumps(out,ensure_ascii=False),encoding="utf8")
        print(name, len(pages), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    run(Path(sys.argv[1]), "--fetch" in sys.argv[2:])

