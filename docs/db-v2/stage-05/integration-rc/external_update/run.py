"""One isolated SPbPU publication while two browser comparisons are open."""

import argparse
import json
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "data")]

from andromeda_db2.catalog_intake import AcademicBinder
from andromeda_db2.sandbox import Sandbox, need, reserve_port, runtime
from prepare import check_bytes, polytechnic_rows

from operator_workflow import CARD, ORG, SOURCE, invoke, packet

CONTROL = "spb-se-2025"


def initial(s, cards):
    first = deepcopy(cards)
    first[CARD]["admission"] = []  # Synthetic omission in the control release only.
    with ExitStack() as stack:
        connections = [
            stack.enter_context(s.connect(k, autocommit=True))
            for k in ("importer", "reviewer", "editor")
        ]
        binder = AcademicBinder(ORG, *connections, s.local["tokens"])
        batch = uuid4()
        receipt = s.portal("importer").stage(
            ORG, batch, binder.bind(list(first.values()))
        )
        need(receipt["issue"] is None, "Control publication could not be staged")
        s.portal("reviewer").review(
            ORG, batch, receipt["sha256"], "SPbPU omission control"
        )
        prior = s.portal("editor").install(ORG, batch, None, uuid4())["release_id"]
        return prior, binder.bind(list(cards.values()))


def browser(s, product, site, prior, cards, commit):
    # Only the temporary reviewer token crosses stdin. Never expose it to Vite,
    # Chromium's environment, the command line or the report.
    params = {
        "site": site,
        "prior": prior,
        "reviewer": s.browser_environment()["DB2_REVIEWER_TOKEN"],
        "target": CARD,
        "control": CONTROL,
        "cards": cards,
    }
    with subprocess.Popen(
        [runtime.node(), str(HERE / "compare.mjs")],
        env=runtime.local_env(),
        cwd=product / "frontend",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as node:
        node.stdin.write(json.dumps(params) + "\n")
        node.stdin.flush()
        need(
            node.stdout.readline().strip() == "READY", "Comparison barrier not reached"
        )
        try:
            current = commit()
            node.stdin.write(current + "\n")
            node.stdin.flush()
            node.stdin.close()
            report = node.stdout.read()
            need(node.wait() == 0, "Comparison failed")
            return current, json.loads(report)
        finally:
            node.stdin.close()


def run(s, product, work, campaigns):
    cards = {c["id"]: c for c in polytechnic_rows() if c["id"] in (CARD, CONTROL)}
    need(
        set(cards) == {CARD, CONTROL} and cards[CARD]["source"]["sha256"] == SOURCE,
        "SPbPU sources changed",
    )
    for key, name in [(CARD, "adm-spb"), (CONTROL, "adm-spb25")]:
        source = cards[key]["source"]
        need(source["id"] == name, "Wrong campaign")
        check_bytes(campaigns / (name + ".pdf"), source["sha256"])
    exams = cards[CARD]["admission"][0]["exams"]
    need(
        len(exams) == 7 and all(x["minimum"] == 47 for x in exams), "Unexpected minima"
    )
    s.init_cluster()
    s.prepare_roles()
    s.migrate()
    s.verify()
    s.provision([ORG])
    prior, bound = initial(s, cards)
    journal = {}

    def cli(action, **kwargs):
        return invoke(s, work, journal, action, action, **kwargs)

    delivery = str(uuid4())
    path = packet(work / "cards.json", delivery, bound)
    staged = cli("stage", packet=path)
    need(staged["id"] == delivery and not staged["issue"], "Unexpected delivery")
    proposal = {"packet": path, "expected": prior, "sha256": staged["sha256"]}
    delta = cli("diff", **proposal)
    expected = {CARD: ("changed", ["admission"]), CONTROL: ("unchanged", [])}
    need(
        len(delta["items"]) == 2
        and {x["id"]: (x["status"], x["changed_fields"]) for x in delta["items"]}
        == expected,
        "Expected only the 2026 admission to change",
    )
    decision = cli("review", rationale="Restore seven SPbPU exam rows", **proposal)
    need(
        decision["release_id"] == prior and decision["sha256"] == staged["sha256"],
        "Review does not match delivery",
    )

    def commit():
        reply = cli(
            "commit",
            organization=ORG,
            delivery=delivery,
            expected=prior,
            command=uuid4(),
        )
        need(
            not reply["replayed"] and reply["release_id"] != prior,
            "Missing publication",
        )
        return reply["release_id"]

    with runtime.application(
        s, product, reserve_port(), reserve_port(), build=True
    ) as (
        _,
        site,
        _,
    ):
        current, evidence = browser(s, product, site, prior, cards, commit)
    if evidence["blockedLocalInjection"]:
        build = product / "frontend/build/client"
        for path in build.rglob("*"):
            if path.suffix in {".js", ".html", ".mjs"} and path.is_file():
                need(
                    b"gc.kis.v2.scr.kaspersky-labs.com"
                    not in path.read_bytes().lower(),
                    "Off-origin script is referenced by the application build",
                )
    return {
        "status": "PASS",
        "initial": "synthetic_omission_2026",
        "prior": prior,
        "current": current,
        "diff": delta["items"],
        "steps": journal,
        "browser": evidence,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--campaigns", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="spb-focus-") as directory:
        work = Path(directory)
        sandbox = Sandbox(work / "postgres", creating=True)
        try:
            result = run(
                sandbox, args.product.resolve(strict=True), work, args.campaigns
            )
        finally:
            sandbox.stop()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
