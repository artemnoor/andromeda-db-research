"""Cross-table rules for a complete in-memory observatory schedule."""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import pairwise

from andromeda_db2.extensions import Ref


def validate_schedule(items, *, previous=(), bindings=None):
    """Overlay a partial correction on the previously reviewed rows."""
    aliases = {}
    for key, row in (bindings or {}).items():
        identity = str(row["entity_id"])
        if identity in aliases:
            raise ValueError("ambiguous previous binding")
        aliases[identity] = key

    def link(value):
        return value.key if isinstance(value, Ref) else aliases[str(value)]

    def index(rows):
        result = {}
        for item in rows:
            if item.key in result:
                raise ValueError(f"duplicate key {item.key}")
            result[item.key] = item
        return result

    state = index(previous)
    if state.keys() != (bindings or {}).keys() or any(
        bindings[key]["kind"] != row.contract.kind for key, row in state.items()
    ):
        raise ValueError("previous state differs from the binding map")
    state.update(index(items))
    slots = defaultdict(list)
    budgets = {}
    exposure = defaultdict(int)
    for key, item in state.items():
        fields = item.fields
        if item.contract.kind == "ext_slot":
            request = state[link(fields["request"])].fields
            if link(fields["target"]) not in {link(t) for t in request["targets"]}:
                raise ValueError(f"{key} target outside approved request")
            start = datetime.fromisoformat(fields["starts"])
            end = datetime.fromisoformat(fields["ends"])
            slots[link(fields["scope"])].append((start, end, key))
            budgets[key] = end - start
        elif item.contract.kind == "ext_frame":
            exposure[link(fields["slot"])] += fields["seconds"]

    for intervals in slots.values():
        intervals.sort()
        for left, right in pairwise(intervals):
            if left[1] > right[0]:
                raise ValueError(f"{left[2]} overlaps {right[2]}")
    for key, seconds in exposure.items():
        if seconds > budgets[key] // timedelta(seconds=1):
            raise ValueError(f"{key} exposure exceeds slot duration")
    return tuple(state.values())


def check_published_state(rows, bindings, release):
    """Match the supplied snapshot to the reader's exact single-channel release."""
    entries = release["entries"]
    by_version = {e["row_version_ref"]: e for e in entries}
    versions = {str(b["version_id"]) for b in bindings.values()}
    if (
        len(versions) != len(bindings)
        or len(versions) != len(entries)
        or versions != by_version.keys()
    ):
        raise ValueError("previous versions differ from the release")
    if len(rows) != len(bindings) or {row.key for row in rows} != bindings.keys():
        raise ValueError("previous keys differ from the binding map")

    def canonical(value):
        if isinstance(value, Ref):
            return str(bindings[value.key]["entity_id"])
        if isinstance(value, (tuple, list)):
            return [canonical(v) for v in value]
        return value

    for row in rows:
        binding = bindings[row.key]
        entry = by_version[str(binding["version_id"])]
        if (
            str(binding["entity_id"]) != entry["entity_id"]
            or binding["kind"] != entry["component_kind"]
            or binding["schema_version"] != entry["canonical"]["schema_version"]
        ):
            raise ValueError(f"previous identity differs from release at {row.key}")
        actual = dict(entry["canonical"]["fields"])
        expected = {key: canonical(v) for key, v in row.fields.items()}
        if "declination" in expected:
            expected["declination"] = Decimal(expected["declination"])
        for name in ("starts", "ends"):
            if name in expected:
                actual[name] = datetime.fromisoformat(actual[name])
                expected[name] = datetime.fromisoformat(expected[name])
        if entry["component_kind"] != row.contract.kind or actual != expected:
            raise ValueError(f"previous data differs from release at {row.key}")
