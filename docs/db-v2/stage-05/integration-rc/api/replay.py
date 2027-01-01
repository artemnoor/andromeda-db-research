"""Cross-check the BMSTU compatibility publication against a disposable legacy reference.

Run in the installed backend environment. No existing DSN is accepted. No credentials,
application data, source documents or local paths go into the JSON result.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql

# Importing the reference from the switch rehearsal must not parse that
# caller's flags, create directories or change its process environment.
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    backend = args.backend.resolve()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(backend / "db_v2" / "tests"))

    from helpers import (
        GROUP_FOR_ROLE,
        LOGIN_ROLES,
        run_migrations,
    )

    for key in list(os.environ):
        if (key.startswith(("PG", "ACADEMIC_DATA_", "ANDROMEDA_", "PROF_TEST_"))
                and key != "ANDROMEDA_DB2_PG_BIN") or key == "DATABASE_URL":
            del os.environ[key]
    os.environ.update(PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                      PYTHONDONTWRITEBYTECODE="1", ANDROMEDA_DATA_MODE="db1")
    if not os.environ.get("ANDROMEDA_DB2_PG_BIN"):
        raise SystemExit("Set ANDROMEDA_DB2_PG_BIN to a PostgreSQL 16.12 bin directory.")
    data = {"server_version": "16.12", "source": "backend/data/bmstu-2026", "legacy_tests": {}}


@contextmanager
def cluster():
    from helpers import DisposableCluster

    with tempfile.TemporaryDirectory(prefix="academic-compat-") as path:
        pg = DisposableCluster(Path(path) / "cluster")
        try:
            pg.start()
            if pg.port == 55474:
                raise RuntimeError("reserved port")
            with psycopg.connect(pg.admin_dsn("postgres")) as conn:
                directory, port, db = conn.execute(
                    "SELECT textsend(current_setting('data_directory')),inet_server_port(),current_database()"
                ).fetchone()
                try:
                    directory=directory.decode("utf-8")
                except UnicodeDecodeError:
                    if os.name!="nt":
                        raise
                    directory=directory.decode("mbcs")
                if (Path(directory).resolve() != pg.data.resolve()
                        or port != pg.port or db != "postgres"):
                    raise RuntimeError("unexpected PostgreSQL instance")
            yield pg
        finally:
            pg.stop()


def legacy(pg, name):
    password = secrets.token_urlsafe(32)
    with psycopg.connect(pg.admin_dsn("postgres"), autocommit=True) as conn:
        # Only the disposable cluster's bootstrap login owns the migration tests.
        conn.execute(sql.SQL("CREATE ROLE andromeda_test LOGIN SUPERUSER PASSWORD {}")
                     .format(sql.Literal(password)))
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER andromeda_test").format(sql.Identifier(name)))
    return f"postgresql+psycopg://andromeda_test:{password}@127.0.0.1:{pg.port}/{name}"


def original_tests():
    for suite, database, key, expected in (
        ("classification_repair", "academic_data_test", "ANDROMEDA_REPAIR_IT_DATABASE_URL", 6),
        ("prof_test_results", "academic_profile_ephemeral", "PROF_TEST_RESULTS_DATABASE_URL", 3),
    ):
        with cluster() as pg:
            env = dict(os.environ, ACADEMIC_DATA_ENV="test", ANDROMEDA_REPAIR_IT="1")
            env[key] = legacy(pg, database)
            report = out / (suite + ".xml")
            with (out / (suite + ".log")).open("wb") as stream:
                status = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
                     f"--junitxml={report}", f"services/api/tests/test_{suite}_postgres.py"],
                    cwd=backend, env=env, stdout=stream, stderr=subprocess.STDOUT, check=False,
                )
            cases = list(ET.parse(report).iter("testcase"))
            passed = [test.get("name") for test in cases if not list(test)]
            data["legacy_tests"][suite] = {"passed": passed, "expected": expected,
                                          "exit_code": status.returncode}
            save()
            if status.returncode or len(passed) != expected:
                raise RuntimeError(f"disposable legacy {suite} test failure")


def save():
    (out / "comparison.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                         encoding="utf-8")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def canonical_time(row):
    """TIMESTAMPTZ values compare as instants, retaining microseconds and nulls."""
    for key, value in row.items():
        if key in ("observed_at", "fetched_at", "starts_at", "ends_at") and value is not None:
            stamp = datetime.fromisoformat(value)
            if stamp.utcoffset() is None:
                raise ValueError("timezone missing")
            row[key] = stamp.astimezone(timezone.utc).isoformat()
        elif isinstance(value, dict) and key != "locator":
            canonical_time(value)
        elif isinstance(value, list):
            for child in value:
                if isinstance(child, dict):
                    canonical_time(child)


def read(client):
    release = client.get("/api/v1/release")
    release.raise_for_status()
    version = release.json()["release_key"]
    result = {}

    def page(name, path=None, **params):
        path = path or name
        rows = []
        params["limit"] = 100
        while True:
            response = client.get("/api/v1/" + path, params=params)
            response.raise_for_status()
            body = response.json()
            meta = body["page"]
            if meta["release_key"] != version:
                raise RuntimeError("release changed during comparison")
            rows += body["items"]
            if not meta["next_cursor"]:
                break
            if len(rows) >= meta["total_count"]:
                raise RuntimeError("cursor did not terminate")
            params["cursor"] = meta["next_cursor"]
        if len(rows) != meta["total_count"] or len({r["external_key"] for r in rows}) != len(rows):
            raise RuntimeError("missing or duplicate keys")
        result.setdefault(name, []).extend(rows)
        return rows

    for collection in ("directions", "programs", "departments", "requirements", "tuition",
                       "exams", "competition-pools", "place-quotas", "individual-achievements", "data-gaps"):
        page(collection)
    for campaign in page("campaigns"):
        for collection in ("calendar", "offerings"):
            page(collection, "campaigns/" + quote(campaign["external_key"], safe="") + "/" + collection)
    for kind in ("historical", "admission"):
        page(kind, "statistics", kind=kind)
    for plan in page("study-plans"):
        page("items", "study-plans/" + quote(plan["external_key"], safe="") + "/items")
    for rows in result.values():
        for row in rows:
            canonical_time(row)
            if "ingested_at" in row and not row.pop("ingested_at"):
                raise RuntimeError("missing physical ingestion timestamp")
    tax = client.get("/api/v1/subject-taxonomies/bmstu-subject-domain-16/v1")
    tax.raise_for_status()
    result["taxonomy"] = [tax.json()]
    return result, release.json(), tax.status_code


def reference():
    from andromeda_api.application.publication import publish_reviewed_bundle
    from andromeda_api.cli import run_database_upgrade
    from andromeda_api.main import create_app

    with cluster() as pg:
        os.environ.update(ACADEMIC_DATA_ENV="test",
                          ACADEMIC_DATA_DATABASE_URL=legacy(pg, "academic_data_test"))
        run_database_upgrade()
        report = publish_reviewed_bundle(backend / "data" / "bmstu-2026", actor="compat-test")
        if report["outcome"] != "committed":
            raise RuntimeError("legacy bootstrap failed")
        # Exercise the original API's grants independently of the bootstrap identity.
        password = secrets.token_urlsafe(32)
        with psycopg.connect(pg.admin_dsn("postgres")) as conn:
            conn.execute(sql.SQL("ALTER ROLE andromeda_api_runtime LOGIN PASSWORD {}")
                         .format(sql.Literal(password)))
        os.environ["ACADEMIC_DATA_DATABASE_URL"] = (
            f"postgresql+psycopg://andromeda_api_runtime:{password}@127.0.0.1:{pg.port}/academic_data_test"
        )
        data["reference_runtime"] = "andromeda_api_runtime"
        with TestClient(create_app()) as client:
            return read(client)


def current():
    from andromeda_api.application.compat_import import publish_bundle
    from andromeda_api.main import create_app
    from andromeda_db2.bootstrap import create_test_login

    os.environ.pop("ACADEMIC_DATA_DATABASE_URL", None)
    os.environ["ANDROMEDA_DATA_MODE"] = "db2"
    with cluster() as pg:
        name = "andromeda_db2_test_comparison"
        upgrade = run_migrations(pg.bootstrap(name)["migrator_dsn"], name)
        if upgrade.returncode:
            raise RuntimeError("DB 2.0 migration failed")
        roles = {k: create_test_login(pg.admin_dsn("postgres"), name, LOGIN_ROLES[k], GROUP_FOR_ROLE[k])[0]
                 for k in ("reader", "importer")}
        receipt = publish_bundle(roles["importer"], backend / "data" / "bmstu-2026")
        data["projection_sha256"] = receipt["projection_sha256"]
        os.environ["ANDROMEDA_DB2_DSN"] = roles["reader"]
        with TestClient(create_app()) as client:
            return read(client)


def compare():
    original_tests()
    print("legacy tests passed", flush=True)
    before, legacy_metadata, old_tax = reference()
    data["legacy"] = {"release": legacy_metadata, "taxonomy_http": old_tax}
    save()
    print("legacy application checked and cluster stopped", flush=True)
    after, current_metadata, new_tax = current()
    data["current"] = {"release": current_metadata, "taxonomy_http": new_tax}
    data["collections"] = {}
    ok = legacy_metadata["source_bundle_sha256"] == current_metadata["source_bundle_sha256"]
    for key in sorted(set(before) | set(after)):
        a, b = before.get(key, []), after.get(key, [])
        fields = sorted({f for x, y in zip(a, b) for f in set(x) | set(y) if x.get(f) != y.get(f)})
        data["collections"][key] = {
            "legacy_rows": len(a), "current_rows": len(b), "legacy_sha256": digest(a),
            "current_sha256": digest(b), "different_fields": fields, "equal": a == b,
        }
        ok &= a == b and digest(a) == digest(b)
    data["status"] = "PASS" if ok and new_tax == 200 else "FAIL"
    save()
    if data["status"] != "PASS":
        raise RuntimeError("check comparison.json")
    print("PASS", flush=True)


if __name__ == "__main__":
    compare()
