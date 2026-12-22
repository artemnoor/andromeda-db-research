"""Normalize curriculum identities and evaluate scoped evidence without title joins."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def editions(program, document, observations):
    batches = defaultdict(list)
    for row in observations:
        batches[row["cohort"]].append(row)
    for year, rows in sorted(batches.items(), key=lambda pair: pair[0] or 0):
        cohort_basis = str(year) if year is not None else "unknown"
        series = f"{program['id']}:plan"
        implementation = f"{program['id']}:implementation"
        revision = f"{series}:{cohort_basis}:{document['sha256'][:16]}"
        elements, occurrence = [], []
        for ordinal, row in enumerate(rows, 1):
            if row["category"] != "item":
                continue
            element_id = f"{revision}:{row['locator']}"
            # Source-local identity is conservative. Text equality and curriculum
            # codes reused across versions do not create an inter-edition identity.
            discipline = f"{element_id}:discipline"
            element = dict(row, id=element_id, discipline=discipline,
                           identity_basis="source_locator", edition=revision, ordinal=ordinal,
                           block_id=f"{revision}:block:{row['block']}")
            elements.append(element)
            occurrence.extend(dict(t, edition=revision, element=element_id,
                                   discipline=discipline, block=element["block_id"],
                                   ordinal=f"{ordinal}:{t['semester']}", identity_status="source_local")
                              for t in row["terms"])
        mark_ambiguous(occurrence)
        status = "parsed" if elements else "outline" if rows[0]["category"] == "public_outline" else "unverified"
        result = dict(organization=program["organization"], program=program["id"],
                      implementation=implementation, plan=series, id=revision, cohort=year,
                      document=document["id"], source_sha256=document["sha256"],
                      status=status, elements=elements, occurrences=occurrence)
        validate_edition(result)
        yield result, rows


def mark_ambiguous(rows):
    counts = Counter((row["discipline"], row["semester"]) for row in rows)
    for row in rows:
        if counts[row["discipline"], row["semester"]] > 1:
            row["identity_status"] = "ambiguous"


def validate_edition(edition):
    rows = edition["occurrences"]
    if (edition["status"] == "parsed" and not rows) or (edition["status"] == "unavailable" and rows):
        raise ValueError("plan availability and occurrences disagree")
    elements = {r["id"]: r for r in edition["elements"]}
    if len(elements) != len(edition["elements"]):
        raise ValueError("duplicate element identity")
    ordinals = set()
    for row in rows:
        element = elements.get(row["element"])
        if (row["edition"] != edition["id"] or element is None
                or element["edition"] != edition["id"] or row["block"] != element["block_id"]
                or row["discipline"] != element["discipline"] or row["ordinal"] in ordinals):
            raise ValueError("occurrence outside its single edition or duplicate ordinal")
        if not row["controls"] and row["control_status"] != "unknown":
            raise ValueError("unknown control must be explicit")
        ordinals.add(row["ordinal"])
    groups = defaultdict(list)
    for row in rows:
        groups[row["discipline"], row["semester"]].append(row)
    if any(len(group) > 1 and not any(r["identity_status"] == "ambiguous" for r in group)
           for group in groups.values()):
        raise ValueError("unmarked occurrences with the same discipline and semester")


def choice_rules(rows, method):
    """Infer a local plan budget from the header and direct option records."""
    groups = defaultdict(list)
    for row in rows:
        if row.get("choice") and row.get("choice_option", row["code"]) == row["code"]:
            groups[row["choice"]].append(row)
    result = {}
    for header in (r for r in rows if r["category"] == "choice"):
        key = header["locator"] if method == "bmstu_pdf" else header["code"]
        options = groups.pop(key, [])
        budget = load_vector(header)
        known = (len(options) >= 2 and bool(budget[2])
                 and all(load_vector(r) == budget and r.get("term_basis") != "choice_slot" for r in options))
        result[key] = dict(minimum=1 if known else None, maximum=1 if known else None,
                           status="inferred_local_budget" if known else "unknown",
                           options=[o["locator"] for o in options], evidence=header["locator"])
    for key, options in groups.items():
        result[key] = dict(minimum=None, maximum=None, status="header_missing",
                           options=[o["locator"] for o in options], evidence=None)
    return result


def load_vector(row):
    return (row.get("credits"), row.get("hours"),
            tuple((t["semester"], t["quantities"]["credits"], t["quantities"]["hours"])
                  for t in row.get("terms", [])))

def possible_selection(rules, choices):
    if set(choices) - set(rules):
        return "invalid"
    unknown = False
    for key, selected in choices.items():
        rule = rules[key]
        if len(set(selected)) != len(selected) or set(selected) - set(rule["options"]):
            return "invalid"
        if rule["maximum"] is None:
            unknown = True
        elif not rule["minimum"] <= len(selected) <= rule["maximum"]:
            return "incompatible"
    # Local compatibility does not assert global compatibility or actual student choice.
    return "unknown" if unknown or set(choices) != set(rules) else "locally_compatible"


def baseline_totals(rows, adapter):
    """Sum the published accounting route exactly once, with separate bounds."""
    counted_source = adapter in {"plx", "rudn_pdf", "tsu_pdf"}
    rules = choice_rules(rows, adapter)
    terms = defaultdict(lambda: {"credits": [], "hours": []})
    totals = {"credits": [], "hours": []}
    excluded_unknown = []
    additional = []
    partial_hours = set()
    for row in rows:
        if row["category"] not in ({"item"} if counted_source else {"item", "choice"}):
            continue
        if row["scope"] == "optional":
            continue
        if row.get("accounting") == "additional_noncredit":
            additional.append({"locator": row["locator"], "hours": row["hours"]})
            continue
        if counted_source:
            if row["included_marker"] == "-":
                continue
            if row["included_marker"] != "+" or row.get("choice") and rules.get(row["choice"], {}).get("status") == "header_missing":
                excluded_unknown.append(row["locator"])
                continue
        elif row["category"] != "choice" and (row.get("choice") or row["scope"] not in {"mandatory", "plan_required"}):
            if not row.get("choice"):
                excluded_unknown.append(row["locator"])
            continue
        for key in totals:
            if row.get(key) is not None:
                totals[key].append(row[key])
        for t in row["terms"]:
            if t["quantities"]["hours"] is None and (t["quantities"]["credits"] is not None or row.get("hours")):
                partial_hours.add(t["semester"])
            for key, values in terms[t["semester"]].items():
                val = t["quantities"][key]
                if val is not None:
                    values.append(val)
    by_semester = {n: {k: sum(v) if v else None for k, v in metrics.items()} for n, metrics in sorted(terms.items())}
    hour_subtotals = {n: by_semester[n]["hours"] for n in sorted(partial_hours) if n in by_semester}
    for n in hour_subtotals:
        by_semester[n]["hours"] = None
    return dict(by_semester=by_semester, observed_hour_subtotals=hour_subtotals, plan_sum={k: sum(v) if v else None for k, v in totals.items()},
                basis="publisher_counted_markers" if counted_source else "leaf_items_and_published_slots",
                additional_noncredit=additional,
                unknown_groups=[k for k, r in rules.items() if r["maximum"] is None], unknown_items=excluded_unknown)

def compare_vectors(left, right):
    left_index = {r["code"]: r for r in left if r.get("code") and r["category"] == "item"}
    right_index = {r["code"]: r for r in right if r.get("code") and r["category"] == "item"}
    fields = ("title", "credits", "hours", "terms")
    return dict(added=sorted(right_index.keys()-left_index.keys()),
                removed=sorted(left_index.keys()-right_index.keys()),
                changed={k: [f for f in fields if left_index[k][f] != right_index[k][f]]
                         for k in sorted(left_index.keys() & right_index.keys())
                         if any(left_index[k][f] != right_index[k][f] for f in fields)})


def verify_taxonomy(taxonomy):
    categories = taxonomy["categories"]
    parent = {c["code"]: c.get("parent") for c in categories}
    if len(parent) != len(categories) or any(p and p not in parent for p in parent.values()):
        raise ValueError("duplicate category or parent outside version")
    for code in parent:
        seen = set()
        while code:
            if code in seen:
                raise ValueError("taxonomy cycle")
            seen.add(code)
            code = parent[code]


def classification(content, taxonomy, method, selected, status, decision=None):
    verify_taxonomy(taxonomy)
    if (status not in {"classified", "needs_review", "approved", "rejected"}
            or status in {"approved", "rejected"} and not decision):
        raise ValueError("invalid or undocumented review decision")
    if not selected or set(selected) - {c["code"] for c in taxonomy["categories"]}:
        raise ValueError("category not in classification version")
    inputs = dict(content=digest(content), taxonomy=digest(taxonomy), method=method)
    return dict(run=digest(inputs), inputs=inputs, categories=sorted(set(selected)),
                status=status, decision=decision)


VERIFIED_REVIEWS = {"author_source_checked", "independent_document_sample",
                    "independent_document_sample_with_scope_correction"}


def validate_career(links, sources):
    """Check all rule references against the pinned source register."""
    by_id = {d["id"]: d for d in sources}
    requirements = {digest(req): req for req in links["requirements"]}
    for req in requirements.values():
        if not by_id.get(req["document"], {}).get("sha256") or not req["locator"].strip():
            raise ValueError(f"unverified requirement {req['document']}")
    for row in links["teaching"]:
        content = by_id.get(row["content"], {})
        requirement = requirements.get(row["requirement_key"])
        if (not requirement or not row["content_locator"].strip() or not content.get("sha256")
                or row["content_sha256"] != content["sha256"]
                or (row["role"], row["function"]) != (requirement["role"], requirement["function"])):
            raise ValueError(f"invalid career evidence at {row['plan']}:{row['row']}")


def evaluate(edition, teaching, requirements, classification_version):
    """Return all rungs with provenance; emit a match only from checked content."""
    elements = {r["locator"]: r for r in edition["elements"]}
    output = []
    for req in requirements:
        candidates = [s for s in teaching if s.get("requirement_key") == digest(req)
                      and s["plan"] == edition["document"] and s["cohort"] == edition["cohort"]]
        for s in candidates or [None]:
            element = elements.get(s["row"]) if s else None
            expected = s and element and element["title"] == s["title"]
            if not expected:
                state = "absent"
            elif s.get("decision") in {"rejected", "hypothesis", "contradiction"}:
                state = s["decision"]
            elif (s.get("decision") == "support_partial" and s.get("skill") == req["skill"]
                  and s.get("outcome", "").strip() and s.get("content_locator", "").strip()
                  and s.get("content_sha256") and s.get("review") in VERIFIED_REVIEWS):
                state = "reasoned"
            else:
                state = "absent"
            result = dict(program=edition["program"], cohort=edition["cohort"], edition=edition["id"],
                          requirement=req, state=state,
                          plan_row=element["locator"] if element else None, content=s,
                          rule="curated-skill-and-scope-v2", category_version=classification_version)
            if element:
                result.update(scope=element["scope"], choice=element["choice"],
                              semesters=[t["semester"] for t in element["terms"]])
            output.append(dict(result, identity=digest(result)))
    return output


def project(editions_and_rows, teaching, requirements, classification_version):
    return [result for edition, _ in editions_and_rows
            for result in evaluate(edition, teaching, requirements, classification_version)]


def compare_editions(pairs):
    groups = defaultdict(list)
    for edition, rows in pairs:
        if edition["status"] == "parsed":
            groups[edition["program"]].append((edition, rows))
    return {f"{left[0]['program']}:{left[0]['cohort']}:{right[0]['cohort']}": compare_vectors(left[1], right[1])
            for group in groups.values() for left, right in combinations(sorted(group, key=lambda x:x[0]["cohort"]), 2)
            if left[0]["cohort"] != right[0]["cohort"] and left[1][0]["method"] == "openpyxl-plx-v1"}
