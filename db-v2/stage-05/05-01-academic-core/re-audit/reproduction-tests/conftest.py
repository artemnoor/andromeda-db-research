import sys
from pathlib import Path

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reauditlib as L


@pytest.fixture(scope="session")
def audit_env():
    env = L.AuditEnv()
    yield env
    env.close()


@pytest.fixture()
def fresh_db(audit_env):
    db = audit_env.new_db()
    yield db
    try:
        with psycopg.connect(db.admin_postgres, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname=%s AND pid <> pg_backend_pid()",
                (db.name,),
            )
            admin.execute(f'DROP DATABASE IF EXISTS "{db.name}" WITH (FORCE)')
    except Exception:
        pass
