"""Build the two immutable source trees and install their wheels in fresh environments."""

from __future__ import annotations

import base64
import hashlib
import os
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

from packaging.requirements import Requirement

BASES = {
    "0023_adm_disclosure": ("2ce3966f9b9c5c44b888082d667a570022b84d96", "0.3.0.dev10"),
    "0024_curriculum": ("a7c11392fc5bf749ede102a0c50358064ba52855", "0.3.0.dev11"),
}


def clean_env():
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            ("ANDROMEDA_", "PG", "ACADEMIC_DATA_", "PYTHON", "GIT_", "UV_")
        )
        and k not in ("VIRTUAL_ENV", "DATABASE_URL", "PROF_TEST_RESULTS_DATABASE_URL")
    }
    env.update(
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        UV_OFFLINE="1",
        SOURCE_DATE_EPOCH="1704067200",
        UV_NO_PROGRESS="1",
        UV_PYTHON_DOWNLOADS="never",
        GIT_TERMINAL_PROMPT="0",
    )
    return env


def run(cmd, cwd):
    proc = subprocess.run(
        cmd, cwd=cwd, env=clean_env(), capture_output=True, timeout=300, check=False
    )
    if proc.returncode:
        # Keep absolute paths and credentials out of evidence.
        raise RuntimeError(f"{cmd[0]} {cmd[1]} exited {proc.returncode}")
    return proc.stdout


def copy_dependencies(py, lock, work):
    """Reuse only locked distributions of this interpreter, not its editable SDK."""
    site = Path(
        run(
            [
                str(py),
                "-I",
                "-X",
                "utf8",
                "-c",
                "import sysconfig; print(sysconfig.get_path('purelib'))",
            ],
            work,
        )
        .decode()
        .strip()
    ).resolve()
    if not site.is_relative_to(work.resolve()):
        raise RuntimeError("venv outside private work directory")
    for spec in lock.read_text(encoding="utf-8").splitlines():
        if not spec or spec[0] in " #":
            continue
        req = Requirement(spec.removesuffix(chr(92)).strip())
        if req.marker and not req.marker.evaluate():
            continue
        dist = distribution(req.name)
        if dist.version not in req.specifier or req.name == "andromeda-db2":
            raise RuntimeError(f"environment does not match uv.lock for {req.name}")
        root = Path(dist.locate_file("")).resolve()
        for item in dist.files:
            if ".." in item.parts or item.suffix == ".pyc":
                continue
            src = Path(dist.locate_file(item)).resolve()
            dest = (site / item).resolve()
            if not src.is_relative_to(root) or not dest.is_relative_to(site):
                raise RuntimeError("dependency path outside site-packages")
            if item.hash:
                digest = hashlib.new(item.hash.mode, src.read_bytes()).digest()
                if (
                    base64.urlsafe_b64encode(digest).decode().rstrip("=")
                    != item.hash.value
                ):
                    raise RuntimeError(f"RECORD mismatch for {req.name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)


def install(product: Path, work: Path, revision: str):
    commit, version = BASES[revision]
    backend = product / "backend"
    source = work / "tree"
    copied = work / "sdk"
    dist = work / "dist"
    env = work / "venv"
    py = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    lock = work / "requirements.txt"
    lock.write_bytes(
        run(
            [
                "uv",
                "export",
                "--frozen",
                "--package",
                "andromeda-db2",
                "--no-emit-project",
                "--no-dev",
                "--no-header",
                "--no-annotate",
            ],
            backend,
        )
    )
    run(
        ["git", "worktree", "add", "--detach", "--no-checkout", str(source), commit],
        product,
    )
    try:
        # Limit the checkout on low-space machines. No untracked build outputs enter it.
        run(["git", "sparse-checkout", "set", "backend/db_v2"], source)
        run(["git", "checkout", "--detach", commit], source)
        if run(["git", "rev-parse", "HEAD"], source).decode().strip() != commit:
            raise RuntimeError("incorrect worktree")
        if run(["git", "status", "--porcelain"], source):
            raise RuntimeError("unclean baseline")
        shutil.copytree(source / "backend" / "db_v2", copied)
    finally:
        run(["git", "worktree", "remove", str(source)], product)
    run(
        [
            "uv",
            "build",
            "--no-build-isolation",
            "--python",
            sys.executable,
            "--wheel",
            "--out-dir",
            str(dist),
            str(copied),
        ],
        work,
    )
    (wheel,) = tuple(dist.glob(f"andromeda_db2-{version}-*.whl"))
    run(["uv", "venv", "--python", sys.executable, str(env)], work)
    copy_dependencies(py, lock, work)
    run(["uv", "pip", "install", "--python", str(py), "--no-deps", str(wheel)], work)
    run(["uv", "pip", "check", "--python", str(py)], work)
    return py, {
        "commit": commit,
        "version": version,
        "dependencies_sha256": hashlib.sha256(lock.read_bytes()).hexdigest(),
        "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
    }
