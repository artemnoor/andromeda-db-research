"""Real loopback API, frontend client and server replay. All answers are synthetic."""

import hashlib
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from importlib.metadata import version
from pathlib import Path

import uvicorn

ROOT = Path.cwd()
os.environ["ANDROMEDA_DATA_MODE"] = "db2"
if "--source" in sys.argv:
    sys.path.insert(0, str(ROOT / "backend/db_v2"))

from andromeda_db2 import compat
from andromeda_db2.sandbox import Sandbox
from andromeda_db2.sandbox.runtime import local_env, node

# The child emits temporary opaque links to its parent over a private pipe.
# No request, response, URL, timestamp, answer or identifier is logged.
CLIENT = r"""
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";
const require = createRequire(process.cwd()+"/package.json");
const base = "http://127.0.0.1:"+Number(process.argv[1]);
const stage=process.argv[2];
const original = global.fetch;
const route="/api/v1/prof-test/results";
const headers={"Content-Type":"application/json"};
const events=[];
global.Request = class extends Request {
  constructor(input, options) {
    super(typeof input==="string" ? new URL(input, base) : input, options);
    if (new URL(this.url).origin!==base) throw Error();
  }
};
global.fetch=async (input,options) => {
  const request = new Request(input,{...options,redirect:"error"});
  const reply=await original(request);
  if(new URL(request.url).pathname===route) events.push({
    version:request.headers.get("X-Andromeda-Profile-Version")==="discover-1",
    dated:request.headers.has("X-Andromeda-Started-At"),
    status:reply.status
  });
  return reply;
};
const bundle = require("esbuild").buildSync({
  stdin:{contents:["api","model","result-share"].map(name=>'export * from "./src/features/prof-test/'+name+'"').join("\n"),
    resolveDir:process.cwd()},
  alias:{"@":process.cwd()+"/src"},define:{"import.meta.env":'{"VITE_ANDROMEDA_DB2":"1"}'},
  bundle:true,format:"cjs",write:false,platform:"node",outfile:"check.cjs",jsx:"automatic"
});
const mod = {exports:{}};
new Function("module","require",bundle.outputFiles[0].text)(mod,require);
const f=mod.exports;
const state=JSON.parse(readFileSync(0,"utf8"));
const out={};
const post=async(path,body,extra={})=>fetch(path,{
  method:"POST",headers:{...headers,...extra},body:JSON.stringify(body)
});
if(stage!=="withdrawn"){
  const data=await f.loadProfTestData();
  const started=new Date().toISOString();
  const answers={interests:["01"],activity:"lecture_hours",avoid:["02"],comparisons:[]};
  const categories=new Map(data.categories.map(x=>[x.code,x]));
  const snapshot=f.buildResultSnapshot({data,answers,categories,ranked:f.rankPrograms(data.profiles,answers)});
  out.count=snapshot.recommendations.length;
  if(stage==="create"){
    const times={fresh:started,legacy:undefined,late:new Date(Date.now()-7200000).toISOString(),
      invalid:new Date(Date.now()+3600000).toISOString()};
    out.no_prior_saves=events.length===0;
    for(const [name,when] of Object.entries(times)){
      const token=f.createResultToken();
      state[name]=token;
      out[name]=await f.saveProfTestResult(token,snapshot,when);
    }
    out.retry=await f.saveProfTestResult(state.fresh,snapshot,times.invalid);
    out.headers=events.slice();
    const requested={"X-Andromeda-Profile-Version":"discover-1","X-Andromeda-Started-At":started};
    const bad=structuredClone(snapshot);
    bad.recommendations[0].score=(bad.recommendations[0].score+1)%101;
    const invalid=async(headers,sample=snapshot)=>(await post(route,{token:f.createResultToken(),snapshot:sample},headers)).status;
    out.rejected={
      stale:await invalid({...requested,"X-Andromeda-Profile-Version":"discover-0"}),
      malformed:await invalid({...requested,"X-Andromeda-Started-At":"not-a-time"}),
      missing_version:await invalid({"X-Andromeda-Started-At":started}),
      score:await invalid(requested,bad)
    };
  }
  if(stage==="sealed")
    out.blocked_save=(await post(route,{token:f.createResultToken(),snapshot})).status;
  out.read={};
  for(const [key,token] of Object.entries(state)){
    const r=await post(route+"/resolve",{token});
    out.read[key]=r.ok ? (isDeepStrictEqual((await r.json()).snapshot,snapshot) ? 200 : -1) : r.status;
  }
} else {
  out.blocked=(await post(route+"/resolve",{token:state.fresh})).status;
}
process.stdout.write(JSON.stringify({out,state}));
"""


