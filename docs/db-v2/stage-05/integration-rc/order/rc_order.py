"""Pytest hook for a second complete run with reversed execution order."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def pytest_collection_modifyitems(config, items):
    names = [x.nodeid for x in items]
    items.reverse()
    output = Path(config.option.xmlpath).with_suffix(".order.json")
    executed = [x.nodeid for x in items]
    if not names or executed != names[::-1] or len(names) != len(set(names)):
        raise RuntimeError("Unexpected collection")
    output.write_text(
        json.dumps(
            {
                "count": len(names),
                "forward": hashlib.sha256("\n".join(names).encode()).hexdigest(),
                "reverse": hashlib.sha256("\n".join(executed).encode()).hexdigest(),
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
