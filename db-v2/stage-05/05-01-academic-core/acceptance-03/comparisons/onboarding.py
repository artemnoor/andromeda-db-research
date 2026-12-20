"""Exercise the documented Russian quickstart through a newly installed console script.

No PostgreSQL cluster needed. Run in the verification environment with all
dependencies already installed. No network, user installs or checkout writes.
"""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Only run reviewed argument vectors, never evaluate a shell or a markdown fence.
WORKFLOW = (
    (
        "plan examples/library/volumes.tsv examples/library/contracts "
        "--include examples/library/shelves.csv --layout examples/library/layout.json --preview"
    ),
    (
        "scaffold examples/library/shelves.csv --kind ext_shelf --channel library "
        "--separator semicolon --key-column Код --key-field code -o shelf-draft"
    ),
    (
        "plan examples/library/shelves.csv shelf-draft/contracts "
        "--layout shelf-draft/layout.json --preview"
    ),
    (
        "plan examples/library/volumes.tsv examples/library/contracts "
        "--layout examples/library/layout.json --partial "
        "--known examples/library/shelves.example.json --preview"
    ),
    (
        "plan examples/library/volumes.tsv examples/library/contracts "
        "--include examples/library/shelves.csv --layout examples/library/layout.json "
        "--namespace east --preview --evidence-template east-bindings.json"
    ),
    (
        "evolve examples/library/revised/volumes.tsv examples/library/contracts "
        "--layout examples/library/layout.json -o library-next"
    ),
    "check library-next/contracts --complete",
    (
        "plan examples/library/revised/volumes.tsv library-next/contracts "
        "--include examples/library/shelves.csv --layout library-next/layout.json --preview"
    ),
    "compile library-next/contracts --complete --transaction -o library-next/install.sql",
    (
        "add examples/library/readings.tsv library-next/contracts --layout library-next/layout.json "
        "--kind ext_reading --channel library --key-column Код --key-field code "
        "--link Книга volume volumes.tsv --field Дата day date --field Мест seats integer "
        "-o library-events"
    ),
    "check library-events/contracts --complete",
    (
        "plan examples/library/readings.tsv library-events/contracts "
        "--include examples/library/revised/volumes.tsv --include examples/library/shelves.csv "
        "--layout library-events/layout.json --preview"
    ),
    "compile library-events/contracts --complete --transaction -o library-events/install.sql",
    "scaffold examples/reading_rooms/rooms.csv --kind ext_room --channel reading --separator semicolon --key-column Корпус --key-column Аудитория --field Корпус building text --field Аудитория number text --field Название name text -o rooms",
    "add examples/reading_rooms/visits.tsv rooms/contracts --layout rooms/layout.json --kind ext_visit --channel reading --key-column Код --key-field code --link-key room rooms.csv Корпус Аудитория --field Читателей visitors integer -o rooms-visits",
    "plan examples/reading_rooms/visits.tsv rooms-visits/contracts --include examples/reading_rooms/rooms.csv --layout rooms-visits/layout.json --preview --evidence-template rooms-visits/keys.json",
    "compile rooms-visits/contracts --complete --transaction -o rooms-visits/install.sql",
    "plan examples/library/volumes.tsv examples/library/contracts --include examples/library/shelves.csv --layout examples/library/layout.json --prior examples/library/shelves.example.json --preview",
    "bundle examples/herbarium/tables.toml --strict -o herbarium",
    "check herbarium/contracts --complete",
    "compile herbarium/contracts --complete --transaction -o herbarium/install.sql",
)
EXPECTED = (
    {"ext_shelf@1": 2, "ext_volume@1": 2},
    {"ext_shelf@1": 2},
    {"ext_volume@1": 2},
    {"ext_shelf@1": 2, "ext_volume@1": 2},
    {"ext_shelf@1": 2, "ext_volume@2": 3},
    {"ext_shelf@1": 2, "ext_volume@2": 3, "ext_reading@1": 2},
    {"ext_room@1": 3, "ext_visit@1": 2},
    {"ext_shelf@1": 2, "ext_volume@1": 2},
    {"ext_cabinet@1": 2, "ext_specimen@1": 3, "ext_card@1": 3},
)


