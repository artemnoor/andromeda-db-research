"""Run the three prototypes in an isolated PostgreSQL cluster."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time

import psycopg

from ingest import SemanticSearch
from prototype import Prototype, TOTAL_DATE
from scenarios import NEXT, command, common, entry, incremental, intake


class Cluster:
    def __init__(self, path):
        self.home = path.resolve()
        self.password = secrets.token_hex(24)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.env = dict(os.environ, PGHOST="127.0.0.1", PGPORT=str(self.port),
                        PGUSER="stage9", PGPASSWORD=self.password, PGDATABASE="postgres")
        self.log = path / "postgres.log"

    def run(self, *args):
        # A Windows service child may keep an inherited pipe open after pg_ctl exits.
        output = self.home / "commands.log"
        with output.open("ab") as stream:
            process = subprocess.run([str(x) for x in args], env=self.env, stdout=stream,
                                     stderr=subprocess.STDOUT, timeout=90)
        if process.returncode:
            raise RuntimeError(f"{args[0]} returned {process.returncode}"+chr(10)
                               + output.read_text(errors="replace")[-3000:])

    def init(self, data):
        password_file = self.home / "pw"
        password_file.write_text(self.password, encoding="ascii")
        try:
            self.run("initdb", "-D", data, "-U", "stage9", "-A", "scram-sha-256",
                     "-E", "UTF8", "--locale=C", "--data-checksums", f"--pwfile={password_file}")
        finally:
            password_file.unlink()
        with (data / "postgresql.conf").open("a", encoding="ascii") as configuration:
            configuration.write(f"\nport={self.port}\nlisten_addresses='127.0.0.1'\n"
                                "cluster_name='andromeda_stage9'\nwal_keep_size='128MB'\n"
                                "shared_buffers='32MB'\n")

    def start(self, data):
        try:
            self.run("pg_ctl", "-D", data, "-l", self.log, "-w", "start")
        except RuntimeError as error:
            if self.log.exists():
                raise RuntimeError(self.log.read_text(errors="replace")[-2000:]) from error
            raise

    def stop(self, data):
        self.run("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")

    def connect(self):
        connection = psycopg.connect(host="127.0.0.1", port=self.port, user="stage9", dbname="postgres",
                                     password=self.password, autocommit=True)
        if connection.execute("SHOW cluster_name").fetchone()[0] != "andromeda_stage9":
            connection.close()
            raise RuntimeError("unexpected PostgreSQL instance")
        return connection


def snapshot(app):
    view = app.facts("editor", TOTAL_DATE)
    return dict(manifest=app.verify_current(), edition=view["edition"], epoch=view["epoch"],
                facts=view["facts"], total=app.total("editor"), paths=app.paths("editor", "E"))


def exercise(cluster, model, size, recover=True):
    primary = cluster.home / "primary"
    backup = cluster.home / "base"
    result = {}
    configs = [("control", False), ("incremental", True), ("intake", False)]
    cluster.init(primary)
    cluster.start(primary)
    try:
        with cluster.connect() as connection:
            connection.execute("CREATE ROLE stage9_reader NOLOGIN")
            result["postgres"] = connection.execute("SHOW server_version").fetchone()[0]
            adapters = {}
            heads = {}
            for name, fast in configs:
                print("Running", name, flush=True)
                app = Prototype(connection, name, incremental=fast, initialize=True)
                adapters[name] = app
                heads[name], shared = common(app, size)
                result[name] = dict(common=shared)
                if name == "incremental":
                    result[name]["additional"] = incremental(app, cluster.connect, heads[name])
                if name == "intake":
                    result[name]["additional"] = intake(app, heads[name], model)

            assert len({result[name]["common"]["manifest"] for name, _ in configs}) == 1
            if not recover:
                return result
            print("Taking and verifying the base backup", flush=True)
            cluster.run("pg_basebackup", "-D", backup, "-X", "stream", "--checkpoint=fast")
            cluster.run("pg_verifybackup", backup)
            gold = {}
            for name, app in adapters.items():
                with app.transaction():
                    head = app._pointer()[0]
                next_edition = command(app, head, "after-backup", {"Вуз 003": [entry("seats", 301)]},
                                       NEXT, NEXT)
                app.apply(next_edition, NEXT)
                app.allow("editor", "restricted", True)
                gold[name] = snapshot(app)
            connection.execute("SELECT pg_switch_wal()")
            connection.execute("CHECKPOINT")
    finally:
        cluster.stop(primary)

    for wal in (primary / "pg_wal").iterdir():
        if re.fullmatch(r"[A-F0-9]{24}", wal.name):
            shutil.copyfile(wal, backup / "pg_wal" / wal.name)
    # PostgreSQL replays the staged pg_wal segments from the base backup's backup_label.
    start = time.perf_counter()
    print("Recovering from retained WAL", flush=True)
    cluster.start(backup)
    try:
        with cluster.connect() as connection:
            for name, fast in configs:
                restored = snapshot(Prototype(connection, name, incremental=fast))
                assert restored == gold[name], name
                result[name]["restore"] = dict(edition=restored["edition"], manifest=restored["manifest"],
                                               replayed_after_backup=True, documents_verified=True)
    finally:
        cluster.stop(backup)
    result["physical_recovery_ms"] = round((time.perf_counter() - start) * 1000, 3)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path, help="Local multilingual-e5-small model directory")
    parser.add_argument("--universities", type=int, default=100)
    parser.add_argument("--output", type=Path, default=Path("stage-09/results.json"))
    parser.add_argument("--scratch", type=Path, help="Existing directory for the temporary cluster")
    parser.add_argument("--no-recovery", action="store_true", help="Run the acceptance checks without physical recovery")
    args = parser.parse_args()
    if args.universities < 4:
        parser.error("--universities must be at least 4")
    if not __debug__:
        parser.error("run without Python optimization to enable assertions")
    for tool in ("initdb", "pg_ctl", "pg_basebackup", "pg_verifybackup"):
        if shutil.which(tool) is None:
            parser.error(f"{tool} missing from PATH")
    model = SemanticSearch(args.model)
    with tempfile.TemporaryDirectory(prefix="andromeda-stage9-", dir=args.scratch) as root:
        result = exercise(Cluster(Path(root)), model, args.universities, recover=not args.no_recovery)
    result["universities"] = args.universities
    result["measured_at"] = datetime.now().astimezone().isoformat()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"PASS: three prototypes, {args.universities} universities, output {args.output.name}")


if __name__ == "__main__":
    main()
