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
                                   ordinal=f"{ordinal}:{term_index}", identity_status="source_local")
                              for term_index, t in enumerate(row["terms"], 1))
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
    if len({r["locator"] for r in edition["elements"]}) != len(elements):
        raise ValueError("duplicate source locator")
    if any(element["edition"] != edition["id"] for element in elements.values()):
        raise ValueError("element outside its single edition")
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
        positive = any(isinstance(v, (int, float)) and v > 0
                       for v in (*budget[:2], *(v for _, c, h in budget[2] for v in (c, h))))
        known = (len(options) >= 2 and positive
                 and all(load_vector(r) == budget and r.get("term_basis") != "choice_slot" for r in options))
        if key in result:
            raise ValueError(f"duplicate choice group {key}")
        membership = {}
        for option in options:
            code = option.get("choice_option", option.get("code"))
            children = [r["locator"] for r in rows if r.get("choice") == key
                        and r.get("choice_option") == code and r["category"] == "item"] if code else []
            membership[option["locator"]] = sorted({option["locator"], *children})
        result[key] = dict(minimum=1 if known else None, maximum=1 if known else None,
                           status="inferred_local_budget" if known else "unknown",
                           options=[o["locator"] for o in options], evidence=header["locator"], membership=membership)
    for key, options in groups.items():
        result[key] = dict(minimum=None, maximum=None, status="header_missing",
                           options=[o["locator"] for o in options], evidence=None)
    return result


def load_vector(row):
    return (row.get("credits"), row.get("hours"),
            tuple((t["semester"], t["quantities"]["credits"], t["quantities"]["hours"])
                  for t in row.get("terms", [])))

def possible_selection(rules, choices, exclusions=()):
    if not isinstance(choices, dict) or set(choices) - set(rules):
        return "invalid"
    unknown = False
    selected_pairs = set()
    for key, selected in choices.items():
        rule = rules[key]
        if (not isinstance(selected, list) or not all(isinstance(v, str) for v in selected)
                or len(set(selected)) != len(selected) or set(selected) - set(rule["options"])):
            return "invalid"
        selected_pairs.update((key, loc) for loc in selected)
        if rule["maximum"] is None:
            unknown = True
        elif len(selected) > rule["maximum"] or len(selected) < rule["minimum"]:
            return "incompatible"
    if any(set(exclusion) <= selected_pairs for exclusion in exclusions):
        return "incompatible"
    return "unknown" if unknown or set(choices) != set(rules) else "locally_compatible"


def route_query(edition, rows, paths, request, exclusions=()):
    """Project evidence for a request without declaring student attainment."""
    if not isinstance(request, dict):
        raise ValueError("selection must be an object")
    if "selection" not in request:
        # Legacy file applies only inside a single explicit edition chosen by the caller.
        request = {"document": edition["document"], "cohort": edition["cohort"], "selection": request}
    for path in paths:
        if path.get("edition") != edition["id"]:
            raise ValueError("career projection outside the requested edition")
    method = source_adapter(rows)
    rules = choice_rules(rows, method)
    selected = request["selection"]
    right_scope = (request.get("document"), request.get("cohort")) == (edition["document"], edition["cohort"])
    if "edition" in request:
        right_scope = right_scope and request["edition"] == edition["id"]
    status = possible_selection(rules, selected, exclusions) if right_scope else "invalid_scope"
    result = {"status": status, "edition": edition["id"], "global_compatibility": "unverified",
              "career": [], "excluded": []}
    if status in {"invalid", "invalid_scope", "incompatible"}:
        return result
    for p in paths:
        group = p.get("choice")
        if not group:
            result["career"].append(dict(p, route_applicability="independent"))
            continue
        if group not in selected or group not in rules:
            result["career"].append(dict(p, route_applicability="undetermined", original_state=p["state"],
                                         state="conditional"))
            continue
        rule = rules[group]
        membership = rule.get("membership", {})
        included = {loc for option in selected[group] for loc in membership.get(option, [option])}
        if p["plan_row"] not in included:
            result["excluded"].append(p["identity"])
        else:
            result["career"].append(dict(p, route_applicability="selected_local" if rule["maximum"] is not None
                                         else "selected_unverified",
                                         original_state=p["state"], state=p["state"] if rule["maximum"] is not None
                                         else "conditional"))
    return result


ADAPTERS = {"openpyxl-plx-v1": "plx", "pdf-bmstu-grid-v1": "bmstu_pdf",
            "pdf-rudn-plx-v1": "rudn_pdf", "pdf-tusur-plan-v1": "tusur_pdf", "pdf-tsu-plx-v1": "tsu_pdf"}


def source_adapter(rows):
    method = rows[0]["method"]
    return ADAPTERS.get(method, method)


def quantity(data, key):
    value = data.get(key)
    state = data.get("quantity_states", {}).get(key, "known" if value is not None else "unknown")
    if state not in {"known", "unknown", "not_applicable", "unavailable"}:
        raise ValueError(f"invalid {key} state {state}")
    if (state == "known") != (value is not None):
        raise ValueError(f"{key} value disagrees with {state}")
    return state, value


def quantity_total(observations):
    states = Counter(s for s, _ in observations)
    known = [v for s, v in observations if s == "known"]
    subtotal = sum(known) if known else None
    incomplete = states["unknown"] or states["unavailable"]
    if incomplete:
        status = "partial" if known else "unavailable" if states["unavailable"] and not states["unknown"] else "unknown"
    else:
        status = "complete" if known else "not_applicable" if states["not_applicable"] else "unknown"
    return {"value": subtotal if status == "complete" else None, "known_subtotal": subtotal,
            "status": status, "observed_counts": dict(sorted(states.items()))}


