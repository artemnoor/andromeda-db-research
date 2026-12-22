"""Recompute changed career pairs and verify them against a full rebuild."""
import argparse
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter

from career_evidence import ReviewedEvidence, decision_key
from lab import load, reviewed, source_file, write_json
from model import choice_rules, digest, route_query, source_adapter


def enumerate_pairs(pairs, ledger, requests):
    routes = {e["id"]: rows for e, rows in pairs}
    inputs = {id_: (request, choice_rules(routes[id_], source_adapter(routes[id_])))
              for id_, request in requests.items() if id_ in routes}
    targets = {}
    for pair, edition in ledger.pairs(pairs):
        route = requests.get(edition["id"])
        route_inputs = inputs.get(edition["id"])
        targets[pair] = (edition, routes[edition["id"]], route, digest([ledger.pair_inputs(edition, pair[1]), route_inputs]))
    return targets


def calculate(ledger, key, target):
    edition, rows, request, _ = target
    values = ledger.evaluate_pair(edition, key[1])
    return {"program": values, "route": route_query(edition, rows, values, request) if request is not None else None}


def rebuild(pairs, ledger, requests):
    return {key: calculate(ledger, key, inputs)
            for key, inputs in enumerate_pairs(pairs, ledger, requests).items()}


def as_records(view):
    return [{"key": pair, "value": view[pair]} for pair in sorted(view)]


def differences(previous, old_targets, new_targets):
    deleted = previous.keys() - new_targets.keys()
    recompute = {key for key, target in new_targets.items()
                 if key not in old_targets or target[-1] != old_targets[key][-1]}
    return recompute, deleted


def update(previous, new_targets, ledger, recompute, deleted):
    result = {key: v for key, v in previous.items() if key not in deleted and key not in recompute}
    result.update({key: calculate(ledger, key, new_targets[key]) for key in recompute})
    changed = {key for key in recompute if key not in previous or previous[key] != result[key]} | deleted
    return result, changed


def measurements(samples):
    return {k: {"median_ms": round(median(s[k] for s in samples), 4),
                "min_ms": round(min(s[k] for s in samples), 4),
                "max_ms": round(max(s[k] for s in samples), 4)} for k in samples[0]}


def trial(pairs, ledger, requests, initial, old_targets, output, repeat):
    samples = []
    for _ in range(repeat):
        start = perf_counter()
        targets = enumerate_pairs(pairs, ledger, requests)
        recomputed, deleted = differences(initial, old_targets, targets)
        discovered = perf_counter()
        result, changed = update(initial, targets, ledger, recomputed, deleted)
        computed = perf_counter()
        write_json(output, as_records(result))
        written = perf_counter()
        full = rebuild(pairs, ledger, requests)
        finished = perf_counter()
        if result != full:
            raise RuntimeError("incremental projection disagrees with full rebuild")
        samples.append(dict(detection=(discovered-start)*1000, recompute=(computed-discovered)*1000,
                            write=(written-computed)*1000, full_rebuild=(finished-written)*1000))
    def describe(keys):
        return [{"edition": key[0], "function": (result if key in result else initial)[key]["program"][0]
                 ["requirement"]["function"], "requirement": key[1]} for key in sorted(keys)]
    return dict(checked=len(targets.keys() | old_targets.keys()), recomputed=describe(recomputed), deleted=describe(deleted),
                changed=describe(changed), unchanged=len(result)-len(changed-deleted),
                repetitions=repeat, timings=measurements(samples), digest=digest(as_records(result)))


def selection(document, group, row):
    return {group: [next(r["locator"] for r in document if r["locator"].startswith(f"План!A{row}:"))]}


