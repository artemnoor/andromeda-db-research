"""Synthetic recovery gate for opt-in links. No tokens or user payloads are exported."""

import argparse
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from andromeda_db2 import compat
from andromeda_db2.sandbox import Sandbox, need
from andromeda_db2.sandbox.integrity import snapshot


def rehearse(origin, restored, work, tests):
    sys.path.insert(0, str(tests))
    from test_compat import _request, profile_db

    origin.init_cluster()
    origin.prepare_roles()
    origin.migrate()
    profile_db.__wrapped__(SimpleNamespace(admin=origin.connect))
    commands = [_request(label) for label in ("active", "retracted", "erased", "both")]
    share = compat.ResultStore(origin.dsn("reader"))
    for item in commands:
        need(share.save(**item) == "created", "fixture rejected")
    expected = snapshot(origin)
    archive = work / "copy.dump"
    origin.backup(archive)
    editor = origin.dsn("editor")
    compat.revoke_result(editor, token_sha256=commands[1]["token_sha256"])
    compat.delete_result(editor, token_sha256=commands[2]["token_sha256"])
    compat.revoke_result(editor, token_sha256=commands[3]["token_sha256"])
    compat.delete_result(editor, token_sha256=commands[3]["token_sha256"])
    restored.restore(archive)
    need(snapshot(restored)["tables"] == expected["tables"], "restore drift")
    reader = compat.ResultStore(restored.dsn("reader"))
    cases = [{"token_sha256": cmd["token_sha256"]} for cmd in commands]
    blocked = 0
    resurrected = 0
    for i, key in enumerate(cases):
        try:
            content = reader.resolve(**key)
        except compat.CompatibilityUnavailable:
            blocked += 1
        else:
            resurrected += int(i > 0 and content is not None)
    if blocked != len(cases):
        raise RuntimeError(
            f"links returned before reconciliation: {resurrected} withdrawn links readable"
        )
    try:
        reader.save(**commands[0])
    except compat.CompatibilityUnavailable:
        pass
    else:
        raise RuntimeError("Link creation open during recovery")
    outcomes = restored.reconcile_results(origin)
    need(
        outcomes["matched"] == 4 and outcomes["changed"] == 3,
        "wrong reconciliation counts",
    )
    need(reader.resolve(**cases[0]) == commands[0]["payload"], "active link changed")
    for item in cases[1:]:
        need(reader.resolve(**item) is None, "link survived")
    with restored.connect() as control:
        records = control.execute("""SELECT status, payload IS NULL, payload_sha256 IS NULL
            FROM compat.result ORDER BY status""").fetchall()
        need(
            records
            == [
                ("active", False, False),
                ("deleted", True, True),
                ("deleted", True, True),
                ("revoked", True, True),
            ],
            "wrong status",
        )
    return {
        "gated": blocked,
        "resurrected": resurrected,
        "reconciled": outcomes,
        "matches_before_rotation": expected["count"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rc-recovery-") as folder:
        work = Path(folder)
        origin = Sandbox(work / "source", creating=True)
        other = Sandbox(work / "recovered", creating=True)
        try:
            result = rehearse(
                origin, other, work, args.product.resolve() / "backend/db_v2/tests"
            )
        finally:
            other.stop()
            origin.stop()
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
