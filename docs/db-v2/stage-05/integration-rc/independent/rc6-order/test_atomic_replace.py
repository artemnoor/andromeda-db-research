"""Run from Product backend/db_v2. Only the disposable PostgreSQL fixtures are used."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

sys.path.insert(0, str(Path.cwd() / "tests"))

from conftest import db as db  # noqa: PLC0414
from conftest import pg_cluster as pg_cluster  # noqa: PLC0414
from conftest import template_cluster as template_cluster  # noqa: PLC0414
from test_registry_approval import VALUES
from test_registry_approval import registry as registry  # noqa: PLC0414
from test_registry_order import wait_for_lock


@pytest.mark.parametrize("will_commit", [False, True])
def test_atomic_replace(registry, db, will_commit):
    r = registry
    book = r.publish()
    r.approve(book)
    review = r.reviewer.connection
    review.execute("SET lock_timeout='30s'")
    cmd_publish = uuid4()
    cmd_review = uuid4()

    def replace():
        with review.transaction():
            new = r.publish([dict(VALUES[0], code="new")], 1, cmd=cmd_publish)
            return r.approve(new, 1, cmd=cmd_review)

    with ThreadPoolExecutor(max_workers=1) as pool, db.connect("editor") as pending:
        pending.execute("SET LOCAL lock_timeout='30s'")
        stored = r.write("a", connection=pending)
        task = pool.submit(replace)
        wait_for_lock(db, review.info.backend_pid, pending.info.backend_pid, task)
        if will_commit:
            pending.commit()
        else:
            pending.rollback()
        result = task.result(timeout=32)
    assert replace() == result
    if will_commit:
        assert r.write("a") == stored
    else:
        with pytest.raises(psycopg.Error, match="stale_or_unknown_vocabulary_code"):
            r.write("a")
    assert r.write("new", "new") == r.write("new", "new")
    with db.admin() as root:
        assert root.execute(
            "select count(*) from ext.definition_binding"
        ).fetchone() == (1 + will_commit,)
        assert root.execute(
            "select count(*) from ing.idempotency_record where scope like 'ext.put_revision:%'"
        ).fetchone() == (1 + will_commit,)
