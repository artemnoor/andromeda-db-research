# -*- coding: utf-8 -*-
"""Reference evaluator for ADM-012/013/014 requirement trees and exceptions."""
from __future__ import annotations

from typing import Any


class RuleTreeError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


def _node_id(n: dict) -> str:
    return n.get("node_id") or n.get("id")


def validate_tree(rule_set: dict, nodes: list[dict]) -> str:
    """Validate a single requirement tree; returns root node id."""
    by_id = {}
    for n in nodes:
        nid = _node_id(n)
        if not nid:
            raise RuleTreeError("TREE_NODE_NO_ID", "node without id")
        if nid in by_id:
            raise RuleTreeError("TREE_DUPLICATE_NODE", f"{nid}")
        by_id[nid] = n
    children: dict[str, list[dict]] = {nid: [] for nid in by_id}
    roots = []
    for nid, n in by_id.items():
        parent = n.get("parent_node_ref")
        if parent:
            if parent not in by_id:
                raise RuleTreeError("TREE_UNKNOWN_PARENT", f"{nid} -> {parent}")
            children[parent].append(n)
        else:
            roots.append(nid)
    if len(roots) != 1:
        raise RuleTreeError("TREE_ROOT_COUNT", f"expected 1 root, got {len(roots)}: {roots}")
    root = roots[0]
    if rule_set.get("root_node_ref") and rule_set["root_node_ref"] != root:
        raise RuleTreeError("TREE_ROOT_MISMATCH", f"rule set root {rule_set['root_node_ref']} != {root}")
    # cycle detection / parent chain
    for nid in by_id:
        seen = set()
        cur = nid
        while cur:
            if cur in seen:
                raise RuleTreeError("TREE_CYCLE", f"cycle at {cur}")
            seen.add(cur)
            cur = by_id[cur].get("parent_node_ref")
    # node shapes and ordinals
    for nid, n in by_id.items():
        kids = children.get(nid, [])
        ordinals = [k.get("ordinal") for k in kids if k.get("ordinal") is not None]
        if len(ordinals) != len(set(ordinals)):
            raise RuleTreeError("TREE_SIBLING_ORDINAL", f"duplicate sibling ordinal under {nid}")
        kind = n.get("node_kind")
        if kind == "operator":
            if n.get("operator") not in {"AND", "OR", "AT_LEAST"}:
                raise RuleTreeError("TREE_OPERATOR_KIND", f"{nid}: bad operator {n.get('operator')}")
            if n.get("exam_ref") is not None or n.get("minimum_score") is not None:
                raise RuleTreeError("TREE_NODE_SHAPE", f"{nid}: operator cannot carry exam/minimum_score")
            if not kids:
                raise RuleTreeError("TREE_EMPTY_OPERATOR", f"{nid}: operator without children")
            if n.get("operator") == "AT_LEAST":
                mc = n.get("min_count")
                if not isinstance(mc, int) or isinstance(mc, bool) or mc < 1 or mc > len(kids):
                    raise RuleTreeError("TREE_AT_LEAST_RANGE", f"{nid}: min_count {mc} not in 1..{len(kids)}")
        elif kind == "exam":
            if not n.get("exam_ref"):
                raise RuleTreeError("TREE_EXAM_REF", f"{nid}: missing exam_ref")
            if n.get("operator") is not None or n.get("min_count") is not None:
                raise RuleTreeError("TREE_NODE_SHAPE", f"{nid}: exam cannot carry operator/min_count")
            if kids:
                raise RuleTreeError("TREE_EXAM_CHILDREN", f"{nid}: exam cannot have children")
        elif kind == "achievement":
            if not n.get("achievement_rule_ref"):
                raise RuleTreeError("TREE_ACHIEVEMENT_REF", f"{nid}: missing achievement_rule_ref")
            if n.get("operator") is not None or n.get("min_count") is not None or n.get("exam_ref") is not None:
                raise RuleTreeError("TREE_NODE_SHAPE", f"{nid}: achievement cannot carry operator/exam/min_count")
            if kids:
                raise RuleTreeError("TREE_ACHIEVEMENT_CHILDREN", f"{nid}: achievement cannot have children")
        else:
            raise RuleTreeError("TREE_NODE_KIND", f"{nid}: unknown node_kind {kind}")
    return root


