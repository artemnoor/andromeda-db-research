"""Run with Product's backend Python from Product root, DB2 PG_BIN set."""

import hashlib
import json
import logging
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

root = Path.cwd()
if "--source" in sys.argv:
    sys.path.insert(0, str(root / "backend/db_v2"))
from andromeda_db2.sandbox import Sandbox
from andromeda_db2.sandbox.runtime import local_env


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def exercise(box, mode, state):
    box.verify()
    from andromeda_api.main import create_app

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(create_app(), access_log=False, log_level="critical")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(150):
                if server.started:
                    break
                time.sleep(0.1)
            assert server.started
            if mode in {"browser", "baseline"}:
                from andromeda_api.application.prof_test_results import token_sha256
                from andromeda_db2.compat import revoke_result

                sync = box.home / mode
                with subprocess.Popen(
                    [
                        "node",
                        Path(__file__).with_name("browser.mjs"),
                        str(sock.getsockname()[1]),
                        mode,
                    ],
                    cwd=root / "frontend",
                    env=local_env(),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                ) as child:
                    child.stdin.write(
                        json.dumps({"sync": str(sync), "token": state}).encode()
                    )
                    child.stdin.close()
                    for _ in range(600):
                        if (
                            sync.with_suffix(".ready").is_file()
                            or child.poll() is not None
                        ):
                            break
                        time.sleep(0.1)
                    assert sync.with_suffix(".ready").is_file(), (
                        "Browser readiness failed"
                    )
                    if not revoke_result(
                        box.dsn("editor"), token_sha256=token_sha256(state)
                    ):
                        raise RuntimeError("Browser revocation failed")
                    sync.with_suffix(".done").touch()
                    if child.wait(timeout=55):
                        raise RuntimeError("Browser recheck failed")
                    return json.loads(child.stdout.read())
            result = subprocess.run(
                [
                    "node",
                    Path(__file__).with_name("probe.mjs"),
                    str(sock.getsockname()[1]),
                    mode,
                ],
                cwd=root / "frontend",
                input=state,
                env=local_env(),
                capture_output=True,
                check=False,
                timeout=100,
            )
            if result.returncode:
                raise RuntimeError(
                    f"Node probe failed in {mode} (exit {result.returncode})"
                )
            return json.loads(result.stdout)
        finally:
            server.should_exit = True
            thread.join(15)
            assert not thread.is_alive()


