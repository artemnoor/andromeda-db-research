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


def bundle_members(options, members):
    """Use a scoped explicit parent or an unambiguous publisher code hierarchy."""
    by_locator = {row["locator"]: row for row in members}
    direct = {row["locator"] for row in options}
    by_code = defaultdict(list)
    for row in members:
        if row.get("code"):
            by_code[row["code"]].append(row)

    membership = {option: {option} for option in direct}
    uncertain = set()
    for row in members:
        loc = row["locator"]
        if loc in direct or row["category"] != "item":
            continue
        child = row
        visited = {loc}
        while True:
            if "bundle_parent" in child:
                parent = by_locator.get(child["bundle_parent"])
                parents = [parent] if parent else []
            else:
                code = child.get("code") or ""
                prefix = code.rstrip(".").rpartition(".")[0]
                parents = []
                while prefix and not parents:
                    parents = by_code.get(prefix, []) + by_code.get(prefix + ".", [])
                    prefix = prefix.rpartition(".")[0]
                if not parents and child.get("choice_option"):
                    parents = by_code.get(child["choice_option"], [])
            if len(parents) != 1 or parents[0]["category"] != "option_bundle":
                uncertain.add(loc)
                break
            child = parents[0]
            parent = child["locator"]
            if parent in visited:
                uncertain.add(loc)
                break
            if parent in direct:
                membership[parent].add(loc)
                break
            visited.add(parent)
    return {option: sorted(locators) for option, locators in membership.items()}, sorted(uncertain)


def choice_rules(rows, method):
    """Infer a local plan budget from the header and direct option records."""
    scopes = {(r.get("document"), r.get("cohort"), r.get("organization"), r.get("source_sha256")) for r in rows}
    if len(scopes) > 1:
        raise ValueError("choice observations must belong to one publication and cohort")
    groups = defaultdict(list)
    for row in rows:
        if row.get("choice"):
            groups[row["choice"]].append(row)
    result = {}
    headers = {}
    for header in (r for r in rows if r["category"] == "choice"):
        key = header["locator"] if method == "bmstu_pdf" else header["code"]
        if key in headers:
            raise ValueError(f"duplicate choice group {key}")
        headers[key] = header
    for key in dict.fromkeys([*headers, *groups]):
        header = headers.get(key)
        members = groups.get(key, [])
        if len({r["locator"] for r in members}) != len(members):
            raise ValueError(f"duplicate locator in choice group {key}")
        options = [r for r in members if r["category"] in {"item", "option_bundle"}
                   and "bundle_parent" not in r
                   and (r.get("choice_role") == "direct" or r.get("choice_option", r["code"]) == r["code"])]
        membership, uncertain = bundle_members(options, members)
        known = False
        if header is not None:
            budget = load_vector(header)
            positive = any(isinstance(v, (int, float)) and v > 0
                           for v in (*budget[:2], *(v for _, c, h in budget[2] for v in (c, h))))
            known = (len(options) >= 2 and positive
                     and all(load_vector(r) == budget and r.get("term_basis") != "choice_slot" for r in options))
        result[key] = dict(minimum=1 if known else None, maximum=1 if known else None,
                           status="inferred_local_budget" if known else "header_missing" if header is None else "unknown",
                           options=[o["locator"] for o in options], evidence=header["locator"] if header else None,
                           membership=membership)
        if uncertain:
            result[key]["uncertain_membership"] = uncertain
    return result


def load_vector(row):
    return (row.get("credits"), row.get("hours"),
            tuple((t["semester"], t["quantities"]["credits"], t["quantities"]["hours"])
                  for t in row.get("terms", [])))

def possible_selection(rules, choices, exclusions=()):
    if not isinstance(choices, dict) or set(choices) - set(rules):
        return "invalid"
    for key, selected in choices.items():
        if (not isinstance(selected, list) or not all(isinstance(v, str) for v in selected)
                or len(set(selected)) != len(selected) or set(selected) - set(rules[key]["options"])):
            return "invalid"
    if any(rules[key]["maximum"] is not None
           and not rules[key]["minimum"] <= len(selected) <= rules[key]["maximum"]
           for key, selected in choices.items()):
        return "incompatible"
    selected_pairs = {(key, loc) for key, selected in choices.items() for loc in selected}
    if any(set(map(tuple, exclusion)) <= selected_pairs for exclusion in exclusions):
        return "incompatible"
    unknown = (set(choices) != set(rules)
               or any(rules[key]["maximum"] is None or rules[key].get("uncertain_membership") and selected
                      for key, selected in choices.items()))
    return "unknown" if unknown else "locally_compatible"


def route_constraints(edition, rules):
    result = []
    for rule in edition.get("compatibility", ()):
        if (rule.get("verdict") not in {"allow", "exclude"} or type(rule.get("synthetic")) is not bool
                or not all(isinstance(rule.get(k), str) and rule[k].strip()
                           for k in ("source", "locator", "decision"))
                or rule.get("edition") != edition["id"]):
            raise ValueError("invalid compatibility provenance or scope")
        members = rule.get("members", ())
        if (len(members) != 2 or any(len(m) != 2 or m[0] not in rules or m[1] not in rules[m[0]]["options"]
                                     for m in members) or members[0][0] == members[1][0]):
            raise ValueError("compatibility must relate direct options in distinct groups")
        result.append(dict(rule, members=sorted(map(list, members))))
    return sorted(result, key=canonical)


