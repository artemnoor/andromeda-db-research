"""In-process HTTP checks for the site's independent text editor in DB 2.0 mode."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--backend", type=Path, required=True)
args = parser.parse_args()
backend = args.backend.resolve()
sys.path[:0] = [str(backend / folder) for folder in
                ("services/site-editor", "services/sqladmin", "platform/directus/metadata")]
os.environ["ANDROMEDA_DATA_MODE"] = "db2"
for key in list(os.environ):
    if key.startswith(("DIRECTUS_", "ACADEMIC_DATA_", "ANDROMEDA_DB2_", "PG")) or key == "DATABASE_URL":
        del os.environ[key]


def run(root):
    os.environ.update(STATE_DIRECTORY=str(root), CREDENTIALS_DIRECTORY=str(root))
    import app as sqladmin
    import apply_metadata
    import editor

    try:
        sqladmin.create_app()
    except RuntimeError as error:
        assert "academic_read" in str(error)
    else:
        raise AssertionError("legacy console opened")
    assert apply_metadata.main() == 2

    password = secrets.token_urlsafe(24)
    salt = secrets.token_bytes(16)
    (root / "verifier").write_text(salt.hex() + ":" + editor.password_hash(password, salt).hex())
    (root / "session").write_text(secrets.token_urlsafe(48))
    application = editor.create_app()
    host = "https://studio.localhost:9443"
    with TestClient(application, base_url=host, follow_redirects=False) as client:
        def read():
            response = client.get("https://localhost/data/site-content.json")
            assert response.status_code == 200
            return response.json()

        before = read()
        denied = client.get("/content")
        assert denied.status_code in {302, 303, 307}
        client.headers.update({"origin": host})
        login = client.post("/login", data={"username": editor.ADMIN_USERNAME, "password": password})
        assert login.status_code in {302, 303, 307}
        form = client.get("/content")
        assert form.status_code == 200
        assert 'href="https://localhost/"' in form.text
        assert "andromedabmstu.ru" not in form.text
        assert client.get("/editor.js").status_code == 200
        fields = {f"{group}.{key}": before[group][key]
                  for group in editor.FIELDS for key in editor.FIELDS[group]}
        fields["home.prefix"] = "Пробная правка заголовка"
        fields["section"] = before["sections"]
        fields.update({f"section-on.{section}": "1" for section in before["sections"]})
        for group in ("menu", "footerLinks"):
            fields[f"{group}.path"] = list(editor.ROUTES)
            for link in before[group]:
                fields[f"{group}.enabled.{link['to']}"] = "1"
                fields[f"{group}.label.{link['to']}"] = link["label"]
        assert client.post("/content", data=dict(fields, revision=0, action="draft")).status_code == 303
        assert read() == before
        assert client.post("/content", data=dict(fields, revision=0, action="publish")).status_code == 409
        assert client.post("/content", data=dict(fields, revision=1, action="publish")).status_code == 303
        assert read()["home"]["prefix"] == fields["home.prefix"]
        assert client.post("/content", data={"revision": 2, "action": "undo"}).status_code == 303
        assert read() == before
    assert not (root / "academic-password").exists()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    connect = socket.socket.connect

    def local_only(sock, target):
        # Windows asyncio creates a socketpair on loopback for its wakeup pipe.
        if target[0] not in ("127.0.0.1", "::1"):
            raise AssertionError("external network disabled")
        return connect(sock, target)

    with tempfile.TemporaryDirectory() as work, patch("socket.socket.connect", local_only):
        run(Path(work))
    print(json.dumps({"draft": True, "conflict": 409, "published": True, "undo": True,
                      "legacy_admin": "disabled", "directus_apply": "disabled", "outbound": 0}))
