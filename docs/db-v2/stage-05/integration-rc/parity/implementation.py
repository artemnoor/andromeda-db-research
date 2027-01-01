"""Independent, file-only check of the BMSTU recommendation input scope."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

PINS = {
    "universities": "3566b20c41116409fd66a8b16a35e6241fdafc58ac4c097cc57fbd52747ca053",
    "directions": "72288c051e0b662903d6fd823385d8c92dc056b75efcb8f5b7b2f937940974af",
    "departments": "10abbd29a41bf4f6e67f8010563eee03937b707b0b5bbe7c606ae6fa4f4e6922",
    "educational_programs": "bb80c9335e33a5f0072692836eb574d91a002286ab298451bbc39530cab0bf71",
    "admission_campaigns": "3be2d1e191d5ca2bee0a72f45e9bc066d4dbdd4d00a7a3aba8c3c62626c028b8",
    "program_offerings": "fbd7315407cf7fe80b4bc66f3ceccc6543339777a0448c6c41bab44cc964fc2a",
    "study_plans": "136e74bd5e75c4a60ee844705fcca5869843b1e072f418c571189a32023e87c1",
    "relationships": "aa6cf1699531dcd2c43de3c0d768801fe55031b3bdcc23b7a2d29904f84e5828",
    "curriculum_items": "888e1484a0f08ba0fda707f02106ab55d344a884a6502d11a0fb52bf178dd004",
}
PARSED = {"parsed_and_profile_identity_verified", "parsed_via_user_confirmed_catalog_link"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def rows(root, name):
    path = (root / f"{name}.jsonl").resolve()
    require(path.parent == root, "Unexpected input directory")
    content = path.read_bytes().replace(b"\r\n", b"\n")
    require(sha256(content).hexdigest() == PINS[name], f"Unverified input: {name}")
    seen = set()
    for line, raw in enumerate(content.splitlines(), 1):
        row = json.loads(raw)
        key = row["external_key"]
        require(key and key not in seen, f"Invalid key: {name}:{line}")
        seen.add(key)
        yield key, row


def assess(program, plan, offers):
    """Classify source candidates only. A compatible scope is not a decision."""
    if plan["status"] not in PARSED:
        return "unavailable_plan"
    exact = [o for o in offers if o.get("educational_program_key") == program["external_key"]]
    if not exact:
        return "no_program_offer"
    same_year = [o for o in exact if o["campaign_year"] == plan["start_year"]]
    if not same_year:
        return "different_year"
    if len(same_year) != 1:
        return "ambiguous"
    offer = same_year[0]
    if plan["duration"].removesuffix(".") != offer["study_duration_label"]:
        return "different_duration"
    if not offer.get("study_form") or program["campus_scope"] == "unverified":
        return "incomplete_scope"
    if (
        offer["study_form"] != plan["study_form"]
        or offer["campus_scope"] != program["campus_scope"]
    ):
        return "different_scope"
    return "candidate_only"


def check(product):
    root = (product / "backend/data/bmstu-2026/data").resolve()
    require(root.is_relative_to(product), "Unexpected input location")
    tables = {n: dict(rows(root, n)) for n in PINS if n != "curriculum_items"}
    programs = tables["educational_programs"]
    plans = tables["study_plans"]
    offers = tables["program_offerings"]
    links = list(tables["relationships"].values())
    (university,) = tables["universities"]
    for name in ("directions", "departments", "admission_campaigns"):
        require(all(x["university_key"] == university for x in tables[name].values()), name)
    for p in programs.values():
        require(
            p["department_key"] in tables["departments"]
            and p["direction_key"] in tables["directions"],
            "Program owner",
        )
    for relation, pairs in {
        "profile_has_profile_specific_curriculum": [
            (v["program_key"], k) for k, v in plans.items()
        ],
        "profile_belongs_to_direction": [(k, v["direction_key"]) for k, v in programs.items()],
        "profile_is_issued_by_department": [(k, v["department_key"]) for k, v in programs.items()],
    }.items():
        edges = [r for r in links if r["relation_type"] == relation]
        require(
            Counter((r["source_key"], r["target_key"]) for r in edges) == Counter(pairs), relation
        )
        require(
            all(r["source_sha256"] and r["source_artifact_key"] for r in edges), "Edge evidence"
        )
        if relation == "profile_has_profile_specific_curriculum":
            for edge in edges:
                plan = plans[edge["target_key"]]
                if plan["status"] in PARSED:
                    require(
                        edge["source_artifact_key"] in plan["source_artifact_keys"], "Plan artifact"
                    )
                    if plan.get("source_sha256"):
                        require(edge["source_sha256"] == plan["source_sha256"], "Plan digest")
    require(
        Counter(a["program_key"] for a in plans.values()) == Counter(programs.keys()),
        "Plan coverage",
    )
    direct = sum(
        (r["source_key"] in plans and r["target_key"] in offers)
        or (r["source_key"] in offers and r["target_key"] in plans)
        for r in links
    )
    require(direct == 0, "Review newly available direct links")

    by_program = defaultdict(list)
    for line, o in enumerate(offers.values(), 1):
        campaign = tables["admission_campaigns"][o["campaign_key"]]
        require(campaign["year"] == o["campaign_year"] == 2026, "Campaign scope")
        require(
            o["source_locator"] and o["source_sha256"] and o["source_artifact_key"],
            "Offering proof",
        )
        if not o.get("educational_program_key"):
            require(o["catalog_join_status"] == "unresolved", "Missing program")
            continue
        p = programs[o["educational_program_key"]]
        require(
            o["direction_key"] == p["direction_key"]
            and p["department_key"] in o["department_keys_in_document"]
            and set(o["department_keys_in_document"]) <= tables["departments"].keys(),
            "Offering owner",
        )
        by_program[p["external_key"]].append((line, o))

    items = Counter()
    evidence = Counter()
    for _, row in rows(root, "curriculum_items"):
        key = row["curriculum_key"]
        plan = plans[key]
        require(
            plan["status"] in PARSED
            and row["program_key"] == plan["program_key"]
            and row["education_year"] == plan["education_year"] == plan["start_year"]
            and row["form"] == plan["study_form"]
            and row["study_plan_url"] == plan["study_plan_url"],
            "Curriculum scope",
        )
        if row.get("source_sha256"):
            require(
                row["source_sha256"] == plan["source_sha256"]
                and row["source_artifact_key"] in plan["source_artifact_keys"],
                "Item proof",
            )
            evidence["item_digest_matches_plan"] += 1
        else:
            require(
                not row.get("source_artifact_key")
                and not plan.get("source_sha256")
                and plan["status"] == "parsed_via_user_confirmed_catalog_link",
                "Unknown proof",
            )
            evidence["no_item_digest"] += 1
        items[key] += 1

    results = Counter()
    flags = Counter()
    examples = defaultdict(list)
    synthetic = {}
    for line, (key, a) in enumerate(plans.items(), 1):
        p = programs[a["program_key"]]
        require(a["study_plan_url"] == p["study_plan_url"], "URL mismatch")
        require((a["status"] in PARSED) == (items[key] > 0), "Plan content")
        matches = by_program.get(a["program_key"], [])
        outcome = assess(p, a, [o for _, o in matches])
        results[outcome] += 1
        if outcome in {"different_year", "different_duration"}:
            examples[outcome].append(
                {"study_plans_line": line, "program_offerings_line": matches[0][0]}
            )
        if outcome in {
            "candidate_only",
            "incomplete_scope",
            "different_duration",
            "different_scope",
        }:
            offer = matches[0][1]
            flags["same_year"] += 1
            flags["unknown_form"] += not offer.get("study_form")
            flags["unknown_language"] += not offer.get("language")
            flags["unverified_campus"] += p["campus_scope"] == "unverified"
        if outcome == "candidate_only" and not synthetic:
            other = dict(offer, external_key="synthetic-second")
            wrong = dict(offer, educational_program_key="synthetic-other")
            synthetic = {
                "second_implementation": assess(p, a, [offer, other]),
                "reordered": assess(p, a, [other, offer]),
                "same_direction_and_department_only": assess(p, a, [wrong]),
            }
    require(
        synthetic
        == {
            "second_implementation": "ambiguous",
            "reordered": "ambiguous",
            "same_direction_and_department_only": "no_program_offer",
        },
        "Ambiguity",
    )
    require(
        results
        == {
            "candidate_only": 52,
            "different_duration": 2,
            "different_year": 2,
            "incomplete_scope": 45,
            "no_program_offer": 26,
            "unavailable_plan": 25,
        },
        "Unexpected source distribution",
    )
    require(
        len(programs) == 152
        and len(offers) == 127
        and len(by_program) == 106
        and sum(items.values()) == 14165,
        "Unexpected cardinality",
    )
    return {
        "invariant": "INV-CAR-001",
        "attribute": "ATT-076-04",
        "status": "PARTIAL",
        "source_check": "PASS",
        "sha256_lf": PINS,
        "real": {
            "programs": len(programs),
            "plans": len(plans),
            "profiles_with_curriculum": len(items),
            "plan_status": Counter(a["status"] for a in plans.values()),
            "curriculum_rows": sum(items.values()),
            "evidence": evidence,
            "unique_program_codes": len({p["code"] for p in programs.values()}),
            "unique_plan_urls": len({p["study_plan_url"] for p in programs.values()}),
            "offers": len(offers),
            "offers_without_program": sum(
                not o.get("educational_program_key") for o in offers.values()
            ),
            "offers_per_program": Counter(len(by_program.get(k, [])) for k in programs),
            "plan_offer_edges": direct,
            "outcomes": results,
            "overlapping_flags": flags,
            "source_lines": examples,
        },
        "synthetic": synthetic,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    print(json.dumps(check(parser.parse_args().product.resolve()), sort_keys=True, indent=2))
