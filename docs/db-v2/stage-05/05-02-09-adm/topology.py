"""Disposable PostgreSQL, pgBackRest and network fixtures for Stage 05.2.9."""

import json
import re
import secrets
import subprocess
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network
from pathlib import Path
from time import monotonic, sleep

import psycopg
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from psycopg.conninfo import make_conninfo

STANZA = "adm"
PGDATA = "/pgdata"
REPO = "/repo"
WORK = "/work"
CFG = f"{WORK}/pgbackrest.conf"
PGPORT = 5432
BACKREST_COMMON = (
    "log-level-console=warn\nlog-level-file=off\n"
    "lock-path=/work/lock\nrepo1-path=/repo\ncompress-type=gz\n"
)


def wait_for(predicate, seconds=45):
    deadline = monotonic() + seconds
    while True:
        value = predicate()
        if value:
            return value
        if monotonic() >= deadline:
            raise TimeoutError("Expected lab state was not reached")
        sleep(0.25)


class PKI:
    def __init__(self, base: Path):
        self.base = base
        self.now = datetime.now(UTC)
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ADM 0529 disposable CA")])
        ca = (self.certificate(self.name, self.key.public_key())
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .sign(self.key, hashes.SHA256()))
        self.ca = base / "ca.crt"
        self.ca.write_bytes(ca.public_bytes(serialization.Encoding.PEM))

    def certificate(self, subject, public_key):
        return (x509.CertificateBuilder().subject_name(subject).issuer_name(self.name).public_key(public_key)
                .serial_number(x509.random_serial_number()).not_valid_before(self.now - timedelta(days=1))
                .not_valid_after(self.now + timedelta(days=2)))

    def issue(self, name):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        cert = (self.certificate(subject, key.public_key())
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.SubjectAlternativeName([
                    x509.DNSName(name), x509.IPAddress(ip_address("127.0.0.1")),
                ]), critical=False)
                .add_extension(x509.ExtendedKeyUsage([
                    ExtendedKeyUsageOID.SERVER_AUTH, ExtendedKeyUsageOID.CLIENT_AUTH,
                ]), critical=False)
                .sign(self.key, hashes.SHA256()))
        pub, private = self.base / f"{name}.crt", self.base / f"{name}.key"
        pub.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                             serialization.NoEncryption()))
        return pub, private


