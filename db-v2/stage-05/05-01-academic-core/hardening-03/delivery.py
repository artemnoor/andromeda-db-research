"""One synthetic publication, a loopback TCP handoff and a concurrent revocation."""

import socket
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from conftest import db, pg_cluster, template_cluster  # noqa: F401
from remediation_helpers import add_full_dataset, make_org, publish_release

from andromeda_db2 import operations_publication as pub


def test_revoke_serializes_handoff_but_cannot_recall_bytes(db):  # noqa: F811
    org = make_org(db, "loopback")
    ds = add_full_dataset(db, org, label="wire")
    rid = publish_release(db, org, ds["components"], key="wire")["release_id"]
    token = org["roles"]["reader"]["token"]
    actor = org["roles"]["reader"]["actor_id"]
    oid = org["org_id"]
    with (
        db.connect("reader", autocommit=True) as reader,
        db.admin() as revoker,
        db.admin() as observer,
        socket.socket() as listener,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        listener.settimeout(5)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        epoch = reader.execute(
            "SELECT gov.capture_lease(%s,%s)", (token, oid)
        ).fetchone()[0]
        release = pub.read_release(reader, token, rid)
        frame = release["manifest_digest"].encode("ascii")
        assert len(frame) == 64

        def revoke():
            revoker.execute("SET LOCAL lock_timeout='30s'")
            assert (
                revoker.execute(
                    """UPDATE gov.permission_grant SET status='revoked', revoked_at=clock_timestamp(),
                   revoked_by=granted_by, revoke_reason='synthetic handoff'
                   WHERE actor_id=%s AND permission_code='read'""",
                    (actor,),
                ).rowcount
                == 1
            )
            revoker.commit()

        def gate():
            return reader.execute(
                """SELECT gov.emit_gate(%s,%s,'read',%s,'publication','release',%s,'wire','published')""",
                (token, epoch, oid, str(rid)),
            ).fetchone()[0]

        revoker_pid = revoker.info.backend_pid
        with socket.create_connection(listener.getsockname(), timeout=5) as sender:
            peer, address = listener.accept()
            with peer:
                assert address == sender.getsockname()
                peer.settimeout(5)
                with reader.transaction():
                    assert gate() is True
                    worker = pool.submit(revoke)
                    end = time.monotonic() + 20
                    while not observer.execute(
                        "SELECT %s=ANY(pg_blocking_pids(%s))",
                        (reader.info.backend_pid, revoker_pid),
                    ).fetchone()[0]:
                        assert not worker.done() and time.monotonic() < end
                        time.sleep(0.02)
                    sender.sendall(frame)
                worker.result(timeout=30)
                # Revalidate a queued second handoff after revocation.
                with (
                    pytest.raises(psycopg.errors.InsufficientPrivilege),
                    reader.transaction(),
                ):
                    if gate():
                        sender.sendall(frame)
                sender.shutdown(socket.SHUT_WR)
                received = bytearray()
                while chunk := peer.recv(256):
                    received.extend(chunk)
                assert received == frame