def _condition_met(condition: Any, ctx: dict) -> bool | None:
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    if isinstance(condition, str):
        if condition in ctx.get("conditions", {}):
            return bool(ctx["conditions"][condition])
        return None  # an unknown condition name is not false
    if isinstance(condition, dict):
        if "fact" in condition:
            val = ctx.get("conditions", {}).get(condition["fact"], None)
            if val is None:
                return None
            if "equals" in condition:
                return val == condition["equals"]
            return bool(val)
        if "all" in condition:
            vals = [_condition_met(c, ctx) for c in condition["all"]]
            if any(v is False for v in vals):
                return False
            return True if all(v is True for v in vals) else None
        if "any" in condition:
            vals = [_condition_met(c, ctx) for c in condition["any"]]
            if any(v is True for v in vals):
                return True
            return False if all(v is False for v in vals) else None
    return None


def _applicable_exceptions(rule_set: dict, exceptions: list[dict], ctx: dict) -> tuple[list[dict], str | None]:
    applic = []
    for ex in exceptions:
        if ex.get("rule_set_ref") != rule_set.get("rule_set_ref", rule_set.get("id")):
            continue
        cat = ex.get("applicant_category_ref")
        if cat and cat != ctx.get("category") and cat != "*":
            continue
        if ex.get("exception_kind") == "add_condition":
            # condition_expression is the condition ADDED by the exception, not
            # an eligibility condition for applying it.
            applic.append(ex)
            continue
        cond = _condition_met(ex.get("condition_expression"), ctx)
        if cond is None:
            return [], f"exception_condition_unknown:{ex.get('id')}"
        if cond:
            applic.append(ex)
    applic.sort(key=lambda x: (-int(x.get("priority", 0)), str(x.get("id"))))
    if applic:
        top = int(applic[0].get("priority", 0))
        tied = [x for x in applic if int(x.get("priority", 0)) == top]
        if len(tied) > 1:
            return [], "exception_priority_tie"
        # Only the highest applicable priority tier is authoritative.  Lower
        # tiers must not overwrite a higher-priority exception.
        return [applic[0]], None
    return [], None


