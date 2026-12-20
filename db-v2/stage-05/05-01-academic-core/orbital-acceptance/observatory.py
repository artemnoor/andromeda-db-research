"""Cross-table rules for a complete in-memory observatory schedule."""

from collections import defaultdict
from datetime import datetime, timedelta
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

    state = {item.key: item for item in previous}
    state.update((item.key, item) for item in items)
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