def baseline_totals(rows, adapter):
    """Report one accounting route, with independent completeness per metric."""
    counted_source = adapter in {"plx", "rudn_pdf", "tsu_pdf", "tusur_pdf"}
    rules = choice_rules(rows, adapter)
    terms = defaultdict(lambda: {"credits": [], "hours": []})
    totals = {"credits": [], "hours": []}
    excluded_unknown = []
    additional = []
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
                excluded_unknown.append(row)
                continue
        elif row["category"] != "choice" and (row.get("choice") or row["scope"] not in {"mandatory", "plan_required"}):
            if not row.get("choice"):
                excluded_unknown.append(row)
            continue
        for key in totals:
            totals[key].append(quantity(row, key))
        for t in row["terms"]:
            for key, observations in terms[t["semester"]].items():
                observations.append(quantity(t["quantities"], key))
    for row in excluded_unknown:
        for observations in totals.values():
            observations.append(("unknown", None))
        for t in row["terms"]:
            for observations in terms[t["semester"]].values():
                observations.append(("unknown", None))
    plan_metrics = {key: quantity_total(obs) for key, obs in totals.items()}
    semester_metrics = {n: {key: quantity_total(obs) for key, obs in by_key.items()}
                        for n, by_key in sorted(terms.items())}
    return dict(by_semester={n: {k: m["value"] for k, m in by_key.items()}
                             for n, by_key in semester_metrics.items()},
                plan_sum={k: m["value"] for k, m in plan_metrics.items()}, plan_metrics=plan_metrics,
                semester_metrics=semester_metrics,
                basis="publisher_counted_markers" if counted_source else "leaf_items_and_published_slots",
                additional_noncredit=additional,
                unknown_groups=[k for k, r in rules.items() if r["maximum"] is None], unknown_items=[row["locator"] for row in excluded_unknown])


def observation_value(row, groups=None):
    # Compare observed content, never physical row coordinates or publisher file order.
    terms = sorted(((t["semester"], quantity(t["quantities"], "credits"), quantity(t["quantities"], "hours"),
                     sorted(c["label"] for c in t.get("controls", []))) for t in row.get("terms", [])),
                   key=canonical)
    return {**{k: row.get(k) for k in ("category", "code", "title", "kind", "block", "scope",
                                      "choice_option", "hour_unit", "term_basis", "included_marker", "accounting")},
            "choice": (groups or {}).get(row.get("choice"), row.get("choice")),
            "credits": row.get("credits"), "hours": row.get("hours"),
            "quantity_states": {key: quantity(row, key)[0] for key in ("credits", "hours")},
            "term_observations": terms}


def compare_vectors(left, right):
    """Compare multisets without asserting cross-edition identity."""
    def counts(rows):
        groups = {r["locator"]: {"block": r["block"], "title": r["title"]}
                  for r in rows if r.get("category") == "choice" and r.get("method") == "pdf-bmstu-grid-v1"}
        return Counter(canonical(observation_value(row, groups)) for row in rows
                       if row.get("category") in {"item", "choice", "option_bundle"})
    first, second = counts(left), counts(right)
    removed = [dict(json.loads(k), count=n) for k, n in sorted((first-second).items())]
    added = [dict(json.loads(k), count=n) for k, n in sorted((second-first).items())]
    candidates = []
    for i, a in enumerate(removed):
        for j, b in enumerate(added):
            if (a["category"] == b["category"] and
                ((a["code"] and a["code"] == b["code"]) or (a["title"] and a["title"] == b["title"]))):
                candidates.append((i, j))
    lr, rr = Counter(i for i, _ in candidates), Counter(j for _, j in candidates)
    first_occurrences = {canonical(json.loads(k)): v for k,v in first.items()}
    second_occurrences = {canonical(json.loads(k)): v for k,v in second.items()}
    def ambiguous(i,j):
        a,b = removed[i],added[j]
        return (lr[i] > 1 or rr[j] > 1 or
                first_occurrences[canonical({k:v for k,v in a.items() if k != "count"})] > 1 or
                second_occurrences[canonical({k:v for k,v in b.items() if k != "count"})] > 1)
    return dict(added=added, removed=removed, changed={},
                matching=[{"removed": i, "added": j, "status": "ambiguous"
                           if ambiguous(i,j)
                           else "candidate_unverified"} for i,j in candidates])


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


def evaluate(edition, reviewed):
    from career_evidence import ReviewedEvidence

    if not isinstance(reviewed, ReviewedEvidence):
        raise TypeError("evaluation requires checked evidence and versioned decisions")
    return reviewed.evaluate(edition)


def project(editions_and_rows, reviewed):
    from career_evidence import ReviewedEvidence

    if not isinstance(reviewed, ReviewedEvidence):
        raise TypeError("projection requires checked evidence and versioned decisions")
    return [result for edition, _ in editions_and_rows for result in reviewed.evaluate(edition)]


def compare_editions(pairs):
    groups = defaultdict(list)
    for edition, rows in pairs:
        if edition["status"] == "parsed":
            groups[edition["program"]].append((edition, rows))
    return {f"{left[0]['program']}:{left[0]['id']}:{right[0]['id']}": compare_vectors(left[1], right[1])
            for group in groups.values()
            for left, right in combinations(sorted(group, key=lambda x: (x[0]["cohort"] or 0, x[0]["id"])), 2)}
