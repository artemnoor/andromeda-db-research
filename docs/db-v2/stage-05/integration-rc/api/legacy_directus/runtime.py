"""Run the unchanged legacy Directus HTTP smoke against fresh local containers."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import xml.etree.ElementTree as ET
from contextlib import ExitStack, contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import legacy_suite as legacy

DOCKER = [
    "docker",
    "--host",
    "npipe:////./pipe/docker_engine"
    if os.name == "nt"
    else "unix:///var/run/docker.sock",
]
APP = "directus/directus:12.4.1"
PG = "postgres:16.12"
LOCAL = "127.0.0.1"
DB = "academic_data_test"
USER = "andromeda_test"
ROLE = "andromeda_directus_runtime"
TEST = "tests/integration/test_directus_runtime.py"
CASE = "test_authenticated_directus_viewer_navigation_and_release_data"
METADATA = "platform/directus/metadata/apply_metadata.py"


def docker(*args, settings=None):
    result = subprocess.run(
        [*DOCKER, *args],
        env={**os.environ, **(settings or {})},
        capture_output=True,
        timeout=100,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("local container operation")
    return result.stdout.decode("utf-8").strip()


@contextmanager
def local_service(helper, service):
    """Two fixed loopback services. The containers have no published ports."""
    port = {"postgres": 5432, "directus": 8055}[service]
    node = """
    const socket=require('node:net').connect(PORT,'127.0.0.1');
    socket.once('error',()=>process.exit(1));
    socket.once('close',()=>process.stdin.destroy());
    process.stdin.pipe(socket).pipe(process.stdout);
    """.replace("PORT", str(port))

    class Request(socketserver.BaseRequestHandler):
        def handle(self):
            with subprocess.Popen(
                [*DOCKER, "exec", "-i", helper, "node", "-e", node],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            ) as child:

                def write():
                    try:
                        while data := self.request.recv(65536):
                            child.stdin.write(data)
                            child.stdin.flush()
                    except OSError:
                        pass
                    finally:
                        try:
                            child.stdin.close()
                        except OSError:
                            pass

                self.request.settimeout(120)
                sender = threading.Thread(target=write, daemon=True)
                sender.start()
                try:
                    while data := child.stdout.read1(65536):
                        self.request.sendall(data)
                except OSError:
                    pass
                finally:
                    try:
                        self.request.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    if child.poll() is None:
                        child.kill()
                    sender.join(3)

    with socketserver.ThreadingTCPServer((LOCAL, 0), Request) as server:
        server.daemon_threads = True
        server.handle_error = lambda *_: None
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join(5)


def verify(url, path):
    with psycopg.connect(url, connect_timeout=10) as conn:
        row = conn.execute("""
            SELECT current_setting('data_directory'),inet_server_port(),current_database(),
                   host(inet_server_addr()),current_setting('server_version_num'),current_user
        """).fetchone()
        if row != (path, 5432, DB, LOCAL, "160012", USER):
            raise RuntimeError("unexpected test database")


def ready(app):
    check = "fetch('http://127.0.0.1:8055/server/ping').then(r=>r.text()).then(t=>console.log(t)).catch(()=>console.log('offline'))"
    for _ in range(80):
        if docker("exec", app, "node", "-e", check) == "pong":
            return
        time.sleep(0.5)
    raise TimeoutError("Directus")


def execute(args, env):
    result = subprocess.run(
        [sys.executable, "-B", *args],
        capture_output=True,
        env=env,
        timeout=1200,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("legacy command")


def smoke(env, tmp, out):
    xml = tmp / "result.xml"
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            f"--basetemp={tmp / 'pytest'}",
            f"--junitxml={xml}",
            TEST,
        ],
        env=env,
        capture_output=True,
        timeout=600,
        check=False,
    )
    cases = list(ET.parse(xml).iter("testcase"))
    if len(cases) != 1 or cases[0].get("name") != CASE:
        raise RuntimeError("unexpected case count")
    case = cases[0]
    out["test_exit_code"] = result.returncode
    if list(case) or result.returncode:
        text = " ".join(n.text or "" for n in case)
        out["test_lines"] = [
            int(line) for line in re.findall(r"test_directus_runtime\.py:(\d+)", text)
        ]
        out["archive_error"] = "release bundle archive is missing" in text
        raise RuntimeError("runtime test")
    manifests = Path(METADATA).parent
    catalog = json.loads((manifests / "collections.json").read_text(encoding="utf-8"))
    relations = json.loads((manifests / "relations.json").read_text(encoding="utf-8"))
    out.update(
        passed=1,
        skipped=0,
        cases={CASE: "PASS"},
        collections=sum(not c.get("hidden", False) for c in catalog["collections"]),
        presets=len(catalog["presets"]),
        relations=len(relations["relations"]),
    )


def run(out):
    if not __debug__ or not all(Path(p).is_file() for p in (TEST, METADATA)):
        raise ValueError("use backend directory and enable assertions")
    env = legacy.environment()
    for k in list(os.environ):
        if k.startswith("DOCKER_"):
            del os.environ[k]
    with ExitStack() as stack:
        tmp = Path(
            stack.enter_context(tempfile.TemporaryDirectory(prefix="legacy-http-"))
        )
        env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), NO_PROXY="*")
        name = "db1http" + secrets.token_hex(8)
        out["step"] = "isolation"
        network = docker("network", "create", "--internal", name)
        stack.callback(docker, "network", "rm", network)
        if docker("network", "inspect", "-f", "{{.Internal}}", network) != "true":
            raise RuntimeError("internal network required")

        def start(image, net, settings, *options, command=()):
            flags = [arg for key in settings for arg in ("-e", key)]
            cid = docker(
                "run",
                "-d",
                "--pull",
                "never",
                "--network",
                net,
                *flags,
                *options,
                image,
                *command,
                settings=settings,
            )
            stack.callback(docker, "rm", "-fv", cid)
            return cid

        out["step"] = "postgres"
        password = secrets.token_hex(24)
        path = "/var/lib/postgresql/data/" + name
        db = start(
            PG,
            network,
            {
                "POSTGRES_DB": DB,
                "POSTGRES_USER": USER,
                "POSTGRES_PASSWORD": password,
                "PGDATA": path,
                "POSTGRES_INITDB_ARGS": "--auth-host=scram-sha-256 --auth-local=trust",
            },
            "--tmpfs",
            "/var/lib/postgresql/data:size=560m",
            command=(
                "postgres",
                "-c",
                "listen_addresses=127.0.0.1",
                "-c",
                "min_wal_size=32MB",
                "-c",
                "max_wal_size=64MB",
                "-c",
                "wal_compression=on",
            ),
        )
        for _ in range(60):
            if docker("inspect", "-f", "{{.State.Running}}", db) != "true":
                raise RuntimeError("postgres exited")
            if not subprocess.run(
                [*DOCKER, "exec", db, "pg_isready", "-h", LOCAL, "-U", USER, "-d", DB],
                capture_output=True,
                timeout=10,
                check=False,
            ).returncode:
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("postgres")
        net = "container:" + db
        helper = start(
            APP,
            net,
            {},
            "--entrypoint",
            "node",
            command=("-e", "setInterval(()=>{},60000)"),
        )
        pg_port = stack.enter_context(local_service(helper, "postgres"))
        if pg_port == 55474:
            raise RuntimeError("reserved port")
        url = f"postgresql://{USER}:{password}@{LOCAL}:{pg_port}/{DB}"
        out["step"] = "verify"
        verify(url, path)
        env["ACADEMIC_DATA_DATABASE_URL"] = url.replace(
            "postgresql:", "postgresql+psycopg:"
        )
        out["step"] = "migrations"
        execute(
            [
                "-c",
                "from andromeda_api.cli import run_database_upgrade; run_database_upgrade()",
            ],
            env,
        )
        verify(url, path)
        out["step"] = "seed"
        execute(
            [
                "-c",
                (
                    "from andromeda_api.application.publication import publish_reviewed_bundle;"
                    "from pathlib import Path; assert publish_reviewed_bundle(Path('data/bmstu-2026'),"
                    "actor='legacy-test')['outcome']=='committed'"
                ),
            ],
            env,
        )
        runtime_pw = secrets.token_hex(24)
        with psycopg.connect(url) as conn:
            first = conn.execute(
                "SELECT release_id FROM active_data_release WHERE slot_key='active'"
            ).fetchone()[0]
            conn.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(ROLE), sql.Literal(runtime_pw)
                )
            )
        out["step"] = "directus"
        admin = {
            "ADMIN_EMAIL": "viewer@example.com",
            "ADMIN_PASSWORD": secrets.token_hex(24),
        }
        app = start(
            APP,
            net,
            {
                **admin,
                "DB_CLIENT": "pg",
                "DB_HOST": LOCAL,
                "DB_PORT": "5432",
                "DB_DATABASE": DB,
                "DB_USER": ROLE,
                "DB_PASSWORD": runtime_pw,
                "DB_SEARCH_PATH": "array:directus_meta,directus_read",
                "SECRET": secrets.token_hex(32),
                "TELEMETRY": "false",
                "PUBLIC_REGISTRATION": "false",
                "EMAIL_TRANSPORT": "sendmail",
                "MARKETPLACE_TRUST": "none",
                "LOG_LEVEL": "warn",
                "HOST": LOCAL,
            },
        )
        ready(app)
        http = stack.enter_context(local_service(helper, "directus"))
        base = f"http://{LOCAL}:{http}"
        env.update(
            DIRECTUS_URL=base,
            DIRECTUS_TEST_URL=base,
            DIRECTUS_ADMIN_EMAIL=admin["ADMIN_EMAIL"],
            DIRECTUS_ADMIN_PASSWORD=admin["ADMIN_PASSWORD"],
        )
        verify(url, path)
        out["step"] = "metadata"
        execute([METADATA, "--mode", "core"], env)
        out["step"] = "restart"
        docker("restart", app)
        ready(app)
        verify(url, path)
        out["step"] = "pytest"
        smoke(env, tmp, out)
        out["step"] = "switch"
        with psycopg.connect(url) as conn:
            second = conn.execute(
                "SELECT release_id FROM active_data_release WHERE slot_key='active'"
            ).fetchone()[0]
            if not second or second == first:
                raise RuntimeError("no second release")
        out["step"] = "cleanup"
    out.update(status="PASS", release_changed=True)
    del out["step"]


if __name__ == "__main__":
    report = {
        "status": "FAIL",
        "mode": "db1",
        "postgresql": "16.12",
        "directus": "12.4.1",
        "source": "backend/data/bmstu-2026",
        "metadata": "core",
    }
    try:
        run(report)
    except Exception as exc:  # noqa: BLE001 - never emit DSNs, arguments or test data
        report.update(
            error=type(exc).__name__,
            lines=[
                f.lineno
                for f in traceback.extract_tb(exc.__traceback__)
                if f.filename == __file__
            ],
        )
    print(json.dumps(report))
    raise SystemExit(int(report["status"] != "PASS"))
