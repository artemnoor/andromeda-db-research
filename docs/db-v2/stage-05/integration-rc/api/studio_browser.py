"""Exercise the actual Studio forms and the DB2 homepage with isolated local services."""

import argparse
import base64
import datetime as dt
import getpass
import hashlib
import http.client
import json
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from andromeda_db2.sandbox import Sandbox, need, write_private
from andromeda_db2.sandbox.runtime import (
    application,
    check_port,
    child,
    local_env,
    node,
)
from cryptography import x509
from cryptography.hazmat.primitives import serialization as serial
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256


def certificate(directory):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "studio.localhost")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .issuer_name(name)
        .subject_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=1))
        .not_valid_after(now + dt.timedelta(hours=8))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("studio.localhost")]), False
        )
        .sign(key, SHA256())
    )
    write_private(
        directory / "cert.pem", cert.public_bytes(serial.Encoding.PEM).decode()
    )
    write_private(
        directory / "key.pem",
        key.private_bytes(
            serial.Encoding.PEM, serial.PrivateFormat.PKCS8, serial.NoEncryption()
        ).decode(),
    )
    public = key.public_key().public_bytes(
        serial.Encoding.DER, serial.PublicFormat.SubjectPublicKeyInfo
    )
    return base64.b64encode(hashlib.sha256(public).digest()).decode()


def ready(process, port):
    for _ in range(150):
        need(
            process.poll() is None,
            "Studio startup failed. Check the Studio environment.",
        )
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Studio startup timed out")


def launch(stack, args, folder, password):
    source = args.product / "backend/services/site-editor"
    env = dict(
        local_env(),
        ANDROMEDA_DATA_MODE="db2",
        STATE_DIRECTORY=str(folder),
        CREDENTIALS_DIRECTORY=str(folder),
        ANDROMEDA_DB2_WEB_PORT=str(args.web_port),
    )
    write_private(folder / "session", secrets.token_urlsafe(48))
    # Reuse Studio's verifier implementation in its own pinned Python environment.
    subprocess.run(
        [
            args.studio_python,
            "-c",
            (
                "import sys,secrets,editor; salt=secrets.token_bytes(16); "
                "open(sys.argv[1],'x').write(salt.hex()+':'+editor.password_hash(sys.stdin.read(),salt).hex())"
            ),
            folder / "verifier",
        ],
        cwd=source,
        input=password.encode(),
        check=True,
        env=env,
        timeout=30,
    )
    pin = certificate(folder)
    for port in (args.studio_port, args.admin_port):
        cmd = [
            args.studio_python,
            "-m",
            "uvicorn",
            "editor:create_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-proxy-headers",
            "--no-access-log",
        ]
        if port == args.admin_port:
            cmd.extend(
                [
                    "--ssl-keyfile",
                    folder / "key.pem",
                    "--ssl-certfile",
                    folder / "cert.pem",
                ]
            )
        proc = stack.enter_context(
            child(cmd, source, env, folder / "studio.log", listener=port)
        )
        ready(proc, port)
    with socket.create_connection(("127.0.0.1", args.admin_port), timeout=3) as sock:
        ctx = ssl.create_default_context(cafile=str(folder / "cert.pem"))
        with ctx.wrap_socket(sock, server_hostname="studio.localhost"):
            pass
    conn = http.client.HTTPConnection("127.0.0.1", args.studio_port, timeout=3)
    try:
        conn.request("GET", "/data/site-content.json", headers={"Host": "localhost"})
        reply = conn.getresponse()
        need(
            reply.status == 200 and reply.getheader("X-Site-Content") == "studio-db2",
            "Not the public Studio DB2 route",
        )
        defaults = args.product / "frontend/src/shared/site-content/defaults.json"
        initial = json.loads(defaults.read_bytes())
        initial["footer"].update(
            json.loads(defaults.with_name("db2.json").read_bytes())["footer"]
        )
        need(json.load(reply) == initial, "Unexpected initial document")
    finally:
        conn.close()
    return pin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--studio-python", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--home", type=Path, help="Populated private SDK sandbox")
    mode.add_argument(
        "--manual", action="store_true", help="Only run a disposable Studio"
    )
    parser.add_argument("--web-port", type=int, default=4287)
    parser.add_argument("--api-port", type=int, default=8287)
    parser.add_argument("--studio-port", type=int, default=9287)
    parser.add_argument("--admin-port", type=int, default=9487)
    args = parser.parse_args()
    args.product = args.product.resolve(strict=True)
    args.studio_python = args.studio_python.absolute()
    ports = {args.studio_port, args.admin_port, args.api_port, args.web_port}
    need(len(ports) == 4, "Use distinct ports")
    for port in ports:
        check_port(port)
    admin = f"https://studio.localhost:{args.admin_port}"
    password = (
        getpass.getpass("Temporary Studio password: ")
        if args.manual
        else secrets.token_urlsafe(36)
    )
    need(
        12 <= len(password) <= 128 and password.isascii(),
        "Use 12 to 128 ASCII characters",
    )
    with (
        tempfile.TemporaryDirectory(prefix="db2-studio-") as work,
        ExitStack() as studio,
    ):
        folder = Path(work).resolve()
        need(
            not any((p / ".git").exists() for p in folder.parents),
            "Use private temp outside Git",
        )
        pin = launch(studio, args, folder, password)
        if args.manual:
            print(f"{admin}/content  Public port {args.studio_port}  SHA256 SPKI {pin}")
            input("Press Enter to stop Studio and discard its temporary state.")
            return
        sandbox = Sandbox(args.home)
        with application(
            sandbox,
            args.product,
            args.api_port,
            args.web_port,
            studio_port=args.studio_port,
        ) as (_, site, _):
            for phase in ("publish", "offline"):
                if phase == "offline":
                    studio.close()
                values = {
                    "site": site,
                    "admin": admin,
                    "pin": pin,
                    "phase": phase,
                    "password": password if phase == "publish" else "",
                    "release": sandbox.portal().catalog()["release_id"],
                }
                script = Path(__file__).with_name("studio_browser.mjs").resolve()
                subprocess.run(
                    [node(), script],
                    cwd=args.product / "frontend",
                    env=local_env(),
                    input=json.dumps(values, default=str).encode(),
                    check=True,
                    timeout=120,
                )


if __name__ == "__main__":
    main()
