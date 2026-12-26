"""Child process for one installed SDK. Accept sandbox capabilities only via a private pipe."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import traceback
from contextlib import ExitStack
from importlib.metadata import version
from pathlib import Path
from uuid import UUID

import andromeda_db2
import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from andromeda_db2 import operations_publication as pub
from andromeda_db2.adapters import bmstu
from andromeda_db2.adm import Admission


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            default=str,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()


def require(test, code):
    if not test:
        raise RuntimeError(code)


def sdk(req):
    pkg = Path(andromeda_db2.__file__).resolve().parent
    if req["historical"]:
        require(
            pkg.is_relative_to(Path(sys.prefix).resolve()), "wheel-outside-environment"
        )
    require(
        version("andromeda-db2") == andromeda_db2.__version__ == req["version"],
        "version",
    )
    config = Config()
    config.set_main_option(
        "script_location", str(pkg / "migrations").replace("%", "%%")
    )
    require(
        ScriptDirectory.from_config(config).get_heads() == [req["head"]],
        "migration-head",
    )
    if req["action"] == "migrate":
        command.upgrade(config, "head")
        return {"version": req["version"], "head": req["head"]}
    require(
        re.fullmatch("andromeda_db2_test_rc_[a-f0-9]{12}", req["database"]),
        "sandbox-name",
    )
    tokens = req["tokens"]
    with ExitStack() as stack:
        connections = {}
        for role, dsn in req["connections"].items():
            info = psycopg.conninfo.conninfo_to_dict(dsn)
            require(
                info.get("host") == "127.0.0.1"
                and info.get("user") == "rc_" + role
                and info.get("dbname") == req["database"]
                and info.get("port", "").isdigit()
                and not info.get("service")
                and not os.getenv("PGSERVICE"),
                "sandbox-route",
            )
            db = stack.enter_context(
                psycopg.connect(
                    dsn, hostaddr="127.0.0.1", autocommit=True, connect_timeout=3
                )
            )
            require(db.info.server_version == 160012, "sandbox-version")
            connections[role] = db
        return probe(req, connections, tokens)


def probe(req, db, tokens):
    report = bmstu.import_academic_slice(
        product_root=Path(req["product"]),
        importer_conn=db["importer"],
        importer_token=tokens["importer"],
        reviewer_conn=db["reviewer"],
        reviewer_token=tokens["reviewer"],
        editor_conn=db["editor"],
        editor_token=tokens["editor"],
    )
    require(
        report["replayed"] and report["status"] in ("partial", "succeeded"), "receipt"
    )
    org = bmstu.BMSTU_ORGANIZATION_ID
    if req["action"] == "publish":
        published = pub.publish_release(
            db["editor"],
            tokens["editor"],
            db["reviewer"],
            tokens["reviewer"],
            org,
            "academic",
            "upgrade-bmstu",
            source_bundle_digest=report["bundle_digest"],
        )
        require(
            published["validation"]["status"] == "passed" and "activation" in published,
            "publication",
        )
        return {"release_id": str(published["release_id"])}
    reader, key = db["reader"], tokens["reader"]
    academic = pub.read_release(reader, key, req["release_id"], exact=True)
    active = pub.read_active_release(reader, key, org, "academic", exact=True)
    proof = pub.verify_release(reader, key, req["release_id"])
    require(
        active["activation_status"] == "active"
        and active["active_activation_id"]
        and active["activated_at"]
        and set(active) - set(academic) == {"activation_status", "active_activation_id", "activated_at"}
        and all(active[k] == v for k, v in academic.items())
        and proof["valid"]
        and proof["entries_checked"] == len(academic["entries"])
        and len(academic["entries"]) > 1400,
        "academic",
    )
    results = {
        "bmstu": {
            "entries": len(academic["entries"]),
            "receipt_sha256": digest(report),
            "answer_sha256": digest(academic),
            "active_sha256": digest(active),
            "proof_sha256": digest(proof),
        },
    }
    editor = Admission(db["editor"], tokens["editor"], req["fixture"], UUID(int=1))
    adm = Admission(reader, key, req["fixture"], UUID(int=1))
    revision, candidate = req["command"]
    receipt = editor.commit("upgrade:issue", revision, candidate)
    require(
        receipt == req["receipt"] and receipt["status"] == "published",
        "admission-replay",
    )
    conflict = editor.commit("upgrade:issue", revision, {**candidate, "plan": []})
    require(conflict["status"] == "key_conflict", "admission-conflict")
    cert = editor.read("certificate", receipt["certificate"])
    require(cert["plan"] == candidate["plan"], "admission-certificate")
    results["synthetic_admission"] = {
        "receipt_sha256": digest(receipt),
        "certificate_sha256": digest(cert),
        "prices_sha256": digest(adm.read("prices")),
        "statistics_sha256": digest(adm.read("statistics")),
        "balance_sha256": digest(adm.read("balance")),
        "conflict": conflict["status"],
    }
    if req.get("curriculum"):
        from andromeda_db2.curriculum import CurriculumClient

        args = req["curriculum"]
        c = CurriculumClient(reader, key, args["organization"])
        plan = c.answer(plan=args["plan"], release=args["release"])
        role = c.answer(role=args["role"], release=args["release"])
        require(
            plan["status"] == "ready"
            and plan["editions"]
            and role["status"] == "ready",
            "plan",
        )
        require(c.answer(plan=args["plan"]) == plan, "active-plan")
        results["nngu_excerpt"] = {
            "plan_sha256": digest(plan),
            "role_sha256": digest(role),
            "editions": len(plan["editions"]),
        }
    return results


if __name__ == "__main__":
    try:
        answer = sdk(json.loads(sys.stdin.buffer.read()))
    except Exception as error:  # noqa: BLE001 - never include private details from child
        print(
            json.dumps(
                {
                    "failure": type(error).__name__,
                    "state": getattr(error, "sqlstate", None),
                    "frames": [
                        (Path(f.filename).name, f.lineno)
                        for f in traceback.extract_tb(error.__traceback__)[-5:]
                    ],
                }
            )
        )
        raise SystemExit(1) from None
    print(json.dumps(answer))