def evaluate_rule_set(rule_set: dict, nodes: list[dict], applicant: dict | None = None, exceptions: list[dict] | None = None) -> dict:
    """Evaluate a rule set against an applicant.

    applicant keys: category, exam_scores {exam_ref: score}, facts {node_id: {"status","score"}},
    conditions {name: bool}.
    Returns dict with status eligible|not_eligible|exception_applied|indeterminate,
    eligible bool|None, base_status, applied_exceptions, trace, reasons.
    """
    exceptions = exceptions or []
    applicant = applicant or {}
    rs_key = rule_set.get("rule_set_ref") or rule_set.get("id")
    nodes = [n for n in nodes if not n.get("rule_set_ref") or n.get("rule_set_ref") == rs_key]
    if rule_set.get("status") not in {"published", "active"}:
        return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [], "trace": [], "reasons": [f"rule_set_not_published:{rule_set.get('status')}"]}
    try:
        root = validate_tree(rule_set, nodes)
    except RuleTreeError as e:
        return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [], "trace": [], "reasons": [e.code]}

    ctx = {
        "category": applicant.get("category"),
        "exam_scores": applicant.get("exam_scores", {}),
        "facts": applicant.get("facts", {}),
        "conditions": applicant.get("conditions", {}),
        "achievements": applicant.get("achievements", {}),
    }
    by_id = {_node_id(n): n for n in nodes}
    children: dict[str, list[dict]] = {nid: [] for nid in by_id}
    for n in nodes:
        if n.get("parent_node_ref"):
            children[n["parent_node_ref"]].append(n)
    for k in children:
        children[k].sort(key=lambda x: (x.get("ordinal", 0), _node_id(x)))

    applicable, ex_reason = _applicable_exceptions(rule_set, exceptions, ctx)
    if ex_reason:
        return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [x.get("id") for x in applicable], "trace": [], "reasons": [ex_reason]}

    waived: set[str] = set()
    min_override: dict[str, float] = {}
    replacements: dict[str, Any] = {}
    added_conditions: list[tuple[str, Any]] = []
    notes: list[str] = []
    for ex in applicable:
        kind = ex.get("exception_kind")
        target = ex.get("target_node_ref")
        notes.append(f"{ex.get('id')}:{kind}")
        if kind == "waive":
            if not target or target not in by_id:
                return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [ex.get("id")], "trace": [], "reasons": ["waive_without_valid_target"]}
            waived.add(target)
        elif kind == "lower_minimum":
            if not target or target not in by_id:
                return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [ex.get("id")], "trace": [], "reasons": ["lower_without_valid_target"]}
            new_min = ex.get("new_minimum_score", ex.get("minimum_score"))
            if new_min is None:
                return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [ex.get("id")], "trace": [], "reasons": ["lower_minimum_missing_value"]}
            min_override[target] = float(new_min)
        elif kind == "replace":
            if not target or target not in by_id:
                return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [ex.get("id")], "trace": [], "reasons": ["replace_without_valid_target"]}
            replacements[target] = ex.get("replacement")
        elif kind == "add_condition":
            added_conditions.append((ex.get("id"), ex.get("condition_expression")))
        elif kind == "separate_competition":
            # separate competition does not change the base eligibility; recorded as applied note
            pass
        else:
            return {"status": "indeterminate", "eligible": None, "base_status": None, "applied_exceptions": [ex.get("id")], "trace": [], "reasons": [f"unknown_exception_kind:{kind}"]}

    trace: list[dict] = []

    def eval_node(nid: str) -> str:
        n = by_id[nid]
        if nid in waived:
            trace.append({"node": nid, "result": "met", "reason": "waived"})
            return "met"
        if nid in replacements:
            rep = replacements[nid]
            res = _eval_replacement(rep, ctx, trace, nid)
            trace.append({"node": nid, "result": res, "reason": "replaced"})
            return res
        if n.get("node_kind") == "achievement":
            rule = n.get("achievement_rule_ref")
            v = ctx.get("achievements", {}).get(rule)
            if isinstance(v, dict):
                st = v.get("status")
                res = "met" if st == "met" else ("not_met" if st == "not_met" else "unknown")
            elif isinstance(v, bool):
                res = "met" if v else "not_met"
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                res = "met" if v > 0 else "not_met"
            else:
                res = "unknown"
            trace.append({"node": nid, "result": res, "reason": "achievement", "rule": rule})
            return res
        if n.get("node_kind") == "exam":
            if nid in ctx["facts"]:
                f = ctx["facts"][nid]
                if isinstance(f, dict) and f.get("status") in {"met", "not_met", "unknown", "not_applicable"}:
                    res = "unknown" if f["status"] in {"unknown", "not_applicable"} else f["status"]
                    if res == "unknown" and f.get("score") is not None:
                        res = _compare_score(f["score"], min_override.get(nid, n.get("minimum_score")))
                    trace.append({"node": nid, "result": res, "reason": "explicit_fact"})
                    return res
            exam = n.get("exam_ref")
            scores = ctx["exam_scores"]
            if exam not in scores:
                trace.append({"node": nid, "result": "unknown", "reason": "score_missing"})
                return "unknown"
            res = _compare_score(scores[exam], min_override.get(nid, n.get("minimum_score")))
            trace.append({"node": nid, "result": res, "reason": "score", "exam": exam, "score": scores[exam]})
            return res
        kids = children[nid]
        results = [eval_node(_node_id(k)) for k in kids]
        op = n.get("operator")
        if op == "AND":
            if "not_met" in results:
                res = "not_met"
            elif all(r == "met" for r in results):
                res = "met"
            else:
                res = "unknown"
        elif op == "OR":
            if any(r == "met" for r in results):
                res = "met"
            elif all(r == "not_met" for r in results):
                res = "not_met"
            else:
                res = "unknown"
        elif op == "AT_LEAST":
            mc = int(n.get("min_count"))
            met = results.count("met")
            unknown = results.count("unknown")
            if met >= mc:
                res = "met"
            elif met + unknown < mc:
                res = "not_met"
            else:
                res = "unknown"
        else:
            res = "unknown"
        trace.append({"node": nid, "result": res, "operator": op})
        return res

    base = eval_node(root)
    # Added conditions combine with base via AND.
    final = base
    for ex_id, cond in added_conditions:
        c = _condition_met(cond, ctx)
        trace.append({"node": None, "exception": ex_id, "condition": cond, "result": "met" if c is True else ("not_met" if c is False else "unknown")})
        if final == "met" and c is not True:
            final = "unknown" if c is None else "not_met"
        elif final == "unknown" and c is False:
            final = "not_met"

    if final == "met":
        status = "exception_applied" if applicable else "eligible"
        eligible = True
    elif final == "not_met":
        status = "not_eligible"
        eligible = False
    else:
        status = "indeterminate"
        eligible = None
    return {
        "status": status,
        "eligible": eligible,
        "base_status": base,
        "applied_exceptions": [x.get("id") for x in applicable],
        "trace": trace,
        "reasons": notes if applicable else [],
    }


