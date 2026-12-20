"""Measure only local SQLite map footprint, with deterministic synthetic identifiers."""

import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from andromeda_db2.extensions import Journal

ORG = str(UUID(int=1))
CHANNEL = "festival"


def measure(folder, count, releases=6):
    database = folder / f"{count}.sqlite"
    journal = Journal(database, namespace="sizing")
    base = None
    samples = []
    rows = {}
    for number in range(count):
        key = f"ext_quota:Q{number:07d}"
        rows[key] = {
            "kind": "ext_quota",
            "schema_version": 1,
            "source_key": key,
            "entity_id": str(UUID(int=1000 + number)),
            "version_id": str(UUID(int=1000 + count + number)),
        }
    first = next(iter(rows))
    old = rows[first]["version_id"]
    for index in range(releases):
        if index:
            rows[first] = {
                **rows[first],
                "version_id": str(UUID(int=1000 + 2 * count + index)),
            }
        event = journal.begin(
            ORG, CHANNEL, f"sample-{index}", fingerprint=f"synthetic-{index}", base=base
        )
        event = journal.advance(event, "written", bindings=rows)
        event = journal.advance(event, "finished")
        base = str(UUID(int=2 + index))
        event = journal.advance(event, "draft", release_id=base)
        event = journal.advance(event, "validated")
        event = journal.advance(event, "active")
        assert event.bindings == rows and journal.pending(ORG, CHANNEL) is None
        samples.append(database.stat().st_size)
    backup = folder / f"{count}.copy"
    journal.backup(backup)
    copy = Journal(backup, namespace="sizing", create=False)
    assert copy.bindings(ORG, CHANNEL, base) == rows
    assert copy.bindings(ORG, CHANNEL, UUID(int=2))[first]["version_id"] == old
    return {"rows": count, "size_bytes": samples, "backup_bytes": backup.stat().st_size}


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    with TemporaryDirectory() as work:
        result = [measure(Path(work), n) for n in (100, 1000, 10000)]
        print(
            json.dumps(
                {"sqlite": sqlite3.sqlite_version, "synthetic": True, "maps": result},
                indent=2,
            )
        )
