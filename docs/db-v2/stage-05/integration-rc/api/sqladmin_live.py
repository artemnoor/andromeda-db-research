"""Exercise the private SQLAdmin service with a fresh local DB2 publication."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path


def wait_for(path):
    until = time.monotonic() + 90
    while not path.exists():
        if time.monotonic() > until:
            raise TimeoutError(path.name)
        time.sleep(0.05)


def exercise(root):
    import app
    import psycopg
    from starlette.testclient import TestClient

    password = secrets.token_urlsafe(24)
    salt = secrets.token_bytes(16)
    private = root / "credentials"
    private.mkdir(mode=0o700)
    (private / "password-verifier").write_text(
        salt.hex() + ":" + app.password_digest(password, salt).hex(), encoding="ascii"
    )
    (private / "session-key").write_text(secrets.token_urlsafe(32), encoding="ascii")
    os.environ["CREDENTIALS_DIRECTORY"] = str(private)
    dsn = os.environ.pop("ANDROMEDA_DB2_DSN")
    try:
        app.create_app()
    except RuntimeError as error:
        assert "academic_read" in str(error)
    else:
        raise AssertionError("Missing DB2 DSN did not stop startup")
    os.environ["ANDROMEDA_DB2_DSN"] = dsn
    service = app.create_app()
    receipt = json.loads((root / "publication.json").read_text())
    release = receipt["release_key"]
    origin = "http://127.0.0.1"
    login = "/console/login"
    programs = "/console/educational-programs/list"
    paths = ["/console/" + view.replace("_", "-") + "/list" for view, *_ in app.VIEWS]
    assert len(set(paths)) == 10
    locked = False

    async def observe(scope, receive, send):
        async def watch(message):
            nonlocal locked
            if (
                not locked
                and scope.get("path") == programs
                and message["type"] == "http.response.body"
                and release.encode() in message["body"]
            ):
                # Observe the real reader transaction on a second connection
                # before allowing the ASGI consumer to take the body.
                with psycopg.connect(dsn) as conn:
                    locked = conn.execute("""
                        SELECT EXISTS (
                            SELECT FROM pg_locks l JOIN pg_stat_activity a USING(pid)
                            WHERE l.locktype='advisory' AND l.classid=260026 AND l.objid=1
                              AND l.mode='ShareLock' AND l.granted AND a.usename=current_user
                              AND a.datname=current_database() AND a.pid<>pg_backend_pid()
                        )""").fetchone()[0]
                assert locked
            await send(message)

        await service(scope, receive, watch)

    with TestClient(observe, base_url=origin, follow_redirects=False) as client:
        for path in ["/console/", *paths]:
            response = client.get(path)
            assert response.status_code == 303 and response.headers["location"] == login
            assert release not in response.text
        assert client.get(login, headers={"host": "invalid.local"}).status_code == 400
        credentials = {"username": app.ADMIN_USER, "password": password}
        assert client.post(login, data=credentials).status_code == 401
        headers = {"origin": origin}
        assert (
            client.post(
                login, headers=headers, data=dict(credentials, password="")
            ).status_code
            == 401
        )
        assert client.get(programs).status_code == 303
        assert client.post(login, headers=headers, data=credentials).status_code == 303
        assert receipt["source_bundle_sha256"] in client.get("/console/").text
        counts = {}
        for path in paths:
            response = client.get(path)
            assert response.status_code == 200 and release in response.text, path
            assert "no-store" in response.headers["cache-control"]
            assert "https://" not in response.text and "http://" not in response.text
            if "source-artifacts" in path:
                assert (
                    "Закрытый реестр" in response.text and "<table" not in response.text
                )
            else:
                assert "<table" in response.text, path
                if "place-quota-assertions" in path:
                    assert "Записей нет" in response.text
                else:
                    assert "<td>" in response.text, path
                counts[path.split("/")[2]] = int(
                    response.text.split("Найдено ")[1].split()[0]
                )
        assert counts == {
            "active-release": 1,
            "educational-programs": 152,
            "directions": 53,
            "departments": 77,
            "admission-campaigns": 1,
            "program-offerings": 127,
            "admission-statistics": 318,
            "place-quota-assertions": 0,
            "study-plans": 152,
        }, counts
        assert locked
        pages = [client.get(programs, params={"page": i}).text for i in range(1, 5)]
        keys = [
            part.split("</td>")[0]
            for page in pages
            for part in page.split("<tr><td>")[1:]
        ]
        assert len(set(keys)) == len(keys) == 152
        found = client.get(programs, params={"search": keys[-1]}).text
        assert keys[-1] in found and "Найдено 1 ·" in found
        descending = client.get(
            programs, params={"sortBy": "external_key", "sort": "desc"}
        )
        assert descending.text.split("<tr><td>")[1].startswith(keys[-1] + "</td>")
        assert (
            client.get("/console/admission-statistics/list?sortBy=score").status_code
            == 200
        )
        assert (
            client.get("/console/program-offerings/list?sortBy=year").status_code == 200
        )
        assert client.get(programs + "?sortBy=unknown").status_code == 400
        assert client.get(programs + "?page=0").status_code == 400
        assert client.post(programs).status_code == 405
        assert client.get("/console/educational-programs/create").status_code == 404
        assert client.get("/console/results/list").status_code == 404
        (root / "withdraw").touch()
        wait_for(root / "withdrawn")
        for path in ["/console/", *paths]:
            response = client.get(path)
            assert response.status_code == 503 and "недоступен" in response.text
            assert release not in response.text and keys[0] not in response.text
            assert "no-store" in response.headers["cache-control"]
        assert client.post("/console/logout", headers=headers).status_code == 303
        assert client.get(programs).status_code == 303

    print(
        json.dumps(
            {
                "status": "PASS",
                "sdk": version("andromeda-db2"),
                "postgresql": "16.12",
                "release": release,
                "counts": counts,
                "locked_during_send": locked,
                "private_sources": "unavailable",
                "withdrawn_503": len(paths) + 1,
                "unauthenticated_303": len(paths) + 1,
            }
        )
    )


def run(product, studio):
    from andromeda_api.application.compat_import import publish_bundle
    from andromeda_db2.compat import publication_history, withdraw
    from andromeda_db2.sandbox import Sandbox, need

    os.environ.setdefault("ANDROMEDA_DB2_PG_BIN", os.getenv("PG_BIN", ""))
    need(os.environ["ANDROMEDA_DB2_PG_BIN"], "Set ANDROMEDA_DB2_PG_BIN or PG_BIN")
    backend = product / "backend"
    service = backend / "services/sqladmin"
    with tempfile.TemporaryDirectory(prefix="db2-console-") as tmp:
        home = Path(tmp)
        root = home / "service"
        root.mkdir()
        sandbox = Sandbox(home / "pg-home", creating=True)
        try:
            sandbox.init_cluster()
            sandbox.prepare_roles()
            sandbox.migrate()
            sandbox.verify()
            with sandbox.connect("reader") as conn:
                need(
                    conn.execute("""
                    SELECT current_user='rc_reader' AND pg_has_role(current_user,
                        'andromeda_db2_reader','USAGE') AND NOT has_table_privilege(
                            current_user, 'compat.record', 'SELECT')
                    """).fetchone()[0],
                    "Unexpected reader privileges",
                )
            receipt = publish_bundle(
                sandbox.dsn("importer"), backend / "data/bmstu-2026"
            )
            (root / "publication.json").write_text(
                json.dumps(
                    {
                        key: receipt[key]
                        for key in ("release_key", "source_bundle_sha256")
                    }
                ),
                encoding="ascii",
            )
            env = dict(os.environ, ANDROMEDA_DB2_DSN=sandbox.dsn("reader"))

            def invoke():
                return subprocess.run(
                    [
                        studio,
                        "-I",
                        "-B",
                        "-X",
                        "utf8",
                        Path(__file__).resolve(),
                        "--exercise",
                        root,
                    ],
                    cwd=service,
                    env=env,
                    check=True,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    timeout=180,
                )

            with ThreadPoolExecutor(max_workers=1) as pool:
                child = pool.submit(invoke)
                while not (root / "withdraw").exists() and not child.done():
                    time.sleep(0.05)
                if not child.done():
                    sandbox.verify()
                    release = receipt["release_key"]
                    reason = "Verify SQLAdmin blocks access to a withdrawn publication"
                    result_receipt = withdraw(sandbox.dsn("editor"), release, reason)
                    _, event = publication_history(sandbox.dsn("reviewer"), release)
                    need(
                        event["action"] == "withdraw"
                        and event["status"] == "recorded"
                        and event["reason"] == reason
                        and event["actor"]
                        and event["release_key"]
                        == result_receipt["release_key"]
                        == release
                        and event["source_bundle_sha256"]
                        == receipt["source_bundle_sha256"]
                        and event["decision_id"] == result_receipt["decision_id"]
                        and event["occurred_at"] == result_receipt["withdrawn_at"]
                        and result_receipt["replayed"] is False,
                        "SQLAdmin withdrawal audit mismatch",
                    )
                    (root / "withdrawn").touch()
                result = json.loads(child.result().stdout)
                need(result["sdk"] == version("andromeda-db2"), "SDK mismatch")
                result["schema"] = sandbox.schema()
                print(json.dumps(result, sort_keys=True))
        finally:
            sandbox.stop()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    if len(sys.argv) == 3 and sys.argv[1] == "--exercise":
        sys.path.insert(0, str(Path.cwd()))
        exercise(Path(sys.argv[2]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--product", type=Path, required=True)
        parser.add_argument("--studio-python", type=Path, required=True)
        args = parser.parse_args()
        for key in list(os.environ):
            if key not in {"ANDROMEDA_DB2_PG_BIN", "PG_BIN"} and (
                key.startswith(("ANDROMEDA_", "PG", "SQLADMIN_", "ACADEMIC_DATA_"))
                or key in {"DATABASE_URL", "CREDENTIALS_DIRECTORY", "PYTHONPATH"}
            ):
                del os.environ[key]
        os.environ["ANDROMEDA_DATA_MODE"] = "db2"
        run(args.product.resolve(strict=True), args.studio_python.absolute())
