"""S17 isolated micro-batches, one synthetic plan and admission card per owner."""

import hashlib
import json
import sys
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, process_time
from uuid import NAMESPACE_DNS, UUID, uuid5

import andromeda_db2
import psutil
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scale"))
import bench
import seed
from seed import AcademicBinder, Adapter, BinarySource, CurriculumClient, Portal, need


def storage(box):
    with box.connect() as control:
        records = {}
        rows = control.execute("""
        SELECT n.nspname, c.relname, pg_total_relation_size(c.oid), pg_indexes_size(c.oid)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE c.relkind='r' AND n.nspname NOT LIKE 'pg_%' AND n.nspname!='information_schema'
        ORDER BY 1,2""").fetchall()
        for namespace, name, total, index in rows:
            if namespace in ("portal", "cur") and total:
                count = control.execute(
                    sql.SQL("SELECT count(*) FROM {}").format(
                        sql.Identifier(namespace, name)
                    )
                ).fetchone()[0]
                if count:
                    records[namespace + "." + name] = {
                        "rows": count,
                        "total": total,
                        "index": index,
                        "bytes_per_row": round(total / count, 2),
                    }
    return {
        "database": seed.size(box),
        "indexes": sum(r[3] for r in rows),
        "tables": records,
    }


def run(n):
    events = []
    process = psutil.Process()

    @contextmanager
    def measure(action):
        start_wal = bench.wal(box)
        start = perf_counter()
        cpu = process_time()
        yield
        events.append(
            {
                "action": action,
                "ms": round(1000 * (perf_counter() - start), 4),
                "client_cpu_ms": round(1000 * (process_time() - cpu), 4),
                "client_rss": process.memory_info().rss,
                "wal": bench.wal(box) - start_wal,
            }
        )

    with bench.laboratory() as box:
        box.verify()
        before = storage(box)
        owners = [
            str(uuid5(NAMESPACE_DNS, f"u{i:03}.example.test")) for i in range(1, n + 1)
        ]
        with measure("provision"):
            box.provision(owners)
        tokens = box.local["tokens"]
        head = None
        documents = 0
        meta_for = {}
        cards = 0
        response = 0
        with ExitStack() as stack:
            conns = {
                r: stack.enter_context(box.connect(r, autocommit=True))
                for r in ("importer", "reviewer", "editor")
            }
            cli = {r: Portal(c, tokens[r]) for r, c in conns.items()}
            curator = Portal(conns["editor"], tokens["curator"])
            for i, owner in enumerate(owners, 1):
                with measure("prepare"):
                    card = seed.make_card(f"u{i:03}", 1)
                    payload = seed.plan_bytes(card, 0)
                    meta = card["source"]
                    meta["sha256"] = hashlib.sha256(payload).hexdigest()
                    meta_for[card["id"]] = meta["sha256"]
                    card["coverage"] = "parsed"
                    documents += len(payload)
                    cards += len(seed.canonical(card).encode())
                with measure("bind"):
                    bound = AcademicBinder(owner, *conns.values(), tokens).bind([card])
                with measure("plan"):
                    source = BinarySource(
                        source_key=card["id"],
                        edition="1",
                        publisher=card["university"],
                        origin=meta["url"],
                        observed_at=datetime.fromisoformat(meta["observed_at"]),
                        media_type="application/json",
                        expected_sha256=meta["sha256"],
                        payload=payload,
                        scope_plan=None,
                        scope_cohort=None,
                    )
                    importer = CurriculumClient(
                        conns["importer"], tokens["importer"], owner
                    )
                    receipt = importer.deliver(card["id"], source, Adapter(bound[0]))
                    need(receipt["status"] == "accepted", "plan")
                    bound[0]["edition_id"] = receipt["editions"][0]["id"]
                    editor = CurriculumClient(conns["editor"], tokens["editor"], owner)
                    release = editor.publish(1)
                    need(release["status"] == "published", "publish plan")
                    bound[0]["curriculum_release"] = release["release"]
                batch = str(uuid5(UUID(owner), "initial"))
                with measure("stage"):
                    staged = cli["importer"].stage(owner, batch, bound)
                    need(staged["issue"] is None, "stage")
                with measure("review"):
                    cli["reviewer"].review(
                        owner,
                        batch,
                        staged["sha256"],
                        "Synthetic source and cohort reconciliation",
                    )
                args = (owner, batch, head, str(uuid5(UUID(owner), "installation")))
                with measure("install"):
                    installed = cli["editor"].install(*args)
                    need(not installed["replayed"], "first install")
                    head = installed["release_id"]
                with measure("repeat"):
                    replay = cli["editor"].install(*args)
                    need(replay["replayed"] and replay["release_id"] == head, "replay")
                with measure("read"):
                    read = box.portal().program(card["id"])
                    need(len(read["plan"]["elements"]) == 94, "plan data")
                    response += len(seed.canonical(read).encode())
            loaded = storage(box)
            for i, owner in enumerate(owners, 1):
                key = f"u{i:03}-p001"
                with measure("edit"):
                    change = curator.publish(
                        key,
                        head,
                        str(uuid5(UUID(owner), "edit")),
                        {
                            "locator": "Sheet 1",
                            "note": "Synthetic locator update",
                            "source_sha256": meta_for[key],
                        },
                    )
                    need(not change["replayed"], "edit")
                    head = change["release_id"]
                need(
                    box.portal().program(key)["source"]["locator"] == "Sheet 1", "stale"
                )
        final = storage(box)
        need(final["tables"]["portal.release"]["rows"] == 2 * n, "release count")
        with measure("backup"):
            archive = box.backup(box.home.parent / "dump")
        return {
            "n": n,
            "events": events,
            "plan_bytes": documents,
            "card_bytes": cards,
            "reply_bytes": response,
            "before": before,
            "loaded": loaded,
            "final": final,
            "archive_bytes": archive["bytes"],
            "migration": box.schema(),
            "sdk": bench.__version__,
        }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "sdk_tree": hashlib.sha256(
                    b"".join(
                        p.relative_to(root).as_posix().encode()
                        + hashlib.sha256(p.read_bytes()).digest()
                        for root in [Path(andromeda_db2.__file__).parent]
                        for p in sorted(root.rglob("*"), key=lambda x: x.as_posix())
                        if p.is_file() and p.suffix != ".pyc"
                    )
                ).hexdigest(),
                "date": datetime.now(timezone.utc).isoformat(),
                "inputs": {
                    Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
                    for f in (__file__, seed.__file__, bench.__file__)
                },
                "runs": [run(n) for _ in range(3) for n in (1, 10)],
            },
            indent=2,
        )
    )