def route_query(edition, rows, paths, request, exclusions=()):
    """Project evidence for a request without declaring student attainment."""
    if not isinstance(request, dict):
        raise ValueError("selection must be an object")
    if "selection" not in request:
        # Legacy file applies only inside a single explicit edition chosen by the caller.
        request = {"document": edition["document"], "cohort": edition["cohort"], "selection": request}
    method = source_adapter(rows)
    rules = choice_rules(rows, method)
    selected = request["selection"]
    right_scope = (request.get("document"), request.get("cohort")) == (edition["document"], edition["cohort"])
    for key in ("edition", "organization", "program", "source_sha256"):
        if key in request:
            right_scope = right_scope and request[key] == edition[("id" if key == "edition" else key)]
    constraints = route_constraints(edition, rules)
    excluded_pairs = [*exclusions, *(r["members"] for r in constraints if r["verdict"] == "exclude")]
    status = possible_selection(rules, selected, excluded_pairs) if right_scope else "invalid_scope"
    result = {"status": status, "edition": edition["id"], "global_compatibility": "unverified",
              "career": [], "excluded": []}
    if constraints and status not in {"invalid", "invalid_scope"}:
        applicable = [r for r in constraints if all(loc in selected.get(group, ()) for group, loc in r["members"])]
        result["compatibility"] = applicable
        if any(r["verdict"] == "exclude" for r in applicable):
            result["global_compatibility"] = "known_conflict"
    if status in {"invalid", "invalid_scope", "incompatible"}:
        return result
    for p in paths:
        if p.get("edition") != edition["id"]:
            raise ValueError("career projection outside the requested edition")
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
        if selected[group] and p["plan_row"] in rule.get("uncertain_membership", ()):
            result["career"].append(dict(p, route_applicability="undetermined", original_state=p["state"],
                                         state="conditional"))
        elif p["plan_row"] not in included:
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
    terms = sorted(({
        "semester": t["semester"], "credits": quantity(t["quantities"], "credits"),
        "hours": quantity(t["quantities"], "hours"), "detail": {k: v for k, v in t["quantities"].items() if k not in ("credits", "hours", "quantity_states")},
        "quantity_states": t["quantities"].get("quantity_states", {}),
        "control_status": t.get("control_status"),
        "controls": sorted(({k: v for k, v in c.items() if k not in ("cell", "locator", "source_box")}
                            for c in t.get("controls", [])), key=canonical),
    } for t in row.get("terms", [])), key=canonical)
    return {**{k: row.get(k) for k in ("category", "code", "observed_code_prefix", "title", "kind", "block", "scope",
                                      "choice_option", "choice_role", "hour_unit", "term_basis", "included_marker", "accounting")},
            "choice": (groups or {}).get(row.get("choice"), row.get("choice")),
            "credits": row.get("credits"), "hours": row.get("hours"),
            "quantity_states": {key: quantity(row, key)[0] for key in ("credits", "hours")},
            "term_observations": terms,
            "quantity_detail": row.get("detail"), "availability": row.get("availability"),
            "competency_status": row.get("competency_status"),
            "competencies": sorted(row["competencies"]) if row.get("competencies") is not None else None}


def compare_vectors(left, right):
    """Compare multisets without asserting cross-edition identity."""
    def counts(rows):
        groups = {r["locator"]: {"block": r["block"], "title": r["title"]}
                  for r in rows if r.get("category") == "choice" and r.get("method") == "pdf-bmstu-grid-v1"}
        by_loc = {r["locator"]: r for r in rows}
        rules = choice_rules(rows, source_adapter(rows)) if rows and any(r.get("choice") for r in rows) and rows[0].get("method") else {}
        membership = {}
        for rule in rules.values():
            for option, members in rule["membership"].items():
                membership[option] = sorted((observation_value(by_loc[loc], groups) for loc in members if loc != option),
                                            key=canonical)
            if rule["evidence"] in by_loc:
                membership[rule["evidence"]] = {
                    "options": sorted((observation_value(by_loc[loc], groups) for loc in rule["options"]), key=canonical),
                    "minimum": rule["minimum"], "maximum": rule["maximum"],
                    "uncertain": sorted((observation_value(by_loc[loc], groups) for loc in rule.get("uncertain_membership", [])),
                                        key=canonical),
                }
        observations = Counter(canonical(observation_value(row, groups)) for row in rows
                               if row.get("category") in {"item", "choice", "option_bundle"})
        structures = Counter(canonical([observation_value(by_loc[loc], groups), value])
                             for loc, value in membership.items())
        for row in rows:
            if "bundle_parent" in row:
                parent = by_loc.get(row["bundle_parent"])
                edge = [observation_value(row, groups), observation_value(parent, groups) if parent else None]
                structures[canonical(["direct_parent", edge])] += 1
        return observations, structures

    (first, left_choices), (second, right_choices) = counts(left), counts(right)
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
    changes = {}
    if left_choices != right_choices:
        changes["choice_structure"] = {
            "added": [dict(value=json.loads(k), count=n) for k, n in sorted((right_choices-left_choices).items())],
            "removed": [dict(value=json.loads(k), count=n) for k, n in sorted((left_choices-right_choices).items())],
        }
    return dict(added=added, removed=removed, changed=changes,
                matching=[{"removed": i, "added": j, "status": "ambiguous"
                           if ambiguous(i,j)
                           else "candidate_unverified",
                           "differing_fields": sorted(k for k in removed[i].keys() | added[j].keys()
                                                      if k != "count" and removed[i].get(k) != added[j].get(k))}
                          for i,j in candidates])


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
