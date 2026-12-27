"""Independent Research expectations for the current Product release."""

import json
from pathlib import Path
from typing import NamedTuple


class Release(NamedTuple):
    sdk: str
    head: str
    tables: int
    installed_inputs: int

    @property
    def added_inputs(self):
        # The frozen 0027 wheel contains 200 package files.
        return self.installed_inputs - 200

    def product_inventory(self):
        """Read only for regression checks, never during SDK import verification."""
        path = Path(__file__).resolve().parent / "order/expected-product.json"
        cases = json.loads(path.read_bytes())
        if not cases or len(cases) != len(set(cases)):
            raise ValueError("Empty or duplicate Product test inventory")
        return len(cases), len({case.split("::", 1)[0] for case in cases})


RELEASE = Release(
    sdk="0.4.0rc14",
    head="0041_delivery_deadline",
    tables=218,
    installed_inputs=233,
)