def run():
    if not __debug__:
        raise RuntimeError("Run without -O")
    logging.disable(logging.CRITICAL)
    from andromeda_api.application.compat_import import publish_bundle
    from andromeda_api.application.prof_test_results import token_sha256
    from andromeda_db2.compat import delete_result, revoke_result

    os.environ["ANDROMEDA_DATA_MODE"] = "db2"
    evidence = {
        "product": git("rev-parse", "HEAD"),
        "sdk": "source" if "--source" in sys.argv else "environment",
        "working_tree_delta": git("diff", "--name-only", "HEAD").splitlines(),
    }
    paths = [
        "backend/db_v2/andromeda_db2/sql/0026_compat.sql",
        "backend/services/api/src/andromeda_api/dependencies/db2.py",
        "backend/services/api/src/andromeda_api/application/verified_result.py",
        "backend/db_v2/andromeda_db2/compat.py",
        "frontend/scripts/verify-db2-result.mjs",
        "frontend/src/features/prof-test/prof-test-report.ts",
        "frontend/src/features/prof-test/model.ts",
        "frontend/src/features/prof-test/prof-test-page.tsx",
    ]
    evidence["files"] = {
        name: git("hash-object", name) for name in paths if Path(name).exists()
    }
    tmp = Path(tempfile.mkdtemp(prefix="profile5-"))
    try:
        box = Sandbox(Path(tmp) / "lab", creating=True)
        try:
            box.init_cluster()
            box.verify(control=True)
            box.prepare_roles()
            box.migrate()
            box.verify()
            publish_bundle(box.dsn("importer"), root / "backend/data/bmstu-2026")
            os.environ["ANDROMEDA_DB2_DSN"] = box.dsn("reader")
            os.environ["ANDROMEDA_DB2_EDITOR_DSN"] = box.dsn("editor")
            first = exercise(box, "save", b"")
            keys = first.pop("state")
            private = json.dumps(keys).encode()
            evidence["initial"] = first
            box.stop()
            assert not (box.pg / "postmaster.pid").exists()
            box.start()
            box.verify()
            evidence["replay"] = exercise(box, "resolve", private)
            with box.connect() as conn:
                version, blob, count = conn.execute("""
                    SELECT p.algorithm_version,p.ranking_blob,count(*)
                    FROM compat.result s JOIN compat.result_policy p USING(policy_version,algorithm_version)
                    WHERE s.status='active' GROUP BY 1,2
                """).fetchone()
                evidence["registry"] = {
                    "algorithm": version,
                    "active": count,
                    "model_matches": blob
                    == git("hash-object", "frontend/src/features/prof-test/model.ts"),
                }
            removed = {}
            for name, operation in [
                ("adaptive", revoke_result),
                ("adaptiveNeutral", delete_result),
            ]:
                token = keys[name]
                assert operation(box.dsn("editor"), token_sha256=token_sha256(token))
                removed[name] = token
            evidence["removed"] = exercise(box, "removed", json.dumps(removed).encode())
            with box.connect() as conn:
                evidence["events"] = dict(
                    conn.execute(
                        "SELECT action,count(*) FROM compat.result_event GROUP BY action"
                    ).fetchall()
                )
                evidence["erased_payloads"] = conn.execute(
                    "SELECT count(*) FROM compat.result WHERE status IN ('revoked','deleted') "
                    "AND payload IS NULL AND payload_sha256 IS NULL"
                ).fetchone()[0]
                # Reproduce an inconsistent old client snapshot directly via the v1 SDK.
                prior = conn.execute(
                    "SELECT payload FROM compat.result WHERE token_sha256=%s",
                    (token_sha256(keys["normal"]),),
                ).fetchone()[0]
            from andromeda_db2.compat import ResultStore, canonical, snapshot, withdraw

            with snapshot(box.dsn("reader")) as reader:
                replay = reader.replay_inputs()
            replay["snapshot"] = prior
            store = ResultStore(box.dsn("reader"))
            if "--baseline-ui" in sys.argv:
                token = secrets.token_urlsafe(32)
                assert (
                    store.save(
                        token_sha256=token_sha256(token),
                        payload=prior,
                        payload_sha256=hashlib.sha256(
                            canonical(prior).encode()
                        ).hexdigest(),
                    )
                    == "created"
                )
                evidence["baseline"] = exercise(box, "baseline", token)
            replay["verifier"] = "0" * 64
            evidence["different_verifier_exit"] = subprocess.run(
                ["node", "scripts/verify-db2-result.mjs"],
                cwd=root / "frontend",
                env=local_env(),
                input=json.dumps(replay).encode(),
                capture_output=True,
                check=False,
                timeout=10,
            ).returncode
            prior["recommendations"][0]["score"] = (first["firstScore"] + 1) % 101
            legacy = secrets.token_urlsafe(32)
            assert (
                store.save(
                    token_sha256=token_sha256(legacy),
                    payload=prior,
                    payload_sha256=hashlib.sha256(
                        canonical(prior).encode()
                    ).hexdigest(),
                )
                == "created"
            )
            evidence["prior_mismatch"] = exercise(
                box, "removed", json.dumps({"old": legacy}).encode()
            )["old"]
            with box.connect() as conn:
                evidence["prior_events"] = [
                    row[0]
                    for row in conn.execute(
                        "SELECT action FROM compat.result_event JOIN compat.result USING(result_id) "
                        "WHERE token_sha256=%s ORDER BY occurred_at",
                        (token_sha256(legacy),),
                    )
                ]
            if "--browser" in sys.argv:
                evidence["browser"] = exercise(box, "browser", keys["normal"])
            withdraw(box.dsn("editor"), prior["releaseKey"])
            evidence["withdrawn"] = exercise(
                box, "removed", json.dumps({"saved": keys["neutral"]}).encode()
            )["saved"]
        finally:
            box.stop()
            assert not (box.pg / "postmaster.pid").exists()
            evidence["stopped"] = True
    finally:
        if (
            evidence.get("stopped")
            and box.home.parent == tmp.resolve()
            and not tmp.is_symlink()
        ):
            shutil.rmtree(tmp)
    bad = ("score", "reason", "rank", "label", "missing", "answers")
    good = ("normal", "neutral", "adaptive", "adaptiveNeutral")
    evidence["checks"] = {
        "normal": all(first[k] == 200 and evidence["replay"][k]["exact"] for k in good),
        "invalid": all(
            first[k] == 422 and first.get(k + "Error") == "invalid_result_snapshot"
            for k in bad
        ),
        "no_signal": first["neutralSaved"] == 0 and first["neutralPdf"] == "blocked",
        "version": evidence["registry"]["model_matches"]
        and evidence["registry"]["active"] == 4,
        "erasure": list(evidence["removed"].values()) == [404, 404]
        and evidence["erased_payloads"] == 2,
        "audit": evidence["events"]
        == {
            "created": 4,
            "resolved": 4,
            "deleted": 1,
            "revoked": 1,
            "access_denied": 2,
        },
        "prior_mismatch": evidence["prior_mismatch"] in (404, 409, 422),
        "prior_audit": evidence["prior_events"] == ["created", "access_denied"],
        "wrong_verifier": evidence["different_verifier_exit"] == 11,
        "withdrawn": evidence["withdrawn"] == 503,
    }
    if "browser" in evidence:
        ui = evidence["browser"]
        evidence["checks"]["browser"] = (
            ui["external"] == ui["pageErrors"] == 0
            and ui["tabDenied"]
            and ui["backDenied"]
            and ui["hiddenCleared"]
            and all(ui[k][0] == 200 and ui[k][-1] == 404 for k in ("history", "tab"))
        )
    if "baseline" in evidence:
        old = evidence["baseline"]
        evidence["checks"]["baseline_reproduced"] = (
            old["external"] == old["pageErrors"] == 0
            and old["fromCache"]
            and old["tabVisible"]
            and old["backVisible"]
            and old["history"] == old["tab"] == [200]
        )
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    sys.exit(0 if all(evidence["checks"].values()) else 1)


if __name__ == "__main__":
    run()
