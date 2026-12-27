"""Exercise natural expiry on a disposable DB, with the real ASGI application."""

import argparse
import asyncio
import json
import logging
import os
import secrets
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import NamedTuple
from unittest.mock import patch
from uuid import uuid4

from andromeda_db2 import __version__
from andromeda_db2.compat import SnapshotResults
from andromeda_db2.portal import Portal
from andromeda_db2.sandbox import Sandbox, need

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scale.seed import seed

TRACE = {b"x-release-id", b"x-source-id"}


async def exchange(app, path, *, auditor=None, payload=None, after_start=None):
    headers = [(b"content-type", b"application/json")]
    if auditor:
        headers.append((b"authorization", b"Bearer " + auditor.encode()))
    scope = {
        "type": "http",
        "method": "POST" if payload else "GET",
        "scheme": "http",
        "http_version": "1.1",
        "path": path,
        "root_path": "",
        "query_string": b"",
        "headers": headers,
        "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 50000),
    }
    starts = []
    data = bytearray()
    sent = {}
    closed = False

    async def receive():
        return {
            "type": "http.request",
            "body": json.dumps(payload).encode() if payload else b"",
            "more_body": False,
        }

    async def send(message):
        if message["type"] == "http.response.start":
            starts.append(message["status"])
            sent.update(message["headers"])
            if after_start and message["status"] == 200:
                await asyncio.to_thread(after_start)
        elif message["type"] == "http.response.body":
            data.extend(message["body"])

    try:
        await app(scope, receive, send)
    except RuntimeError as error:
        if str(error) != "delivery_closed" or not after_start:
            raise
        closed = True
    need(len(starts) == 1, "Expected one response start")
    return starts[0], sent, data, closed


def pause_at(box, deadline):
    crossed = []

    def pause():
        with box.connect(autocommit=True) as db:
            need(
                db.execute("SELECT clock_timestamp() < %s", (deadline,)).fetchone()[0],
                "Deadline already passed before pause",
            )
            db.execute(
                "SELECT pg_sleep(greatest(0,extract(epoch from (%s-clock_timestamp())))+0.12)",
                (deadline,),
            )
            crossed.append(
                db.execute("SELECT clock_timestamp() >= %s", (deadline,)).fetchone()[0]
            )

    return pause, crossed


def arm_session(box, role):
    # Re-arm only between completed requests. The read itself sees no writer.
    with box.connect() as db:
        rows = db.execute(
            """UPDATE gov.server_session SET expires_at=clock_timestamp()+interval '2 seconds'
               WHERE actor_id=%s AND revoked_at IS NULL RETURNING expires_at""",
            (box.local["actors"][role],),
        ).fetchall()
        need(len(rows) == 1, "Expected exactly one synthetic session")
        return rows[0][0]


class SyntheticShare(NamedTuple):
    token: str
    expires_at: datetime


async def wait_in_logger(app, path, pause, request):
    """Observe the ASGI handoff, then expire access in a blocking handler."""
    from andromeda_api.main import logger

    order = []

    class SlowLog(logging.Handler):
        def emit(self, record):
            if record.msg.startswith("db2_response "):
                order.append("log")
                pause()

    previous = logger.level, logger.propagate
    handler = SlowLog()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        result = await exchange(
            app, path, **request, after_start=lambda: order.append("start")
        )
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous[0])
        logger.propagate = previous[1]
    need(order == ["start", "log"], "Logger interrupted final delivery check")
    return result


async def probe(
    app, box, path, release, method=None, auditor=None, share=None, slow_log=False
):
    request = {"auditor": auditor, "payload": share and {"token": share.token}}
    deadline = (
        share.expires_at if share else arm_session(box, "auditor" if auditor else "public")
    )
    status, headers, control, _ = await exchange(app, path, **request)
    need(
        status == 200
        and control
        and headers[b"x-release-id"].decode() == release
        and headers.get(b"x-source-id"),
        "Missing live control or source trace",
    )
    pause, crossed = pause_at(box, deadline)
    if method:
        reader = SnapshotResults if share else Portal
        original = getattr(reader, method)

        def delayed(*args, **kwargs):
            result = original(*args, **kwargs)
            pause()
            return result

        with patch.object(reader, method, delayed):
            code, trace, body, closed = await exchange(app, path, **request)
        rejected = (
            code == (404 if share else 401)
            and not TRACE.intersection(trace)
            and body != control
            and set(json.loads(body)) == {"error"}
            and json.loads(body)["error"]["code"]
            == ("result_not_found" if share else "invalid_identity")
        )
    else:
        if slow_log:
            code, trace, body, closed = await wait_in_logger(app, path, pause, request)
        else:
            code, trace, body, closed = await exchange(
                app, path, **request, after_start=pause
            )
        rejected = code == 200 and closed and not body
    need(crossed == [True], "Expected exactly one crossing of the database deadline")
    subsequent, _, _, _ = await exchange(app, path, **request)
    return {
        "control": status,
        "crossed_deadline": True,
        "start": code,
        "trace": bool(TRACE.intersection(trace)),
        "delivery_closed": closed,
        "zero_body": not body,
        "same_document": body == control,
        "subsequent": subsequent,
        "passed": rejected and subsequent == (404 if share else 401),
    }


