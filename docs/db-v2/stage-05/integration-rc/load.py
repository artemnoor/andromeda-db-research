"""Load the verified demo or originals via the installed native DB2 clients."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from runpy import run_path
from uuid import NAMESPACE_DNS, UUID, uuid5

from andromeda_api.application.compat_import import publish_bundle
from andromeda_db2.adapters import bmstu
from andromeda_db2.catalog_intake import AcademicBinder, QuarantinedExtract, canonical
from andromeda_db2.curriculum import BinarySource, CurriculumClient
from andromeda_db2.portal import Portal
from andromeda_db2.sandbox import Sandbox, need

HERE = Path(__file__).resolve().parent
RELEASE = run_path(str(HERE / "release_contract.py"))["RELEASE"]
LAB = HERE.parent / "05-03-01-curriculum-careers"
sys.path.insert(0, str(HERE / "data"))
from prepare import prepare


def owner(slug):
    if slug == "bm":
        return bmstu.BMSTU_ORGANIZATION_ID
    return str(uuid5(NAMESPACE_DNS, "rc." + slug + ".andromeda.test"))


def fixed(owner_id, label):
    return str(uuid5(UUID(owner_id), label))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def read_excerpt(curr, cards):
    """Eight option rows, one evidenced claim and no invented semester values."""
    source = json.loads((HERE / "excerpt.json").read_bytes())
    card = next(c for c in cards if c["id"] == "nn-rpis-2025")

    class OptionRows:
        version = "catalog-excerpt-v1"

        def parse(self, blob):
            value = json.loads(blob.payload)
            return [
                dict(
                    value["extract"],
                    implementation_version=card["implementation_version_id"],
                )
            ]

    def deliver(key, extract, adapter=None, scoped=False):
        meta = source["documents"][key]
        payload = canonical(
            {"extract": extract, "upstream_sha256": meta["sha256"]}
        ).encode("utf-8")
        wrapper = BinarySource(
            source_key=key,
            edition="excerpt/" + meta["edition"],
            publisher=meta["publisher"],
            origin=meta["url"],
            observed_at=datetime.fromisoformat(meta["retrieved_at"]),
            media_type="application/json",
            expected_sha256=hashlib.sha256(payload).hexdigest(),
            payload=payload,
            scope_plan=source["plan"]["plan"] if scoped else None,
            scope_cohort=source["plan"]["cohort"] if scoped else None,
        )
        receipt = curr.deliver("excerpt:" + key, wrapper, adapter)
        need(receipt["status"] == "accepted", "Excerpt registration failed")
        return receipt

    plan = deliver("nn-rpis-plan-2025", source["plan"], OptionRows())
    card["coverage"] = "excerpt"
    card["edition_id"] = plan["editions"][0]["id"]
    req = source["requirement"]
    claim = source["claim"]
    spec = deliver(req["document"], req)
    teaching = deliver("nn-rpis-rpd-54", claim, scoped=True)
    return [
        {
            "sequence": 1,
            "action": "accept",
            "kind": "requirement",
            "key": req["role"] + ":" + req["function"],
            "role": req["role"],
            "function": req["function"],
            "document": spec["document"],
            "locator": req["locator"],
            "statement": req["interpretation"],
            "review": "Public standard, attributed extract",
        },
        {
            "sequence": 2,
            "action": "accept",
            "kind": "claim",
            "key": claim["identity"],
            "requirement_sequence": 1,
            "edition": card["edition_id"],
            "plan_locator": claim["locator"],
            "document": teaching["document"],
            "locator": claim["content_locator"],
            "extent": "partial",
            "outcome": claim["outcome"],
            "review": claim["review"],
        },
    ]


class Originals:
    """Preserve the Stage 05.3.2 event scope. No synthetic exclusions enter this feed."""

    def __init__(self, raw, holdout):
        sys.path.insert(0, str(LAB))
        from lab import documents, load, programs, reviewed

        self.raw = raw
        self.holdout = holdout
        self.registered = {d["id"]: d for d in documents(True, True)}
        self.registry = programs(True, True)
        self.plans = [d for d in self.registered.values() if d.get("adapter")]
        self.corpus = load(
            raw, True, include={d["id"] for d in self.plans}, new_raw=holdout
        )
        self.ledger = reviewed(raw, True, holdout)

    def publish(self, slug, curr, cards):
        from lab import source_file
        from product_adapter import capture, normalize

        versions = defaultdict(dict)
        for card in cards:
            if card["coverage"] == "parsed":
                versions[card["program"]][card["cohort"]] = card[
                    "implementation_version_id"
                ]
        receipts = {}

        def register(key, adapter=None):
            if key not in receipts:
                meta = self.registered[key]
                root = self.holdout if meta.get("corpus") == "holdout" else self.raw
                blob = capture(source_file(root, meta), meta)
                result = curr.deliver(key, blob, adapter)
                need(
                    result["status"] == "accepted"
                    and result["sha256"] == meta["sha256"],
                    "Ineligible evidence " + key,
                )
                receipts[key] = result
            return receipts[key]

        for doc in self.plans:
            prog = doc["program"]
            if self.registry[prog]["organization"] != slug:
                continue

            # lab.load has just verified and parsed these same bytes once. Use
            # the same normalization as RegisteredPlanAdapter without a second
            # PDF/XLSX extraction. Re-check the captured bytes and key, even
            # when two publisher files happen to have identical contents.
            def build_adapter(metadata, bindings):
                class ReviewedPlan:
                    version = metadata["adapter"] + ":research-observations-v1"

                    def parse(adapter_self, source):
                        need(
                            source.source_key == metadata["id"]
                            and source.sha256 == metadata["sha256"],
                            "Source identity changed during import",
                        )
                        pairs = [
                            (e, obs)
                            for e, obs in self.corpus
                            if e["document"] == metadata["id"]
                        ]
                        need(
                            bool(pairs)
                            and all(e["cohort"] in bindings for e, _ in pairs),
                            "Missing academic binding",
                        )
                        return [
                            normalize(e, obs, bindings[e["cohort"]]) for e, obs in pairs
                        ]

                return ReviewedPlan()

            adapter = (
                None
                if doc["adapter"] == "itmo_grid"
                else build_adapter(doc, versions[prog])
            )
            register(doc["id"], adapter)
        if not receipts:
            return []
        for card in cards:
            if card["coverage"] == "parsed":
                doc = receipts[card["source"]["id"]]
                matches = [
                    e["id"]
                    for e in doc["editions"]
                    if e["cohort"] == card["cohort"]
                    and e["plan"] == card["program"] + ":plan"
                ]
                need(len(matches) == 1, "Ambiguous or missing plan binding")
                card["edition_id"] = matches[0]
        events = []
        positions = {}

        def req_key(req):
            return ":".join([req["role"], req["function"], req["locator"]])

        for requirement in self.ledger.inputs["links"]["requirements"]:
            key = req_key(requirement)
            need(key not in positions, "Repeated requirement identity")
            positions[key] = len(events) + 1
            events.append(
                {
                    "sequence": positions[key],
                    "action": "accept",
                    "kind": "requirement",
                    "key": key,
                    "role": requirement["role"],
                    "function": requirement["function"],
                    "document": register(requirement["document"])["document"],
                    "locator": requirement["locator"],
                    "statement": requirement["interpretation"],
                    "review": "Registered professional standard",
                }
            )
        for edition, _ in self.corpus:
            if edition["organization"] != slug:
                continue
            selected = next(
                (
                    e["id"]
                    for e in receipts[edition["document"]]["editions"]
                    if e["cohort"] == edition["cohort"]
                ),
                None,
            )
            if selected is None:
                continue
            for claim in self.ledger.evaluate(edition):
                if claim["state"] != "reasoned":
                    continue
                content = claim["content"]
                extra = content.get("corroboration")
                proof = (
                    {}
                    if not extra
                    else {
                        "corroboration_document": register(extra["document"])[
                            "document"
                        ],
                        "corroboration_locator": extra["locator"],
                    }
                )
                events.append(
                    dict(
                        sequence=len(events) + 1,
                        action="accept",
                        kind="claim",
                        key=claim["identity"],
                        requirement_sequence=positions[req_key(claim["requirement"])],
                        edition=selected,
                        plan_locator=claim["plan_row"],
                        document=register(content["content"])["document"],
                        locator=content["content_locator"],
                        extent="partial",
                        outcome=content["outcome"],
                        review=claim["basis"]["event"]["review"],
                        **proof,
                    )
                )

        return events


def academic(s, product, conns):
    tokens = s.local["tokens"]
    start = time.perf_counter()
    report = bmstu.import_academic_slice(
        product_root=product,
        importer_conn=conns["importer"],
        importer_token=tokens["importer"],
        editor_conn=conns["editor"],
        editor_token=tokens["editor"],
        reviewer_conn=conns["reviewer"],
        reviewer_token=tokens["reviewer"],
    )
    outcome = {"replayed": report["replayed"], "seconds": time.perf_counter() - start}
    if not report["replayed"]:
        with s.connect() as control:
            audit = bmstu.roundtrip_check(
                control, bmstu.BMSTU_ORGANIZATION_ID, bmstu.load_bundle(product), report
            )
        need(audit["ok"] and not audit["errors"], "Academic row reconciliation failed")
        outcome.update(
            checked=audit["checked"],
            counts=report["counts"],
            bundle=report["bundle_digest"],
        )
    return outcome


def publish_cards(s, conns, programs, originals):
    tokens = s.local["tokens"]
    published = {}
    head = None
    for slug in sorted({c["organization"] for c in programs}):
        started = time.perf_counter()
        o = owner(slug)

        def client(name, organization_id=o):
            return CurriculumClient(conns[name], tokens[name], organization_id)

        rows = [c for c in programs if c["organization"] == slug]
        binder = AcademicBinder(
            o, conns["importer"], conns["reviewer"], conns["editor"], tokens
        )
        if slug == "bm":
            # The bundle carries a long official name. Register the reviewed
            # local display designation before validating the existing owner.
            # Both evidence and the designation command have stable receipts.
            first = min(rows, key=lambda r: r["id"])
            observation, decision = binder.evidence(first)
            conns["editor"].execute(
                """SELECT core.add_designation(%s,%s,'organization',%s,%s,
                'short','ru',NULL,NULL,false,false,'active',NULL,%s,%s,%s)""",
                (
                    tokens["editor"],
                    o,
                    o,
                    first["university"],
                    observation,
                    decision,
                    "rc:short:" + str(observation),
                ),
            )
        try:
            cards = binder.bind(rows, existing_owner=slug == "bm")
        except QuarantinedExtract as error:
            raise RuntimeError(f"Quarantine {slug}: {error.receipt['issue']}") from None
        if originals is not None:
            events = originals.publish(slug, client("importer"), cards)
        elif slug == "nn":
            events = read_excerpt(client("importer"), cards)
        else:
            events = []
        if events:
            base = client("reader").answer(plan="bootstrap")["revision"]
            decision = client("reviewer").edit_catalog(base, events)
            need(decision["status"] == "accepted", "Concurrent curriculum change")
            activated = client("editor").publish(decision["revision"])
            need("release" in activated, "Curriculum activation failed")
            for c in cards:
                if c.get("edition_id"):
                    c["curriculum_release"] = activated["release"]
        batch = fixed(o, "delivery:" + digest(cards))
        staged = Portal(conns["importer"], tokens["importer"]).stage(o, batch, cards)
        need(
            staged["issue"] is None, "Quarantine " + slug + ": " + str(staged["issue"])
        )
        review = Portal(conns["reviewer"], tokens["reviewer"]).review(
            o,
            batch,
            staged["sha256"],
            "Reconcile sources, cohort, programme and accessible plan version",
        )
        release = Portal(conns["editor"], tokens["editor"]).install(
            o, batch, head, fixed(o, "install:" + batch)
        )
        head = release["release_id"]
        published[slug] = {
            "seconds": time.perf_counter() - started,
            "delivery": batch,
            "sha256": staged["sha256"],
            "decision": review,
            "release_id": head,
            "manifest": release["manifest_sha256"],
            "replayed": release["replayed"],
            "cards": len(cards),
            "editions": sum("edition_id" in c for c in cards),
            "events": len(events),
        }
        print(
            "catalogue",
            slug,
            "entries",
            len(cards),
            "replay",
            release["replayed"],
            flush=True,
        )
    return published


def load(s, product, raw=None, holdout=None):
    s.verify()
    prepared = prepare(raw, holdout)
    programs = prepared["programs"]
    owners = {owner(c["organization"]) for c in programs}
    if not s.local["tokens"]:
        s.provision(owners)
    tokens = s.local["tokens"]
    result = {
        "mode": prepared["mode"],
        "manifest": digest(prepared),
        "cards": len(programs),
    }
    with ExitStack() as stack:
        conns = {
            k: stack.enter_context(s.connect(k, autocommit=True))
            for k in ("importer", "reviewer", "editor", "reader")
        }
        result["academic"] = academic(s, product, conns)
        if s.schema() == "0023_adm_disclosure":
            return result
        if s.schema() == "0024_curriculum":
            o = owner("nn")
            mini = prepare()["programs"]
            bound = AcademicBinder(
                o, conns["importer"], conns["reviewer"], conns["editor"], tokens
            ).bind([c for c in mini if c["organization"] == "nn"])
            journal = read_excerpt(
                CurriculumClient(conns["importer"], tokens["importer"], o), bound
            )
            current = CurriculumClient(conns["reader"], tokens["reader"], o).answer(
                plan="bootstrap"
            )
            decision = CurriculumClient(
                conns["reviewer"], tokens["reviewer"], o
            ).edit_catalog(current["revision"], journal)
            result["curriculum"] = CurriculumClient(
                conns["editor"], tokens["editor"], o
            ).publish(decision["revision"])
            return result
        need(s.schema() == RELEASE.head, "Unknown application schema")
        start = time.perf_counter()
        result["v1"] = publish_bundle(
            s.dsn("importer"), product / "backend/data/bmstu-2026"
        )
        result["compat_seconds"] = time.perf_counter() - start
        start = time.perf_counter()
        originals = None if raw is None else Originals(raw, holdout)
        result["parse_seconds"] = time.perf_counter() - start
        result["v2"] = publish_cards(s, conns, programs, originals)
    active = s.portal().catalog()
    result["release_id"] = active["release_id"]
    result["visible"] = len(active["items"])
    if not any(x["replayed"] for x in result["v2"].values()):
        need(len(programs) == result["visible"], "Unexpected published count")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    state = Sandbox(args.home)
    report = load(state, args.product.resolve(), args.raw, args.holdout)
    args.out.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print("loaded", report["mode"], report["cards"])
