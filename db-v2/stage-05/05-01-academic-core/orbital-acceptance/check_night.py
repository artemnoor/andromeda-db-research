"""Preview one complete observatory schedule without opening a DB connection."""

import argparse
import json
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from andromeda_db2.extensions import Bundle, ContractError, scaffold_bundle

from observatory import validate_schedule

ROOT = Path(__file__).parent
with (ROOT / "tables.toml").open("rb") as source:
    FILES = tuple(Path(table["file"]).stem for table in tomllib.load(source)["tables"])


def preview(folder):
    with TemporaryDirectory() as temp:
        # The structural and domain checks must inspect identical bytes.
        snapshot = Path(temp)
        for stem in FILES:
            path = folder / (stem + ".csv")
            (snapshot / path.name).write_bytes(path.read_bytes())
        draft = snapshot / "preview"
        report = scaffold_bundle(
            ROOT / "tables.toml", draft, input_dir=snapshot, strict=True
        )
        bundle = Bundle.load(draft / "contracts")
        # In-memory identifiers only. No imports, claims or approvals can be persisted here.
        items = bundle.read(
            *(snapshot / (name + ".csv") for name in FILES),
            layout=draft / "layout.json",
            observation_id=uuid4(),
            decision_id=uuid4(),
        )
        validate_schedule(items)
        return {
            "preview": True,
            "versions": report["versions"],
            "rows": len(items),
            "missing": report["missing"],
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", nargs="?", type=Path, default=ROOT)
    try:
        print(json.dumps(preview(cli.parse_args().folder), ensure_ascii=False))
    except (ContractError, ValueError, OSError) as exc:
        cli.error(str(exc))
