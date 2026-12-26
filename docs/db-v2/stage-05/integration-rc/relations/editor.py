"""One disposable S19 session. Browser capabilities expire between stages."""

import argparse
import json
import os
import secrets
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs

from check import Ref, __version__, laboratory, need, paths, workspace

COUNCILS = {"north": "Совет Севера", "south": "Совет Юга"}
EVENTS = {"other": "День науки", "day": "Форум проектов"}
ACTIONS = {
    "create": "editor",
    "attach": "editor",
    "correct": "editor",
    "submit": "editor",
    "publish": "reviewer",
}


class Session:
    def __init__(self, lab):
        box, owners, _, e, i, r, self.reader = lab
        self.change, self.uid, self.publish, self.current, self.bindings = workspace(
            box, owners[0], False, e, i, r, self.reader
        )
        self.change(
            "catalogue",
            {
                "a": {"title": "Учебный вуз"},
                **{k: {"title": v} for k, v in EVENTS.items()},
            },
        )
        self.stage = "create"
        self.council = self.original = self.event = self.summary = ""
        self.denied = set()

    def apply(self, action, value):
        if action != self.stage:
            return False
        if action == "create":
            if value not in COUNCILS:
                return False
            self.council = COUNCILS[value]
            self.stage = "attach"
        elif action == "attach":
            if value not in EVENTS:
                return False
            self.original = self.event = value
            self.stage = "correct"
        elif action == "correct":
            if value not in EVENTS or value == self.original:
                return False
            self.event = value
            self.stage = "submit"
        elif action == "submit":
            self.stage = "publish"
        elif action == "publish":
            self.stage = "locked"
            self.change(
                "confirmed",
                {
                    "ca": {"title": self.council, "university": self.uid("a")},
                    "va": {"occasion": self.uid(self.event), "participant": Ref("ca")},
                    "root": {"visits": [Ref("va")]},
                },
            )
            release = self.publish("confirmed")
            observed, n = paths(self.reader, release)
            need(
                n == 1
                and observed == [[EVENTS[self.event], self.council, "Учебный вуз"]]
                and self.uid(self.original) not in json.dumps(release),
                "incorrect relation",
            )
            self.summary = " → ".join(observed[0])
            self.stage = "done"
        return True

    def render(self, role):
        out = """<!doctype html><html lang="ru"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Андромеда · Учебная редакция</title>
        <style>
        body{background:#f0f4f6;color:#122835;font:18px/1.5 system-ui;margin:0}
        main{max-width:620px;margin:6vh auto;padding:32px;background:white;border-radius:16px}
        small{font-weight:bold;color:#126054} h1{font-size:30px;line-height:1.2}
        button,select{display:block;font:inherit;padding:12px 16px;border-radius:8px;
        margin:12px 0 24px;border:1px solid #576d75;width:100%}
        button{border:0;cursor:pointer;background:#075f56;color:white;font-weight:600}
        :focus-visible{outline:3px solid #e27600;outline-offset:3px}
        aside{padding:16px;background:#edf6f5;border-left:4px solid #075f56}
        </style><main><small>АНДРОМЕДА / ИЗОЛИРОВАННЫЙ СТЕНД · S19</small>"""
        out += (
            "<h1>"
            + ("Редактор" if role == "editor" else "Проверяющий")
            + " · Учебный вуз</h1>"
        )
        if self.stage == "done":
            return (
                out
                + f"<h2>Опубликовано</h2><aside>{self.summary}</aside></main></html>"
            )
        out += "<p>Учебные данные. До подтверждения публикации нет.</p>"
        if self.council:
            out += f"<aside>{self.council}"
            if self.original != self.event:
                out += f"<br>Было в черновике — {EVENTS[self.original]}"
            if self.event:
                out += f"<br>Сейчас — {EVENTS[self.event]}"
            out += "</aside>"
        if role == "editor" and self.stage == "publish":
            return out + "<h2>На проверке</h2></main></html>"
        out += f'<form method="post" action="/{self.stage}">'
        if self.stage in ("create", "attach", "correct"):
            choices = COUNCILS if self.stage == "create" else EVENTS
            caption = {
                "create": "Название совета",
                "attach": "Событие",
                "correct": "Уточнённое событие",
            }[self.stage]
            out += f'<label>{caption}<select name="value" required><option value="">Выберите из списка</option>'
            for key, title in choices.items():
                if key != self.original:
                    out += f'<option value="{key}">{title}</option>'
            out += "</select></label>"
        label = {
            "create": "Создать совет",
            "attach": "Связать с событием",
            "correct": "Исправить связь",
            "submit": "Передать на проверку",
            "publish": "Подтвердить и опубликовать",
        }[self.stage]
        return out + f"<button>{label}</button></form></main></html>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, body=""):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
        )
        if status == 303:
            self.send_header("Location", "/")
        self.end_headers()
        self.wfile.write(body.encode())

    def request_page(self):
        srv = self.server
        session = srv.session
        if (
            self.headers.get("Host") != srv.address
            or not srv.key
            or not secrets.compare_digest(
                self.headers.get("X-Lab", "").encode(), srv.key.encode()
            )
        ):
            return self.reply(403)
        if self.command == "GET":
            if self.path != "/":
                return self.reply(404)
            return self.reply(200, session.render(srv.role))
        action = self.path.removeprefix("/")
        if self.headers.get("Origin") != "http://" + srv.address:
            return self.reply(403)
        if ACTIONS.get(action) != srv.role:
            session.denied.add((srv.role, action))
            return self.reply(403)
        length = self.headers.get("Content-Length", "0")
        if not length.isdecimal() or len(length) > 3 or int(length) > 100:
            return self.reply(400)
        form = parse_qs(self.rfile.read(int(length)).decode("ascii"))
        if not session.apply(action, form.get("value", [""])[0]):
            return self.reply(409)
        return self.reply(303)

    do_GET = do_POST = request_page


