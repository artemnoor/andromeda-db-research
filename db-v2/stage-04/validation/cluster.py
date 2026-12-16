"""Own a disposable PG 16.12 cluster; no connection string inputs are accepted."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile

import psycopg


class Cluster:
    def __init__(self, base: Path, port: int, password: str):
        self.base = base
        self.data = base / "data"
        self.port = port
        self.password = password

    def command(self, name, *args, **kwargs):
        bin_dir = Path(os.environ["PG_BIN"])
        binary = bin_dir / (name + (".exe" if os.name == "nt" else ""))
        command = [str(binary), *map(str, args)]
        if name == "pg_ctl" and "start" in args:
            with (self.base / "start.log").open("w", encoding="utf-8") as log:
                return subprocess.run(command, check=True, timeout=120, stdout=log,
                                      stderr=subprocess.STDOUT, **kwargs)
        return subprocess.run(command, check=True, timeout=120, capture_output=True,
                              encoding="utf-8", errors="replace", **kwargs)

    def connect(self, *, db="postgres", autocommit=False):
        return psycopg.connect(host="127.0.0.1", port=self.port, user="postgres",
                               password=self.password, dbname=db, connect_timeout=5,
                               options="-c statement_timeout=15000 -c lock_timeout=8000",
                               autocommit=autocommit)

    def start(self):
        self.command("pg_ctl", "-D", self.data, "-l", self.base / "postgres.log", "-w", "start")

    def stop(self):
        self.command("pg_ctl", "-D", self.data, "-m", "fast", "-w", "stop")


@contextmanager
def isolated():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="stage04-", dir=os.environ.get("ANDROMEDA_STAGE04_TMP")) as tmp:
        cluster = Cluster(Path(tmp), port, secrets.token_urlsafe(24))
        file = cluster.base / "pw"
        file.write_text(cluster.password + "\n", encoding="ascii")
        try:
            cluster.command("initdb", "-D", cluster.data, "-U", "postgres", "--no-locale", "-E", "UTF8",
                            "--auth=scram-sha-256", f"--pwfile={file}")
        finally:
            file.unlink()
        with (cluster.data / "postgresql.conf").open("a", encoding="ascii") as conf:
            conf.write(f"\nlisten_addresses = '127.0.0.1'\nport = {port}\n"
                       "shared_buffers = '32MB'\nmax_connections = 48\n")
        cluster.start()
        try:
            with cluster.connect() as conn:
                version = conn.execute("SHOW server_version_num").fetchone()[0]
                if version != "160012":
                    raise RuntimeError(f"Expected PostgreSQL 16.12, got {version}")
            yield cluster
        finally:
            cluster.stop()
