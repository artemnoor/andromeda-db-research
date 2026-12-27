"""Isolated Directus metadata store + local Andromeda DB2 HTTP server."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx

if not __debug__:
    print(json.dumps({"status": "FAIL", "reason": "assertions_required"}))
    raise SystemExit(1)

backend = Path.cwd()
sys.path[:0] = [str(backend / "db_v2/tests"), str(backend / "platform/directus")]
for key in list(os.environ):
    if (
        key.startswith(("PG", "ACADEMIC_DATA_", "ANDROMEDA_", "PROF_TEST_", "DOCKER_"))
        and key != "ANDROMEDA_DB2_PG_BIN"
    ) or key == "DATABASE_URL":
        del os.environ[key]
os.environ.update(ANDROMEDA_DATA_MODE="db2", PYTHONUTF8="1")
docker = [
    "docker",
    "--host",
    "npipe:////./pipe/docker_engine"
    if os.name == "nt"
    else "unix:///var/run/docker.sock",
]


def run(*args, env=None, stdin=None):
    proc = subprocess.run(
        [*docker, *args],
        input=stdin,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=100,
    )
    if proc.returncode:
        raise RuntimeError(f"Docker {args[0]} failed ({proc.returncode})")
    return proc.stdout.strip()


@contextmanager
def isolated():
    net = "db2studio" + secrets.token_hex(8)
    db, app = net + "pg", net + "app"
    with ExitStack() as cleanup:
        network = run("network", "create", "--internal", net)
        cleanup.callback(run, "network", "rm", network)

        def start(name, image, config, *args):
            flags = [value for k in config for value in ("-e", k)]
            cid = run(
                "run",
                "-d",
                "--pull",
                "never",
                "--network",
                net,
                "--name",
                name,
                *flags,
                *args,
                image,
                env={**os.environ, **config},
            )
            cleanup.callback(run, "rm", "-fv", cid)

        pw = secrets.token_hex(24)
        start(
            db,
            "postgres:16.12",
            {"POSTGRES_PASSWORD": secrets.token_hex(24)},
            "--tmpfs",
            "/var/lib/postgresql/data",
        )
        for _ in range(60):
            if run("inspect", "-f", "{{.State.Running}}", db) != "true":
                raise RuntimeError("Postgres exited")
            if not subprocess.call(
                [
                    *docker,
                    "exec",
                    db,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ):
                break
            time.sleep(0.5)
        run(
            "exec",
            "-i",
            db,
            "psql",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            stdin=f"CREATE ROLE studio LOGIN PASSWORD '{pw}'; CREATE DATABASE studio OWNER studio;",
        )
        auth = {"email": "admin@example.com", "password": secrets.token_hex(24)}
        start(
            app,
            "directus/directus:12.4.1",
            {
                "DB_CLIENT": "pg",
                "DB_HOST": db,
                "DB_PORT": "5432",
                "DB_USER": "studio",
                "DB_PASSWORD": pw,
                "DB_DATABASE": "studio",
                "SECRET": secrets.token_hex(32),
                "ADMIN_EMAIL": auth["email"],
                "ADMIN_PASSWORD": auth["password"],
                "TELEMETRY": "false",
                "MARKETPLACE_TRUST": "none",
                "LOG_LEVEL": "warn",
                "PUBLIC_REGISTRATION": "false",
                "EMAIL_TRANSPORT": "sendmail",
            },
        )

        class LocalTransport(httpx.BaseTransport):
            def handle_request(self, req):
                source = """
                const fs=require('node:fs');
                const {path,method,headers,body}=JSON.parse(fs.readFileSync(0,'utf8'));
                fetch('http://127.0.0.1:8055'+path,{method,headers,body:body||undefined,
                       redirect:'manual',signal:AbortSignal.timeout(6000)})
                  .then(async r=>console.log(JSON.stringify([r.status,await r.text()])))
                  .catch(()=>console.log('[503,""]'));
                """
                if run("inspect", "-f", "{{.State.Running}}", app) != "true":
                    raise RuntimeError("exited")
                raw = run(
                    "exec",
                    "-i",
                    app,
                    "node",
                    "-e",
                    source,
                    stdin=json.dumps(
                        {
                            "path": req.url.raw_path.decode(),
                            "method": req.method,
                            "headers": {
                                k: v
                                for k, v in req.headers.items()
                                if k in ("authorization", "content-type")
                            },
                            "body": req.content.decode(),
                        }
                    ),
                )
                status, content = json.loads(raw)
                return httpx.Response(status, content=content)

        with httpx.Client(
            base_url="http://127.0.0.1:8055", transport=LocalTransport()
        ) as client:
            for _ in range(60):
                if client.get("/server/ping").text == "pong":
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("Directus unavailable")
            yield client, auth


def request(client, path, body, token=None):
    response = client.post(path, headers=headers(token), json=body)
    if response.status_code not in (200, 201):
        raise RuntimeError(f"{path} returned {response.status_code}")
    return response.json()["data"]


def headers(token):
    return {"Authorization": f"Bearer {token}"} if token else {}


def granular_rules(client, admin, policy, viewer):
    """Probe the supported configuration on synthetic metadata only."""
    collection = "db2_notes"
    path = "/items/" + collection
    request(
        client,
        "/collections",
        {
            "collection": collection,
            "meta": {},
            "schema": {},
            "fields": [
                {"field": name, "type": "string", "schema": {}}
                for name in ("route", "note")
            ],
        },
        admin,
    )
    for route in ("programs", "directions"):
        request(client, path, {"route": route, "note": "fixture"}, admin)
    results = {}
    for kind, rules in (
        ("rows", {"fields": ["*"], "permissions": {"route": {"_eq": "programs"}}}),
        ("fields", {"fields": ["id", "route"]}),
    ):
        response = client.post(
            "/permissions",
            headers=headers(admin),
            json={
                "policy": policy,
                "collection": collection,
                "action": "read",
                **rules,
            },
        )
        if response.status_code == 403:
            assert "custom_permission_rules_enabled" in response.text
            results[kind] = {
                "status": "BLOCKED",
                "http": 403,
                "feature": "custom_permission_rules_enabled",
            }
        else:
            response.raise_for_status()
            permission = response.json()["data"]["id"]
            items = client.get(path, headers=headers(viewer)).json()["data"]
            if kind == "rows":
                assert [item["route"] for item in items] == ["programs"]
            else:
                assert sorted(item["route"] for item in items) == [
                    "directions",
                    "programs",
                ]
                assert all(set(item) == {"id", "route"} for item in items)
                assert (
                    client.get(
                        path, params={"fields": "note"}, headers=headers(viewer)
                    ).status_code
                    == 403
                )
            results[kind] = {"status": "PASS", "http": response.status_code}
            client.delete(
                f"/permissions/{permission}", headers=headers(admin)
            ).raise_for_status()
        assert client.get(path, headers=headers(viewer)).status_code == 403
    return results


def configure(client, auth):
    admin = request(client, "/auth/login", auth)["access_token"]

    def create(path, body):
        return request(client, path, body, admin)

    role = create("/roles", {"name": "Laboratory viewer"})["id"]
    policy = create("/policies", {"name": "Read public routes", "app_access": True})[
        "id"
    ]
    assignment = {"role": role, "policy": policy}
    link = create("/access", assignment)["id"]
    collection = "db2_catalog"
    create(
        "/collections",
        {
            "collection": collection,
            "meta": {"display_template": "{{route}}"},
            "schema": {},
            "fields": [
                {"field": name, "type": "string", "schema": {}} for name in ("route",)
            ],
        },
    )
    permission = create(
        "/permissions",
        {
            "policy": policy,
            "collection": collection,
            "action": "read",
            "fields": ["*"],
        },
    )["id"]
    for route in ["programs", "study-plans"]:
        create("/items/db2_catalog", {"route": route})
    viewer = {"email": "viewer@example.com", "password": secrets.token_hex(24)}
    create("/users", {**viewer, "role": role})
    token = request(client, "/auth/login", viewer)["access_token"]
    rules = granular_rules(client, admin, policy, token)
    other = {"email": "other@example.com", "password": secrets.token_hex(24)}
    empty = create("/roles", {"name": "No routes"})["id"]
    create("/users", {**other, "role": empty})
    denied = request(client, "/auth/login", other)["access_token"]
    path = "/items/db2_catalog"
    assert client.get(path, headers=headers(denied)).status_code == 403
    assert client.get(path).status_code == 403
    rows = client.get(path, headers=headers(token)).json()["data"]
    assert sorted(row["route"] for row in rows) == ["programs", "study-plans"]
    assert all(set(row) == {"route", "id"} for row in rows)
    assert client.get("/items/db2_notes", headers=headers(token)).status_code == 403
    assert (
        client.post(path, json={"route": "extra"}, headers=headers(token)).status_code
        == 403
    )
    assert (
        client.patch(
            path + "/1", json={"route": "extra"}, headers=headers(token)
        ).status_code
        == 403
    )
    assert client.delete(path + "/1", headers=headers(token)).status_code == 403
    return admin, permission, token, denied, link, assignment, rules


@contextmanager
def serve():
    import uvicorn
    from andromeda_api.main import create_app

    app = create_app()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started and app.state.engine is None
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=30
            ) as api:
                yield api
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def verify(studio, token, pg, admin, denied, link, assignment):
    import psycopg
    from andromeda_api.application.compat_import import publish_bundle
    from andromeda_db2.bootstrap import create_test_login
    from andromeda_db2.compat import publication_history, withdraw
    from db2_viewer import page
    from helpers import GROUP_FOR_ROLE, LOGIN_ROLES, run_migrations

    with psycopg.connect(pg.admin_dsn("postgres")) as conn:
        directory, port, db = conn.execute(
            "SELECT textsend(current_setting('data_directory')),inet_server_port(),current_database()"
        ).fetchone()
        try:
            directory = directory.decode("utf-8")
        except UnicodeDecodeError:
            if os.name != "nt":
                raise
            directory = directory.decode("mbcs")
        assert (
            Path(directory).resolve() == pg.data.resolve()
            and port == pg.port
            and db == "postgres"
        )
    name = "andromeda_db2_test_studio"
    assert run_migrations(pg.bootstrap(name)["migrator_dsn"], name).returncode == 0
    roles = {
        k: create_test_login(
            pg.admin_dsn("postgres"), name, LOGIN_ROLES[k], GROUP_FOR_ROLE[k]
        )[0]
        for k in LOGIN_ROLES
    }
    checks = {}
    for role, dsn in roles.items():
        with psycopg.connect(dsn) as conn:
            flags = conn.execute("""
                SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb,
                    pg_has_role(current_user,'andromeda_db2_owner','MEMBER'),
                    pg_has_role(current_user,'andromeda_db2_migrator','MEMBER'),
                    has_database_privilege(current_database(),'CREATE')
                FROM pg_roles WHERE rolname=current_user
            """).fetchone()
            assert flags == (False,) * 7
            count, unsafe, missing = conn.execute("""
                SELECT count(*), count(*) FILTER (WHERE
                      relowner <> 'andromeda_db2_owner'::regrole OR
                      has_table_privilege(c.oid,'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER') OR
                      has_any_column_privilege(c.oid,'SELECT,INSERT,UPDATE,REFERENCES')),
                      array_agg(nspname||'.'||relname ORDER BY nspname,relname) FILTER (WHERE NOT relrowsecurity)
                FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                WHERE c.relkind IN ('r','p') AND nspname NOT LIKE 'pg_%'
                  AND nspname <> 'information_schema'
            """).fetchone()
            assert count > 150 and unsafe == 0, (role, count, unsafe)
            assert set(missing or ()) <= {
                "db2_meta.environment",
                "db2_meta.alembic_version_db2",
                "db2_meta.remediation_0006_report",
            }, missing
            checks[role] = {"tables": count, "no_rls": len(missing or ())}
    receipt = publish_bundle(roles["importer"], backend / "data" / "bmstu-2026")
    os.environ["ANDROMEDA_DB2_DSN"] = roles["reader"]
    with serve() as api:
        paths = []

        def record(req):
            assert "authorization" not in req.headers
            paths.append(req.url.path)

        api.event_hooks["request"].append(record)
        responses = []
        api.event_hooks["response"].append(
            lambda response: responses.append(response.status_code)
        )
        try:
            page(studio, api, token, "directions")
        except PermissionError:
            pass
        else:
            raise AssertionError("missing bookmark")
        counts = {}
        cursors = {}
        assert not paths
        for route in ("programs", "study-plans"):
            first = page(studio, api, token, route)
            cursors[route] = first["page"]["next_cursor"]
            assert cursors[route]
            second = page(studio, api, token, route, cursors[route])
            for part in first, second:
                assert part["source_sha256"] == receipt["source_bundle_sha256"]
                assert part["page"]["release_key"] == receipt["release_key"]
            assert not second["page"]["next_cursor"]
            keys = [row["external_key"] for row in first["items"] + second["items"]]
            assert len(keys) == len(set(keys)) == 152
            counts[route] = len(keys)
        assert paths == ["/api/v1/" + route for route in counts for _ in range(2)]
        assert responses == [200] * len(paths)
        responses.clear()
        paths.clear()
        studio.delete(f"/access/{link}", headers=headers(admin)).raise_for_status()
        for key in (denied, token):
            for route in counts:
                try:
                    page(studio, api, key, route, cursors[route])
                except httpx.HTTPStatusError as exc:
                    assert exc.response.status_code == 403
                else:
                    raise AssertionError("role should have no bookmarks")
        assert not paths
        request(studio, "/access", assignment, admin)
        for route in counts:
            restored = page(studio, api, token, route, cursors[route])
            assert restored["page"]["release_key"] == receipt["release_key"]
            assert restored["source_sha256"] == receipt["source_bundle_sha256"]
        assert responses == [200] * len(counts)
        release = receipt["release_key"]
        reason = "Verify Directus stops serving withdrawn catalogue pages"
        decision = withdraw(roles["editor"], release, reason)
        _, event = publication_history(roles["reviewer"], release)
        assert event["action"] == "withdraw" and event["status"] == "recorded"
        assert event["reason"] == reason and event["actor"]
        assert event["release_key"] == decision["release_key"] == release
        assert event["source_bundle_sha256"] == receipt["source_bundle_sha256"]
        assert event["decision_id"] == decision["decision_id"]
        assert event["occurred_at"] == decision["withdrawn_at"]
        assert decision["replayed"] is False
        statuses = {}
        for route in counts:
            statuses[route] = []
            for cursor in (None, cursors[route]):
                try:
                    page(studio, api, token, route, cursor)
                except httpx.HTTPStatusError as exc:
                    assert exc.request.url.path == "/api/v1/" + route
                    assert exc.response.status_code == 503
                    body = exc.response.json()
                    assert body["error"]["code"] == "active_release_unavailable"
                    assert "items" not in body
                    statuses[route].append(exc.response.status_code)
                else:
                    raise AssertionError("stale release")
        return {
            "after_withdrawal": statuses,
            "withdrawal_code": "active_release_unavailable",
            "no_role_grant": 403,
            "role_grant_removed": 403,
            "denied_api_requests": 0,
            "role_grant_restored": 200,
            "table_checks": checks,
            "counts": counts,
            "withdrawn": 503,
            "source": receipt["source_bundle_sha256"],
        }


def main():
    from helpers import DisposableCluster

    assert (backend / "data/bmstu-2026").is_dir()
    with isolated() as (client, auth):
        admin, permission, token, denied, link, assignment, rules = configure(
            client, auth
        )
        with tempfile.TemporaryDirectory(prefix="db2studio") as tmp:
            pg = DisposableCluster(Path(tmp) / "cluster")
            try:
                pg.start()
                outcome = verify(client, token, pg, admin, denied, link, assignment)
                outcome["granular_permissions"] = rules
            finally:
                pg.stop()
        client.delete(
            f"/permissions/{permission}", headers=headers(admin)
        ).raise_for_status()
        assert (
            client.get("/items/db2_catalog", headers=headers(token)).status_code == 403
        )
    print(
        json.dumps(
            {**outcome, "anonymous": 403, "write": [403, 403, 403], "revoked": 403}
        )
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - never emit DSNs or response bodies
        import traceback

        lines = [
            frame.lineno
            for frame in traceback.extract_tb(exc.__traceback__)
            if frame.filename == __file__
        ]
        print(
            json.dumps({"status": "FAIL", "error": type(exc).__name__, "lines": lines})
        )
        raise SystemExit(1) from None