class Lab:
    def __init__(self, directory, image, cleanup: ExitStack):
        self.directory = Path(directory)
        self.image = image
        self.cleanup = cleanup
        self.prefix = "adm529-" + secrets.token_hex(4)
        self.pki = PKI(self.directory)
        self.password = secrets.token_urlsafe(27)
        self.replication_password = secrets.token_urlsafe(27)
        self.repo_password = secrets.token_urlsafe(40)
        self.secret_values = [self.password, self.replication_password, self.repo_password]

    def docker(self, *args, check=True, data=None, timeout=90):
        command = ["docker", *map(str, args)]
        result = subprocess.run(command, input=data, encoding="utf-8", errors="replace",
                                capture_output=True, timeout=timeout)
        if check and result.returncode:
            output = result.stderr + result.stdout
            for value in self.secret_values:
                output = output.replace(value, "<redacted>")
            raise RuntimeError(f"Docker {args[0]} exited {result.returncode}: {output[-1800:]}")
        return result

    def network(self, kind, *, internal=False):
        name = f"{self.prefix}-{kind}"
        networks = self.docker("network", "ls", "--quiet").stdout.split()
        ranges = self.docker("network", "inspect", "--format", "{{range .IPAM.Config}}{{println .Subnet}}{{end}}",
                             *networks).stdout.split()
        allocated = [ip_network(block) for block in ranges if ":" not in block]
        subnet = next((block for block in ip_network("10.253.0.0/16").subnets(new_prefix=28)
                       if not any(block.overlaps(other) for other in allocated)), None)
        if subnet is None:
            raise RuntimeError("No unused Docker lab subnet is available")
        self.docker("network", "create", "--subnet", subnet, "--label", f"adm529={self.prefix}",
                    *(["--internal"] if internal else []), name)
        self.cleanup.callback(self.docker, "network", "rm", name)
        return name

    def volume(self, name):
        volume = f"{self.prefix}-{name}"
        self.docker("volume", "create", "--label", f"adm529={self.prefix}", volume)
        self.cleanup.callback(self.docker, "volume", "rm", volume)
        return volume

    def node(self, alias, network, *, pg=False, mounts=()):
        container = f"{self.prefix}-{alias}"
        args = ["run", "-d", "--name", container, "--label", f"adm529={self.prefix}",
                "--network", network, "--network-alias", alias, "--restart", "no"]
        if pg:
            args += ["-p", "127.0.0.1::5432"]
        for source, target, read_only in mounts:
            args += ["--mount", f"type=volume,source={source},target={target}"
                     + (",readonly" if read_only else "")]
        self.docker(*args, "--entrypoint", "sleep", self.image, "infinity")
        self.cleanup.callback(self.docker, "rm", "-f", "-v", container)
        node = Node(self, alias, container, pg)
        node.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", WORK)
        node.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", f"{WORK}/lock")
        return node

    def route(self, primary, standby, connection):
        return make_conninfo(connection, host="127.0.0.1,127.0.0.1",
                             port=f"{primary.port},{standby.port}", target_session_attrs="read-write")

    def copy_offline_repository(self, source, copy_name):
        destination = self.volume(copy_name)
        self.docker(
            "run", "--rm", "--network", "none", "--label", f"adm529={self.prefix}",
            "--mount", f"type=volume,source={source},target=/source,readonly",
            "--mount", f"type=volume,source={destination},target=/destination",
            "--entrypoint", "cp", self.image, "-a", "/source/.", "/destination/",
        )
        return destination

    def versions(self):
        inspect = json.loads(self.docker("image", "inspect", self.image).stdout)[0]
        return {"image_id": inspect["Id"], "engine": self.docker("version", "--format", "{{.Server.Version}}").stdout.strip()}


