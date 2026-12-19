"""Maximum scheduleable credit for the MAC reserve upper bound.

Rows contain the nonnegative log contributions already calculated by
``mac_winner_budget.credits``. This module only finds the maximum sum that
fits the two-slot schedule; it does not simulate fills or settle returns.
Intervals are half-open, so exits at a clock happen before entries there.
"""
from collections import defaultdict
from math import isfinite


def maximum(rows, core):
    """Return the maximum total weight scheduleable under the reserve rules.

    Each row is ``(start, last, symbol, event, weight)``. At most two rows may
    be held at once, overlapping rows must have different symbols, and every
    overlapping pair must include a core event. Any row may be skipped.
    """
    starts, ends = defaultdict(list), defaultdict(list)
    weights, symbols, is_core, lasts = [], [], [], []
    for index, (start, last, symbol, event, weight) in enumerate(rows):
        weight = float(weight)
        if not start < last:
            raise ValueError("rows must have start < last")
        if not isfinite(weight) or weight < 0:
            raise ValueError("weights must be finite and nonnegative")
        starts[start].append(index)
        ends[last].append(index)
        weights.append(weight)
        symbols.append(symbol)
        is_core.append(event in core)
        lasts.append(last)

    # idle is the best completed schedule; one maps each active row to the
    # best schedule containing it. Pair schedules wait until their first exit.
    idle = 0.0
    one = {}
    due = defaultdict(dict)

    for at in sorted(starts.keys() | ends.keys()):
        for remaining, value in due.pop(at, {}).items():
            if remaining is None:
                idle = max(idle, value)
            else:
                one[remaining] = max(one.get(remaining, 0.0), value)

        # Release all rows closing now before considering new starts.
        for index in ends[at]:
            value = one.pop(index, None)
            if value is not None:
                idle = max(idle, value)

        for index in starts[at]:
            # A pair is valid only when symbols differ and at least one row
            # is core. Its next update is deferred until the first exit.
            for active, value in one.items():
                if symbols[active] == symbols[index]:
                    continue
                if not (is_core[active] or is_core[index]):
                    continue
                release = min(lasts[active], lasts[index])
                remaining = None if lasts[active] == lasts[index] else (
                    active if lasts[active] > lasts[index] else index
                )
                candidate = value + weights[index]
                by_remaining = due[release]
                by_remaining[remaining] = max(by_remaining.get(remaining, 0.0), candidate)

            one[index] = max(one.get(index, 0.0), idle + weights[index])

    assert not one and not due
    return idle
