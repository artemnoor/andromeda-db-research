"""Independent audit harness for Andromeda DB 2.0 Stage 05.1.

Creates its own disposable PostgreSQL 16.12 cluster (or uses an audit cluster
provided through AUDIT_ADMIN_DSN/AUDIT_TEMPLATE_DB), applies the five product
migrations through the normal bootstrap/Alembic path, and opens application
role connections bound to server sessions. Tests use only synthetic data.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from datetime import date, timedelta
from pathlib import Path

import psycopg

ROLE_KEYS = ("importer", "editor", "reviewer", "reader", "service")
LOGIN_ROLES = {
    "importer": "andromeda_test_importer",
    "editor": "andromeda_test_editor",
    "reviewer": "andromeda_test_reviewer",
    "reader": "andromeda_test_reader",
    "service": "andromeda_test_service",
}
GROUP_FOR_ROLE = {
    "importer": "andromeda_db2_importer",
    "editor": "andromeda_db2_editor",
    "reviewer": "andromeda_db2_reviewer",
    "reader": "andromeda_db2_reader",
    "service": "andromeda_db2_service",
}
PASSWORDS = {k: secrets.token_urlsafe(24) for k in ROLE_KEYS}
TEMPLATE_DB = "andromeda_db2_test_auditbase"


def product_root() -> Path:
    root = os.environ.get("ANDROMEDA_PRODUCT_ROOT")
    if not root:
        raise RuntimeError("set ANDROMEDA_PRODUCT_ROOT to the checked-out product repository")
    return Path(root)


def pg_bin() -> Path:
    raw = os.environ.get("ANDROMEDA_DB2_PG_BIN") or os.environ.get("PG_BIN")
    if not raw:
        raise RuntimeError("set ANDROMEDA_DB2_PG_BIN to PostgreSQL 16.12 bin")
    return Path(raw)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class DisposableCluster:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="andromeda-audit-pg-"))
        self.data = self.root / "data"
        self.port = _free_port()
        self.password = secrets.token_urlsafe(18)
        self.log = self.root / "postgres.log"
        self.bin = pg_bin()

    def _exe(self, name: str) -> str:
        return str(self.bin / (name + (".exe" if os.name == "nt" else "")))

    def start(self):
        pwfile = self.root / "pwfile"
        pwfile.write_text(self.password, encoding="ascii")
        try:
            subprocess.run(
                [self._exe("initdb"), "-D", str(self.data), "-U", "postgres",
                 "--no-locale", "-E", "UTF8", "--auth=scram-sha-256", f"--pwfile={pwfile}"],
                check=True, capture_output=True, timeout=120,
            )
        finally:
            pwfile.unlink(missing_ok=True)
        with (self.data / "postgresql.conf").open("a", encoding="ascii") as f:
            f.write(
                f"\nlisten_addresses = '127.0.0.1'\nport = {self.port}\n"
                "shared_buffers = '32MB'\nmax_connections = 80\n"
            )
        # Do not capture pg_ctl output through pipes on Windows: the postgres child inherits
        # the pipe handles and subprocess.run would block until timeout even though the server started.
        start_log = self.root / "pg_ctl_start.log"
        with start_log.open("w", encoding="utf-8") as out:
            subprocess.run(
                [self._exe("pg_ctl"), "-D", str(self.data), "-l", str(self.log), "-w", "start"],
                check=True, stdout=out, stderr=subprocess.STDOUT, timeout=90,
            )
        with psycopg.connect(self.admin_dsn("postgres"), connect_timeout=5) as c:
            ver = c.execute("SHOW server_version_num").fetchone()[0]
            if ver != "160012":
                raise RuntimeError(f"PostgreSQL 16.12 required, got {ver}")

    def stop(self):
        try:
            subprocess.run(
                [self._exe("pg_ctl"), "-D", str(self.data), "-m", "immediate", "-w", "stop"],
                capture_output=True, timeout=60,
            )
        finally:
            shutil.rmtree(self.root, ignore_errors=True)

    def admin_dsn(self, database: str = "postgres") -> str:
        return f"postgresql://postgres:{self.password}@127.0.0.1:{self.port}/{database}"


def _run_migrations(url: str, database: str):
    root = product_root() / "backend" / "db_v2"
    env = os.environ.copy()
    env.update({
        "ANDROMEDA_DB2_ENVIRONMENT": "test",
        "ANDROMEDA_DB2_EXPECTED_DATABASE": database,
        "ANDROMEDA_DB2_URL": url,
        "PYTHONUTF8": "1",
        "PYTHONPATH": str(root),
    })
    r = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(root / "alembic.ini"), "upgrade", "head"],
        cwd=str(root), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
    )
    if r.returncode != 0:
        raise RuntimeError(f"alembic failed: {r.stdout[-2000:]}\n{r.stderr[-4000:]}")


def _bootstrap_template(admin_dsn: str):
    backend = product_root() / "backend" / "db_v2"
    sys.path.insert(0, str(backend))
    from andromeda_db2.bootstrap import bootstrap_database
    with psycopg.connect(admin_dsn, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{TEMPLATE_DB}" WITH (FORCE)')
    info = bootstrap_database(admin_dsn, TEMPLATE_DB, "test", "audit-migrator-pw-123456")
    _run_migrations(info["migrator_dsn"], TEMPLATE_DB)
    return info


class AuditEnv:
    """Session-scoped cluster/template holder."""

    def __init__(self):
        self.cluster = None
        admin_dsn = os.environ.get("AUDIT_ADMIN_DSN")
        if admin_dsn:
            self.admin_postgres = admin_dsn
            self.template = os.environ.get("AUDIT_TEMPLATE_DB", TEMPLATE_DB)
            with psycopg.connect(self.admin_postgres) as c:
                ver = c.execute("SHOW server_version_num").fetchone()[0]
                if ver != "160012":
                    raise RuntimeError(f"PostgreSQL 16.12 required, got {ver}")
                exists = c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (self.template,)).fetchone()
                if not exists:
                    _bootstrap_template(self.admin_postgres)
        else:
            self.cluster = DisposableCluster()
            self.cluster.start()
            self.admin_postgres = self.cluster.admin_dsn("postgres")
            self.template = TEMPLATE_DB
            _bootstrap_template(self.admin_postgres)
        self._cleanup_dbs: list[str] = []

    def close(self):
        if self.cluster:
            self.cluster.stop()
        elif self._cleanup_dbs:
            try:
                with psycopg.connect(self.admin_postgres, autocommit=True) as admin:
                    for name in self._cleanup_dbs:
                        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            except Exception:
                pass

    def new_db(self) -> "AuditDB":
        name = f"andromeda_db2_test_a{secrets.token_hex(4)}"
        with psycopg.connect(self.admin_postgres, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            admin.execute(f'CREATE DATABASE "{name}" TEMPLATE "{self.template}" OWNER "andromeda_db2_owner"')
        self._cleanup_dbs.append(name)
        admin_db = psycopg.conninfo.make_conninfo(self.admin_postgres, dbname=name)
        with psycopg.connect(admin_db, autocommit=True) as admin:
            admin.execute("UPDATE db2_meta.environment SET database_name=%s, environment='test'", (name,))
        backend = product_root() / "backend" / "db_v2"
        sys.path.insert(0, str(backend))
        from andromeda_db2.bootstrap import create_test_login
        for key, login in LOGIN_ROLES.items():
            create_test_login(self.admin_postgres, name, login, GROUP_FOR_ROLE[key], PASSWORDS[key])
        return AuditDB(name, admin_db, self.admin_postgres, self.cluster)


class AuditDB:
    def __init__(self, name: str, admin_dsn: str, admin_postgres: str, cluster):
        self.name = name
        self.admin_dsn = admin_dsn
        self.admin_postgres = admin_postgres
        self.cluster = cluster

    def role_dsn(self, role_key: str) -> str:
        return psycopg.conninfo.make_conninfo(
            self.admin_dsn, user=LOGIN_ROLES[role_key], password=PASSWORDS[role_key]
        )

    def admin(self, *, autocommit: bool = False):
        return psycopg.connect(self.admin_dsn, autocommit=autocommit, connect_timeout=5)

    def connect(self, role_key: str, *, autocommit: bool = False):
        return psycopg.connect(self.role_dsn(role_key), autocommit=autocommit, connect_timeout=5)

    # ---- trusted setup helpers (direct SQL as admin, before issuing tokens) ----
    def create_actor(self, admin: psycopg.Connection, name: str, kind: str = "editor") -> str:
        row = admin.execute(
            "INSERT INTO gov.actor(actor_kind, display_name) VALUES (%s,%s) RETURNING id",
            (kind, name),
        ).fetchone()
        return str(row[0])

    @staticmethod
    def _descriptor(desc: str):
        if desc.startswith("explicit:"):
            return "explicit", desc.split(":", 1)[1]
        return desc, None

    def insert_grant(
        self, admin: psycopg.Connection, *, organization_id: str, actor_id: str,
        permission: str, module_scope: str = "unrestricted", object_scope: str = "unrestricted",
        operation_scope: str | None = None, release_scope: str = "unrestricted",
        data_status_scope: str = "unrestricted", organization_scope: str | None = None,
        valid_from: date | None = None, valid_to: date | None = None,
        valid_from_open: bool = False, valid_to_open: bool = True,
        status: str = "active", decision_id: str | None = None,
    ) -> str:
        organization_scope = organization_scope or f"explicit:{organization_id}"
        operation_scope = operation_scope or f"explicit:{permission}"
        if decision_id is None:
            decision_id = str(admin.execute(
                "INSERT INTO gov.editorial_decision(organization_id, decision_kind, actor_id, rationale) "
                "VALUES (%s,'accept',%s,'audit trusted bootstrap grant') RETURNING id",
                (organization_id, actor_id),
            ).fetchone()[0])
        if valid_from is None:
            valid_from = date.today() - timedelta(days=1)
        dims = [
            self._descriptor(organization_scope), self._descriptor(module_scope),
            self._descriptor(object_scope), self._descriptor(operation_scope),
            self._descriptor(release_scope), self._descriptor(data_status_scope),
        ]
        values = [
            actor_id, None, permission,
            dims[0][0], dims[0][1], dims[1][0], dims[1][1], dims[2][0], dims[2][1],
            dims[3][0], dims[3][1], dims[4][0], dims[4][1], dims[5][0], dims[5][1],
            valid_from, valid_to, valid_from_open, valid_to_open, status,
            actor_id, decision_id,
        ]
        placeholders = ",".join(["%s"] * len(values))
        return str(admin.execute(
            f"""INSERT INTO gov.permission_grant(
                actor_id, role_code, permission_code,
                organization_scope_kind, organization_scope_value,
                module_scope_kind, module_scope_value, object_scope_kind, object_scope_value,
                operation_scope_kind, operation_scope_value, release_scope_kind, release_scope_value,
                data_status_scope_kind, data_status_scope_value,
                valid_from, valid_to, valid_from_open, valid_to_open, status, granted_by, decision_id)
            VALUES ({placeholders}) RETURNING id""",
            values,
        ).fetchone()[0])

    def issue_token(
        self, admin: psycopg.Connection, role_key: str, actor_id: str, roles: list[str],
        organization_id: str, *, token: str | None = None, expires_in: str = "1 hour",
        authorization_version: int | None = None,
    ) -> str:
        token = token or secrets.token_urlsafe(32)
        if authorization_version is None:
            authorization_version = admin.execute(
                "SELECT gov.current_epoch(%s::uuid)", (organization_id,)
            ).fetchone()[0]
        admin.execute(
            """INSERT INTO gov.server_session(token_hash, principal_role, actor_id, roles,
                   authorization_version, expires_at)
               VALUES (sha256(convert_to(%s,'UTF8')), %s, %s, %s, %s, clock_timestamp() + %s::interval)""",
            (token, LOGIN_ROLES[role_key], actor_id, roles, int(authorization_version), expires_in),
        )
        return token

    def issue_token_for(self, role_key: str, actor_id: str, roles: list[str],
                        organization_id: str, **kwargs) -> str:
        with self.admin() as admin:
            token = self.issue_token(
                admin, role_key, actor_id, roles, organization_id, **kwargs
            )
            admin.commit()
        return token

    def setup_org_roles(self, org_id: str | None = None, *, label: str = "org",
                        permissions: dict[str, list[str]] | None = None) -> dict:
        org_id = org_id or str(uuid.uuid4())
        permissions = permissions or {
            "importer": ["ingest"], "editor": ["edit", "publish"],
            "reviewer": ["decide"], "reader": ["read"],
        }
        specs = {}
        for role_key, perms in permissions.items():
            with self.admin() as admin:
                actor_id = self.create_actor(admin, f"{role_key}-{label}-{secrets.token_hex(3)}",
                                             "service" if role_key == "service" else "editor")
                for perm in perms:
                    self.insert_grant(admin, organization_id=org_id, actor_id=actor_id, permission=perm)
                admin.commit()
            specs[role_key] = {"actor_id": actor_id}
        for role_key, spec in specs.items():
            with self.admin() as admin:
                spec["token"] = self.issue_token(admin, role_key, spec["actor_id"], [role_key], org_id)
                admin.commit()
        specs["organization_id"] = org_id
        return specs

    def seed_provenance(self, org_id: str, roles: dict, *, label: str | None = None,
                        payload: bytes | None = None, raw_value: str | None = None,
                        extraction_status: str = "ok", epistemic_status: str = "known",
                        observed_at: str = "2026-12-12T09:02:52+00:00",
                        decision_kind: str = "accept", rationale: str = "audit synthetic decision") -> dict:
        label = label or secrets.token_hex(4)
        payload = payload if payload is not None else f'{{"audit_fixture":"{label}"}}\n'.encode("utf-8")
        raw_value = raw_value if raw_value is not None else payload.decode("utf-8").strip()
        imp = roles["importer"]["token"]
        with self.connect("importer", autocommit=True) as c:
            source_id = c.execute(
                "SELECT prv.register_source(%s,%s::uuid,%s,%s,'document_repository','official_primary','unknown',NULL)",
                (imp, org_id, f"audit-source-{label}-{secrets.token_hex(3)}", f"Audit source {label}"),
            ).fetchone()[0]
            artifact_id = c.execute(
                """SELECT prv.ingest_artifact(%s,%s::uuid,%s::uuid,%s,%s,%s::timestamptz,
                    'application/json',%s,'stored','audit-fixture')""",
                (imp, org_id, source_id, f"https://example.test/audit/{label}",
                 f"https://example.test/audit/{label}", observed_at, payload),
            ).fetchone()[0]
            edition_id = c.execute(
                """SELECT prv.register_document_edition(%s,%s::uuid,%s::uuid,
                    'source',NULL,%s,'fixture',%s,NULL,NULL,%s,'2026-12-12')""",
                (imp, org_id, artifact_id, f"Audit document {label}", f"audit-{label}",
                 label + secrets.token_hex(3)),
            ).fetchone()[0]
            obs_id = c.execute(
                """SELECT prv.record_observation(%s,%s::uuid,%s::uuid,%s::uuid,
                    'line','1',%s,%s,'import',%s::timestamptz,%s,%s,'audit-fixture')""",
                (imp, org_id, artifact_id, edition_id, raw_value,
                 f"audit-dataset-{label}-{secrets.token_hex(3)}", observed_at,
                 extraction_status, epistemic_status),
            ).fetchone()[0]
        with self.connect("reviewer", autocommit=True) as c:
            decision_id = c.execute(
                """SELECT gov.create_decision(%s,%s::uuid,%s,ARRAY['audit']::text[],%s,'{}'::text[],NULL,NULL,%s)""",
                (roles["reviewer"]["token"], org_id, decision_kind, rationale,
                 f"audit-dec-{label}-{secrets.token_hex(4)}"),
            ).fetchone()[0]
        return {
            "source_id": str(source_id), "artifact_id": str(artifact_id),
            "edition_id": str(edition_id), "observation_id": str(obs_id),
            "decision_id": str(decision_id), "payload_sha256": hashlib.sha256(payload).hexdigest(),
        }

    def setup_org(self, *, label: str = "org", org_id: str | None = None,
                  extra_permissions: dict[str, list[str]] | None = None) -> dict:
        org_id = org_id or str(uuid.uuid4())
        roles = self.setup_org_roles(org_id, label=label, permissions=extra_permissions)
        prov = self.seed_provenance(org_id, roles, label=label)
        with self.connect("editor", autocommit=True) as c:
            result = c.execute(
                """SELECT core.create_organization(%s,%s::uuid,%s,'university',NULL,'https://example.test','active',
                    NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
                (roles["editor"]["token"], org_id, f"Audit Organization {label}",
                 prov["observation_id"], prov["decision_id"],
                 f"create-org-{label}-{secrets.token_hex(4)}"),
            ).fetchone()[0]
        return {"org_id": org_id, "roles": roles, "prov": prov,
                "org_version_id": str(result["version_id"]), "entity_id": str(result["entity_id"])}


