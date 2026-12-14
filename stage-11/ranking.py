"""Small diagnostic of vector retrieval across the full real catalog."""
import argparse
import gzip
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stage-09"))
from ingest import SemanticSearch
from prototype import digest
from sources import catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=HERE / "ranking.json")
    args = parser.parse_args()
    model = SemanticSearch(args.model)
    raw = gzip.decompress(args.capture.read_bytes())
    dataset, excluded = catalog(raw, 2026)
    observations = list(dataset.values())
    questions = json.loads((HERE / "semantic_questions.json").read_text(encoding="utf-8"))
    assert set(code for _, code in questions) <= {row["value"]["code"] for row in observations}
    assert not excluded
    start = time.perf_counter()
    vectors = []
    for position in range(0, len(observations), 16):
        batch = observations[position:position + 16]
        vectors.extend(model.embed(["passage: " + row["title"] for row in batch]))
    matrix = model.torch.stack(vectors)
    build_ms = (time.perf_counter() - start) * 1000
    data = []
    for text, expected in questions:
        start = time.perf_counter()
        vector = model.embed(["query: " + text])[0]
        scores = (matrix @ vector).tolist()
        ranking = sorted(range(len(scores)), key=lambda index: (-scores[index], observations[index]["key"]))
        # Repeated profiles of one direction should not consume all ranking slots.
        directions = list(dict.fromkeys(observations[index]["value"]["code"] for index in ranking))
        semantic = directions[:5]
        ms = (time.perf_counter()-start)*1000
        tokens = text.lower().split()
        lexical_order = sorted(range(len(scores)), key=lambda index: (
            -sum(token in observations[index]["title"].lower() for token in tokens), observations[index]["key"]))
        lexical = list(dict.fromkeys(observations[index]["value"]["code"] for index in lexical_order
                        if any(token in observations[index]["title"].lower() for token in tokens)))[:5]
        data.append(dict(query=text, expected=expected, e5=semantic, lexical=lexical, ms=ms))
    report = dict(corpus_sha256=digest(raw), rows=len(observations), build_ms=build_ms,
                  top={method: {str(k): sum(row["expected"] in row[method][:k] for row in data)
                                for k in (1, 3, 5)} for method in ("e5", "lexical")}, queries=data)
    args.output.write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode() + b"\n")
    print(report["top"])


if __name__ == "__main__":
    main()