def browser(srv, args, role):
    srv.role, srv.key = role, secrets.token_urlsafe(32)
    try:
        process = subprocess.run(
            ["node", str(Path(__file__).with_name("browser.cjs"))],
            cwd=args.frontend,
            input=json.dumps(["http://" + srv.address, srv.key, role, args.manual]),
            env={
                name: val
                for name, val in os.environ.items()
                if name.upper()
                in {
                    "PATH",
                    "PATHEXT",
                    "SYSTEMROOT",
                    "WINDIR",
                    "SYSTEMDRIVE",
                    "COMSPEC",
                    "HOME",
                    "USERPROFILE",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "TMP",
                    "TEMP",
                    "TMPDIR",
                    "PLAYWRIGHT_BROWSERS_PATH",
                    "LD_LIBRARY_PATH",
                    "LANG",
                    "XDG_CACHE_HOME",
                    "DISPLAY",
                    "XAUTHORITY",
                    "XDG_RUNTIME_DIR",
                }
            },
            text=True,
            capture_output=True,
            check=False,
            timeout=600 if args.manual else 75,
        )
        need(process.returncode == 0, "Chromium flow failed: " + process.stderr[:250])
        return json.loads(process.stdout)
    finally:
        srv.key = ""


def releases(box):
    with box.connect() as control:
        return control.execute("SELECT count(*) FROM pub.release").fetchone()[0]


def run(args):
    with laboratory() as lab, HTTPServer(("127.0.0.1", 0), Handler) as srv:
        box, _, head, *_ = lab
        srv.address = "127.0.0.1:" + str(srv.server_port)
        srv.session = session = Session(lab)
        srv.key = ""
        worker = Thread(target=srv.serve_forever, daemon=True)
        worker.start()
        try:
            editor = browser(srv, args, "editor")
            need(
                session.stage == "publish" and releases(box) == 0,
                "unreviewed publication",
            )
            if args.manual:
                input(
                    "Передайте управление проверяющему. Для открытия проверки нажмите Enter. "
                )
            reviewer = browser(srv, args, "reviewer")
            need(session.stage == "done" and releases(box) == 1, "publication count")
            need(
                paths(session.reader, session.current())[1] == 1,
                "unexpected active release",
            )
            if not args.manual:
                need(
                    session.denied == {("editor", "publish"), ("reviewer", "correct")},
                    "missing permission controls",
                )
            return {
                "sdk": __version__,
                "migration": head,
                "mode": "manual" if args.manual else "automation",
                "editor": editor,
                "reviewer": reviewer,
                "before": 0,
                "after": 1,
                "old_link_published": False,
                "result": session.summary,
            }
        finally:
            srv.shutdown()
            worker.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("frontend", type=Path)
    parser.add_argument("--manual", action="store_true")
    print(json.dumps(run(parser.parse_args()), indent=2))