def add_full_dataset(db: AuditDB, org: dict, *, label: str = "ds",
                     with_extra_program: bool = False,
                     with_second_unit: bool = False) -> dict:
    """Create a policy-complete academic dataset through editor operations."""
    org_id = org["org_id"]
    roles = org["roles"]
    prov = org["prov"]
    tok = roles["editor"]["token"]
    obs = prov["observation_id"]
    dec = prov["decision_id"]
    out = {"components": [("organization", org["org_version_id"])]}
    with db.connect("editor", autocommit=True) as c:
        campus = c.execute(
            """SELECT core.create_campus(%s,%s::uuid,'Main campus','known','Moscow','Moscow',NULL,NULL,'active',
                NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, obs, dec, f"{label}-campus-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["campus"] = {"entity_id": str(campus["entity_id"]), "version_id": str(campus["version_id"])}
        out["components"].append(("campus", out["campus"]["version_id"]))

        unit = c.execute(
            """SELECT core.create_org_unit(%s,%s::uuid,'department','Department One','01','known','active','main_unit',
                'Audit unit',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, obs, dec, f"{label}-unit1-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["unit"] = {"entity_id": str(unit["entity_id"]), "version_id": str(unit["version_id"])}
        out["components"].append(("org_unit", out["unit"]["version_id"]))

        rel_id = c.execute(
            """SELECT core.create_org_relation(%s,%s::uuid,'legal_membership','org_unit',%s::uuid,
                'organization',%s::uuid,false,'verified',NULL,NULL,false,false,NULL,NULL,
                %s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["unit"]["entity_id"], org_id, obs, dec,
             f"{label}-rel-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["org_relation_id"] = str(rel_id)
        out["components"].append(("org_relation", str(rel_id)))

        desig_id = c.execute(
            """SELECT core.add_designation(%s,%s::uuid,'organization',%s::uuid,%s,'official','ru',
                NULL,NULL,false,false,'active',NULL,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, org_id, f"Audit Organization {label}", obs, dec,
             f"{label}-desig-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["designation_id"] = str(desig_id)
        out["components"].append(("designation", str(desig_id)))

        direction = c.execute(
            """SELECT prg.create_direction(%s,%s::uuid,'bachelor','02.03.01','Audit Direction',
                NULL,NULL,'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, obs, dec, f"{label}-dir-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["direction"] = {"entity_id": str(direction["entity_id"]), "version_id": str(direction["version_id"])}
        out["components"].append(("direction", out["direction"]["version_id"]))

        program = c.execute(
            """SELECT prg.create_program(%s,%s::uuid,%s::uuid,'Audit Program','main','active',
                2026,'Audit program',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["direction"]["entity_id"], obs, dec,
             f"{label}-prog-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["program"] = {
            "entity_id": str(program["entity_id"]), "version_id": str(program["version_id"]),
            "owner_id": str(program["owner_id"]),
        }
        out["components"].append(("program", out["program"]["version_id"]))
        out["components"].append(("program_owner", out["program"]["owner_id"]))

        pu = c.execute(
            """SELECT prg.add_program_unit(%s,%s::uuid,%s::uuid,%s::uuid,'delivery',NULL,NULL,false,false,
                %s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["program"]["entity_id"], out["unit"]["entity_id"], obs, dec,
             f"{label}-pu-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["program_unit_id"] = str(pu)
        out["components"].append(("program_unit", str(pu)))

        profile = c.execute(
            """SELECT prg.create_profile(%s,%s::uuid,%s::uuid,'Audit Profile','P-01','known','profile',
                'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["program"]["entity_id"], obs, dec,
             f"{label}-prof-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["profile"] = {"entity_id": str(profile["entity_id"]), "version_id": str(profile["version_id"])}
        out["components"].append(("profile", out["profile"]["version_id"]))

        impl = c.execute(
            """SELECT prg.create_implementation(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                'очная','known','ru','known',NULL,NULL,NULL,'known',NULL,'unknown',NULL,'active',
                NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["program"]["entity_id"], out["profile"]["entity_id"], obs, dec,
             f"{label}-impl-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["implementation"] = {"entity_id": str(impl["entity_id"]), "version_id": str(impl["version_id"])}
        out["components"].append(("implementation", out["implementation"]["version_id"]))

        iu = c.execute(
            """SELECT prg.add_implementation_unit(%s,%s::uuid,%s::uuid,%s::uuid,'delivery',NULL,NULL,false,false,
                %s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["implementation"]["entity_id"], out["unit"]["entity_id"], obs, dec,
             f"{label}-iu-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["implementation_unit_id"] = str(iu)
        out["components"].append(("implementation_unit", str(iu)))

        ic = c.execute(
            """SELECT prg.add_implementation_campus(%s,%s::uuid,%s::uuid,%s::uuid,'delivery',NULL,NULL,false,false,
                %s::uuid,%s::uuid,%s)""",
            (tok, org_id, out["implementation"]["entity_id"], out["campus"]["entity_id"], obs, dec,
             f"{label}-ic-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["implementation_campus_id"] = str(ic)
        out["components"].append(("implementation_campus", str(ic)))

        tax_id = c.execute(
            """SELECT cls.create_taxonomy(%s,%s::uuid,%s,%s,'Audit taxonomy',NULL,'active',%s::uuid,%s::uuid,%s)""",
            (tok, org_id, f"audit-tax-{label}-{secrets.token_hex(3)}", f"Audit taxonomy {label}",
             obs, dec, f"{label}-tax-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        tv_id = c.execute(
            """SELECT cls.create_taxonomy_version(%s,%s::uuid,%s::uuid,'v1',%s,clock_timestamp(),'published',
                NULL,NULL,false,false,NULL,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, tax_id, prov["payload_sha256"], obs, dec,
             f"{label}-tv-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        tc_id = c.execute(
            """SELECT cls.create_taxonomy_category(%s,%s::uuid,%s::uuid,'CAT-1','Category One','Definition one',
                1,NULL,%s::uuid,%s::uuid,%s)""",
            (tok, org_id, tv_id, obs, dec, f"{label}-tc-{secrets.token_hex(3)}"),
        ).fetchone()[0]
        out["taxonomy"] = {"taxonomy_id": str(tax_id), "version_id": str(tv_id), "category_id": str(tc_id)}
        out["components"].append(("taxonomy_version", str(tv_id)))
        out["components"].append(("taxonomy_category", str(tc_id)))

        if with_extra_program:
            p2 = c.execute(
                """SELECT prg.create_program(%s,%s::uuid,%s::uuid,'Audit Program Two','main','active',
                    2026,'Second program',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
                (tok, org_id, out["direction"]["entity_id"], obs, dec,
                 f"{label}-prog2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            prof2 = c.execute(
                """SELECT prg.create_profile(%s,%s::uuid,%s::uuid,'Audit Profile Two','P-02','known','profile',
                    'active',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
                (tok, org_id, p2["entity_id"], obs, dec,
                 f"{label}-prof2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            impl2 = c.execute(
                """SELECT prg.create_implementation(%s,%s::uuid,%s::uuid,2026,%s::uuid,
                    'очная','known','ru','known',NULL,NULL,NULL,'known',NULL,'unknown',NULL,'active',
                    NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
                (tok, org_id, p2["entity_id"], prof2["entity_id"], obs, dec,
                 f"{label}-impl2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            pu2 = c.execute(
                """SELECT prg.add_program_unit(%s,%s::uuid,%s::uuid,%s::uuid,'delivery',NULL,NULL,false,false,
                    %s::uuid,%s::uuid,%s)""",
                (tok, org_id, p2["entity_id"], out["unit"]["entity_id"], obs, dec,
                 f"{label}-pu2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            iu2 = c.execute(
                """SELECT prg.add_implementation_unit(%s,%s::uuid,%s::uuid,%s::uuid,'delivery',NULL,NULL,false,false,
                    %s::uuid,%s::uuid,%s)""",
                (tok, org_id, impl2["entity_id"], out["unit"]["entity_id"], obs, dec,
                 f"{label}-iu2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            ic2 = c.execute(
                """SELECT prg.add_implementation_campus(%s,%s::uuid,%s::uuid,%s::uuid,'delivery',NULL,NULL,false,false,
                    %s::uuid,%s::uuid,%s)""",
                (tok, org_id, impl2["entity_id"], out["campus"]["entity_id"], obs, dec,
                 f"{label}-ic2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            out["program2"] = {
                "program_entity_id": str(p2["entity_id"]), "program_version_id": str(p2["version_id"]),
                "program_owner_id": str(p2["owner_id"]),
                "profile_entity_id": str(prof2["entity_id"]), "profile_version_id": str(prof2["version_id"]),
                "implementation_entity_id": str(impl2["entity_id"]),
                "implementation_version_id": str(impl2["version_id"]),
                "program_unit_id": str(pu2), "implementation_unit_id": str(iu2),
                "implementation_campus_id": str(ic2),
            }
            out["components2"] = [
                ("program", out["program2"]["program_version_id"]),
                ("program_owner", out["program2"]["program_owner_id"]),
                ("profile", out["program2"]["profile_version_id"]),
                ("implementation", out["program2"]["implementation_version_id"]),
                ("program_unit", out["program2"]["program_unit_id"]),
                ("implementation_unit", out["program2"]["implementation_unit_id"]),
                ("implementation_campus", out["program2"]["implementation_campus_id"]),
            ]
            out["components"].extend(out["components2"])

        if with_second_unit:
            u2 = c.execute(
                """SELECT core.create_org_unit(%s,%s::uuid,'department','Department Two','02','known','active','main_unit',
                    'Second unit',NULL,NULL,false,false,%s::uuid,%s::uuid,%s)""",
                (tok, org_id, obs, dec, f"{label}-unit2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            r2 = c.execute(
                """SELECT core.create_org_relation(%s,%s::uuid,'legal_membership','org_unit',%s::uuid,
                    'organization',%s::uuid,false,'verified',NULL,NULL,false,false,NULL,NULL,
                    %s::uuid,%s::uuid,%s)""",
                (tok, org_id, u2["entity_id"], org_id, obs, dec,
                 f"{label}-rel2-{secrets.token_hex(3)}"),
            ).fetchone()[0]
            out["unit2"] = {"entity_id": str(u2["entity_id"]), "version_id": str(u2["version_id"]),
                            "org_relation_id": str(r2)}
            out["components_unit2"] = [("org_unit", out["unit2"]["version_id"]), ("org_relation", str(r2))]
            out["components"].extend(out["components_unit2"])
    return out


def publish_release(db: AuditDB, org: dict, refs: list[tuple[str, str]], *, key: str,
                    activate: bool = True, policy_key: str = "academic-core-05.1",
                    policy_version: str = "1", decision_kind: str = "publish",
                    idempotency_key: str | None = None) -> dict:
    org_id = org["org_id"]
    roles = org["roles"]
    e_tok = roles["editor"]["token"]
    r_tok = roles["reviewer"]["token"]
    with db.connect("editor", autocommit=True) as ec, db.connect("reviewer", autocommit=True) as rc:
        release_id = str(ec.execute(
            """SELECT pub.create_release(%s,%s::uuid,'academic',%s,NULL,NULL,%s)""",
            (e_tok, org_id, key, idempotency_key),
        ).fetchone()[0])
        for kind, ref in refs:
            ec.execute("SELECT pub.add_release_entry(%s,%s::uuid,%s,%s::uuid)",
                       (e_tok, release_id, kind, ref))
        decision_id = str(rc.execute(
            """SELECT gov.create_decision(%s,%s::uuid,%s,ARRAY[%s]::text[],%s,'{}'::text[],NULL,NULL,%s)""",
            (r_tok, org_id, decision_kind, key, f"Audit publication decision for {key}",
             f"audit-pubdec-{key}-{secrets.token_hex(3)}"),
        ).fetchone()[0])
        validation = rc.execute(
            "SELECT pub.validate_release(%s,%s::uuid,%s,%s,%s::uuid,NULL)",
            (r_tok, release_id, policy_key, policy_version, decision_id),
        ).fetchone()[0]
        activation = None
        if activate and validation.get("status") == "passed":
            activation = ec.execute(
                "SELECT pub.activate_release(%s,%s::uuid,'audit activation',NULL)",
                (e_tok, release_id),
            ).fetchone()[0]
    return {"release_id": release_id, "decision_id": decision_id,
            "validation": validation, "activation": activation}


def error_of(fn):
    try:
        fn()
    except psycopg.Error as exc:
        return exc
    return None