async def synthetic_share(app, box, product, phase):
    from andromeda_api.application.compat_import import publish_bundle
    from andromeda_api.application.prof_test_results import token_sha256

    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    from test_compat import _request

    publication = publish_bundle(
        box.dsn("importer"), product / "backend/data/bmstu-2026"
    )
    release = publication["release_key"]
    fixture = _request(
        releaseKey=release, programCount=152, rankedProgramCount=127, otherPrograms=[]
    )["payload"]
    path = "/api/v1/prof-test/results"
    original, short = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    saved = await exchange(app, path, payload={"token": original, "snapshot": fixture})
    need(saved[0] == 200, "Synthetic snapshot save failed")
    # Insert a distinct, aged fixture. Preserve policy duration, payload and
    # digest from the API save. No trigger changes or edits to existing shares.
    with box.connect() as db:
        rows = db.execute(
            """WITH stamp AS MATERIALIZED (SELECT clock_timestamp()+interval '2 seconds' AS deadline)
               INSERT INTO compat.result(token_sha256,release_key,policy_version,algorithm_version,
                   schema_version,retention_seconds,saved_at,expires_at,payload,payload_sha256)
               SELECT %s,release_key,policy_version,algorithm_version,schema_version,retention_seconds,
                   deadline-make_interval(secs=>retention_seconds),deadline,payload,payload_sha256
               FROM compat.result CROSS JOIN stamp WHERE token_sha256=%s AND status='active'
               RETURNING expires_at""",
            (token_sha256(short), token_sha256(original)),
        ).fetchall()
        need(len(rows) == 1, "Synthetic aged snapshot missing")
    return await probe(
        app,
        box,
        path + "/resolve",
        release,
        method="resolve" if phase == "before_start" else None,
        share=SyntheticShare(short, rows[0][0]),
        slow_log=phase == "during_log",
    )


async def scenario(box, product):
    prior = seed(box, universities=1, programs=3)["releases"][-1]
    current = box.portal("curator").revoke(
        "u001-p002", prior, uuid4(), "Synthetic publication review"
    )["release_id"]
    audit = box.local["tokens"]["auditor"]
    base = "/api/v2/programs"
    cases = [
        ("program", base + "/u001-p001", current, None),
        ("catalog", base, current, None),
        ("history", base + "/u001-p002/history/" + prior, prior, audit),
        (
            "withdrawal",
            base + "/u001-p002/history/" + current + "/withdrawal",
            current,
            audit,
        ),
    ]
    results = {}
    with patch.dict(os.environ, box.api_environment()):
        from andromeda_api.main import create_app

        app = create_app()
        async with app.router.lifespan_context(app):
            for method, path, release, auditor in cases:
                for phase in ("before_start", "before_body"):
                    results[method + "_" + phase] = await probe(
                        app,
                        box,
                        path,
                        release,
                        method if phase == "before_start" else None,
                        auditor,
                    )
            results["catalog_during_log"] = await probe(
                app, box, base, current, slow_log=True
            )
            for phase in ("before_start", "before_body", "during_log"):
                results["profile_" + phase] = await synthetic_share(
                    app, box, product, phase
                )
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", type=Path, required=True)
    product = parser.parse_args().product.resolve()
    with tempfile.TemporaryDirectory(prefix="rc-expiry-") as work:
        box = Sandbox(Path(work) / "lab", creating=True)
        try:
            box.init_cluster()
            box.prepare_roles()
            box.migrate()
            result = {
                "sdk": __version__,
                "schema": box.schema(),
                "cases": asyncio.run(scenario(box, product)),
            }
        finally:
            box.stop()
    print(json.dumps(result, sort_keys=True), flush=True)
    need(
        all(case["passed"] for case in result["cases"].values()),
        "Natural expiry checks failed",
    )


if __name__ == "__main__":
    main()
