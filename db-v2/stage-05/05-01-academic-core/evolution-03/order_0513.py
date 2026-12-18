"""Exercise the actual list of collected tests in a deterministic order."""
import random

import pytest


def pytest_addoption(parser):
    group = parser.getgroup("Stage 05.1.3")
    group.addoption("--order-0513", choices=("normal", "reverse", "shuffle"), default="normal")
    group.addoption("--seed-0513", type=int, default=513)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    order = config.getoption("--order-0513")
    if order == "reverse":
        items.reverse()
    elif order == "shuffle":
        random.Random(config.getoption("--seed-0513")).shuffle(items)
