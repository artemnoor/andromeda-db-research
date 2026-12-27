"""Pause the real ASGI send callback while a DB 2.0 writer tries to commit.

Uses only a newly provisioned disposable cluster with artificial readers.
No network service or connection settings are accepted from the command line.
"""

import argparse
import asyncio
import json
import os
import secrets
import sys
import tempfile
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from andromeda_db2 import compat
from andromeda_db2.sandbox import Sandbox, need, reserve_port, runtime

from scale.seed import seed


async def request(app, path, pause=None, payload=None):
    status = 0
    body = bytearray()
    headers = {}

    async def receive():
        return {
            "type": "http.request",
            "body": json.dumps(payload).encode() if payload is not None else b"",
            "more_body": False,
        }

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = message["status"]
            headers.update(dict(message["headers"]))
            if pause is not None and status == 200:
                await pause()
        elif message["type"] == "http.response.body":
            body.extend(message["body"])

    scope = {
        "type": "http",
        "method": "POST" if payload is not None else "GET",
        "scheme": "http",
        "http_version": "1.1",
        "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 50000),
        "path": path,
        "root_path": "",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    await app(scope, receive, send)
    return status, headers, json.loads(body)


async def contend(app, box, url, writer, current, payload=None):
    pending = None
    state = None

    async def pause():
        nonlocal pending, state
        pending = asyncio.create_task(asyncio.to_thread(writer))
        with box.connect(autocommit=True) as db:
            for _ in range(150):
                if pending.done():
                    await pending
                    state = "committed_before_send"
                    break
                if db.execute("""SELECT EXISTS(SELECT FROM pg_stat_activity
                WHERE datname=current_database() AND wait_event_type='Lock'
                AND cardinality(pg_blocking_pids(pid))>0 AND
                (query ILIKE '%portal.activate%' OR query ILIKE '%compat.erase_result%' OR query ILIKE '%UPDATE gov.permission_grant%'))""").fetchone()[
                    0
                ]:
                    state = "waiting_until_send"
                    break
                await asyncio.sleep(0.01)

    status, headers, data = await request(app, url, pause, payload)
    need(status == 200 and pending is not None, "controlled read failed")
    need(
        (data["release_id"] if payload is None else data["snapshot"]["releaseKey"])
        == current
        == headers[b"x-release-id"].decode(),
        "release mismatch",
    )
    await asyncio.wait_for(pending, timeout=5)
    after, _, visible = await request(app, url, payload=payload)
    return {"during": state, "after": after, "release_confirmed": True}, visible


async def results(app, box, product):
    from andromeda_api.application.prof_test_results import token_sha256

    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    from andromeda_api.application.compat_import import publish_bundle
    from test_compat import _request

    release = publish_bundle(box.dsn("importer"), product / "backend/data/bmstu-2026")
    save = "/api/v1/prof-test/results"
    resolve = save + "/resolve"
    value = secrets.token_urlsafe(32)
    payload = _request(
        releaseKey=release["release_key"],
        programCount=152,
        rankedProgramCount=127,
        otherPrograms=[],
    )["payload"]
    command = {"token": value, "snapshot": payload}
    status, headers, _ = await request(app, save, payload=command)
    need(
        status == 200 and b"no-store" in headers[b"cache-control"],
        f"profile save: {status}",
    )

    def retract():
        need(
            compat.revoke_result(box.dsn("editor"), token_sha256=token_sha256(value)),
            "retraction failed",
        )

    held, _ = await contend(
        app, box, resolve, retract, payload["releaseKey"], {"token": value}
    )
    need(held["after"] == 404, "retracted result was accessible")
    for route, n, used in ((save, 60, 1), (resolve, 180, 2)):
        for _ in range(n - used):
            status, headers, _ = await request(app, route, payload={})
            need(status == 422, "invalid body unexpectedly accepted or gated")
        status, headers, _ = await request(app, route, payload={})
        need(
            status == 429
            and headers[b"retry-after"] == b"60"
            and b"no-store" in headers[b"cache-control"],
            "quota not enforced",
        )
    held["per_database_quotas"] = [60, 180]
    # A fresh OS process has its own FastAPI lifespan and cannot rely on
    # memory belonging to the parent. Both POST budgets must still be spent.
    port = reserve_port()
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "andromeda_api.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-proxy-headers",
        "--no-access-log",
        "--log-level",
        "warning",
    ]
    with runtime.child(
        cmd,
        box.home,
        {**runtime.local_env(), **box.api_environment()},
        box.home / "peer.log",
        listener=port,
    ) as peer:
        runtime.ready(peer, runtime.origin(port), box.portal().catalog()["release_id"])
        statuses = []
        for path in (save, resolve):
            with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as client:
                client.request(
                    "POST",
                    path,
                    body=b"{}",
                    headers={"Content-Type": "application/json"},
                )
                result = client.getresponse()
                result.read()
                statuses.append(result.status)
        need(statuses == [429, 429], f"Quotas reset across workers: {statuses}")
        held["new_process"] = statuses
    return held


async def scenario(box, product):
    meta = seed(box, universities=1, programs=3)
    current = meta["releases"][-1]
    result = {}
    with patch.dict(os.environ, box.api_environment()):
        from andromeda_api.main import create_app

        app = create_app()
        async with app.router.lifespan_context(app):
            for name, key in [("detail", "u001-p001"), ("catalog", "u001-p002")]:
                path = "/api/v2/programs" + ("/" + key if name == "detail" else "")

                def withdraw(card=key, expected=current):
                    return box.portal("curator").revoke(
                        card, expected, uuid4(), "Rechecking publication basis"
                    )

                observation, after = await contend(app, box, path, withdraw, current)
                result[name] = observation
                if name == "detail":
                    need(observation["after"] == 404, "withdrawn detail is current")
                else:
                    need(
                        observation["after"] == 200
                        and [x["id"] for x in after["items"]] == ["u001-p003"],
                        "withdrawn list is current",
                    )
                current = box.portal().catalog()["release_id"]

            result["shared_profile"] = await results(app, box, product)

            def expire():
                with box.connect() as db:
                    num = db.execute(
                        """UPDATE gov.permission_grant SET status='expired'
                        WHERE actor_id=%s AND status='active'""",
                        (box.local["actors"]["public"],),
                    ).rowcount
                    need(num == 1, "wrong lab permission count")

            result["grant"], _ = await contend(
                app, box, "/api/v2/programs/u001-p003", expire, current
            )
            need(result["grant"]["after"] == 403, "expired access still current")
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rc-asgi-") as work:
        box = Sandbox(Path(work) / "stand", creating=True)
        try:
            box.init_cluster()
            box.prepare_roles()
            box.migrate()
            result = asyncio.run(scenario(box, args.product.resolve()))
        finally:
            box.stop()
    print(json.dumps(result, sort_keys=True), flush=True)
    need(
        all(r["during"] == "waiting_until_send" for r in result.values()),
        "commit before response emission",
    )


if __name__ == "__main__":
    main()
