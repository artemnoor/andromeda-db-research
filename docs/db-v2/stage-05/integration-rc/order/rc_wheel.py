"""Load the installed SDK before legacy test fixtures prepend their source tree.

Source-specific migration tests still run the checkout's alembic.ini. Other
operations and the fresh-cluster rehearsals migrate from the installed wheel.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import sys
import sysconfig
from pathlib import Path
from runpy import run_path

RELEASE = run_path(str(Path(__file__).resolve().parents[1] / "release_contract.py"))[
    "RELEASE"
]
PURELIB = Path(sysconfig.get_path("purelib")).resolve()
SDK = PURELIB / "andromeda_db2"
sys.path.insert(0, str(PURELIB))
try:
    package = importlib.import_module("andromeda_db2")
finally:
    sys.path.remove(str(PURELIB))

if Path(package.__file__).resolve().parent != SDK or package.__version__ != RELEASE.sdk:
    raise RuntimeError("The installed DB 2.0 wheel did not win import resolution")


def pytest_sessionfinish(session, exitstatus):
    paths = {}
    for name, mod in tuple(sys.modules.items()):
        if mod is None or not (
            name == "andromeda_db2" or name.startswith("andromeda_db2.")
        ):
            continue
        origin = getattr(mod, "__file__", None)
        if origin is None:
            if not getattr(mod, "__path__", None) or any(
                not Path(d).resolve().is_relative_to(SDK) for d in mod.__path__
            ):
                raise RuntimeError("Unknown SDK origin " + name)
            continue
        path = Path(origin).resolve()
        if not path.is_relative_to(SDK):
            raise RuntimeError("Unexpected SDK origin " + name)
        paths[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if "andromeda_db2" not in paths:
        raise RuntimeError("The installed SDK was unloaded")
    report = {
        "sdk": package.__version__,
        "exitstatus": int(exitstatus),
        "origin": "site-packages",
        "collected": session.testscollected,
        "modules": paths,
    }
    output = getattr(session.config.option, "xmlpath", None)
    if output:
        Path(output).with_suffix(".sdk.json").write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