def invoke(argv, cwd, env, *, fails=False):
    p = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        encoding="utf-8",
        capture_output=True,
        timeout=180,
        check=False,
    )
    if p.returncode != (2 if fails else 0):
        raise RuntimeError(
            f"status {p.returncode} from {Path(argv[0]).name}: {p.stderr[-900:]}"
        )
    if fails:
        assert "Traceback" not in p.stderr and "error:" in p.stderr
    return p.stdout


def exercise(product, temp):
    source = product / "backend/db_v2"
    doc = (source / "QUICKSTART.ru.md").read_text(encoding="utf-8-sig")
    steps = [
        shlex.split(line)[1:]
        for line in doc.splitlines()
        if line.startswith("andromeda-types ")
    ]
    reviewed = [shlex.split(step) for step in WORKFLOW]
    assert steps == reviewed
    install = temp / "installed"
    build = temp / "build"
    run = temp / "Каталог читателя"
    run.mkdir()
    for folder in ("examples/library", "examples/reading_rooms", "examples/herbarium"):
        shutil.copytree(source / folder, run / folder)
    shutil.copytree(
        source / "andromeda_db2",
        build / "andromeda_db2",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy(source / "pyproject.toml", build)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH", None)
    for name in (
        "DATABASE_URL",
        "ANDROMEDA_DB2_URL",
        "AUDIT_ADMIN_DSN",
        "AUDIT_TEMPLATE_DB",
    ):
        env.pop(name, None)
    invoke(
        [
            sys.executable,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-index",
            "--disable-pip-version-check",
            "--no-build-isolation",
            "--no-cache-dir",
            "--no-deps",
            "--no-compile",
            "--ignore-installed",
            "--prefix",
            str(install),
            ".",
        ],
        build,
        env,
    )
    (package,) = install.rglob("andromeda_db2/__init__.py")
    env["PYTHONPATH"] = str(package.parent.parent)
    cli = install / (
        "Scripts/andromeda-types.exe" if os.name == "nt" else "bin/andromeda-types"
    )
    assert cli.is_file()
    pkg = invoke(
        [
            sys.executable,
            "-c",
            "import andromeda_db2 as m;print(m.__file__);print(m.__version__)",
        ],
        run,
        env,
    ).splitlines()
    assert Path(pkg[0]).is_relative_to(install)
    plans = []
    for argv in reviewed:
        result = invoke([cli, *argv], run, env)
        if argv[0] in ("plan", "bundle"):
            data = json.loads(result)
            assert data["versions"] == EXPECTED[len(plans)]
            rows = sum(data["versions"].values())
            assert data["rows"] == rows and data["preview"] is True
            assert data["missing"] == {"observation_id": rows, "decision_id": rows}
            channel = "reading" if "ext_room@1" in data["versions"] else "library"
            if argv[0] == "bundle":
                assert not data["generated_fields"] and "--strict" in argv
                channel = "herbarium"
            assert data["channels"] == [channel] and data["prerequisites"] == []
            if "--prior" in argv:
                compare = data["bindings"]
                assert compare == {"matched": 2, "new": 2, "outside_input": 0}
            plans.append(rows)
    assert len(plans) == len(EXPECTED)
    compiled = run / "library-next/install.sql"
    sql = compiled.read_text(encoding="utf-8").strip()
    assert sql.startswith("BEGIN;") and sql.endswith("COMMIT;")
    assert sql.count("ext.install(") == 3
    linked = run / "library-events"
    added = (linked / "install.sql").read_text(encoding="utf-8").strip()
    assert added.startswith("BEGIN;") and added.endswith("COMMIT;")
    assert added.count("ext.install(") == 4
    for earlier in (run / "library-next/contracts").glob("*.json"):
        assert (
            earlier.read_bytes() == (linked / "contracts" / earlier.name).read_bytes()
        )
    target = json.loads((linked / "layout.json").read_text(encoding="utf-8"))[
        "readings.tsv"
    ]
    assert target["local"] == ["volume"] and target["key_field"] == "code"
    schema = json.loads(
        invoke([cli, "schema", "examples/library/contracts/volume.toml"], run, env)
    )
    assert schema["properties"]["shelf"]["x-target"] == "ext_shelf"
    assert "price" not in schema["required"] and "title" in schema["required"]
    # Repeating commands must leave the operator's prior output intact.
    template = json.loads((run / "east-bindings.json").read_text(encoding="utf-8"))
    assert template == {
        f"east.ext_{kind}:00{n}": [None, None]
        for kind in ("shelf", "volume")
        for n in (1, 2)
    }
    invoke(
        [cli, *reviewed[4][:-3], "--evidence", "east-bindings.json"],
        run,
        env,
        fails=True,
    )
    rooms = run / "rooms-visits"
    room_keys = json.loads((rooms / "keys.json").read_text(encoding="utf-8"))
    assert room_keys == {
        key: [None, None]
        for key in (
            'ext_room#["А","001"]',
            'ext_room#["А","002"]',
            'ext_room#["Б","001"]',
            "ext_visit:001",
            "ext_visit:002",
        )
    }
    compound = (rooms / "install.sql").read_text(encoding="utf-8").strip()
    assert compound.startswith("BEGIN;") and compound.endswith("COMMIT;")
    assert compound.count("ext.install(") == 2
    herbarium = run / "herbarium"
    layout = json.loads((herbarium / "layout.json").read_bytes())
    assert layout["cards.tsv"]["columns"]["Код"] == "key"
    assert layout["cards.tsv"]["link_columns"] == {"specimen": ["Код"]}
    assert layout["specimens.csv"]["link_columns"] == {"cabinet": ["Корпус", "Шкаф"]}
    artefacts = {p: p.read_bytes() for p in herbarium.rglob("*") if p.is_file()}
    assert len(artefacts) == 5
    compiled_bundle = artefacts[herbarium / "install.sql"].decode("utf8").strip()
    assert compiled_bundle.startswith("BEGIN;") and compiled_bundle.endswith("COMMIT;")
    assert compiled_bundle.count("ext.install(") == 3
    for step in (1, 4, 5, 8, 9, 12, 13, 14, 15, 16, 18, 20):
        invoke([cli, *reviewed[step]], run, env, fails=True)
    assert all(p.read_bytes() == data for p, data in artefacts.items())
    assert compiled.read_text(encoding="utf-8").strip() == sql
    assert (linked / "install.sql").read_text(encoding="utf-8").strip() == added
    assert (rooms / "install.sql").read_text(encoding="utf-8").strip() == compound
    assert json.loads((rooms / "keys.json").read_text(encoding="utf-8")) == room_keys
    invoke([cli, *reviewed[0][:-1]], run, env, fails=True)
    variants = json.loads(
        invoke(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve().with_name("draft_variants.py")),
            ],
            run,
            env,
        )
    )
    return {
        "variants": variants,
        "version": pkg[1],
        "commands_in_quickstart": len(reviewed),
        "preview_sizes": plans,
        "install_calls": 3,
        "schema_checked": True,
        "overwrite_rejected": 12,
        "drafted_together": 3,
        "linked_scalar_and_composite": True,
        "composite_keys": 3,
        "binding_preview": compare,
        "expanded_install_calls": 4,
        "earlier_contracts_kept": 3,
        "unbound_write_plan_rejected": True,
    }


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("product", type=Path)
    args = cli.parse_args()
    root = args.product.resolve(strict=True)
    env = os.environ.copy()
    assert not invoke(["git", "status", "--porcelain"], root, env)
    head = invoke(["git", "rev-parse", "HEAD"], root, env).strip()
    with tempfile.TemporaryDirectory() as work:
        result = exercise(root, Path(work))
    assert not invoke(["git", "status", "--porcelain"], root, env)
    assert head == invoke(["git", "rev-parse", "HEAD"], root, env).strip()
    print(json.dumps({"product": head, "offline": result}, indent=2))


if __name__ == "__main__":
    main()