class Node:
    def __init__(self, lab, alias, container, pg):
        self.lab, self.alias, self.container = lab, alias, container
        if pg:
            bound = self.lab.docker("port", container, f"{PGPORT}/tcp").stdout.strip()
            match = re.fullmatch(r"127\.0\.0\.1:(\d+)", bound)
            if not match:
                raise RuntimeError("The lab database must use an ephemeral loopback port")
            self.port = int(match.group(1))

    def run(self, *args, user="root", **kwargs):
        return self.lab.docker("exec", "--user", user, self.container, *args, **kwargs)

    def file(self, source, name, mode="600"):
        dest = f"{WORK}/{name}"
        self.lab.docker("cp", source, f"{self.container}:{dest}")
        self.run("chown", "postgres:postgres", dest)
        self.run("chmod", mode, dest)

    def text(self, name, content, mode="600"):
        path = self.lab.directory / f"{self.alias}-{name}"
        path.write_text(content, encoding="ascii", newline="\n")
        try:
            self.file(path, name, mode)
        finally:
            path.unlink()

    def pg(self, *args, **kwargs):
        return self.run(*args, user="postgres", **kwargs)

    def pki(self):
        pub, key = self.lab.pki.issue(self.alias)
        try:
            self.file(pub, "node.crt")
            self.file(key, "node.key")
            self.file(self.lab.pki.ca, "ca.crt")
        finally:
            pub.unlink()
            key.unlink()

    def admin_dsn(self, name="postgres"):
        return make_conninfo(host="127.0.0.1", port=self.port, user="postgres", dbname=name,
                             password=self.lab.password, sslmode="verify-full",
                             sslrootcert=str(self.lab.pki.ca), channel_binding="require",
                             gssencmode="disable", connect_timeout=3)

    def pgconf(self, *, archive=False):
        rows = [
            "listen_addresses='*'", "port=5432", "unix_socket_directories='/var/run/postgresql'",
            "ssl=on", "ssl_cert_file='/work/node.crt'", "ssl_key_file='/work/node.key'",
            "ssl_min_protocol_version='TLSv1.2'", "password_encryption='scram-sha-256'",
            "wal_level=replica", "wal_keep_size='64MB'", "fsync=on", "full_page_writes=on",
            "synchronous_commit=on", "hot_standby=on", "max_connections=60", "shared_buffers='32MB'",
            f"hba_file='{WORK}/pg_hba.conf'",
        ]
        if archive:
            rows.extend(("archive_mode=on", "archive_timeout=10s",
                         "archive_command='pgbackrest --config=/work/pgbackrest.conf --stanza=adm archive-push %p'"))
        else:
            rows.append("archive_mode=off")
        self.text("postgresql.conf", "\n".join(rows) + "\n")
        self.text("pg_hba.conf", "local all all peer\n"
                  "hostnossl all all all reject\nhostnossl replication all all reject\n"
                  "hostssl all all all scram-sha-256\n"
                  "hostssl replication adm529_replication all scram-sha-256\n")

    def start_db(self):
        self.pg("pg_ctl", "-D", PGDATA, "-l", f"{WORK}/postgres.log", "-w", "-t", "45",
                "-o", f"-c config_file={WORK}/postgresql.conf", "start", timeout=55)

    def init(self):
        self.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", PGDATA)
        self.text("init-pass", self.lab.password + "\n")
        try:
            self.pg("initdb", "-D", PGDATA, "-U", "postgres", "--no-locale", "-E", "UTF8",
                    "--data-checksums", "--auth-local=peer", "--auth-host=scram-sha-256",
                    f"--pwfile={WORK}/init-pass")
        finally:
            self.pg("rm", "-f", f"{WORK}/init-pass")
        self.start_db()

    def replica_from(self, source):
        self.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", PGDATA)
        self.text("repl.pass", f"{source.alias}:5432:*:adm529_replication:{self.lab.replication_password}\n")
        info = make_conninfo(host=source.alias, user="adm529_replication", port=PGPORT,
                             application_name="adm_standby", passfile=f"{WORK}/repl.pass",
                             sslmode="verify-full", sslrootcert=f"{WORK}/ca.crt",
                             channel_binding="require", gssencmode="disable")
        self.pg("pg_basebackup", "-D", PGDATA, "-d", info, "-R", "-X", "stream", "-c", "fast", "-w")
        self.pg("pg_verifybackup", PGDATA)
        self.start_db()

    def repo_server(self):
        self.run("install", "-d", "-o", "postgres", "-g", "postgres", "-m", "700", REPO)
        self.text("pgbackrest.conf", "[global]\n" + BACKREST_COMMON +
                  "repo1-retention-full=2\n"
                  "tls-server-address=0.0.0.0\n"
                  "tls-server-ca-file=/work/ca.crt\n"
                  "tls-server-cert-file=/work/node.crt\n"
                  "tls-server-key-file=/work/node.key\n"
                  "tls-server-auth=primary=adm\ntls-server-auth=standby=adm\n")
        self.lab.docker("exec", "-d", "--user", "postgres", self.container, "pgbackrest", f"--config={CFG}", "server")

    def repo_config(self, remote=None, *, password=None):
        cipher = self.lab.repo_password if password is None else password
        if password is not None:
            self.lab.secret_values.append(password)
        config = ("[global]\n" + BACKREST_COMMON +
                  f"repo1-cipher-type=aes-256-cbc\nrepo1-cipher-pass={cipher}\nrepo1-retention-full=2\n")
        if remote:
            config += (f"repo1-host={remote}\nrepo1-host-type=tls\n"
                       "repo1-host-ca-file=/work/ca.crt\nrepo1-host-cert-file=/work/node.crt\n"
                       "repo1-host-key-file=/work/node.key\n")
        config += f"\n[{STANZA}]\npg1-path={PGDATA}\npg1-port={PGPORT}\n"
        self.text("pgbackrest.conf", config)

    def backup(self, *args, check=True, timeout=120):
        return self.pg("pgbackrest", f"--config={CFG}", f"--stanza={STANZA}", *args,
                       check=check, timeout=timeout)

    def restore(self, *args, start=True):
        self.run("install", "-d", "-m", "700", "-o", "postgres", "-g", "postgres", PGDATA)
        self.backup("restore", *args)
        if start:
            self.start_db()

    def admin(self, database="postgres"):
        return psycopg.connect(self.admin_dsn(database), autocommit=True)
