"""Private shadow upgrade. No database or credentials are accepted on the command line."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import traceback
from contextlib import ExitStack
from pathlib import Path
from runpy import run_path
from time import perf_counter
from types import SimpleNamespace
from uuid import uuid4

import andromeda_db2
from andromeda_db2.portal import PortalError
from andromeda_db2.sandbox import Sandbox, need
from andromeda_db2.sandbox.integrity import diagnostics, snapshot
from install import BASES, clean_env, install, run
from sqlalchemy import event
from sqlalchemy.engine import Engine

HERE = Path(__file__).resolve().parent
RELEASE = run_path(str(HERE.parent / "release_contract.py"))["RELEASE"]
HEAD = RELEASE.head
ROLES = ("reader", "editor", "importer", "reviewer")
sys.path.insert(0, str(HERE.parent))
from load import load, owner, prepare


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def failure(error):
    return {
        "failure": type(error).__name__,
        "portal_code": error.code if isinstance(error, PortalError) else None,
        "state": getattr(error, "sqlstate", None),
        "frames": [
            (Path(f.filename).name, f.lineno)
            for f in traceback.extract_tb(error.__traceback__)[-5:]
        ],
    }


class Interrupted(Exception):
    """Stop only after 0025 was applied inside the real upgrade transaction."""


def interrupt(s):
    def after(connection, cursor, statement, params, context, many):
        if "alembic_version_db2" in statement and statement.lstrip().upper().startswith(
            "UPDATE"
        ):
            point = connection.connection.driver_connection.execute(
                "SELECT version_num, to_regclass('portal.release') IS NOT NULL "
                "FROM db2_meta.alembic_version_db2"
            ).fetchone()
            if point == ("0025_portal", True):
                raise Interrupted

    event.listen(Engine, "after_cursor_execute", after)
    try:
        try:
            s.migrate()
        except Interrupted:
            return
        raise RuntimeError("interruption hook did not run")
    finally:
        event.remove(Engine, "after_cursor_execute", after)


def seed_fixture(s, fixture):
    """Product's synthetic ADM test on a dedicated, non-university fixture owner."""
    from andromeda_db2.adapters.bmstu import _record_version_facts
    from auth_helpers import seed_provenance
    from test_adm import Lab

    db = SimpleNamespace(admin=s.connect, connect=s.connect)
    roles = {
        role: {"token": s.local["tokens"][role], "actor_id": s.local["actors"][role]}
        for role in ROLES
    }
    prov = seed_provenance(db, fixture, roles, label="upgrade")
    with (
        s.connect("editor", autocommit=True) as conn,
        s.connect("importer", autocommit=True) as source,
    ):
        organization = conn.execute(
            """SELECT core.create_organization(%s,%s::uuid,%s,'university',NULL,
            'https://example.test','active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (
                roles["editor"]["token"],
                fixture,
                "ADM fixture",
                prov["observation_id"],
                prov["decision_id"],
                "upgrade:fixture",
            ),
        ).fetchone()[0]
        _record_version_facts(
            importer_conn=source,
            importer_token=roles["importer"]["token"],
            editor_conn=conn,
            editor_token=roles["editor"]["token"],
            org_id=fixture,
            decision_id=prov["decision_id"],
            observation_id=prov["observation_id"],
            kind="organization",
            entity_id=fixture,
            version_id=str(organization["version_id"]),
            fields={"official_name": "ADM fixture", "status": "active"},
            key="upgrade:organization",
        )
    with ExitStack() as stack:
        lab = Lab(db, stack, {"org_id": fixture, "roles": roles})
        lab.ready()
        rev, candidate = lab.editor.prepare()
        need(
            candidate["status"] == "candidate" and candidate["plan"],
            "fixture candidate",
        )
        receipt = lab.editor.commit("upgrade:issue", rev, candidate)
        need(receipt["status"] == "published", "fixture receipt")
        return {"fixture": fixture, "command": (rev, candidate), "receipt": receipt}


class Trial:
    def __init__(self, product, out, work, revision):
        self.product, self.out, self.work, self.revision = product, out, work, revision
        package = Path(andromeda_db2.__file__).resolve().parent
        self.report = {
            "source_revision": revision,
            "target_revision": HEAD,
            "product_head": run(["git", "rev-parse", "HEAD"], product).decode().strip(),
            "sdk": andromeda_db2.__version__,
            "postgresql": "16.12",
            "python": sys.version.split()[0],
            "files": {
                (p.relative_to(package).as_posix() if p.is_relative_to(package) else p.name): sha(p)
                for p in (
                    HERE / "client.py",
                    HERE / "upgrade.py",
                    HERE / "install.py",
                    HERE.parent / "load.py",
                    HERE.parent / "excerpt.json",
                    HERE.parent / "data" / "prepare.py",
                    package / "portal.py",
                    package / "compat.py",
                    package / "sql" / "0025_portal.sql",
                    package / "sql" / "0026_compat.sql",
                    package / "sql/0027_academic.sql",
                    package / "sql/0027_adm_details.sql",
                    package / "sql/0027_decisions.sql",
                    package / "sql/0027_career.sql",
                    package / "sql/0027_labels.sql",
                    package / "sql/0027_resolution.sql",
                    package / "sql/0027_vocabulary.sql",
                    package / "migrations/versions/0027_review.py",
                    package / "sql/0027_measures.sql",
                    package / "migrations/versions/0028_offer_identity.py",
                    package / "sql/0028_offer_identity.sql",
                    package / "migrations/versions/0029_catalog_coherence.py",
                    package / "sql/0029_catalog_coherence.sql",
                    package / "migrations/versions/0030_registry_gate.py",
                    package / "migrations/versions/0031_catalog_interval.py",
                    package / "migrations/versions/0032_registry_order.py",
                    package / "migrations/versions/0033_vocabulary_order.py",
                    package / "migrations/versions/0034_integrity.py",
                    package / "migrations/versions/0035_taxonomy_order.py",
                    package / "migrations/versions/0036_receipt_contract.py",
                    package / "migrations/versions/0037_evidence_order.py",
                    package / "migrations/versions/0038_withdrawal_reason.py",
                    package / "migrations/versions/0039_taxonomy_guard.py",
                    package / "migrations/versions/0040_compat_decision.py",
                    package / "migrations/versions/0041_delivery_deadline.py",
                    package / "migrations/versions/0042_result_seal.py",
                    package / "sql/0030_registry_gate.sql",
                    package / "sql/0031_catalog_interval.sql",
                    package / "sql/0032_registry_order.sql",
                    package / "sql/0033_vocabulary_order.sql",
                    package / "sql/0034_integrity.sql",
                    package / "sql/0035_taxonomy_order.sql",
                    package / "sql/0036_receipts.sql",
                    package / "sql/0036_validation.sql",
                    package / "sql/0037_evidence_order.sql",
                    package / "sql/0038_withdrawal_reason.sql",
                    package / "sql/0039_taxonomy_guard.sql",
                    package / "sql/0040_compat_decision.sql",
                    package / "sql/0041_delivery_deadline.sql",
                    package / "sql/0042_result_seal.sql",
                    package / "sql/0037_curriculum_inputs.sql",
                    package / "receipts.py",
                    package / "delivery.py",
                    package / "sql/0034_adm_catalog.sql",
                    package / "models/extension.py",
                    package / "resolution.py",
                    package / "extensions/registry.py",
                    package / "extensions/batch.py",
                    package / "adm/details.py",
                    package / "curriculum/details.py",
                    package / "sandbox" / "integrity.py",
                    product / "backend/db_v2/tests/test_adm.py",
                )
            },
            "observations": [],
            "status": "RUNNING",
        }
        self.context = {}
        self.source = Sandbox(work / "source", creating=True)
        self.shadow = Sandbox(work / "shadow", creating=True)

    def save(self):
        path = self.out / (self.revision + ".json")
        path.write_text(
            json.dumps(self.report, sort_keys=True, indent=2, default=str) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    def step(self, expected, task):
        row = {"expected": expected}
        self.report["observations"].append(row)
        print(self.revision, expected, flush=True)
        self.save()
        start = perf_counter()
        try:
            row["observed"] = task()
            row["passed"] = True
        except Exception as error:
            row["observed"] = failure(error)
            row["passed"] = False
            raise
        finally:
            row["seconds"] = round(perf_counter() - start, 3)
            self.save()

    def child(self, s, action, historical=True):
        s.verify()
        env = clean_env()
        request = {
            "action": action,
            "historical": historical,
            "product": str(self.product),
            "head": self.revision if historical else HEAD,
            "database": s.name,
            "version": BASES[self.revision][1]
            if historical
            else andromeda_db2.__version__,
        }
        if action == "migrate":
            env.update(
                ANDROMEDA_DB2_ENVIRONMENT="test",
                ANDROMEDA_DB2_EXPECTED_DATABASE=s.name,
                ANDROMEDA_DB2_URL=s.dsn("migrator"),
            )
        else:
            request.update(
                self.context,
                connections={r: s.dsn(r) for r in ROLES},
                tokens={r: self.source.local["tokens"][r] for r in ROLES},
            )
        proc = subprocess.run(
            [
                str(self.old if historical else sys.executable),
                "-I",
                "-X",
                "utf8",
                "-B",
                str(HERE / "client.py"),
            ],
            env=env,
            cwd=self.work,
            timeout=360,
            input=json.dumps(request, default=str).encode(),
            capture_output=True,
            check=False,
        )
        s.verify()
        result = json.loads(proc.stdout)
        if proc.returncode:
            self.report["child_diagnostic"] = {
                k: result[k] for k in ("failure", "state", "frames")
            }
            raise RuntimeError("SDK probe failed")
        return result

    def setup(self):
        self.old, record = install(self.product, self.work, self.revision)
        self.source.init_cluster()
        self.source.prepare_roles()
        record["migration"] = self.child(self.source, "migrate")
        need(self.source.schema() == self.revision, "old revision missing")
        return record

    def populate(self):
        s = self.source
        fixture = str(uuid4())
        s.provision(
            {owner(c["organization"]) for c in prepare()["programs"]} | {fixture}
        )
        self.context.update(seed_fixture(s, fixture))
        result = load(s, self.product)
        need(not result["academic"]["replayed"], "initial import replayed")
        self.context.update(self.child(s, "publish"))
        if self.revision == "0024_curriculum":
            excerpt = json.loads((HERE.parent / "excerpt.json").read_bytes())
            self.context["curriculum"] = {
                "organization": owner("nn"),
                "plan": excerpt["plan"]["plan"],
                "role": excerpt["requirement"]["role"],
                "release": result["curriculum"]["release"],
            }
        self.proof = self.child(s, "probe")
        need(
            self.proof == self.child(s, "probe", False),
            "new client on old schema differs",
        )
        self.base = snapshot(s)
        return {
            "academic_bundle": result["academic"]["bundle"],
            "answers": self.proof,
            "snapshot": self.base,
            "schema": s.schema(),
        }

    def match(self, s, expected):
        before = snapshot(s)
        need(before["sha256"] == expected["sha256"], "snapshot mismatch before probe")
        for historical in (True, False):
            observed = self.child(s, "probe", historical)
            need(self.proof == observed, "SDK answers differ")
        after = snapshot(s)
        need(before["sha256"] == after["sha256"], "replays altered rows")
        return {
            "tables": after["count"],
            "sha256": after["sha256"],
            "sdk_answers_equal": True,
            "replay_unchanged": True,
            "schema": s.schema(),
        }

    def restore(self):
        checkpoint = self.work / "source.dump"
        saved = self.source.backup(checkpoint)
        restored = self.shadow.restore(checkpoint)
        need(restored["sha256"] == saved["sha256"], "archive mismatch")
        self.shadow.local["tokens"] = self.source.local["tokens"].copy()
        self.shadow.local["actors"] = self.source.local["actors"].copy()
        return {
            "backup": saved,
            "restore": restored,
            "comparison": self.match(self.shadow, self.base),
        }

    def stop_after_25(self):
        s = self.shadow
        interrupt(s)
        need(s.schema() == self.revision, "version not rolled back")
        with s.connect() as conn:
            need(
                conn.execute(
                    "SELECT to_regnamespace('portal'),to_regnamespace('compat')"
                ).fetchone()
                == (None, None),
                "partial schema",
            )
        s.stop()
        s.start()
        return {
            "interrupted_after": "0025_portal",
            "comparison": self.match(s, self.base),
        }

    def migrate(self):
        s = self.shadow
        need(s.migrate() == HEAD, "upgrade failed")
        self.migrated = snapshot(s)
        old = self.base["tables"]
        current = self.migrated["tables"]
        changed = sorted(
            name for name, info in old.items() if current.get(name) != info
        )
        if changed:
            self.report["unexpected_changes"] = changed
        need(not changed, "existing data changed")
        added = {k: v for k, v in current.items() if k not in old}
        need(
            "portal.release" in added and "compat.publication" in added,
            "missing modules",
        )
        need(s.migrate() == HEAD, "second upgrade failed")
        return {
            "unchanged_tables": len(old),
            "added": added,
            "comparison": self.match(s, self.migrated),
        }

    def extend(self):
        s = self.shadow
        result = load(s, self.product)
        need(
            result["academic"]["replayed"] and result["visible"] == result["cards"],
            "new publication",
        )
        after = diagnostics(s)
        self.filled = snapshot(s)
        return {
            "catalog": after,
            "projection_sha256": result["v1"]["projection_sha256"],
            "comparison": self.match(s, self.filled),
        }

    def exercise(self):
        try:
            self.step(
                "Fresh wheel, old SDK head, new PostgreSQL 16.12 cluster", self.setup
            )
            self.step(
                "Real academic publication, synthetic ADM receipt, compatible clients",
                self.populate,
            )
            self.step(
                "Restore into an empty cluster with identical rows, answers and receipts",
                self.restore,
            )
            self.step(
                "Abort after 0025 DDL, restart and retain entire original state",
                self.stop_after_25,
            )
            self.step(
                "Retry and repeat upgrade without changing any prior table or client answer",
                self.migrate,
            )
            self.step(
                "Publish native catalog and v1 projection, preserve prior receipts and answers",
                self.extend,
            )
            self.step(
                "Read from the unchanged old primary again",
                lambda: self.match(self.source, self.base),
            )
            self.step(
                "Read from the upgraded shadow again",
                lambda: self.match(self.shadow, self.filled),
            )
        finally:
            try:
                self.shadow.stop()
            finally:
                self.source.stop()
        self.report["status"] = "PASS"
        self.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--from-revision", choices=tuple(BASES))
    args = parser.parse_args()
    need(__debug__, "run without -O")
    for key in list(os.environ):
        if (
            key.startswith(("ANDROMEDA_", "ACADEMIC_DATA_", "PG", "PROF_TEST_"))
            and key != "ANDROMEDA_DB2_PG_BIN"
        ):
            del os.environ[key]
    product = args.product.resolve(strict=True)
    sys.path.insert(0, str(product / "backend/db_v2/tests"))
    args.out.mkdir(parents=True, exist_ok=False)
    for revision in [args.from_revision] if args.from_revision else BASES:
        with tempfile.TemporaryDirectory(prefix="rc-e-") as work:
            trial = Trial(product, args.out, Path(work), revision)
            try:
                trial.exercise()
            except Exception as error:  # noqa: BLE001 - record only safe failure metadata
                trial.report.update(status="FAIL", diagnostic=failure(error))
                trial.save()
                print("FAILED", revision, type(error).__name__, flush=True)
                return 1
            print("PASS", revision, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
