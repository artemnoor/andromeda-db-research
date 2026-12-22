"""Version-bound editorial decisions and a single checked evidence input."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from model import canonical, digest, validate_edition, verify_taxonomy

RULE = "curated-skill-and-scope-v4"
SHA = re.compile(r"[a-f0-9]{64}\Z")
ROOT = Path(__file__).resolve().parent


def revision_number(value, *, initial=False):
    if type(value) is not int or not (0 if initial else 1) <= value <= 2**63 - 1:
        raise ValueError("revision must be a signed 64-bit integer within range")
    return value


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def decision_key(claim, req):
    return digest([claim["plan"], claim["cohort"], claim["row"], req["role"], req["function"], req["locator"]])


def source_version(source):
    return {k: source.get(k) for k in ("id", "sha256", "edition", "cohort", "program", "publisher")}


def taxonomy_skill(taxonomy, code):
    categories = {c["code"]: c for c in taxonomy["categories"]}
    parents = []
    while code in categories:
        entry = categories[code]
        parents.append(entry)
        code = entry.get("parent")
    return {"id": taxonomy["id"], "version": taxonomy["version"], "lineage": parents}


def element_fingerprint(element):
    fields = ("locator", "title", "code", "observed_code_prefix", "scope", "choice", "choice_option",
              "terms", "kind", "block", "credits", "hours", "hour_unit", "included_marker", "source_sha256")
    return digest({key: element.get(key) for key in fields})


def basis(claim, req, sources, taxonomy):
    plan = sources[claim["plan"]]
    teaching = sources[claim["content"]]
    work = sources[req["document"]]
    extra = claim.get("corroboration")
    return {"rule": RULE, "plan": source_version(plan), "scope": plan["program"],
            "claim": claim, "teaching": source_version(teaching),
            "requirement": req, "work": source_version(work),
            "corroboration": {"citation": extra, "source": source_version(sources[extra["document"]])} if extra else None,
            "classification": taxonomy_skill(taxonomy, req["skill"])}


class ReviewedEvidence:
    """Canonical copy of a source snapshot. Missing bytes cannot support a current claim."""

    def __init__(self, links, sources, decisions, taxonomy, raw=None):
        data = json.loads(canonical({"links": links, "sources": sources, "decisions": decisions, "taxonomy": taxonomy}))
        self._data = data
        verify_taxonomy(data["taxonomy"])
        links, taxonomy = data["links"], data["taxonomy"]
        by_id = self._sources = {d["id"]: d for d in data["sources"]}
        if len(by_id) != len(sources):
            raise ValueError("duplicate document id")
        requirements = self._requirements = {digest(req): req for req in links["requirements"]}
        if len(requirements) != len(links["requirements"]):
            raise ValueError("duplicate exact requirement")
        self._candidates = defaultdict(lambda: defaultdict(list))
        self._availability = {}
        self._active = {}
        sequence = 0
        for event in data["decisions"]:
            current = revision_number(event["sequence"])
            if (current <= sequence or event["status"] not in {"accepted", "revoked"}
                    or not SHA.fullmatch(event["basis_sha256"]) or not event.get("review")):
                raise ValueError("invalid or duplicate decision event")
            previous = self._active.get(event["key"])
            if event["status"] == "revoked" and (previous is None or previous["status"] != "accepted"
                                                  or previous["basis_sha256"] != event["basis_sha256"]):
                raise ValueError("revocation must identify the active basis")
            sequence = current
            self._active[event["key"]] = event
        references = set()
        for req in requirements.values():
            if not req["locator"].strip() or not taxonomy_skill(taxonomy, req["skill"])["lineage"]:
                raise ValueError("requirement needs locator and a known skill")
            references.add(req["document"])
        for claim in links["teaching"]:
            req = requirements.get(claim["requirement_key"])
            if (req is None or (claim["role"], claim["function"], claim["skill"])
                    != (req["role"], req["function"], req["skill"])
                    or not claim["row"].strip() or not claim["content_locator"].strip()):
                raise ValueError("invalid exact requirement or evidence locator")
            content = by_id.get(claim["content"], {})
            if claim["content_sha256"] != content.get("sha256"):
                raise ValueError(f"{claim['content']}: declared digest disagrees with registry")
            extra = claim.get("corroboration")
            if extra and not extra["locator"].strip():
                raise ValueError("corroborating locator missing")
            documents = [claim["plan"], claim["content"], req["document"]]
            if extra:
                documents.append(extra["document"])
            references.update(documents)
            if set(documents) - by_id.keys():
                raise ValueError("missing referenced document")
            key = decision_key(claim, req)
            material = basis(claim, req, by_id, taxonomy)
            self._candidates[claim["plan"], claim["cohort"]][claim["requirement_key"]].append(
                (key, material, tuple(documents)))
        for key in sorted(references):
            doc = by_id.get(key, {})
            if not SHA.fullmatch(doc.get("sha256") or ""):
                raise ValueError(f"unversioned evidence file {key}")
            filename = key + "." + doc["ext"]
            if Path(filename).name != filename or "\\" in filename or ":" in filename:
                raise ValueError("evidence filename must be local and flat")
            roots = raw if isinstance(raw, (tuple, list)) else (raw,)
            path = next((Path(p) / filename for p in roots if p is not None and (Path(p) / filename).is_file()), None)
            if path is not None and path.is_file():
                if sha256(path.read_bytes()).hexdigest() != doc["sha256"]:
                    raise ValueError(f"{key}: byte digest mismatch")
                self._availability[key] = "bytes_verified"
            else:
                self._availability[key] = "bytes_unavailable"
        self._requirement_inputs = {key: {
            "requirement": req, "work": source_version(by_id[req["document"]]),
            "classification": taxonomy_skill(taxonomy, req["skill"]), "rule": RULE,
        } for key, req in requirements.items()}

    @property
    def inputs(self):
        return json.loads(canonical(self._data))

    def _candidate_inputs(self, edition, key, elements):
        records = self._candidates.get((edition["document"], edition["cohort"]), {}).get(key, ())
        candidates = []
        for decision_id, chain, documents in records:
            claim = chain["claim"]
            element = elements.get(claim["row"])
            event = self._active.get(decision_id)
            row_sha256 = element_fingerprint(element) if element else None
            scope_matches = (edition["program"] == chain["scope"]
                             and edition.get("source_sha256") == chain["plan"]["sha256"]
                             and chain["teaching"]["program"] == edition["program"]
                             and str(chain["teaching"]["cohort"]) == str(edition["cohort"])
                             and (not chain["corroboration"] or
                                  (chain["corroboration"]["source"]["program"] == edition["program"]
                                   and str(chain["corroboration"]["source"]["cohort"]) == str(edition["cohort"]))))
            candidates.append({"chain": chain, "decision_id": decision_id, "event": event,
                "availability": {d: self._availability[d] for d in documents}, "scope_matches": scope_matches,
                "row_sha256": row_sha256,
                "element": {k: element.get(k) for k in ("locator", "title", "code", "scope", "choice", "choice_option")}
                           | {"semesters": [t["semester"] for t in element["terms"]]} if element else None})
        return candidates

    def requirement_dependencies(self):
        return {key: digest(inputs) for key, inputs in self._requirement_inputs.items()}

    def candidate_dependencies(self, edition):
        groups = self._candidates.get((edition["document"], edition["cohort"]), {})
        elements = {r["locator"]: r for r in edition["elements"]} if groups else {}
        return {key: digest(self._candidate_inputs(edition, key, elements))
                for key in groups}

    def pair_inputs(self, edition, key):
        """Actual dependencies of one pair, including missing and revoked grounds."""
        groups = self._candidates.get((edition["document"], edition["cohort"]), {})
        elements = {r["locator"]: r for r in edition["elements"]} if key in groups else {}
        return json.loads(canonical({
            "program": edition["program"], "cohort": edition["cohort"], "edition": edition["id"],
            **self._requirement_inputs[key], "candidates": self._candidate_inputs(edition, key, elements),
        }))

    def evaluate_pair(self, edition, key):
        values = self.pair_inputs(edition, key)
        output = []
        for candidate in values["candidates"] or [None]:
            p = None if candidate is None else candidate["chain"]["claim"]
            element = None if candidate is None else candidate["element"]
            state = "absent"
            if candidate:
                event = candidate["event"]
                if not element:
                    state = "absent"
                elif not candidate["scope_matches"] or element["title"] != p["title"]:
                    state = "scope_mismatch"
                elif event and event["status"] == "revoked":
                    state = "revoked"
                elif (not event or event["basis_sha256"] != digest(candidate["chain"])
                      or event.get("row_sha256") != candidate["row_sha256"]):
                    state = "review_required"
                elif "bytes_unavailable" in candidate["availability"].values():
                    state = "unverified_source"
                elif p["decision"] == "support_partial" and p["outcome"].strip():
                    state = "reasoned"
                elif p["decision"] in {"rejected", "hypothesis", "contradiction"}:
                    state = p["decision"]
            result = {k: values[k] for k in ("program", "cohort", "edition", "requirement", "rule")}
            result.update(state=state, plan_row=element["locator"] if element else None, content=p,
                          basis=candidate, classification=values["classification"])
            if element:
                result.update({k: element[k] for k in ("scope", "choice", "semesters")})
            output.append(dict(result, identity=digest(result)))
        return json.loads(canonical(output))

    def pairs(self, editions):
        for edition, _ in editions:
            validate_edition(edition)
            for key in self._requirements:
                yield (edition["id"], key), edition

    def evaluate(self, edition):
        return [v for (identity, key), ed in self.pairs([(edition, ())])
                for v in self.evaluate_pair(ed, key)]


def load_reviewed(raw, sources, control=False, addition=False):
    links = read(ROOT / "data/career.json")
    if control:
        links["teaching"] += read(ROOT / "data/control-career.json")
    if addition:
        links["teaching"] += read(ROOT / "remediation/holdout-career.json")
    decisions = read(ROOT / "remediation/decisions.json")
    if addition:
        decisions += read(ROOT / "remediation/holdout-decisions.json")
    return ReviewedEvidence(links, sources, decisions, read(ROOT / "remediation/skills.json"), raw)