def run(pairs, ledger, raw, repeat=5, released=None):
    """Apply synthetic deltas to independently verified snapshots of actual plans and RPDs."""
    original = ledger.inputs
    rp, rp_rows = next((e,r) for e,r in pairs if e["document"] == "nn-rpis-plan-2025")
    group = "Б1.В.ДВ.02"
    requests = {rp["id"]: selection(rp_rows, group, 66)}
    old_targets = enumerate_pairs(pairs, ledger, requests)
    initial = {key: calculate(ledger, key, v) for key,v in old_targets.items()}
    if released is not None:
        reconstructed = {}
        for key,(edition, rows, request, _) in old_targets.items():
            snapshot = [p for p in released[key[0]] if digest(p["requirement"]) == key[1]]
            reconstructed[key] = {"program": snapshot, "route": route_query(edition, rows, snapshot, request)
                                  if request is not None else None}
        if reconstructed != initial:
            raise RuntimeError("initial career projection disagrees with stored Product release")
        initial = reconstructed
    old_digest = digest(as_records(initial))
    claims = original["links"]["teaching"]
    position = next(i for i, c in enumerate(claims) if c["content"] == "nn-pip-rpd-154")
    study = claims[position]
    work = next(r for r in original["links"]["requirements"] if digest(r) == study["requirement_key"])
    tests = {}
    with tempfile.TemporaryDirectory(prefix="stage0531-invalidation-") as scratch:
        directory = Path(scratch)

        def check(name, mutate=None, changed_pairs=pairs, selected=requests, fresh=None):
            data = deepcopy(original)
            if mutate is not None:
                mutate(data)
            started = perf_counter()
            snapshot = ReviewedEvidence(**data, raw=(fresh, raw))
            verification_ms = (perf_counter()-started)*1000
            tests[name] = trial(changed_pairs, snapshot, selected, initial, old_targets, directory/"projection.json", repeat)
            tests[name]["source_verification_ms"] = round(verification_ms, 4)

        def annotation(data):
            data["links"]["teaching"][position]["outcome"] += " [synthetic clarification]"
        check("one_annotation", annotation)

        def install_revision(doc):
            old = next(d for d in original["sources"] if d["id"] == doc)
            revision_folder = directory / doc
            revision_folder.mkdir()
            path = source_file(revision_folder, old)
            payload = source_file(raw, old).read_bytes() + b"\n"
            path.write_bytes(payload)
            updated = sha256(payload).hexdigest()

            def mutate(data):
                next(d for d in data["sources"] if d["id"] == doc)["sha256"] = updated
                for c in data["links"]["teaching"]:
                    if c["content"] == doc:
                        c["content_sha256"] = updated
            return mutate, revision_folder

        amendment, location = install_revision(study["content"])
        check("rpd_revision", amendment, fresh=location)
        amendment, location = install_revision(work["document"])
        check("labor_revision", amendment, fresh=location)
        alternate = work["document"] + "-synthetic-successor"
        alternative_folder = directory / alternate
        alternative_folder.mkdir()
        original_work = next(record for record in original["sources"] if record["id"] == work["document"])
        publication = dict(original_work, id=alternate, edition="synthetic alternative source identity")
        content = source_file(raw, original_work).read_bytes() + b"\n"
        publication["sha256"] = sha256(content).hexdigest()
        source_file(alternative_folder, publication).write_bytes(content)

        def change_work_identity(data):
            data["sources"].append(publication)
            keys = {}
            for requirement in data["links"]["requirements"]:
                if requirement["document"] == work["document"]:
                    old_key = digest(requirement)
                    requirement["document"] = alternate
                    keys[old_key] = digest(requirement)
            for claim in data["links"]["teaching"]:
                key = claim["requirement_key"]
                if key in keys:
                    claim["requirement_key"] = keys[key]

        check("replace_labor_document_identity", change_work_identity, fresh=alternative_folder)
        check("remove_teaching_claim", lambda data: data["links"]["teaching"].pop(position))
        omitted = deepcopy(original)
        omitted["links"]["teaching"].pop(position)
        missing_ledger = ReviewedEvidence(**omitted, raw=raw)
        missing_targets = enumerate_pairs(pairs, missing_ledger, requests)
        missing_view = {key: calculate(missing_ledger, key, v) for key,v in missing_targets.items()}
        tests["restore_observed_approved_claim"] = trial(pairs, ledger, requests, missing_view,
            missing_targets, directory/"projection.json", repeat)

        def add_claim(data):
            created = data["links"]["teaching"][position].copy()
            created["row"] = "synthetic:unobserved"
            data["links"]["teaching"].append(created)
        check("add_unobserved_teaching_claim", add_claim)
        check("remove_edition", changed_pairs=[(e,r) for e,r in pairs if e["document"] != study["plan"]])
        changed_pairs = deepcopy(pairs)
        changed = next(e for e,_ in changed_pairs if e["document"] == study["plan"] and e["cohort"] == study["cohort"])
        removed = next(r["id"] for r in changed["elements"] if r["locator"] == study["row"])
        changed["elements"] = [r for r in changed["elements"] if r["id"] != removed]
        changed["occurrences"] = [r for r in changed["occurrences"] if r["element"] != removed]
        check("remove_plan_item", changed_pairs=changed_pairs)
        check("route_option", selected={rp["id"]: selection(rp_rows, group, 67)})

        def revoke(data):
            events = data["decisions"]
            key = decision_key(study, work)
            previous = max((v for v in events if v["key"] == key), key=lambda v: v["sequence"])
            events.append(dict(previous, sequence=max(v["sequence"] for v in events)+1,
                               status="revoked", review="synthetic revocation"))
        check("decision_revocation", revoke)

        def reclassify(data):
            skill = next(c for c in data["taxonomy"]["categories"] if c["code"] == study["skill"])
            skill["parent"] = None
        check("real_classification_hierarchy", reclassify)
    if {r["function"] for r in tests["rpd_revision"]["changed"]} != {"В/03.4", "А/04.3"}:
        raise RuntimeError("shared RPD dependencies were lost")
    if digest(as_records(initial)) != old_digest:
        raise RuntimeError("historical projection changed")
    return dict(scope="synthetic deltas over actual sources", baseline_pairs=len(initial),
                original_digest=old_digest, baseline_read_from_postgres=released is not None, scenarios=tests)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--raw", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    write_json(args.out, run(load(args.raw, True), reviewed(args.raw, True), args.raw))
