"""Rehearse the normal product CLI, a fresh legacy reference and DB2 restore.

Only disposable local clusters are accepted. The frontend is rebuilt in each
process. Do not start another build or run a test against the same checkout.
"""

import _thread
import argparse
import collections
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from runpy import run_path
from time import perf_counter as clock

import httpx
import psycopg
from andromeda_db2 import __version__
from andromeda_db2.sandbox import Sandbox, reserve_port
from andromeda_db2.sandbox.__main__ import main as operator
from andromeda_db2.sandbox.integrity import snapshot
from andromeda_db2.sandbox.runtime import check_port, child, local_env, node, origin
from psycopg import sql as query

from api import replay
from operations import temporary

RELEASE = run_path(str(Path(__file__).resolve().parent / "release_contract.py"))[
    "RELEASE"
]


def save(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


canonical = replay.digest


def version(path):
    return subprocess.check_output(
        ["git", "-C", path, "rev-parse", "HEAD"], text=True
    ).strip()


def verify_heads():
    assert version(product) == product_sha and version(research) == research_sha


class SwitchRehearsal:
    def __init__(self, trace):
        self.trace = trace.resolve()
        assert not self.trace.exists() and not any(
            (d / ".git").exists() for d in (self.trace, *self.trace.parents)
        )
        self.trace.mkdir(parents=True, mode=0o700)
        self.api_port = reserve_port()
        self.web_port = reserve_port()
        assert self.api_port != self.web_port
        self.api = origin(self.api_port)
        self.web = origin(self.web_port)
        self.info = {
            "status": "RUNNING",
            "preflight": [],
            "product": product_sha,
            "research": research_sha,
            "sdk": __version__,
            "apps": {},
            "sha256": {
                f.name: sha(f)
                for f in [
                    rc / "switch.py",
                    rc / "web/switch-browser.mjs",
                    rc / "web/loopback.cjs",
                    rc / "api/replay.py",
                ]
            },
        }
        self.step = "boot"

    def phase(self, key):
        self.step = key
        print(key, flush=True)
        save(self.trace / "report.json", dict(self.info, step=self.step))

    def inactive(self, port):
        with socket.socket() as sock:
            sock.settimeout(0.5)
            assert sock.connect_ex(("127.0.0.1", int(port))) != 0

    def preflight(self):
        verify_heads()
        assert __version__ == RELEASE.sdk
        assert Path(sys.executable).resolve().is_relative_to(backend / ".venv")
        for d in [backend, frontend, backend / "services/api", product]:
            assert not any(
                (d / f).exists()
                for f in [
                    ".env",
                    ".env.local",
                    ".env.test",
                    ".env.production",
                    ".env.production.local",
                    ".env.development",
                    ".env.development.local",
                ]
            )
        for port in (self.web_port, self.api_port):
            check_port(port)
        assert Path(replay.__file__).resolve() == rc / "api/replay.py"
        self.info["preflight"] += [
            "isolated environment",
            "installed checkout",
            "loopback",
            "no dotenv overrides",
            "installed package",
        ]

    def cli(self, home, cmd, *args):
        self.phase("cli-" + cmd)
        start = clock()
        cp = subprocess.run(
            [sys.executable, "-m", "andromeda_db2.sandbox", "--home", home, cmd, *args],
            cwd=self.trace,
            env=baseline_env,
            check=False,
            timeout=420,
            capture_output=True,
        )
        if cp.returncode:
            # No driver messages, keys or raw environments in public outputs.
            raise RuntimeError(f"{cmd} failed ({cp.returncode})")
        v = json.loads(cp.stdout.decode("utf-8-sig").strip().splitlines()[-1])
        self.info.setdefault("cli", []).append(
            {
                "cmd": cmd,
                "exit": cp.returncode,
                "response_sha256": canonical(v),
                "elapsed": round(clock() - start, 3),
            }
        )
        return v

    def details(self, http, rows, release, modern, mode):
        from urllib.parse import quote

        detail = {}
        related = {}
        samples = collections.Counter()
        encoded = 0

        def ask(path, code=200):
            response = http.get("/api/v1/" + path)
            if response.status_code != code:
                raise RuntimeError(
                    "Unexpected status at "
                    + path.partition("/")[0]
                    + " "
                    + str(response.status_code)
                )
            if modern:
                assert response.headers.get(
                    "x-db-mode"
                ) == "db2" and response.headers.get("x-request-id")
            else:
                assert response.headers.get("x-db-mode") != "db2"
            samples[code] += 1
            if code != 200:
                return None
            value = response.json()
            if isinstance(value, dict):
                replay.canonical_time(value)
                if "ingested_at" in value:
                    assert value.pop("ingested_at")
            return value

        health = ask("health")
        assert health["active_release_key"] == release["release_key"]
        for entity in [
            "campaigns",
            "departments",
            "directions",
            "exams",
            "programs",
            "requirements",
            "study-plans",
        ]:
            branch = {}
            for item in rows[entity]:
                key = item["external_key"]
                assert key not in branch
                encoded += int("/" in key)
                response = ask(entity + "/" + quote(key, safe=""))
                if response != item:
                    save(
                        self.trace / ("detail-" + mode + ".json"),
                        {
                            "entity": entity,
                            "key_hash": canonical(key),
                            "fields": sorted(
                                k
                                for k in set(response) | set(item)
                                if response.get(k) != item.get(k)
                            ),
                        },
                    )
                    raise RuntimeError("Item differs from collection: " + entity)
                branch[key] = canonical(response)
            detail[entity] = {"count": len(branch), "sha256": canonical(branch)}
            ask(entity + "/absent-qualifier-no-such-entry", 404)
        for prog in rows["programs"]:
            key = prog["external_key"]
            page = ask("programs/" + quote(key, safe="") + "/study-plans?limit=100")
            expect = {
                v["external_key"]: v
                for v in rows["study-plans"]
                if v["program_key"] == key
            }
            assert (
                page["page"]["total_count"] == len(expect) == len(page["items"])
                and not page["page"]["next_cursor"]
            )
            assert page["page"]["release_key"] == release["release_key"]
            for row in page["items"]:
                if "ingested_at" in row:
                    assert row.pop("ingested_at")
            assert {v["external_key"]: v for v in page["items"]} == expect
            related[key] = canonical(expect)
        source = backend / "data/bmstu-2026/data/competition_pools.jsonl"
        pools = [
            row
            for line in source.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
            if "source_sha256" not in (row := json.loads(line))
        ]
        found = {q["external_key"]: q for q in rows["competition-pools"]}
        conflict = zero = 0
        for pool in pools:
            value = found[pool["external_key"]]
            assert value["direction_code"] == pool["direction_code"]
            assert value.get("places") == pool["places"]
            assert value["places_by_source_row"] == pool["places_by_source_row"]
            conflict += int(pool["places"] is None)
            zero += int(pool["places"] == 0)
        assert len(found) == 940 and len(pools) == 104 and conflict == 50 and zero == 8
        report = {
            "pools": {
                "visible": len(found),
                "cross_checked": len(pools),
                "indeterminate": conflict,
                "explicit_zero": zero,
            },
            "single_key": detail,
            "embedded_slash": encoded,
            "associations": len(related),
            "associations_sha256": canonical(related),
            "statuses": dict(samples),
            "health_linked_to_release": True,
        }
        if "detail" not in self.info:
            self.info["detail"] = report
        else:
            assert report == self.info["detail"]
        return canonical(report)

    def witness(self, mode, home=None):
        client_dir = frontend / "build/client"
        modern = mode != "reference"
        assert (client_dir / ".andromeda-db2").exists() is modern
        assert (client_dir / "sitemap.xml").exists() is (not modern)
        assert (client_dir / "data/prof-test-profile-snapshot.json").exists() is (
            not modern
        )
        self.phase("browser-" + mode)
        env = dict(
            local_env(),
            MODE=mode,
            WEB_ORIGIN=self.web,
            OUTPUT=str(self.trace / (mode + ".json")),
        )
        if mode == "start":
            test = Sandbox(home)
            test.verify()
            env["DB2_EDITOR_TOKEN"] = test.browser_environment()["DB2_EDITOR_TOKEN"]
        code = subprocess.run(
            [node(), str(rc / "web/switch-browser.mjs")],
            cwd=frontend,
            env=env,
            capture_output=True,
            check=False,
            timeout=330,
        ).returncode
        data = load(self.trace / (mode + ".json"))
        if code:
            raise RuntimeError("browser-" + str(data.get("failure", "?")))
        assert data["status"] == "PASS"
        self.phase("api-" + mode)
        with httpx.Client(base_url=self.web, timeout=45, trust_env=False) as http:
            resp = http.get("/api/v2/programs")
            if modern:
                assert resp.status_code == 200 and resp.headers["x-db-mode"] == "db2"
                assert resp.json()["release_id"] == data["current"]
            else:
                assert resp.status_code == 404
            rows, release, tax = replay.read(http)
            detail_sha = self.details(http, rows, release, modern, mode)
            comparison = {
                k: {"count": len(z), "sha256": canonical(z)} for k, z in rows.items()
            }
            assert (
                tax == 200
                and len(rows) == 18
                and sum(len(z) for z in rows.values()) == 17935
            )
            if "comparison" not in self.info:
                self.info.update(
                    comparison=comparison, bundle_sha256=release["source_bundle_sha256"]
                )
            else:
                assert comparison == self.info["comparison"]
                assert release["source_bundle_sha256"] == self.info["bundle_sha256"]
            if modern:
                card = http.get("/api/v2/programs/nn-rpis-2025")
                assert (
                    card.status_code == 200
                    and card.json()["release_id"] == data["current"]
                )
                data["card_sha256"] = canonical(card.json())
            self.info["apps"][mode] = {
                "browser": data,
                "detail": detail_sha,
                "api_v2_status": resp.status_code,
                "legacy_collection_sha256": canonical(comparison),
                "bundle_sha256": release["source_bundle_sha256"],
                "html_sha256": sha(client_dir / "index.html"),
                "db2_marker": modern,
            }

    def wait(self, proc, url):
        limit = clock() + 80
        with httpx.Client(timeout=3, trust_env=False) as client:
            while clock() < limit:
                assert proc.poll() is None
                try:
                    resp = client.get(url + "/api/v1/release")
                    if (
                        resp.status_code == 200
                        and resp.json()["source_bundle_sha256"]
                        == self.info["bundle_sha256"]
                    ):
                        return
                except httpx.TransportError:
                    pass
                time.sleep(0.25)
            raise RuntimeError("Reference unavailable")

    def modern(self, mode, home):
        self.phase("serve-" + mode)
        start = clock()
        failures = []
        quit_flag = threading.Event()
        ready = threading.Event()

        def exercise():
            try:
                until = clock() + 700
                while not quit_flag.is_set() and clock() < until:
                    try:
                        with httpx.Client(timeout=3, trust_env=False) as http:
                            response = http.get(self.web + "/api/v2/programs")
                        if (
                            response.status_code == 200
                            and response.headers.get("x-db-mode") == "db2"
                        ):
                            ready.set()
                            self.info.setdefault("serve_ready_seconds", {})[mode] = (
                                round(clock() - start, 3)
                            )
                            break
                    except httpx.TransportError:
                        pass
                    quit_flag.wait(0.3)
                if ready.is_set():
                    self.witness(mode, home)
                elif not quit_flag.is_set():
                    raise RuntimeError("Modern app did not start")
            except Exception as exc:  # noqa: BLE001 — re-raised on the main thread
                failures.append(exc)
            finally:
                if not quit_flag.is_set():
                    _thread.interrupt_main()

        t = threading.Thread(target=exercise, daemon=True)
        t.start()
        try:
            rc = operator(
                [
                    "--home",
                    str(home),
                    "serve",
                    "--product",
                    str(product),
                    "--api-port",
                    str(self.api_port),
                    "--web-port",
                    str(self.web_port),
                    "--build",
                ]
            )
        finally:
            quit_flag.set()
            t.join(120)
        if failures:
            raise failures[0]
        assert rc == 0 and ready.is_set() and not t.is_alive()
        self.inactive(self.api_port)
        self.inactive(self.web_port)
        self.info["apps"][mode]["serve_exit"] = rc

    def reference(self):
        self.phase("reference-create")
        from andromeda_api.application.publication import publish_reviewed_bundle
        from andromeda_api.cli import run_database_upgrade

        with replay.cluster() as pg:
            assert pg.port not in (self.api_port, self.web_port)
            os.environ.update(
                ACADEMIC_DATA_ENV="test",
                ACADEMIC_DATA_DATABASE_URL=replay.legacy(pg, "academic_data_test"),
                ANDROMEDA_DATA_MODE="db1",
            )
            try:
                run_database_upgrade()
                rep = publish_reviewed_bundle(
                    backend / "data/bmstu-2026", actor="compat-test"
                )
                assert rep["outcome"] == "committed"
                key = secrets.token_urlsafe(32)
                with psycopg.connect(pg.admin_dsn("postgres")) as con:
                    con.execute(
                        query.SQL(
                            "ALTER ROLE andromeda_api_runtime LOGIN PASSWORD {}"
                        ).format(query.Literal(key))
                    )
                old = f"postgresql+psycopg://andromeda_api_runtime:{key}@127.0.0.1:{pg.port}/academic_data_test"
                ref_env = dict(
                    local_env(),
                    ACADEMIC_DATA_ENV="test",
                    ANDROMEDA_DATA_MODE="db1",
                    ACADEMIC_DATA_DATABASE_URL=old,
                )
                oldcmd = [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "andromeda_api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(self.api_port),
                    "--no-proxy-headers",
                    "--no-access-log",
                ]
                self.phase("reference-api")
                check_port(self.api_port)
                check_port(self.web_port)
                start = clock()
                with child(
                    oldcmd,
                    backend,
                    ref_env,
                    self.trace / "reference-api.log",
                    listener=self.api_port,
                ) as api_proc:
                    self.wait(api_proc, self.api)
                    public_env = dict(
                        local_env(),
                        API_PROXY_TARGET=self.api,
                        SEO_API_ORIGIN=self.api,
                        VITE_API_BASE_URL="",
                        VITE_ANALYTICS_SITE_ID="",
                        VITE_ANDROMEDA_DB2="0",
                        npm_config_offline="true",
                        npm_config_audit="false",
                        npm_config_fund="false",
                        NODE_OPTIONS="--require="
                        + json.dumps(
                            (rc / "web/loopback.cjs").as_posix(), ensure_ascii=False
                        ),
                        LOOPBACK_BLOCKED=str(self.trace / "blocked.log"),
                    )
                    assert not any("DATABASE" in k or "TOKEN" in k for k in public_env)
                    self.phase("reference-build")
                    with (self.trace / "reference-build.log").open("xb") as log:
                        build = subprocess.run(
                            [shutil.which("npm"), "run", "build"],
                            cwd=frontend,
                            env=public_env,
                            stdout=log,
                            stderr=subprocess.STDOUT,
                            check=False,
                            timeout=760,
                        )
                        assert build.returncode == 0
                    self.phase("reference-web")
                    args = [
                        node(),
                        str(frontend / "node_modules/vite/bin/vite.js"),
                        "preview",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(self.web_port),
                        "--strictPort",
                    ]
                    with child(
                        args,
                        frontend,
                        public_env,
                        self.trace / "reference-preview.log",
                        listener=self.web_port,
                    ) as server:
                        self.wait(server, self.web)
                        self.info["serve_ready_seconds"]["reference"] = round(
                            clock() - start, 3
                        )
                        self.witness("reference")
                    assert not (self.trace / "blocked.log").exists()
            finally:
                os.environ.clear()
                os.environ.update(baseline_env)
        self.inactive(pg.port)
        self.inactive(self.api_port)
        self.inactive(self.web_port)
        self.info["reference"] = (
            "New disposable 16.12 cluster, test database, official academic bundle, andromeda_api_runtime, loopback-only SEO and API, retired before DB2 restore."
        )

    def inspect(self):
        self.preflight()
        with temporary() as root:
            home = root / "source"
            target = root / "restored"
            archive = root / "checkpoint.dump"
            try:
                first = self.cli(
                    home, "init", "--product", product, "--research", research
                )
                assert (
                    first["visible"] == first["imported"] == 8 and not first["replay"]
                )
                self.modern("start", home)
                source = Sandbox(home)
                source.verify()
                before = snapshot(source)
                backup = self.cli(home, "backup", "--archive", archive)
                assert backup["sha256"] == sha(archive)
                assert self.cli(home, "stop")["stopped"]
                self.inactive(source.local["port"])
                self.info.update(initial=first, backup=backup)
                self.reference()
                restored = self.cli(target, "restore", "--archive", archive)
                new = Sandbox(target)
                new.verify()
                after = snapshot(new)
                assert (
                    before["count"] == after["count"] == RELEASE.tables
                    and before["tables"].keys() == after["tables"].keys()
                )
                assert new.pg != source.pg
                changed = sorted(
                    k
                    for k in before["tables"]
                    if before["tables"][k] != after["tables"][k]
                )
                assert changed == ["gov.server_session"]
                assert restored["restored"]["results_sealed"]
                assert restored["status"]["profile_results"] == 1
                assert restored["status"]["profile_links_sealed"]
                self.cli(home, "start")
                sync = self.cli(target, "reconcile-results", "--source-home", home)
                assert sync == {"matched": 1, "changed": 0, "reopened": True}
                assert self.cli(home, "stop")["stopped"]
                self.inactive(source.local["port"])
                proof = self.cli(target, "verify")
                assert proof["tables"] == RELEASE.tables
                assert proof["status"]["schema"] == restored["restored"]["schema"]
                assert proof["status"]["schema"] == RELEASE.head
                assert proof["status"]["profile_results"] == 1
                assert not proof["status"]["profile_links_sealed"]
                self.info.update(
                    restore={
                        "tables": RELEASE.tables,
                        "schema": proof["status"]["schema"],
                        "rotated": changed,
                        "reconciled": sync["matched"],
                        "origin_stopped": True,
                        "target_checked": True,
                        "sealed_until_reconciled": True,
                        "checksum_confirmed": True,
                        "post_rotation_sha256": proof["content_sha256"],
                    }
                )
                self.modern("recovered", target)
                modes = self.info["apps"]
                original, legacy, recovered = (
                    modes[k]["browser"] for k in ["start", "reference", "recovered"]
                )
                assert (
                    original["card_sha256"] == recovered["card_sha256"]
                    and original["current"] == recovered["current"]
                )
                assert original["path"] == legacy["path"] == recovered["path"]
                assert original["scope"] == recovered["scope"] == "pool-and-direction"
                assert legacy["scope"] == "legacy-plan"
                assert original["display"] == recovered["display"]
                for key in ("places", "admission"):
                    assert original["display"][key] != legacy["display"][key]
                for key, value in original["facts"].items():
                    assert value == legacy["facts"][key] == recovered["facts"][key], key
                assert (
                    len(original["facts"])
                    == len(legacy["facts"])
                    == len(recovered["facts"])
                    == 7
                )
                assert original["detail_sha256"] == recovered["detail_sha256"]
                assert original["published_sha256"] == recovered["published_sha256"]
                self.info["bmstu_legacy_main_text_equal"] = (
                    original["detail_sha256"] == legacy["detail_sha256"]
                )
                assert self.cli(target, "stop")["stopped"]
                self.inactive(new.local["port"])
            finally:
                for home_ in [target, home]:
                    if (home_ / "private.json").is_file():
                        Sandbox(home_).stop()
        assert not root.exists()
        verify_heads()
        self.info["status"] = "PASS"
        self.phase("end")
        print("PASS switch", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")
    rc = Path(__file__).resolve().parent
    product = args.product.resolve(strict=True)
    research = rc.parents[3]
    product_sha, research_sha = version(product), version(research)
    frontend = product / "frontend"
    backend = product / "backend"
    sys.path.insert(0, str(backend / "db_v2/tests"))
    baseline_env = {
        **local_env(),
        "ANDROMEDA_DB2_PG_BIN": os.environ["ANDROMEDA_DB2_PG_BIN"],
    }
    os.environ.clear()
    os.environ.update(baseline_env)
    probe = SwitchRehearsal(args.out)
    try:
        probe.inspect()
    except Exception as exc:
        probe.info.update(
            status="FAIL", failed_step=probe.step, exception=type(exc).__name__
        )
        save(probe.trace / "report.json", probe.info)
        print("FAIL", probe.step, type(exc).__name__, flush=True)
        raise