def check(condition, label):
    if not condition:
        raise RuntimeError(label)


def exercise(box, stage, state):
    from andromeda_api.main import create_app

    box.verify()
    os.environ["ANDROMEDA_DB2_DSN"] = box.dsn("reader")
    os.environ["ANDROMEDA_DB2_EDITOR_DSN"] = box.dsn("editor")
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
            check(server.started, "startup")
            proc = subprocess.run(
                [
                    node(),
                    "--input-type=module",
                    "-e",
                    CLIENT,
                    str(sock.getsockname()[1]),
                    stage,
                ],
                cwd=ROOT / "frontend",
                env=local_env(),
                input=json.dumps(state).encode(),
                capture_output=True,
                timeout=140,
                check=False,
            )
            check(proc.returncode == 0, "node-" + stage)
            response = json.loads(proc.stdout)
            state.update(response["state"])
            return response["out"]
        finally:
            server.should_exit = True
            thread.join(20)
            check(not thread.is_alive(), "shutdown")


def observe(box):
    box.verify()
    with box.connect() as conn:
        return conn.execute("""
        SELECT r.result_id,a.version_source,a.start_status,a.started_at,t.recalculated_at,
            t.recommendations_at,r.saved_at,r.expires_at,v.version_label,v.test_key,r.algorithm_version,
            (SELECT count(*) FROM compat.recommendation m
             JOIN compat.record c ON (c.release_key,c.kind,c.external_key)=(m.release_key,m.plan_kind,m.plan_key)
             WHERE m.result_id=r.result_id AND m.release_key=r.release_key
             AND m.status='preliminary' AND m.plan_kind='plans'
             AND c.body->>'program_key'=r.payload->'recommendations'->(m.rank-1)->>'programKey'
             AND c.body->>'profile_link_status'='verified' AND c.body->>'status'='parsed'
             AND (r.payload->'recommendations'->(m.rank-1)->>'rank')::integer=m.rank)
        FROM compat.result r
        JOIN compat.test_attempt a USING(result_id)
        JOIN compat.test_result t USING(result_id)
        JOIN compat.career_version v USING(version_label,policy_version)
        WHERE r.status='active' ORDER BY r.result_id
        """).fetchall()


def check_sealed(box, state, names):
    sealed = exercise(box, "sealed", state)
    check(
        sealed["blocked_save"] == 503 and sealed["read"] == dict.fromkeys(names, 503),
        "seal",
    )
    return sealed


def result_access(box, *, opened):
    names = ["resolve_result", "resolve_for_delivery", "save_result", "save_attempt"]
    with box.connect() as conn:
        rows = conn.execute(
            """
            SELECT proname, has_function_privilege('andromeda_db2_reader', p.oid, 'EXECUTE')
            FROM pg_proc p WHERE pronamespace='compat'::regnamespace
            AND proname::text = ANY(%s)
            """,
            (names,),
        ).fetchall()
    check(sorted(rows) == sorted((name, opened) for name in names), "result grants")
    return dict(rows)


def counters(box):
    with box.connect() as conn:
        return list(
            conn.execute("""SELECT (SELECT count(*) FROM compat.test_attempt),
            (SELECT count(*) FROM compat.test_result),(SELECT count(*) FROM compat.recommendation),
            (SELECT count(*) FROM compat.result WHERE payload IS NOT NULL),
            (SELECT count(*) FROM compat.test_question),(SELECT count(*) FROM compat.test_option)""").fetchone()
        )


