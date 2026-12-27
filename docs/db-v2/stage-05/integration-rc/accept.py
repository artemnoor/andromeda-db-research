"""Run one or several isolated acceptance groups on the installed Git pair."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from runpy import run_path
from zipfile import ZipFile

RC = Path(__file__).resolve().parent
RELEASE = run_path(str(RC / "release_contract.py"))["RELEASE"]
RESEARCH = RC.parents[3]
PYTHON = "Scripts/python.exe" if os.name == "nt" else "bin/python"
CORE = (
    "components",
    "parity",
    "emission",
    "integrity",
    "demo",
    "full",
    "replay",
    "switch",
    "upgrade",
    "pitr",
    "regression",
    "reverse",
)
EXTRA = (
    "sources",
    "external",
    "legacy",
    "extensions",
    "relations",
    "studio",
    "directus",
    "capacity",
    "lifecycle",
    "diagnostics",
)


def need(condition, description):
    if not condition:
        raise RuntimeError(description)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    text = json.dumps(
        data, ensure_ascii=False, indent=2, allow_nan=False, sort_keys=True
    )
    path.write_text(text + "\n", encoding="utf-8", newline="\n")


def git(path, *args):
    return subprocess.check_output(["git", "-C", path, *args], text=True).strip()


def require_checkout(root, version):
    need(
        git(root, "rev-parse", "HEAD") == version, "Checkout differs from installation"
    )
    need(not git(root, "status", "--porcelain"), "Use a clean checkout")


def check_package(python, archive, env, source):
    code = "import andromeda_db2 as a,pathlib;print(pathlib.Path(a.__file__).resolve().parent)"
    folder = Path(
        subprocess.check_output(
            [python, "-I", "-X", "utf8", "-c", code], env=env, encoding="utf-8"
        ).strip()
    )
    need(folder.parent.name == "site-packages", "The SDK must be installed as a wheel")
    with ZipFile(archive) as distribution:
        members = {n for n in distribution.namelist() if n.startswith("andromeda_db2/")}
        inputs = {
            f.relative_to(source).as_posix(): f
            for f in (source / "andromeda_db2").rglob("*")
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"
        }
        need(
            set(inputs) == members
            and all(
                path.read_bytes().replace(b"\r\n", b"\n") == distribution.read(name)
                for name, path in inputs.items()
            ),
            "Wheel does not reproduce the checkout",
        )
        files = {
            f.relative_to(folder.parent).as_posix()
            for f in folder.rglob("*")
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"
        }
        need(
            members == files
            and all(
                distribution.read(n) == (folder.parent / n).read_bytes()
                for n in members
            ),
            "Installed package differs from the built wheel",
        )


def check_storage(data, sdk):
    grid = (1, 10, 30, 100)
    need(
        data["status"] == "PASS"
        and data["s17"] == "PARTIAL"
        and data["profile"] == "synthetic"
        and data["sdk"] == sdk
        and data["migration"] == RELEASE.head
        and data["postgres"] == 160012
        and not data["failed_runs"]
        and set(data["summary"]) == set(map(str, grid))
        and [(r["n"], r["repeat"]) for r in data["runs"]]
        == [(n, attempt) for attempt in (1, 2, 3) for n in grid],
        "Missing S17 storage observations",
    )
    for n in grid:
        item = data["summary"][str(n)]
        rows = [r for r in data["runs"] if r["n"] == n]
        need(
            item["packages"] == n
            and len(item["sensitivity"]) == 10
            and item["indexes_bytes"] > 0
            and all(
                r["sdk"] == sdk
                and r["migration"] == data["migration"]
                and r["postgres"] == data["postgres"]
                and r["projection"]["full"]["returned"] == n
                and r["projection"]["incremental"]["returned"] == 1
                and r["final"]["tables"]["portal.release"]["rows"] == n * 2
                and r["document_bytes"] == r["plan_bytes"] > 0
                and r["vector_candidates"] == r["generated_vector_bytes"] == 0
                for r in rows
            ),
            "Invalid S17 storage observations",
        )


def check_lifecycle(data, sdk):
    actions = {
        "batch_stage",
        "deliver_excerpt",
        "edit_catalog",
        "build",
        "revision",
        "full",
        "targeted",
        "publish_revision",
        "stage",
        "review",
        "install",
        "search",
        "program",
        "edit",
        "revoke",
    }
    samples = data["samples"]
    need(
        data["status"] == "PASS"
        and data["errors"] == 0
        and data["sdk"] == sdk
        and data["schema"] == RELEASE.head
        and data["pg"] == "16.12"
        and data["demo_cards"] == 5
        and data["synthetic_cards"] == 152
        and data["repeats"] == 3
        and len(samples) == 6
        and len(data["corpus_sha256"]) == 64
        and len({s["semantic_sha256"] for s in samples}) == 1
        and set(data["operations"]) == actions
        and all(
            set(s["events"]) == actions
            and s["batch_rows"] == [152, 456]
            and s["history_versions"] == 2
            and s["projection_claims"] == [2, 3]
            for s in samples
        ),
        "Incomplete lifecycle observations",
    )
    for mode in ("cold", "warm"):
        rows = [s for s in samples if s["mode"] == mode]
        need([s["repeat"] for s in rows] == [1, 2, 3], "Missing lifecycle pair")
        for action in actions:
            times = [s["events"][action]["ms"] for s in rows]
            need(
                all(0 < elapsed < float("inf") for elapsed in times)
                and data["operations"][action][mode]
                == {
                    "n": 3,
                    "first_ms": round(times[0], 3),
                    "p50_ms": round(sorted(times)[1], 3),
                },
                f"Invalid lifecycle timing for {action} ({mode})",
            )


class Acceptance:
    def __init__(self, args):
        self.args = args
        self.p = args.product.resolve(strict=True)
        self.server = self.p / "backend"
        self.web = self.p / "frontend"
        self.py = self.server / ".venv" / PYTHON
        self.lab = args.setup / "lab" / PYTHON
        self.out = args.out
        need(
            not self.out.exists()
            and not any((d / ".git").exists() for d in self.out.parents),
            "Choose a new private report directory outside Git",
        )
        info = read(args.setup / "installation.json")
        self.info = {
            k: info[k]
            for k in (
                "product",
                "research",
                "wheel",
                "sdk",
                "postgres",
                "npm",
                "node",
                "uv",
            )
        }
        self.assert_checkout()
        for key, path in (
            ("uv_lock_sha256", self.server / "uv.lock"),
            ("npm_lock_sha256", self.web / "package-lock.json"),
            ("research_lock_sha256", RC / "requirements.txt"),
        ):
            need(digest(path) == info[key], "Dependency lock changed")
        archive = args.setup / "distribution" / info["wheel"]["wheel"]
        need(
            digest(archive) == info["wheel"]["sha256"] and info["wheel"]["builds"] == 2,
            "Wheel differs from the reproducible build",
        )
        self.archive = archive
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(
                (
                    "PG",
                    "ANDROMEDA_",
                    "VITE_",
                    "PYTHON",
                    "PYTEST",
                    "ACADEMIC_DATA_",
                    "DATABASE_URL",
                    "PROF_TEST_",
                    "API_PROXY_",
                    "SEO_API_ORIGIN",
                    "DB2_",
                    "UV_PROJECT_",
                    "VIRTUAL_ENV",
                )
            )
        }
        self.env.update(
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUTF8="1",
            UV_NO_PROGRESS="1",
            ANDROMEDA_DB2_PG_BIN=str(
                Path(os.environ["ANDROMEDA_DB2_PG_BIN"]).resolve(strict=True)
            ),
        )
        for interpreter in [self.py, self.lab]:
            check_package(interpreter, archive, self.env, self.server / "db_v2")
        self.out.mkdir(parents=True, mode=0o700)
        self.tmp = self.out / "tmp"
        self.tmp.mkdir()
        self.env["ANDROMEDA_DB2_TMP"] = str(self.tmp)
        self.info.update(status="RUNNING", steps=[], jobs=[], external_conditions={})
        self.save()

    def save(self):
        save(self.out / "run.json", self.info)

    def assert_checkout(self):
        for path, key in ((self.p, "product"), (RESEARCH, "research")):
            require_checkout(path, self.info[key])

    def run(self, label, *cmd, cwd=None, env=None, as_json=False):
        print(label, flush=True)
        name = label + (".json" if as_json else ".log")
        begin = time.perf_counter()
        if not Path(cmd[0]).is_absolute():
            cmd = (shutil.which(cmd[0]) or cmd[0], *cmd[1:])
        job = {"name": label, "status": "FAIL"}
        self.info["jobs"].append(job)
        self.save()
        with (
            (self.out / name).open("xb") as log,
            (self.out / (label + ".stderr")).open("xb") as err,
        ):
            proc = subprocess.run(
                [str(x) for x in cmd],
                cwd=cwd or self.out,
                env={**self.env, **(env or {})},
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=err,
                timeout=28800,
                check=False,
            )
        job.update(
            exit=proc.returncode,
            seconds=round(time.perf_counter() - begin, 3),
            sha256=digest(self.out / name),
        )
        self.save()
        need(
            not proc.returncode, "Failed " + label + " (see its private log and stderr)"
        )
        if as_json:
            data = read(self.out / name)
            conditions = self.info["external_conditions"]
            if label == "legacy-suite":
                need(
                    data["status"] in ("PASS", "PARTIAL"), "Legacy integration failure"
                )
                conditions["legacy_integrations"] = data["status"]
            if label == "legacy-directus":
                need(
                    data["status"] == "PASS"
                    and data["release_changed"]
                    and data["passed"] == 1
                    and data["skipped"] == 0,
                    "Invalid release change",
                )
            if label in ("legacy-suite", "legacy-directus") and all(
                (self.out / filename).is_file()
                for filename in ("legacy-suite.json", "legacy-directus.json")
            ):
                old = read(self.out / "legacy-suite.json")["modules"]
                extra = read(self.out / "legacy-directus.json")
                primary = old["directus_runtime"]
                need(
                    set(primary["cases"]) == set(extra["cases"])
                    and set(extra["cases"].values()) == {"PASS"}
                    and sum(
                        item["passed"]
                        for k, item in old.items()
                        if k != "directus_runtime"
                    )
                    == 31
                    and all(
                        item["status"] == "PASS"
                        for k, item in old.items()
                        if k != "directus_runtime"
                    )
                    and extra["release_changed"]
                    and extra["status"] == "PASS",
                    "Legacy case names or statuses differ",
                )
                self.info["integrations_by_identity"] = {
                    "cases": 32,
                    "passed": 32,
                    "supplement": sorted(extra["cases"]),
                    "initial_skip": primary["skipped"],
                }
                conditions["legacy_integrations"] = "PASS"
            if label == "pitr":
                need(
                    data["status"] == "PASS" and data["phase"] == "clean",
                    "Incomplete PITR",
                )
            if label == "review-27":
                prior = read(RC / "independent/review27/verified.json")["synthetic"]
                observed = data["synthetic"]
                need(
                    len(prior) == 25
                    and len(observed) == 32
                    and all(observed.get(k) == v for k, v in prior.items())
                    and all(v["status"] == "PASS" for v in observed.values()),
                    "Decision scoping failed",
                )
            if label == "scope-06":
                need(
                    data["head"] == RELEASE.head
                    and data["audit"]["installed_tables"] == RELEASE.tables
                    and data["audit"]["new_tables"] == 35
                    and all(data["audit"]["references"].values())
                    and data["audit"]
                    == {
                        **read(RC / "parity/installed-0027.json"),
                        "installed_tables": RELEASE.tables,
                    }
                    and data["registry_witness"] == "ext.pre_registry_usage"
                    and data["taxonomy_witness"] == "cls.taxonomy_build"
                    and data["decision_witness"] == "compat.decision_event"
                    and data["installed_inputs"] == RELEASE.installed_inputs
                    and len(data["added"]) == RELEASE.added_inputs,
                    "Schema or reviewed source references changed",
                )
            if label == "parity-implementation":
                need(
                    data == read(RC / "parity/implementation.json")
                    and data["source_check"] == "PASS",
                    "BMSTU plan and implementation audit changed",
                )
                conditions["inv_car_001"] = data["status"]
            if label == "parity-check":
                need(
                    not data["failures"] and data["sdk_cases"] >= 43,
                    "SDK controls missing",
                )
                for key in ("ob08", "ob23"):
                    conditions[key] = data[key].upper()
            if label == "adm-controls":
                need(
                    data["with_and_without_proof"] == 114
                    and data["ap29_negative"]
                    == {"omitted": "indeterminate", "wrong": "indeterminate"}
                    and data["schema_matches"]
                    and data["synthetic_scores"] == 4995,
                    "ADM control sample changed",
                )
            if label == "directus":
                rules = data["granular_permissions"]
                need(set(rules) == {"rows", "fields"}, "Missing Directus policy probes")
                for kind, rule in rules.items():
                    need(
                        rule["status"] in ("PASS", "BLOCKED"),
                        "Directus policy check failed",
                    )
                    conditions["directus_" + kind] = rule["status"]
            if label == "lifecycle":
                check_lifecycle(data, self.info["sdk"])
            if label == "storage":
                check_storage(data, self.info["sdk"])
                conditions["S17"] = data["s17"]
            if label == "estimate":
                need(
                    data["comparison"]["total_cost_status"] == "PARTIAL"
                    and data["scale_status"] == "PASS"
                    and not data["scale_missing"]
                    and set(data["scale"]) == {"2", "5", "10", "30"}
                    and data["batches_sha256"] == digest(self.out / "batches.json")
                    and all(
                        row["operations_each"] == 100
                        and row["input_sha256"]
                        == digest(self.out / f"scale-{size}.json")
                        for size, row in data["scale"].items()
                    ),
                    "Expected scoped cost estimate",
                )
                conditions["total_cost"] = data["comparison"]["total_cost_status"]
                timings = data["comparison"]["server_time"]
                need(
                    set(timings)
                    == {
                        "provision",
                        "prepare",
                        "bind",
                        "plan",
                        "stage",
                        "review",
                        "install",
                        "repeat",
                        "read",
                        "edit",
                        "backup",
                    },
                    "Incomplete S17 time comparison",
                )
                verdicts = {}
                for name, row in timings.items():
                    one, unit = row["elapsed_per_package_ms"]
                    ratio = unit / one if one > 0 else None
                    verdict = (
                        "unmeasured"
                        if ratio is None
                        else "within"
                        if ratio <= 1.2
                        else "above"
                    )
                    need(
                        row["server_time_ratio"] == ratio
                        and row["server_time_120pct"] == verdict,
                        f"S17 arithmetic differs for {name}",
                    )
                    verdicts[name] = {"ratio": ratio, "verdict": verdict}
                self.info["server_time_120pct"] = verdicts
            if label == "ex09":
                need(
                    data["participants"] == 0 and data["human_trial"] == "BLOCKED",
                    "Automated trials cannot substitute for participants",
                )
                conditions["human_editors"] = data["human_trial"]
                conditions["S19"] = data["S19"]
        job["status"] = "PASS"
        self.save()

    def raw(self):
        need(self.args.corpus, "Specify --corpus")
        return [
            "--raw",
            self.args.corpus / "raw",
            "--holdout",
            self.args.corpus / "holdout",
        ]

    def scenario(self, full):
        key = "full" if full else "demo"
        self.run(
            key,
            self.py,
            "-B",
            RC / "operations.py",
            "--product",
            self.p,
            "--out",
            self.out / key,
            *(self.raw() if full else []),
        )
        data = read(self.out / key / "operations.json")
        need(
            data["status"] == "PASS"
            and data["revision"] == RELEASE.head
            and data["sdk"] == self.info["sdk"]
            and data["initial"]["programs"] == (40 if full else 8)
            and data["recovery"]["tables"]
            == data["resupply"]["tables"]
            == RELEASE.tables
            and data["compat_decision"] == data["recovery"]["compat_decision"]
            and data["compat_decision"]["action"] == "publish"
            and data["compat_decision"]["status"] == "recorded"
            and data["recovery"]["withdrawn_restore"]["tables"] == RELEASE.tables
            and data["recovery"]["withdrawn_restore"]["replayed"] is True
            and data["recovery"]["withdrawn_restore"]["unavailable"] is True
            and data["recovery"]["withdrawn_restore"]["decision"]["action"]
            == "withdraw"
            and data["recovery"]["pdf"]["decision"]["status"] == "recorded"
            and data["recovery"]["pdf"]["decision"]["reason_sha256"]
            == hashlib.sha256(
                b"Cancel comparison PDF delivery during the restored release drill"
            ).hexdigest()
            and all(
                data["recovery"]["pdf"]["decision"][k]
                == data["recovery"]["withdrawn_restore"]["decision"][k]
                for k in (
                    "release_key",
                    "decision_id",
                    "occurred_at",
                    "source_bundle_sha256",
                    "status",
                    "reason_sha256",
                )
            )
            and all(
                data["recovery"]["withdrawn_restore"]["decision"][k]
                == data["compat_decision"][k]
                for k in ("release_key", "source_bundle_sha256", "projection_sha256")
            )
            and data["recovery"]["pdf"]["status"] == "PASS"
            and data["recovery"]["pdf"]["downloaded_before"] == 1
            and data["recovery"]["pdf"]["downloaded_after"] == 0
            and data["recovery"]["pdf"]["release_check_after"] == 503
            and data["recovery"]["pdf"]["seat_queries"] >= 8
            and data["recovery"]["seats"]["answered"] == 6
            and data["recovery"]["seats"]["rejected"] == 13
            and len(data["recovery"]["seats"]["kinds"]) == 5
            and data["recovery"]["seats"]["withdrawn"] == 503
            and data["withdrawal"]
            == data["restart_withdrawal"]
            == data["recovery"]["withdrawal"]
            and data["withdrawal"]["reason_status"] == "recorded"
            and data["withdrawal"]["previous_release_id"]
            == data["example"]["published"]
            and min(data["failures"]["post_withdrawal"].values()) >= 100
            and set(data["failures"]["post_withdrawal"])
            == {
                "detail_404",
                "filtered_absent",
                "evaluation_404",
                "unauthenticated_reason_401",
            }
            and data["warm_http"]["errors"] == 0
            and data["warm_http"]["unique_requests"] == 840,
            "Incomplete end-to-end report",
        )
        for role in ("applicant", "editor", "after"):
            need(
                {"year-bookmark", "admission-card", "choices", "trace"}
                <= set(data["browser"][role]["checks"]),
                "Missing year or selection check for " + role,
            )
        need(
            {
                "open-current-history",
                "keep-requested-history",
                "historical-choice",
                "revocation",
                "withdrawal-history",
                "lost-revoke-receipt",
            }
            <= set(data["browser"]["editor"]["checks"]),
            "Missing cross-tab release check",
        )
        for role in ("applicant", "editor"):
            need(
                {
                    "bmstu-query-bookmark",
                    "bmstu-code-bookmark",
                    "bmstu-direction-bookmark",
                }
                <= set(data["browser"][role]["checks"]),
                "Missing academic bookmark or keyboard check for " + role,
            )
        timings = data["warm_http"]["operations"]
        for operation, limit in (
            ("card", 300),
            ("search", 500),
            ("compare", 800),
            ("v1_search", 500),
        ):
            for metric in ("p95_ms", "p99_ms"):
                value = timings[operation][metric]
                need(
                    0 < value <= limit,
                    f"HTTP latency budget exceeded for {operation} {metric}",
                )

    def parity(self):
        self.run(
            "adm-wheel",
            self.py,
            "-BI",
            RC / "order/adm_wheel.py",
            "--product",
            self.p,
            cwd=RESEARCH,
            as_json=True,
        )
        self.run(
            "adm-controls",
            self.py,
            "-BI",
            RC / "adm_controls.py",
            cwd=RESEARCH,
            as_json=True,
        )
        for name in ("check", "postgres", "implementation"):
            self.run(
                "parity-" + name,
                self.py,
                "-BI",
                RC / "parity" / (name + ".py"),
                "--product",
                self.p,
                cwd=RESEARCH,
                as_json=True,
            )
        self.run(
            "parity-ranking",
            "node",
            RC / "parity/ranking.mjs",
            "--product",
            self.p,
            cwd=self.p / "frontend",
            as_json=True,
        )

        self.run(
            "scope-05",
            self.py,
            "-BI",
            RC / "parity/references.py",
            "--product",
            self.p,
            cwd=RESEARCH,
            as_json=True,
        )
        six = RC / "independent/scope6"
        self.run(
            "scope-06",
            self.py,
            "-BI",
            RC / "parity/rc2_scope.py",
            self.p,
            cwd=RESEARCH,
            as_json=True,
        )
        for name, flags in (("typed-facts", ()), ("typed-tree", ("--tree",))):
            self.run(
                name,
                self.py,
                "-B",
                six / "probe.py",
                *flags,
                cwd=RESEARCH,
                as_json=True,
            )
        self.run(
            "review-27",
            self.py,
            "-B",
            RC / "validation/registry.py",
            self.p,
            self.tmp,
            cwd=RESEARCH,
            as_json=True,
        )
        self.run(
            "profile-attribution",
            self.py,
            "-B",
            RC / "profile_attribution/check.py",
            cwd=self.p,
            as_json=True,
        )
        self.run(
            "profile-05",
            self.py,
            "-B",
            RC / "parity/profile5.py",
            "--browser",
            cwd=self.p,
            as_json=True,
        )

    def pitr(self):
        self.run(
            "pitr", self.py, "-B", RC / "pitr/check.py", cwd=RESEARCH, as_json=True
        )

    def legacy(self):
        self.run(
            "legacy-suite",
            self.py,
            "-B",
            RC / "api/legacy_suite.py",
            cwd=self.server,
            as_json=True,
        )

    def emission(self):
        self.run(
            "expiry",
            self.py,
            "-B",
            RC / "api/expiry.py",
            "--product",
            self.p,
            as_json=True,
        )
        observed = read(self.out / "expiry.json")
        need(
            observed["sdk"] == RELEASE.sdk
            and observed["schema"] == RELEASE.head
            and set(observed["cases"])
            == {
                f"{route}_before_{phase}"
                for route in ("program", "catalog", "history", "withdrawal", "profile")
                for phase in ("start", "body")
            }
            | {"catalog_during_log", "profile_during_log"},
            "Natural expiry coverage changed",
        )
        for name, row in observed["cases"].items():
            denied = 404 if name.startswith("profile_") else 401
            after_start = name.endswith(("_body", "_during_log"))
            need(
                row["control"] == 200
                and row["crossed_deadline"]
                and row["passed"]
                and not row["same_document"]
                and row["subsequent"] == denied
                and row["start"] == (200 if after_start else denied)
                and row["delivery_closed"] == row["zero_body"] == after_start
                and row["trace"] == after_start,
                "Stale delivery after deadline on " + name,
            )
        for label in ["emission", "privacy"]:
            self.run(
                label,
                self.py,
                "-B",
                RC / (label + ".py"),
                "--product",
                self.p,
                as_json=True,
            )

    def integrity(self):
        required = {
            "recheck": (
                "current unchanged True",
                "rollback locator row 17 decision row 17",
                "blank correction rejected invalid_publication",
                "two scopes rejected quarantined_extract",
                "level quarantine unknown_education_level",
                "portal.delivery 1",
                "prv.observation 0",
                "prg.program_version 0",
                "parallel direction activation rejected 422",
                "parallel rebind quarantined academic_scope",
                "stale direction refused and history unchanged",
                "direction latest True issue None",
                "direction count 1",
                "offset-time, late update, two owners, race, revoke, replay and history OK",
                "compat exact item 1 get returned None False",
                "post-withdraw replayed True",
                "post-withdraw unavailable",
            ),
            "finalcheck": (
                "before allowed accepted academic_scope",
                "after allowed accepted academic_scope",
                "december refused academic_scope academic_scope",
                "jan refused academic_scope academic_scope",
                "undated refused academic_scope accepted",
                "independent refused academic_scope academic_scope",
                "missingyear refused academic_scope accepted",
                "explicit undated successor selected by academic model [(True,)]",
                "partial refused academic_scope accepted",
            ),
        }
        for script, expected in required.items():
            label = "catalog-" + script
            self.run(
                label,
                self.py,
                "-I",
                "-X",
                "utf8",
                "-B",
                RC / "parity/rc2_catalog.py",
                script,
                cwd=self.p,
            )
            lines = (
                (self.out / (label + ".log")).read_text(encoding="utf-8").splitlines()
            )
            need(
                all(lines.count(text) == 1 for text in expected),
                "Review counterexample failed " + script,
            )
        self.info["catalog_assertions"] = sum(map(len, required.values()))
        preserved = (RC / "independent/offer-identity/probe.py").read_text(
            encoding="utf-8"
        )
        current = RC / "parity/offer_identity.py"
        need(
            preserved.count("0028_offer_identity") == 1
            and preserved.count(', base, uuid4())["release_id"]') >= 2
            and preserved.replace("0028_offer_identity", RELEASE.head)
            .replace(
                'revoke(row["id"], base, uuid4())',
                'revoke(row["id"], base, uuid4(), "Reconcile offer")',
            )
            .replace(
                'revoke(pair[win]["id"], base, uuid4())',
                'revoke(pair[win]["id"], base, uuid4(), "Reconcile offer")',
            )
            == current.read_text(encoding="utf-8"),
            "Independent checks may only update the head and supply a withdrawal reason",
        )
        self.run(
            "offer-identity",
            self.py,
            "-BI",
            current,
            self.server / "db_v2/tests",
            cwd=self.tmp,
        )
        lines = (
            (self.out / "offer-identity.log").read_text(encoding="utf-8").splitlines()
        )
        controls = [
            "Partner: PASS",
            "Withdrawal: PASS",
            "BIND-2 PASS",
            "EXAM-3 PASS",
            "CAMPUS-1 PASS",
            "Distinct PASS",
            "Race 0 PASS",
            "Race 1 PASS",
            "RESUPPLY PASS",
        ]
        need(
            all(
                lines.count(x) == 1
                for x in ["160012", f"Head {RELEASE.head}", *controls]
            ),
            "Offer identity and resupply checks failed",
        )
        self.info["offer_identity_checks"] = controls
        self.run(
            "operator-workflow",
            self.py,
            "-B",
            RC / "operator_workflow.py",
            cwd=RESEARCH,
            as_json=True,
        )
        operator = read(self.out / "operator-workflow.json")
        need(
            operator["status"] == "PASS"
            and operator["prior"] != operator["current"]
            and operator["exam_rows"] == 7
            and len(operator["steps"]) == 23
            and operator["curriculum_repair"]["supported_before"] > 0
            and operator["curriculum_repair"]["supported_after"] == 0
            and sum(v["exit"] != 0 for v in operator["steps"].values()) == 10,
            "Incomplete operator workflow",
        )
        self.info["operator_commands"] = len(operator["steps"])

    def demo(self):
        self.scenario(False)

    def full(self):
        self.scenario(True)

    def regress(self, reverse):
        key = "reverse" if reverse else "regression"
        self.run(
            key,
            self.lab,
            "-B",
            RC / "regression.py",
            "--product",
            self.p,
            "--out",
            self.out / key,
            *self.raw(),
            "--groups",
            self.args.groups,
            *(["--reverse"] if reverse else []),
        )
        report = read(self.out / key / "report.json")
        tests, modules = RELEASE.product_inventory()
        need(
            report["tables"] == RELEASE.tables
            and report["sdk"] == self.info["sdk"]
            and report["modules"] == modules
            and report["tests"]["product"]["total"] == tests
            and (("reversed" in report) == reverse),
            "Partial group",
        )
        second = self.out / ("regression" if reverse else "reverse") / "report.json"
        if second.exists():
            other = read(second)
            for name in (
                "tests",
                "tables",
                "sdk",
                "postgres",
                "semantic",
                "modules",
                "table_names",
            ):
                need(
                    report[name] == other[name],
                    "Different regression outcomes in " + name,
                )
            self.info["both_orders_match"] = True

    def regression(self):
        self.regress(False)

    def reverse(self):
        self.regress(True)

    def replay(self):
        self.run(
            "shadow",
            self.py,
            "-B",
            RC / "api/replay.py",
            "--backend",
            self.server,
            "--out",
            self.out / "shadow",
            cwd=self.server,
        )
        self.run(
            "mapper",
            self.py,
            "-B",
            RC / "api/mapper.py",
            "--out",
            self.out / "mapper",
            cwd=self.server,
        )

        self.run(
            "bundle-checkouts",
            self.py,
            "-B",
            RC / "validation/verify_bundle.py",
            "--product",
            self.p,
            cwd=self.server,
            as_json=True,
        )
        verified = read(self.out / "bundle-checkouts.json")
        generated = read(self.out / "mapper/mapper.json")
        shadow = read(self.out / "shadow/comparison.json")
        need(
            verified["status"] == generated["status"] == shadow["status"] == "PASS"
            and verified["both"] == generated["data"]
            and shadow["legacy"]["release"]["source_bundle_sha256"]
            == verified["both"]["bundle_sha256"]
            and shadow["projection_sha256"] == verified["both"]["dto_sha256"],
            "Different current source bytes or projection across Git and shadow checks",
        )

    def switch(self):
        self.run(
            "switch",
            self.py,
            "-B",
            RC / "switch.py",
            "--product",
            self.p,
            "--out",
            self.out / "switch",
        )
        self.switch_evidence()

    def switch_evidence(self):
        path = self.out / "switch/report.json"
        data = read(path)
        versions = ("product", "research", "sdk")
        need(
            data["status"] == "PASS"
            and data["step"] == "end"
            and all(data[k] == self.info[k] for k in versions)
            and data["restore"]["tables"] == RELEASE.tables
            and data["restore"]["schema"] == RELEASE.head
            and data["restore"]["rotated"] == ["gov.server_session"]
            and data["restore"]["sealed_until_reconciled"]
            and data["restore"]["reconciled"] == 1
            and data["restore"]["target_checked"]
            and data["restore"]["origin_stopped"],
            "Switch did not restore and verify the installed revision",
        )
        apps = data["apps"]
        need(set(apps) == {"start", "reference", "recovered"}, "Switch stages")
        for stage, record in apps.items():
            current = stage != "reference"
            checks = record["browser"]["checks"]
            need(
                record["browser"]["status"] == "PASS"
                and record["db2_marker"] is current
                and record["api_v2_status"] == (200 if current else 404)
                and record["bundle_sha256"] == data["bundle_sha256"]
                and record["detail"] == apps["start"]["detail"]
                and record["browser"]["facts"] == apps["start"]["browser"]["facts"]
                and len(record["browser"]["facts"]) == 7
                and record["legacy_collection_sha256"]
                == apps["start"]["legacy_collection_sha256"]
                and {"search-legacy-query", "open-bmstu"} <= set(checks)
                and ("published-result" in checks) == current,
                f"Switch {stage} mismatched build, public DTO or browser result",
            )
        need(
            {"conflict-one", "conflict-two", "replace-manual-copy", "profile-opt-in"}
            <= set(apps["start"]["browser"]["checks"])
            and apps["start"]["browser"]["api"]["v2.409"] == 2
            and apps["start"]["browser"]["card_sha256"]
            == apps["recovered"]["browser"]["card_sha256"],
            "Conflicting drafts or restored card",
        )
        rows = data["comparison"]
        detail = data["detail"]
        need(
            len(rows) == 18
            and sum(v["count"] for v in rows.values()) == 17935
            and len(detail["single_key"]) == 7
            and detail["associations"] == rows["programs"]["count"] == 152
            and detail["embedded_slash"] > 0
            and detail["pools"]
            == {
                "visible": 940,
                "cross_checked": 104,
                "indeterminate": 50,
                "explicit_zero": 8,
            },
            "Switch scope",
        )
        shadow = self.out / "shadow/comparison.json"
        if "replay" in self.info["steps"]:
            comparison = read(shadow)
            need(
                comparison["status"] == "PASS"
                and comparison["legacy"]["release"]["source_bundle_sha256"]
                == data["bundle_sha256"]
                and set(rows) == set(comparison["collections"])
                and all(
                    rec["equal"]
                    and rec["legacy_sha256"]
                    == rec["current_sha256"]
                    == rows[key]["sha256"]
                    and rec["legacy_rows"] == rec["current_rows"] == rows[key]["count"]
                    for key, rec in comparison["collections"].items()
                ),
                "Switch and separate shadow migration disagree",
            )
        self.info["switch_sha256"] = digest(path)

    def upgrade(self):
        self.run(
            "upgrade",
            self.py,
            "-B",
            RC / "upgrade/upgrade.py",
            "--product",
            self.p,
            "--out",
            self.out / "upgrade",
        )
        self.run(
            "verify-upgrade",
            self.py,
            "-B",
            RC / "upgrade/check.py",
            self.out / "upgrade",
        )

    def components(self):
        self.run("lint-python", self.py, "-m", "ruff", "check", ".", cwd=self.server)
        self.run(
            "openapi-v1",
            self.py,
            "-B",
            self.web / "scripts/export_openapi.py",
            "--check",
            cwd=self.server,
        )
        by_name = {}
        for label, flags in (("pytest", []), ("pytest-reverse", ["-p", "rc_order"])):
            xml = self.out / ("backend-reverse.xml" if flags else "backend.xml")
            self.run(
                label,
                self.py,
                "-B",
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                *flags,
                "--tb=short",
                "-m",
                "not integration",
                "--junitxml",
                xml,
                cwd=self.server,
                env={"PYTHONPATH": str(RC / "order")},
            )
            root = ET.parse(xml).getroot()
            cases = list(root.iter("testcase"))
            entries = [
                (
                    case.attrib["classname"],
                    case.attrib["name"],
                    case.find("skipped") is not None,
                )
                for case in cases
            ]
            by_name[label] = entries
            self.info[label] = {
                key: len(root.findall(".//" + key))
                for key in ["testcase", "skipped", "failure", "error"]
            }
            self.info[label]["skips"] = sorted(n for _, n, skip in entries if skip)
            self.info[label]["identity_sha256"] = hashlib.sha256(
                json.dumps(sorted(entries), ensure_ascii=False).encode()
            ).hexdigest()
            need(
                len(entries) == len(set(entries))
                and len(entries) >= 405
                and sum(
                    c.endswith("test_db2_delivery_frames") and not skipped
                    for c, _, skipped in entries
                )
                == 13
                and sum(
                    c.endswith("test_db2_pool_pages") and not skipped
                    for c, _, skipped in entries
                )
                == 12
                and sum(c.endswith("test_db2_api") for c, _, _ in entries) == 20
                and {
                    "test_withdrawal_contract_and_privacy",
                    "test_partial_pool_startup_releases_every_slot_and_keeps_db1_off",
                }
                <= {
                    n
                    for c, n, skipped in entries
                    if c.endswith("test_db2_api") and not skipped
                }
                and sum(c.endswith("test_db2_parser_mode") for c, _, _ in entries) == 8
                and sum(
                    n.startswith("test_profile_release_matches_v1_wire_format[")
                    for _, n, _ in entries
                )
                == 3
                and sum(c.endswith("test_db2_seats") for c, _, _ in entries) == 36
                and sum(c.endswith("test_db2_catalog_cli") for c, _, _ in entries)
                == 30,
                "Backend collection changed",
            )
            need(
                set(self.info[label]["skips"])
                <= {
                    "test_profile_seeded_catalog_and_curriculum_reads",
                    "test_live_capture_restores_the_exact_official_dam_pdf",
                    "test_live_snapshot_candidate_has_no_within_plan_conflicts",
                },
                "Unexpected backend skip",
            )
        need(
            by_name["pytest"] == by_name["pytest-reverse"][::-1],
            "Different backend order or outcome",
        )
        self.info["backend_reversed"] = True
        webenv = {
            "VITE_ANDROMEDA_DB2": "1",
            "API_PROXY_TARGET": "http://127.0.0.1:8181",
            "SEO_API_ORIGIN": "http://127.0.0.1:8181",
        }
        for label in ["api:db2:check", "lint", "typecheck"]:
            self.run(
                label.replace(":", "-"), "npm", "run", label, cwd=self.web, env=webenv
            )
        with (RC / "api/routes.csv").open(encoding="utf-8", newline="") as stream:
            routes = list(csv.DictReader(stream))
        expected_routes = {
            (method.upper(), path, op["operationId"])
            for path, methods in read(self.web / "openapi.db2.json")["paths"].items()
            for method, op in methods.items()
            if isinstance(op, dict) and "operationId" in op
        }
        need(
            len(routes) == len(expected_routes) == 39
            and expected_routes
            == {(r["method"], r["path"], r["operation"]) for r in routes}
            and all(
                r["check"]
                and r["db2_provider"]
                and (
                    r["consumer"] == "public v1"
                    or (self.web / "src" / r["consumer"]).is_file()
                )
                for r in routes
            ),
            "OpenAPI route map no longer matches the application",
        )
        self.info["routes"] = {
            version: sum(
                path.startswith(f"/api/{version}/") for _, path, _ in expected_routes
            )
            for version in ("v1", "v2")
        }
        ui_cases = {}
        for label, env, flags in [
            ("web-default", {"VITE_ANDROMEDA_DB2": "0"}, []),
            ("web-db2", webenv, []),
            (
                "web-db2-shuffled",
                webenv,
                ["--sequence.shuffle", "--sequence.seed=2800532"],
            ),
        ]:
            self.run(
                label,
                "npm",
                "test",
                "--",
                "--maxWorkers=2",
                *flags,
                "--reporter=json",
                "--outputFile",
                self.out / (label + "-tests.json"),
                cwd=self.web,
                env=env,
            )
            data = read(self.out / (label + "-tests.json"))
            self.info[label] = {
                k: data.get(k)
                for k in (
                    "numTotalTests",
                    "numPassedTests",
                    "numFailedTests",
                    "numPendingTests",
                    "numTodoTests",
                )
            }
            need(
                data["success"]
                and data["numTotalTests"] == data["numPassedTests"] >= 372,
                "Vitest failure, skipped test or changed inventory",
            )
            cases = [
                (
                    Path(group["name"]).resolve().relative_to(self.web).as_posix(),
                    x["fullName"],
                    x["status"],
                )
                for group in data["testResults"]
                for x in group["assertionResults"]
            ]
            need(len(cases) == data["numTotalTests"], "Incomplete Vitest names")
            self.info[label]["identity_sha256"] = hashlib.sha256(
                json.dumps(sorted(cases), ensure_ascii=False).encode()
            ).hexdigest()
            ui_cases[label] = cases
        need(
            sorted(ui_cases["web-default"])
            == sorted(ui_cases["web-db2"])
            == sorted(ui_cases["web-db2-shuffled"])
            and ui_cases["web-db2"] != ui_cases["web-db2-shuffled"],
            "Vitest shuffle or outcomes differ",
        )
        self.info["web_shuffled"] = True
        self.run(
            "viewer-unit",
            self.py,
            "-B",
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            RC / "directus/test_viewer.py",
            cwd=self.server,
        )
        self.run("sources-unit", self.lab, "-B", RC / "data/test_sources.py")

    def external(self):
        need(self.args.corpus, "Specify --corpus")
        # This probe migrates its own cluster to head. Pin the installed input
        # even when this step runs independently of the schema parity suite.
        with ZipFile(self.archive) as wheel:
            contract = json.loads(
                wheel.read("andromeda_db2/models/schema-contract.json")
            )
            need(
                self.info["sdk"] == RELEASE.sdk
                and contract["migration_chain"][-1] == RELEASE.head,
                "Unexpected external update SDK or migration",
            )
        self.run(
            "external-update",
            self.py,
            "-B",
            "-X",
            "utf8",
            RC / "external_update/run.py",
            "--product",
            self.p,
            "--campaigns",
            self.args.corpus / "campaigns",
            as_json=True,
        )
        result = read(self.out / "external-update.json")
        browser = result["browser"]
        need(
            result["status"] == "PASS"
            and result["prior"] != result["current"]
            and set(result["steps"]) == {"stage", "diff", "review", "commit"}
            and all(step["exit"] == 0 for step in result["steps"].values())
            and browser["mixedReadRefused"]
            and browser["trustedFocus"]
            and browser["identicalHistory"]
            and browser["minima47"] == 7
            and len(browser["trace"]) >= 7,
            "Incomplete comparison after CLI publication",
        )

    def sources(self):
        raw = self.raw()
        need(self.args.adm7 and self.args.adm10, "Use both admission snapshots")
        reg = ["--adm7", self.args.adm7, "--adm10", self.args.adm10]
        d = RC / "data"
        campaigns = self.args.corpus / "campaigns"
        for label, script, params in [
            ("byte-evidence", "verify_sources.py", ["--product", self.p, *raw, *reg]),
            ("coordinates", "coordinates.py", raw),
            ("admissions", "replay_admission.py", ["--product", self.p, *reg]),
            ("polytechnic", "polytechnic.py", ["--campaigns", campaigns]),
            ("onboard", "onboard.py", ["--campaigns", campaigns, "--tmp", self.tmp]),
        ]:
            self.run(
                label,
                self.lab,
                "-B",
                d / script,
                *params,
                "--out",
                self.out / (label + ".json"),
            )
        second = RC / "parity/current_probe.py"
        reference = (RC / "independent/current_probe.py").read_text(encoding="utf-8")
        need(
            reference.count('ed.revoke("q", head, uuid4())') == 1
            and reference.replace(
                'Path(__file__).parent / "proof-3"',
                'Path(__file__).parents[1] / "independent/proof-3"',
            ).replace(
                'ed.revoke("q", head, uuid4())',
                'ed.revoke("q", head, uuid4(), "Reconcile offer")',
            )
            == second.read_text(encoding="utf-8"),
            "Second review must preserve the controls and only update path and reason",
        )
        self.run(
            "second-review",
            self.py,
            "-B",
            second,
            d,
            campaigns,
        )
        self.run(
            "sources-review",
            self.py,
            "-B",
            RC / "independent/proof-3/sources.py",
            d,
            self.args.corpus,
        )
        blind = RC / "independent/rc4-final/data"
        self.run(
            "nngu-blind",
            self.lab,
            "-B",
            "-X",
            "utf8",
            blind / "check.py",
            RC,
            self.args.corpus,
            as_json=True,
        )
        cases = read(self.out / "nngu-blind.json")
        need(
            cases == read(blind / "results.json")
            and len(cases) == 45
            and set(cases.values()) == {"PASS"},
            "Different values in the independent NNGU reading",
        )
        self.run(
            "source-pack",
            self.lab,
            "-B",
            d / "acquire.py",
            "--research",
            "--campaigns",
            "--from-raw",
            self.args.corpus / "raw",
            "--from-holdout",
            self.args.corpus / "holdout",
            "--from-campaigns",
            campaigns,
            "--out",
            self.out / "checked-sources",
        )

    def extensions(self):
        a = self.args
        need(
            a.documents and a.museum and a.etu and a.tver,
            "Provide --documents, --museum, --etu and --tver",
        )
        d = RC / "data"
        self.run(
            "museum",
            self.lab,
            "-B",
            d / "extension/run.py",
            "--product",
            self.p,
            "--original",
            a.museum,
            "--tmp",
            self.tmp,
            "--out",
            self.out / "museum.json",
        )
        self.run(
            "followup",
            self.lab,
            "-B",
            d / "followup/review.py",
            "--corpus",
            a.documents,
            "--out",
            self.out / "followup.json",
        )
        self.run(
            "joint",
            self.lab,
            "-B",
            d / "followup/joint.py",
            "--product",
            self.p,
            "--original",
            a.documents / "cde.pdf",
            "--with-plans",
            a.documents,
            "--estimates",
            "--tmp",
            self.tmp,
            "--out",
            self.out / "joint.json",
        )
        self.run(
            "etu",
            self.py,
            "-B",
            d / "etu/run.py",
            "--corpus",
            a.etu,
            "--out",
            self.out / "etu.json",
        )

        museum = read(self.out / "museum.json")
        estimates = read(self.out / "joint.json")["estimated_students"]
        visits = read(self.out / "etu.json")
        need(
            museum["series_write_denied"] == ["unreviewed", "rejected", "archived"]
            and museum["series_definition_history"]
            == ["rejected", "approved", "archived"]
            and museum["distinct_definition_bindings"] == 3
            and museum["meaning_change_without_new_schema"] == "rejected"
            and estimates["owner_definitions"] == 3
            and estimates["definition_bindings"] == 12
            and estimates["missing_partner_denials"] == 2
            and estimates["returned_estimates"] == [15, 20, 20, 20]
            and visits["schema"] == RELEASE.head
            and visits["definitions"] == 3
            and [r["definition_bindings"] for r in visits["releases"]] == [4, 2]
            and all(
                r["unchanged_tables"] == RELEASE.tables + len(r["extension_tables"])
                and r["replayed"]
                and r["extension_tables"]
                == [
                    "ext.ext_etu_fees_v1",
                    "ext.ext_etu_places_v1",
                    "ext.ext_etu_plan_v1",
                ]
                for r in visits["releases"]
            ),
            "Incomplete extension registration or replay",
        )
        self.info["registered_types"] = {
            "museum_bindings": 3,
            "joint_bindings": 12,
            "etu_bindings": 6,
        }
        for name in ("details", "resolution"):
            self.run(
                name,
                self.py,
                "-B",
                d / name / "check.py",
                "--corpus",
                a.tver,
                "--out",
                self.out / (name + ".json"),
                cwd=RC,
            )
        fixture = RESEARCH / "stage-07/input/fixture.json"
        for label, script, arguments, reference in (
            (
                "extension-s10",
                d / "s10/s10.py",
                ("-I", ["--product", self.p, "--fixture", fixture, "--tmp", self.tmp]),
                d / "s10/sample.json",
            ),
            (
                "candidate-s13",
                d / "s13/check.py",
                ("-I", ["--fixture", fixture, "--corpus", a.tver]),
                d / "s13/sample.json",
            ),
            (
                "tver-grid",
                d / "tver/check_grid.py",
                (None, ["--corpus", a.tver]),
                d / "tver/grid.json",
            ),
        ):
            flag, options = arguments
            report = self.out / (label + ".json")
            self.run(
                label,
                self.py,
                "-B",
                *([flag] if flag else []),
                script,
                *options,
                "--out",
                report,
            )
            need(read(report) == read(reference), "Unexpected result for " + label)
        controls = d / "tver-control"
        self.run(
            "tver-reads",
            self.py,
            "-B",
            controls / "compare.py",
            "--corpus",
            a.tver,
            "--out",
            self.out / "tver-agreement.json",
        )
        need(
            read(self.out / "tver-agreement.json") == read(controls / "agreement.json"),
            "Tver control drift",
        )
        self.run(
            "tver",
            self.py,
            "-B",
            d / "tver/run.py",
            "--corpus",
            a.tver,
            "--out",
            self.out / "tver.json",
        )
        self.run(
            "tver-ui",
            self.py,
            "-B",
            controls / "application.py",
            "--corpus",
            a.tver,
            "--product",
            self.p,
            "--out",
            self.out / "tver-application",
            "--build",
        )

    def relations(self):
        self.run("relations", self.py, "-B", RC / "relations/check.py", as_json=True)
        self.run(
            "editor", self.py, "-B", RC / "relations/editor.py", self.web, as_json=True
        )

        self.run(
            "ex09", self.py, "-B", RC / "relations/ex09.py", self.web, as_json=True
        )

    def studio(self):
        path = self.out / "private-studio"
        studio = path / PYTHON
        self.run("studio-env", "uv", "venv", "--python", "3.11", path)
        self.run(
            "studio-install",
            "uv",
            "pip",
            "install",
            "--python",
            studio,
            "--require-hashes",
            "-r",
            self.server / "services/sqladmin/requirements.txt",
        )
        self.run(
            "studio-httpx",
            "uv",
            "pip",
            "install",
            "--python",
            studio,
            "--require-hashes",
            "--no-deps",
            "-r",
            RC / "api/studio-httpx.txt",
        )
        self.run("studio-pins", "uv", "pip", "check", "--python", studio)
        self.run(
            "site-text", studio, "-B", RC / "api/studio.py", "--backend", self.server
        )
        self.run(
            "sqladmin-deps",
            "uv",
            "pip",
            "install",
            "--python",
            studio,
            "--no-deps",
            "--require-hashes",
            "-r",
            RC / "api/studio-db2.txt",
        )
        self.run(
            "sqladmin-sdk",
            "uv",
            "pip",
            "install",
            "--python",
            studio,
            "--no-deps",
            self.archive,
        )
        self.run("sqladmin-pins", "uv", "pip", "check", "--python", studio)
        self.run(
            "sqladmin-live",
            self.py,
            "-B",
            RC / "api/sqladmin_live.py",
            "--product",
            self.p,
            "--studio-python",
            studio,
            as_json=True,
        )
        need(
            read(self.out / "sqladmin-live.json")["status"] == "PASS",
            "SQLAdmin failure",
        )
        home = self.out / "private-home"
        sandbox = [self.py, "-B", "-m", "andromeda_db2.sandbox", "--home", home]
        try:
            self.run(
                "create", *sandbox, "init", "--product", self.p, "--research", RESEARCH
            )
            self.run("verify", *sandbox, "verify")
            self.run(
                "site-build",
                "npm",
                "run",
                "build",
                cwd=self.web,
                env={
                    "VITE_ANDROMEDA_DB2": "1",
                    "API_PROXY_TARGET": "http://127.0.0.1:8181",
                    "SEO_API_ORIGIN": "http://127.0.0.1:8181",
                },
            )
            self.run(
                "studio-browser",
                self.py,
                "-B",
                RC / "api/studio_browser.py",
                "--home",
                home,
                "--product",
                self.p,
                "--studio-python",
                studio,
            )
        finally:
            if (home / "private.json").exists():
                self.run("stop", *sandbox, "stop")

    def directus(self):
        self.run(
            "legacy-directus",
            self.py,
            "-B",
            RC / "api/legacy_directus/runtime.py",
            cwd=self.server,
            as_json=True,
        )
        self.run(
            "viewer", self.py, "-B", RC / "directus/test_viewer.py", cwd=self.server
        )
        self.run(
            "directus",
            self.py,
            "-B",
            RC / "directus/runtime.py",
            cwd=self.server,
            as_json=True,
        )

    def diagnostics(self):
        for folder in ["s15", "http_matrix"]:
            self.run(
                folder + "-check", self.py, "-B", RC / folder / "check.py", cwd=RESEARCH
            )

    def lifecycle(self):
        self.run("lifecycle-check", self.py, "-B", RC / "lifecycle/check.py")
        self.run("lifecycle", self.py, "-B", RC / "lifecycle/run.py", as_json=True)

    def capacity(self):
        self.run("cost-check", self.py, "-B", RC / "cost/test_estimate.py")
        self.run("storage-check", self.py, "-B", RC / "cost/storage/test_matrix.py")
        sizes = (2, 5, 10, 30)
        for size in sizes:
            self.run(
                "scale-" + str(size),
                self.py,
                "-B",
                RC / "scale/bench.py",
                "--universities",
                size,
                "--repeats",
                "100",
                as_json=True,
            )
        self.run("batches", self.py, "-B", RC / "cost/measure.py", as_json=True)
        self.run(
            "estimate",
            self.py,
            "-B",
            RC / "cost/estimate.py",
            "--require-full",
            self.out / "batches.json",
            *[self.out / ("scale-" + str(n) + ".json") for n in sizes],
            as_json=True,
        )
        self.run("storage", self.py, "-B", RC / "cost/storage/matrix.py", as_json=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "product",
        "setup",
        "out",
        "corpus",
        "adm7",
        "adm10",
        "documents",
        "museum",
        "etu",
        "tver",
    ):
        parser.add_argument(
            "--" + name,
            type=lambda s: Path(s).resolve(),
            required=name in ("product", "setup", "out"),
        )
    parser.add_argument("--groups", type=int, choices=(1, 2, 3, 4), default=3)
    parser.add_argument(
        "--step",
        choices=(*CORE, *EXTRA, "core", "all"),
        action="append",
        help="Default demo. 'all' excludes the two multi-hour load runs.",
    )
    args = parser.parse_args()
    need(__debug__, "Do not disable assertions")
    selection = []
    for group in args.step or ["demo"]:
        selection.extend(
            CORE + EXTRA if group == "all" else CORE if group == "core" else (group,)
        )
    test = Acceptance(args)
    started = time.perf_counter()
    passed = False
    try:
        for step in dict.fromkeys(selection):
            getattr(test, step)()
            test.assert_checkout()
            test.info["steps"].append(step)
            test.save()
        passed = True
    finally:
        test.info.update(
            status=(
                "PARTIAL"
                if any(v != "PASS" for v in test.info["external_conditions"].values())
                else "PASS"
            )
            if passed
            else "FAIL",
            execution="PASS" if passed else "FAIL",
            seconds=round(time.perf_counter() - started, 3),
        )
        test.save()
    print(test.info["status"], ", ".join(test.info["steps"]))


if __name__ == "__main__":
    main()
