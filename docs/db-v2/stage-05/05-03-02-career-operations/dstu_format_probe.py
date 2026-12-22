"""Check the split-semester PDF layout on two independently inspected DSTU rows."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

import fitz


DOCUMENT = {
    "source": "dstu-pe-2024",
    "sha256": "f0bde15c83ce65cc72074aa09812ad1cb8d5f541ca11cece989e146825ef6b9a",
    "origin": "https://back.dstu.ru/sveden/files/eio/UP_09.03.04_Programmnaya_ingheneriya%2C_RPIS_%28OFO%2C_2024%29.pdf",
}
CHECKS = (
    ("Менеджмент", (3, 5), ("Б1.8.ДВ.02.01", "Б1.В.ДВ.02.01")),
    ("Машинное обучение", (4, 6), ("Б1.В.ДВ.04.С1", "Б1.В.ДВ.04.01")),
)


def observe(page, title):
    matches = page.search_for(title)
    if len(matches) != 1:
        raise ValueError(f"unresolved title coordinates: {title}")
    box = matches[0]
    strip = page.get_textbox(fitz.Rect(26, box.y0 - 2, 410, box.y1 + 2))
    identifiers = re.findall(r"Б1\.[0-9А-Я]+\.ДВ\.\d+\.[0-9А-Я]+", strip)
    if len(identifiers) != 1 or not re.search(r"\b108\b", strip):
        raise ValueError(f"row evidence no longer matches the registered control: {title}")
    return {"page": page.number + 1, "bbox": [round(x, 2) for x in box], "observed_code": identifiers[0]}


def inspect(path):
    started = perf_counter()
    payload = path.read_bytes()
    if sha256(payload).hexdigest() != DOCUMENT["sha256"]:
        raise ValueError("unregistered DSTU input")
    observations = []
    with fitz.open(stream=payload, filetype="pdf") as document:
        if len(document) != 7:
            raise ValueError("unexpected page count")
        for title, pages, oracle in CHECKS:
            records = [observe(document[n - 1], title) for n in pages]
            values = tuple(item["observed_code"] for item in records)
            if values != oracle:
                raise ValueError(f"observations disagree with independent review: {title}")
            observations.append({"title": title, "locators": records, "status": "needs_review",
                                 "reason": "code_readings_disagree", "accepted_copies": 0})
    return {**DOCUMENT, "observations": observations, "milliseconds": round((perf_counter() - started) * 1000, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.write_text(json.dumps(inspect(args.source), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