def run(result):
    from andromeda_api.application.compat_import import publish_bundle
    from andromeda_api.application.prof_test_results import token_sha256

    result.update(
        product=subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        sdk=version("andromeda-db2"),
        origin="source" if "--source" in sys.argv else "installed",
        verifier=json.loads(
            subprocess.check_output(
                [node(), "frontend/scripts/verify-db2-result.mjs", "--identity"],
                env=local_env(),
            )
        )["checksum"],
    )
    package = Path(compat.__file__).parent
    files = [
        Path("compat.py"),
        Path("sandbox/__init__.py"),
        Path("sql/0026_compat.sql"),
        Path("sql/0027_career.sql"),
        Path("sql/0041_delivery_deadline.sql"),
        Path("sql/0042_result_seal.sql"),
        Path("sandbox/integrity.py"),
    ]

    def digest(path):
        return hashlib.sha256(path.read_text(encoding="utf-8").encode()).hexdigest()

    result["package"] = {path.as_posix(): digest(package / path) for path in files}
    app = ROOT / "backend/services/api/src/andromeda_api"
    result["application"] = {
        file: digest(app / file)
        for file in ("dependencies/db2.py", "application/verified_result.py")
    }
    check(
        (package.resolve() == (ROOT / "backend/db_v2/andromeda_db2").resolve())
        == ("--source" in sys.argv),
        "sdk origin",
    )
    check(
        all(
            digest(ROOT / "backend/db_v2/andromeda_db2" / path)
            == digest(package / path)
            for path in files
        ),
        "package",
    )
    tmp = Path(tempfile.mkdtemp(prefix="profile-check-")).resolve()
    boxes = []
    state = {}
    try:
        box = Sandbox(tmp / "primary", creating=True)
        boxes.append(box)
        box.init_cluster()
        box.verify(control=True)
        box.prepare_roles()
        box.migrate()
        box.verify()
        publish_bundle(box.dsn("importer"), ROOT / "backend/data/bmstu-2026")
        result["initial"] = counters(box)
        check(result["initial"] == [0, 0, 0, 0, 4, 12], "initial")
        first = result["api"] = exercise(box, "create", state)
        names = {"fresh", "legacy", "late", "invalid"}
        check(
            first["no_prior_saves"]
            and all(first[name] == "created" for name in names)
            and first["retry"] == "existing"
            and first["count"] == 5,
            "opt-in",
        )
        check(
            first["headers"]
            == [
                {"status": 200, "dated": flag, "version": flag}
                for flag in (True, False, True, True, True)
            ],
            "headers",
        )
        check(
            first["rejected"]
            == {"stale": 409, "malformed": 422, "missing_version": 422, "score": 422}
            and first["read"] == dict.fromkeys(names, 200),
            "replay",
        )
        rows = observe(box)
        result["after"] = counters(box)
        check(result["after"] == [4, 4, 20, 4, 4, 12], "counts")
        result["starts"] = sorted(row[2] for row in rows)
        check(
            result["starts"] == ["client_claim", "invalid", "late", "unknown"], "starts"
        )
        for (
            _,
            origin,
            status,
            started,
            computed,
            formed,
            saved,
            expires,
            label,
            key,
            algorithm,
            count,
        ) in rows:
            check(
                (started is not None) == (status == "client_claim")
                and (origin == "replay_only") == (status == "unknown")
                and (started is None or started <= computed)
                and computed <= formed <= saved
                and (expires - saved).total_seconds() == 3600
                and count == 5,
                "time",
            )
            check(
                (label, key, algorithm)
                == ("discover-1", "discover", "title-rules-v1+rankPrograms-v1"),
                "policy",
            )
        result["chronology"] = True
        archive = tmp / "copy.dump"
        box.backup(archive)
        check(
            compat.revoke_result(
                box.dsn("editor"), token_sha256=token_sha256(state["legacy"])
            ),
            "revoke",
        )
        check(
            compat.delete_result(
                box.dsn("editor"), token_sha256=token_sha256(state["late"])
            ),
            "delete",
        )
        copy = Sandbox(tmp / "restored", creating=True)
        boxes.append(copy)
        check(copy.restore(archive)["results_sealed"], "restore")
        result["restored_access"] = result_access(copy, opened=False)
        check(observe(copy) == rows, "restored metadata")
        result["sealed"] = check_sealed(copy, state, names)
        # Fault injection in the disposable, still sealed restore only.
        # Keep the exact synthetic tuple in memory so no missing fact is guessed.
        copy.verify()
        with copy.connect() as conn:
            removed = conn.execute("""
                DELETE FROM compat.recommendation WHERE rank=5 AND result_id IN (
                    SELECT result_id FROM compat.test_attempt WHERE start_status='client_claim')
                RETURNING result_id, rank, status, release_key, plan_kind, plan_key
            """).fetchall()
            check(len(removed) == 1, "fault injection")
        try:
            copy.reconcile_results(box)
        except RuntimeError as err:
            check("Profile attribution differed" in str(err), "wrong failure")
        else:
            raise RuntimeError("reopened damaged restore")
        result["damaged_access"] = result_access(copy, opened=False)
        result["damaged_sealed"] = check_sealed(copy, state, names)
        with copy.connect() as conn:
            conn.execute(
                "INSERT INTO compat.recommendation VALUES (%s,%s,%s,%s,%s,%s)",
                removed[0],
            )
        check(observe(copy) == rows, "atomic rollback")
        result["damaged_restore_rejected"] = True
        result["reconciled"] = copy.reconcile_results(box)
        check(
            result["reconciled"]["changed"] == 2 and observe(copy) == observe(box),
            "reconcile",
        )
        result["reconciled_access"] = result_access(copy, opened=True)
        result["surviving"] = counters(copy)
        check(result["surviving"] == [2, 2, 10, 2, 4, 12], "surviving")
        read = result["reopened"] = exercise(copy, "read", state)
        check(
            read["read"] == {"fresh": 200, "legacy": 404, "invalid": 200, "late": 404},
            "reopened",
        )
        with compat.snapshot(copy.dsn("reader")) as current:
            release = current.metadata["release_key"]
            source = current.metadata["source_bundle_sha256"]
        reason = "Verify withdrawal erases saved profile results after restore"
        decision = compat.withdraw(copy.dsn("editor"), release, reason)
        _, event = compat.publication_history(copy.dsn("reviewer"), release)
        check(
            event["action"] == "withdraw"
            and event["status"] == "recorded"
            and event["reason"] == reason
            and event["actor"]
            and event["release_key"] == decision["release_key"] == release
            and event["source_bundle_sha256"] == source
            and event["decision_id"] == decision["decision_id"]
            and event["occurred_at"] == decision["withdrawn_at"]
            and decision["replayed"] is False,
            "profile withdrawal audit",
        )
        result["erased"] = counters(copy)
        result["withdrawn"] = exercise(copy, "withdrawn", state)
        check(
            result["erased"] == result["initial"]
            and result["withdrawn"]["blocked"] == 503,
            "withdrawal",
        )
    finally:
        for sandbox in reversed(boxes):
            sandbox.stop()
            check(not (sandbox.pg / "postmaster.pid").exists(), "stop")
        if boxes and all(b.home.parent == tmp for b in boxes) and not tmp.is_symlink():
            shutil.rmtree(tmp)
        result["stopped"] = True


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    report = {"status": "FAIL"}
    try:
        run(report)
        report["status"] = "PASS"
    except Exception as error:  # noqa: BLE001 - never emit private subprocess or DB exceptions
        import traceback

        report["failure"] = {
            "error": type(error).__name__,
            "line": next(
                (
                    frame.lineno
                    for frame in reversed(traceback.extract_tb(error.__traceback__))
                    if frame.filename == __file__
                ),
                0,
            ),
        }
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(report["status"] != "PASS")
