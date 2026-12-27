"""Run the preserved profile probe with an audited RC13 withdrawal."""

import hashlib
import sys
from pathlib import Path


def checked_withdraw(withdraw, box, release):
    from andromeda_db2.compat import publication_history

    reason = "Verify withdrawn profile results cannot be retrieved by the browser"
    receipt = withdraw(box.dsn("editor"), release, reason)
    published, event = publication_history(box.dsn("reviewer"), release)
    assert published["action"] == "publish"
    assert event["action"] == "withdraw" and event["status"] == "recorded"
    assert event["actor"] and event["reason"] == reason
    assert event["release_key"] == receipt["release_key"] == release
    assert event["source_bundle_sha256"] == published["source_bundle_sha256"]
    assert event["decision_id"] == receipt["decision_id"]
    assert event["occurred_at"] == receipt["withdrawn_at"]
    assert receipt["replayed"] is False


def main():
    path = Path(__file__).resolve().parents[1] / "independent/profile5/check.py"
    source = path.read_text(encoding="utf-8")
    expected = "5a3d7ad47c824c0c6b6c4a354b38ad4401ac5fbd010285fe8a977d8bf7c8e04d"
    if hashlib.sha256(source.encode()).hexdigest() != expected:
        raise RuntimeError("Archived profile probe changed")
    call = '            withdraw(box.dsn("editor"), prior["releaseKey"])\n'
    if not __debug__ or source.count(call) != 1:
        raise RuntimeError("Expected unoptimized original profile probe")
    adapted = source.replace(
        call, '            checked_withdraw(withdraw, box, prior["releaseKey"])\n'
    )
    namespace = {
        "__name__": "__main__",
        "__file__": str(path),
        "checked_withdraw": checked_withdraw,
    }
    sys.argv[0] = str(path)
    # Only the pinned probe and the fixed replacement above are executed.
    exec(compile(adapted, str(path), "exec"), namespace)  # noqa: S102


if __name__ == "__main__":
    main()
