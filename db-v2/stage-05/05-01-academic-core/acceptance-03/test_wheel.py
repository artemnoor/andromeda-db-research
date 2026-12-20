"""Build the SDK offline, install it outside the tree, and upgrade a real local database."""

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from test_0512_legacy import legacy as legacy  # noqa: PLC0414 - pytest fixture

PROBE = """
import sys
from pathlib import Path
from importlib.metadata import distribution
root, examples = map(Path, sys.argv[1:])
sys.path.insert(0,str(root))
import andromeda_db2
from andromeda_db2.extensions import Bundle
from andromeda_db2.sources import CapturedFile
from datetime import datetime, timezone
from alembic import command
from alembic.config import Config
assert Path(andromeda_db2.__file__).is_relative_to(root)
dist = distribution("andromeda-db2")
assert dist.version == andromeda_db2.__version__
main = next(ep for ep in dist.entry_points if ep.name=="andromeda-types").load()
assert main(["check", "--complete", str(examples)]) == 0
assert len(Bundle.load(examples).read(examples/"instruments.csv",examples/"rooms.csv")) == 2
tables = examples.parent / "library"
captured = CapturedFile.read(tables/"shelves.csv", supplier="east",dataset="library",
    edition="december",observed_at=datetime(2026,12,12,tzinfo=timezone.utc))
assert captured.content_type=="text/csv" and captured.payload==(tables/"shelves.csv").read_bytes()
assert Bundle.load(tables/"contracts").plan(
    captured, layout=tables/"layout.json", partial=True, namespace="east",
    preview=True)["versions"]=={"ext_shelf@1":2}
plan = Bundle.load(tables/"contracts").plan(
    tables/"volumes.tsv",tables/"shelves.csv",layout=tables/"layout.json",preview=True)
assert plan["rows"]==4 and plan["missing"]==dict(observation_id=4,decision_id=4)
assert main(["plan",str(tables/"volumes.tsv"),str(tables/"contracts"),
             "--partial","--layout",str(tables/"layout.json"),"--known",
             str(tables/"shelves.example.json"),"--preview"])==0
out = root.parent/"bundle"
assert main(["scaffold", str(tables/"shelves.csv"), "--kind", "ext_shelf",
             "--channel", "library", "--key-column", "Код", "--key-field", "code",
             "--separator", "semicolon", "-o", str(out)])==0
assert Bundle.load(out/"contracts").plan(
    tables/"shelves.csv", layout=out/"layout.json", preview=True)["rows"]==2
next_out = root.parent/"next"
assert main(["evolve", str(tables/"revised/volumes.tsv"), str(tables/"contracts"),
             "--layout", str(tables/"layout.json"), "-o", str(next_out)])==0
next_bundle = Bundle.load(next_out/"contracts")
assert not next_bundle.prerequisites()
assert next_bundle.plan(tables/"revised/volumes.tsv",tables/"shelves.csv",
    layout=next_out/"layout.json",preview=True)["versions"]=={"ext_shelf@1":2,"ext_volume@2":3}
additional = root.parent/"expanded"
assert main(["add", str(tables/"readings.tsv"), str(next_out/"contracts"),
    "--layout", str(next_out/"layout.json"), "--channel", "library", "--kind", "ext_reading",
    "--key-column", "Код", "--key-field", "code", "--link", "Книга", "volume", "volumes.tsv",
    "--field", "Дата", "day", "date", "--field", "Мест", "seats", "integer", "-o", str(additional)])==0
expanded = Bundle.load(additional/"contracts")
assert not expanded.prerequisites()
assert expanded.plan(tables/"readings.tsv",tables/"revised/volumes.tsv",tables/"shelves.csv",
    layout=additional/"layout.json",preview=True)["versions"]=={
        "ext_shelf@1":2,"ext_volume@2":3,"ext_reading@1":2}
config=Config()
config.set_main_option("script_location","andromeda_db2:migrations")
command.upgrade(config, "head")
command.upgrade(config, "head")
"""


def test_installed_wheel(legacy, tmp_path):
    base = Path(os.environ["ANDROMEDA_PRODUCT_ROOT"]) / "backend/db_v2"
    source, install = tmp_path / "source", tmp_path / "installed"
    source.mkdir()
    shutil.copyfile(base / "pyproject.toml", source / "pyproject.toml")
    tracked = subprocess.check_output(
        ["git", "ls-files", "--", "andromeda_db2"],
        cwd=base,
        text=True,
        encoding="utf-8",
    ).splitlines()
    assert "andromeda_db2/sql/0012_identity_types.json" in tracked
    for name in tracked:
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / name, dest)
    pip = [
        sys.executable,
        "-I",
        "-B",
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
    ]
    subprocess.run(
        [*pip, "wheel", "--no-deps", "--no-build-isolation", "--no-index", str(source)],
        cwd=tmp_path,
        check=True,
        timeout=120,
        capture_output=True,
    )
    (wheel,) = tmp_path.glob("*.whl")
    with zipfile.ZipFile(wheel) as package:
        for name in tracked:
            assert package.read(name) == (base / name).read_bytes()
        assert all(
            not name.startswith(("examples/", "tests/")) for name in package.namelist()
        )
    subprocess.run(
        [
            *pip,
            "install",
            "--no-index",
            "--no-deps",
            "--no-compile",
            "--target",
            str(install),
            str(wheel),
        ],
        cwd=tmp_path,
        check=True,
        timeout=120,
        capture_output=True,
    )
    env = os.environ.copy()
    env.update(
        ANDROMEDA_DB2_ENVIRONMENT="test",
        ANDROMEDA_DB2_EXPECTED_DATABASE=legacy.database,
        ANDROMEDA_DB2_URL=legacy.migrator_dsn,
    )
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            PROBE,
            str(install),
            str(base / "examples/typed"),
        ],
        cwd=tmp_path,
        env=env,
        check=True,
        timeout=180,
        capture_output=True,
    )
    with legacy.admin() as c:
        assert c.execute(
            "SELECT version_num FROM db2_meta.alembic_version_db2"
        ).fetchall() == [("0017_temporal_basis",)]
        assert c.execute("SELECT count(*) FROM idn.builtin_writer").fetchone() == (13,)
