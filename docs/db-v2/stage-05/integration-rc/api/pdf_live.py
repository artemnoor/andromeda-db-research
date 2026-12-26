"""Exercise comparison PDF delivery and one real withdrawal on the restored sandbox."""

import base64
import json
import re
import subprocess
from threading import Timer

import pymupdf
from andromeda_db2 import compat
from andromeda_db2.sandbox import need
from andromeda_db2.sandbox.runtime import local_env, node


def verify_pdf(payload, release):
    need(payload["release"] == release, "Wrong browser release")
    activated = payload["activated_at"]
    need(activated, "No activation date")
    pdf = base64.b64decode(payload["pdf"], validate=True)
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        text = "".join("".join(page.get_text().split()) for page in document)
        for expected in (
            "01.03.02-01",
            "01.03.03-03",
            "Датаактивациивыпуска:" + activated,
            "Академическийвыпуск:" + release,
            "Бюджет·общийконкурс:Вместимостьпула·34места",
            "Бюджет·общийконкурс:Вместимостьпула·38мест",
        ):
            need(expected in text, "Missing PDF fact " + expected)
        for expected, count in (
            ("2026·предложениеприёма", 2),
            ("Платное·общийконкурс:Вместимостьпула·18мест", 2),
            ("Числомест,выделенныхпрограмме,неподтверждено.", 4),
        ):
            need(text.count(expected) == count, "Wrong PDF scope " + expected)
        return len(document)


def verify_and_withdraw(target, product, site, release):
    target.verify()
    need(re.fullmatch(r"http://127\.0\.0\.1:[0-9]+", site), "Only local frontend")
    with subprocess.Popen(
        [node(), "scripts/accept-db2-pdf.mjs", site],
        cwd=product / "frontend",
        env=local_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as process:
        timer = Timer(180, process.kill)
        timer.start()
        try:
            first = process.stdout.readline()
            need(first, "No comparison PDF")
            pages = verify_pdf(json.loads(first), release)
            need(process.stdout.readline() == b"withdraw\n", "No PDF font request")
            target.verify()
            compat.withdraw(target.dsn("editor"), release)
            process.stdin.write(b"done\n")
            process.stdin.flush()
            evidence = process.stdout.readline()
            need(process.wait() == 0 and evidence, "PDF withdrawal check failed")
        finally:
            timer.cancel()
            if process.poll() is None:
                process.kill()
    return {**json.loads(evidence), "pages": pages, "status": "PASS"}
