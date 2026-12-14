"""Two university adapters, checked candidates and E5 retrieval."""
from collections import defaultdict
import csv
import hashlib
from io import StringIO
import re
from pathlib import Path
import json

from bs4 import BeautifulSoup


def import_documents(sources):
    candidates = defaultdict(list)
    quarantine = []
    for source in sources:
        name, body = source["publisher"], source["body"]
        if source["format"] == "html":
            soup = BeautifulSoup(body, "html.parser")
            rows = [(tr.get("data-offer"), tr.get("data-section"), tr.get_text(" ", strip=True))
                    for tr in soup.select("tr[data-offer]")]
        elif source["format"] == "csv":
            rows = [(row["programme"], row["category"], row["quantity"])
                    for row in csv.DictReader(StringIO(body), delimiter=";")]
        else:
            raise ValueError("unknown source format")
        for number, (offer, heading, value) in enumerate(rows, 1):
            evidence = dict(publisher=name, document_no=source["number"], locator=f"row {number}",
                            document=body, valid=["2026-01-01", "2027-01-01"])
            if not offer or not re.fullmatch(r"[a-z0-9_-]+", offer) or heading not in {"бюджет", "бюджетные места"} or not re.fullmatch(r"[0-9]+", value):
                quarantine.append(dict(**evidence, reason="unrecognized offer, heading or quantity", observed=value))
                continue
            candidates[offer].append(dict(**evidence, value=int(value)))

    accepted = []
    disputes = {}
    for offer, records in sorted(candidates.items()):
        roots = {(row["publisher"], row["document_no"],
                  hashlib.sha256(row["document"].encode()).hexdigest(), row["value"]): row for row in records}
        if len({record["value"] for record in roots.values()}) != 1:
            disputes[offer] = list(roots.values())
            continue
        row = next(iter(roots.values()))
        accepted.append(dict(**row, key="seats" if offer == "main" else offer,
                             title="Бюджетные места " + offer, scope=""))
    return accepted, disputes, quarantine


class SemanticSearch:
    def __init__(self, path):
        from transformers import AutoModel, AutoTokenizer
        import torch
        pinned = Path(__file__).resolve().parents[1] / "stage-07/input/multilingual-e5-small.json"
        files = json.loads(pinned.read_text(encoding="utf-8"))["files"]
        for name, checksum in files.items():
            if checksum:
                with (Path(path) / name).open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                        raise ValueError("model file differs from stage 7 revision: " + name)
        self.torch = torch
        torch.set_num_threads(2)
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModel.from_pretrained(path, local_files_only=True).eval()

    def embed(self, texts):
        torch = self.torch
        batch = self.tokenizer(texts, padding=True, truncation=True, max_length=512, return_tensors="pt")
        with torch.inference_mode():
            output = self.model(**batch).last_hidden_state
            mask = batch["attention_mask"].unsqueeze(-1)
            return torch.nn.functional.normalize((output * mask).sum(dim=1) / mask.sum(dim=1), dim=1)

    def query(self, facts, query, *, campaign, intent=None):
        """Structured intent links a question to a published field and exact campaign."""
        if campaign != 2026 or intent not in {"seats", "fee"}:
            return {"status": "needs_context", "candidates": []}
        # Only the already-authorized facts returned by the database enter the model.
        eligible = [row for row in facts if row["key"] == intent]
        if not eligible:
            return {"status": "insufficient_evidence", "candidates": []}
        inputs = ["query: " + query] + [
            f"passage: {row['university']} {row['title']} {row['value']}" for row in eligible
        ]
        vectors = self.embed(inputs)
        scores = (vectors[1:] @ vectors[0]).tolist()
        ranked = sorted(zip(scores, eligible), key=lambda item: (-item[0], item[1]["university"]))[:3]
        return {"status": "candidates", "candidates": [
            {"score": round(score, 6), **record} for score, record in ranked
        ]}
