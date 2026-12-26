"""Replay the source-only parts of Stage 05.2.7 and 05.2.10. Does not connect to a DB."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ["product", "adm7", "adm10", "out"]:
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("The historic admission checks require assertions")
    earlier = HERE / "05-02-07-adm"
    later = HERE / "05-02-10-adm"
    with tempfile.TemporaryDirectory() as home:
        target = Path(home) / "corpus.json"
        subprocess.run(
            [sys.executable, "-B", str(earlier / "extract.py"), str(args.adm7), str(target)], check=True
        )
        payload = target.read_bytes()
    if payload != (earlier / "corpus.json").read_bytes().replace(b"\r\n", b"\n"):
        raise ValueError("05.2.7 campaign corpus changed")
    os.environ["ANDROMEDA_PRODUCT_ROOT"] = str(args.product.resolve())
    sys.path.insert(0, str(later))
    import campaign

    registry = json.loads((later / "sources.json").read_bytes())
    documents = campaign.pinned_documents(registry, args.adm10, args.adm7)
    prior = json.loads(payload)
    it = campaign.itmo_facts(documents, registry["manual_readings"], prior)
    nn = campaign.unn_facts(documents, registry["manual_readings"], prior)
    report = {
        "stage_05_2_7": {
            "sha256": hashlib.sha256(payload).hexdigest(),
            "equal": True,
            "records": {k: len(v) for k, v in prior.items()},
            "items": sum(len(r["items"]) for r in prior["routes"]),
        },
        "stage_05_2_10": {
            "signed_spo_routes": it["signed_spo_routes"],
            "exam_list_conflicts": it["exam_list_conflicts"],
            "unknown_professional_minima": it["unknown_professional_minima"],
            "effective_unn_04_05_01_physics_minimum": nn["verified_effective_physics_minimum"],
        },
    }
    args.out.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