def _compare_score(score, minimum) -> str:
    if score is None:
        return "unknown"
    if minimum is None:
        return "met"
    try:
        return "met" if float(score) >= float(minimum) else "not_met"
    except (TypeError, ValueError):
        return "unknown"


def _eval_replacement(rep: Any, ctx: dict, trace: list[dict], parent: str) -> str:
    if rep is None:
        return "unknown"
    if isinstance(rep, dict) and rep.get("node_kind") == "exam":
        exam = rep.get("exam_ref")
        if exam not in ctx.get("exam_scores", {}):
            return "unknown"
        return _compare_score(ctx["exam_scores"][exam], rep.get("minimum_score"))
    if isinstance(rep, dict) and "constant" in rep:
        return "met" if rep["constant"] is True else ("not_met" if rep["constant"] is False else "unknown")
    if isinstance(rep, dict) and rep.get("node_kind") == "operator":
        vals = []
        for child in rep.get("children", []):
            vals.append(_eval_replacement(child, ctx, trace, parent))
        op = rep.get("operator")
        if op == "AND":
            if "not_met" in vals:
                return "not_met"
            return "met" if all(v == "met" for v in vals) else "unknown"
        if op == "OR":
            if "met" in vals:
                return "met"
            return "not_met" if all(v == "not_met" for v in vals) else "unknown"
        if op == "AT_LEAST":
            mc = int(rep.get("min_count", 1))
            met = vals.count("met")
            unk = vals.count("unknown")
            if met >= mc:
                return "met"
            if met + unk < mc:
                return "not_met"
            return "unknown"
    return "unknown"


def select_applicable_rule_sets(rule_sets: list[dict], campaign_ref: str, category: str | None, target_refs: list[str], as_of: str | None = None) -> dict:
    """Select published rule sets for a campaign/category/target.

    Returns {"rule_sets": [...], "status": "unique"|"none"|"ambiguous"}.
    Category-specific rules take precedence over wildcard rules; if two rules
    have the same specificity and are active/overlap, result is ambiguous.
    """
    def active(rs: dict) -> bool:
        if rs.get("status") not in {"published", "active"}:
            return False
        if as_of:
            if rs.get("valid_from") and as_of < rs["valid_from"]:
                return False
            if rs.get("valid_to") and as_of >= rs["valid_to"]:
                return False
        return True

    cands = []
    for rs in rule_sets:
        if rs.get("campaign_ref") != campaign_ref or not active(rs):
            continue
        cat = rs.get("applicant_category_ref")
        if cat not in (None, category, "*"):
            continue
        scopes = rs.get("scope_refs") or rs.get("targets") or []
        if scopes and target_refs and not (set(scopes) & set(target_refs)):
            continue
        specificity = (1 if cat == category and cat not in (None, "*") else 0) + (1 if scopes else 0)
        cands.append((specificity, rs))
    if not cands:
        return {"rule_sets": [], "status": "none"}
    maxs = max(s for s, _ in cands)
    top = [rs for s, rs in cands if s == maxs]
    if len(top) > 1:
        return {"rule_sets": top, "status": "ambiguous"}
    return {"rule_sets": top, "status": "unique"}
