"""Run the original integration modules against fresh local PostgreSQL only."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path.cwd()
TESTS = ROOT / "tests/integration"
DATABASE = "academic_data_test"
EXPECTED = {
    "db_migrations": 3,
    "directus_permissions": 2,
    "runtime_admission_permissions": 5,
    "api_read_profile": 1,
    "directus_runtime": 1,
    "proposals_postgres": 15,
    "postgres_import": 5,
}


def environment():
    keep = {
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATH",
        "PATHEXT",
        "SYSTEMDRIVE",
        "TMP",
        "TEMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "ANDROMEDA_DB2_PG_BIN",
    }
    clean = {k: v for k, v in os.environ.items() if k.upper() in keep}
    clean.update(
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        ANDROMEDA_DATA_MODE="db1",
        ACADEMIC_DATA_ENV="test",
        LOGNAME="legacy-test",
        ANDROMEDA_PROFILE_EXPECT_BATCHED="1",
    )
    return clean


def check_target(pg, connection, name):
    directory, port, db, address, version = connection.execute(
        """SELECT textsend(current_setting('data_directory')),inet_server_port(),
                  current_database(),host(inet_server_addr()),current_setting('server_version_num')"""
    ).fetchone()
    try:
        directory = directory.decode("utf-8")
    except UnicodeDecodeError:
        if os.name != "nt":
            raise
        directory = directory.decode("mbcs")
    if (
        Path(directory).resolve() != pg.data.resolve()
        or port != pg.port
        or db != name
        or address != "127.0.0.1"
        or version != "160012"
        or port == 55474
    ):
        raise RuntimeError("unexpected PostgreSQL instance")


def prepare(pg):
    password = secrets.token_urlsafe(32)
    with psycopg.connect(pg.admin_dsn("postgres"), autocommit=True) as conn:
        check_target(pg, conn, "postgres")
        # Bound WAL growth on the temporary server during repeated large imports.
        conn.execute("ALTER SYSTEM SET min_wal_size = '32MB'")
        conn.execute("ALTER SYSTEM SET max_wal_size = '64MB'")
        conn.execute("ALTER SYSTEM SET wal_compression = 'on'")
        conn.execute("SELECT pg_reload_conf()")
        conn.execute(
            sql.SQL("CREATE ROLE andromeda_test LOGIN SUPERUSER PASSWORD {}").format(
                sql.Literal(password)
            )
        )
        conn.execute("CREATE DATABASE academic_data_test OWNER andromeda_test")
    url = f"postgresql://andromeda_test:{password}@127.0.0.1:{pg.port}/{DATABASE}"
    with psycopg.connect(url) as conn:
        check_target(pg, conn, DATABASE)
    return url.replace("postgresql:", "postgresql+psycopg:")


def size(path):
    if os.name == "nt":
        import ctypes

        allocated = ctypes.windll.kernel32.GetCompressedFileSizeW
        allocated.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        allocated.restype = ctypes.c_uint32

    total = 0
    for folder, _, names in os.walk(path):
        for name in names:
            file = Path(folder) / name
            try:
                if os.name == "nt":
                    value = allocated(str(file), None)
                    if value == 0xFFFFFFFF:
                        value = file.stat().st_size
                else:
                    value = file.stat().st_blocks * 512
                total += value
            except FileNotFoundError:
                continue
    return total


def execute(command, env, tmp, result):
    with subprocess.Popen(
        [sys.executable, "-B", *command],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as proc:
        deadline = time.monotonic() + 3600
        try:
            while proc.poll() is None:
                used = size(tmp)
                result["peak_sample_bytes"] = max(result["peak_sample_bytes"], used)
                if used > 670_000_000:
                    raise BufferError("temporary storage limit")
                if time.monotonic() > deadline:
                    raise TimeoutError("test process")
                time.sleep(0.65)
            return proc.returncode
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def module(name, env, tmp, result):
    report = tmp / f"{name}.xml"
    code = execute(
        [
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "-o",
            "tmp_path_retention_policy=failed",
            f"--basetemp={tmp / name}",
            f"--junitxml={report}",
            f"tests/integration/test_{name}.py",
        ],
        env,
        tmp,
        result,
    )
    cases = {}
    if report.is_file():
        for index, case in enumerate(ET.parse(report).iter("testcase"), 1):
            key, has_params, _ = case.get("name", "").partition("[")
            if not re.fullmatch(r"test_[a-z0-9_]+", key):
                key = "collection_error"
            if has_params:
                key += f"[{index}]"
            verdict = "PASS"
            for node in case:
                if node.tag in ("error", "failure"):
                    verdict = "FAIL"
                    lines = re.findall(r"test_" + name + r"\.py:(\d+)", node.text or "")
                    if lines:
                        result.setdefault("failure_lines", {})[key] = list(
                            map(int, lines)
                        )
                    break
                if node.tag == "skipped":
                    verdict = "SKIP"
            cases[key] = verdict
    passed = list(cases.values()).count("PASS")
    skipped = list(cases.values()).count("SKIP")
    status = "FAIL"
    if code == 0 and len(cases) == EXPECTED[name]:
        if passed == EXPECTED[name]:
            status = "PASS"
        elif name == "directus_runtime" and skipped == 1:
            status = "PARTIAL"
    result["modules"][name] = {
        "status": status,
        "exit_code": code,
        "expected": EXPECTED[name],
        "passed": passed,
        "skipped": skipped,
        "cases": cases,
    }
    if status == "PARTIAL":
        result["modules"][name].update(
            reason="requires_separate_docker_run",
            supplement="api/legacy_directus/runtime.py",
        )
    if name == "api_read_profile" and status == "PASS":
        data = json.loads(
            Path(env["ANDROMEDA_PROFILE_OUTPUT"]).read_text(encoding="utf-8")
        )
        result["profile"] = {
            "plans": data["studyPlanCatalog"]["records"],
            "pages": data["studyPlanCatalog"]["pages"],
            "query_limit": 20,
            "queries": {
                k: v["sql_query_count"]
                for k, v in data.items()
                if isinstance(v, dict) and "sql_query_count" in v
            },
        }


def group(names, result):
    from helpers import DisposableCluster

    with tempfile.TemporaryDirectory(prefix="legacy-") as raw:
        tmp = Path(raw).resolve()
        if os.name == "nt":
            # Only mark this newly created empty NTFS directory for compression.
            subprocess.run(
                ["compact.exe", "/C", "/Q", str(tmp)],
                check=False,
                capture_output=True,
                timeout=30,
            )
        env = dict(
            os.environ,
            TMP=str(tmp),
            TEMP=str(tmp),
            TMPDIR=str(tmp),
            ANDROMEDA_PROFILE_OUTPUT=str(tmp / "profile.json"),
        )
        pg = DisposableCluster(tmp / "pg")
        try:
            pg.start()
            env["ACADEMIC_DATA_DATABASE_URL"] = prepare(pg)
            if "postgres_import" not in names:
                setup = "from andromeda_api.cli import run_database_upgrade; run_database_upgrade()"
                if "api_read_profile" in names:
                    setup += (
                        "; from andromeda_api.application.publication import publish_reviewed_bundle"
                        "; from pathlib import Path"
                        "; assert publish_reviewed_bundle(Path('data/bmstu-2026'), "
                        "actor='compat-test')['outcome'] == 'committed'"
                    )
                if execute(["-c", setup], env, tmp, result):
                    raise RuntimeError("legacy bootstrap")
            for name in names:
                result["step"] = name
                module(name, env, tmp, result)
        finally:
            pg.stop()


def run(result):
    clean = environment()
    os.environ.clear()
    os.environ.update(clean)
    if not os.environ.get("ANDROMEDA_DB2_PG_BIN") or not __debug__:
        raise ValueError("PostgreSQL 16.12 and assertions required")
    if set(TESTS.glob("test_*.py")) != {TESTS / f"test_{name}.py" for name in EXPECTED}:
        raise ValueError("integration inventory changed")
    sys.path.insert(0, str(ROOT / "db_v2/tests"))
    for names in (
        (
            "db_migrations",
            "runtime_admission_permissions",
            "api_read_profile",
            "directus_permissions",
            "directus_runtime",
        ),
        ("proposals_postgres",),
        ("postgres_import",),
    ):
        result["step"] = "setup_" + names[0]
        group(names, result)
    del result["step"]
    states = {m["status"] for m in result["modules"].values()}
    result["status"] = (
        "FAIL" if "FAIL" in states else "PARTIAL" if "PARTIAL" in states else "PASS"
    )


if __name__ == "__main__":
    outcome = {
        "status": "FAIL",
        "postgresql": "16.12",
        "mode": "db1",
        "source": "backend/data/bmstu-2026",
        "peak_sample_bytes": 0,
        "modules": {},
    }
    try:
        run(outcome)
    except Exception as exc:  # noqa: BLE001 - suppress DSNs and private test data
        outcome["error"] = type(exc).__name__
        outcome["lines"] = [
            f.lineno
            for f in traceback.extract_tb(exc.__traceback__)
            if f.filename == __file__
        ]
    print(json.dumps(outcome))
    raise SystemExit(int(outcome["status"] == "FAIL"))
