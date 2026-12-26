"""Exercise an independently selected intake in the actual Product application."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
from andromeda_api.application.compat_import import publish_bundle
from andromeda_db2.sandbox import Sandbox, need, reserve_port
from andromeda_db2.sandbox.runtime import application, local_env, node

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tver"))
from intake import Corpus
from run import OWNER, exercise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    base = args.out.resolve()
    product = args.product.resolve()
    web = product / "frontend"
    need(
        not any((f / ".git").exists() for f in base.parents),
        "Use a private evidence directory",
    )
    base.mkdir()
    with tempfile.TemporaryDirectory(prefix="rc-tver-") as work:
        s = Sandbox(Path(work) / "app", creating=True)
        try:
            s.init_cluster()
            s.prepare_roles()
            s.migrate()
            s.provision([str(OWNER)])
            corpus = Corpus(args.corpus)
            result = exercise(s, corpus)
            publish_bundle(s.dsn("importer"), product / "backend/data/bmstu-2026")
            one, two = reserve_port(), reserve_port()
            while one == two:
                two = reserve_port()
            with application(
                s,
                product,
                one,
                two,
                build=args.build or not (web / "build/client/index.html").is_file(),
            ) as (api, site, _):
                portal = s.portal()
                release = portal.catalog()["release_id"]
                with httpx.Client(base_url=api, trust_env=False, timeout=20) as client:
                    for year in (2025, 2026):
                        key = corpus.inputs(year)[0]["id"]
                        expected = portal.program(key)
                        response = client.get("/api/v2/programs/" + key)
                        data = response.json()
                        need(
                            response.status_code == 200
                            and response.headers["x-db-mode"] == "db2"
                            and response.headers["x-release-id"]
                            == expected["release_id"]
                            == release
                            and response.headers["x-source-id"]
                            == expected["source"]["sha256"],
                            "wrong headers",
                        )
                        for field in (
                            "route",
                            "cohort",
                            "program_version_id",
                            "curriculum_release",
                            "source",
                            "admission",
                        ):
                            need(
                                data[field] == expected[field],
                                "wire mismatch: " + field,
                            )
                        need(len(data["plan"]["elements"]) == 60, "plan leaf count")
                with (base / "browser.log").open("wb") as stream:
                    proc = subprocess.run(
                        [node(), str(HERE / "browse.mjs"), site, str(base), release],
                        cwd=web,
                        env=local_env(),
                        stdout=stream,
                        stderr=subprocess.STDOUT,
                        timeout=130,
                        check=False,
                    )
                need(proc.returncode == 0, "Browser failed, see private browser.log")
            result["browser"] = json.loads((base / "steps.json").read_bytes())
            result["projected_cards"] = 2
            result["http_matches_sdk"] = True
            (base / "result.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        finally:
            s.stop()


if __name__ == "__main__":
    main()
