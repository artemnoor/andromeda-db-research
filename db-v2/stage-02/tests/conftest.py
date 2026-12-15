# -*- coding: utf-8 -*-
import json
import os
import sys
from pathlib import Path

import pytest

STAGE = Path(__file__).resolve().parents[1]
VALIDATION = STAGE / "validation"
FIXTURES = STAGE / "fixtures"
sys.path.insert(0, str(VALIDATION))

from semantic_engine import Model, validate_instance  # noqa: E402


@pytest.fixture(scope="session")
def model_data():
    with open(STAGE / "domain-model.json", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="session")
def model(model_data):
    return Model(model_data)


@pytest.fixture(scope="session")
def schema():
    with open(STAGE / "domain-model.schema.json", encoding="utf-8") as f:
        return json.load(f)


def load_fixture(name):
    with open(FIXTURES / name, encoding="utf-8") as f:
        return json.load(f)


def issues_for(fixture):
    return validate_instance(fixture, Model())


def codes(issues):
    return [x["code"] for x in issues]
