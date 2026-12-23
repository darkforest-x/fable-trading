"""Replay native M1 parent tickets with configurable weights on their two legs.

This preserves the finite-account admission and 5-minute marking rules in
``capital.allocate``. Only each native leg's share of size and cashflows varies.
"""

from __future__ import annotations

import math
from collections import Counter

import numpy as np

from . import capital as c


def _weights(ticket):
    """Validate two positive leg weights and the ticket's weighted net R."""
    legs = ticket["legs"]
    if len(legs) != 2:
        raise ValueError(f"{ticket['event']}: expected exactly two native legs")
    try:
        weights = [float(leg.get("weight", 0.5)) for leg in legs]
        net_r = sum(weight * float(leg["net"]) for weight, leg in zip(weights, legs))
        ticket_net = float(ticket["net_r"])
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError(f"{ticket['event']}: leg weights and net values must be numeric") from exc
    if not all(math.isfinite(weight) and weight > 0 for weight in weights):
        raise ValueError(f"{ticket['event']}: leg weights must be finite and positive")
    if not math.isclose(sum(weights), 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError(f"{ticket['event']}: leg weights must sum to one")
    if not math.isclose(ticket_net, net_r, rel_tol=1e-10, abs_tol=1e-10):
        raise ValueError(f"{ticket['event']}: net_r must equal weighted native-leg net")
    return weights


def allocate(tickets, market, times, *, sample_at=None):
    """Size tickets at admission and mark weighted native legs on the 5m grid.

    Ticket admission, capacity, costs, funding, and mark timing match
    ``capital.allocate``. The two leg weights determine their shares of units,
    exposure, realized cashflows, and interim marks.
    """
    changes = np.zeros(len(times))
    exposure = np.zeros(len(times))
    active = {}
    accepted, skipped = [], []
    totals = Counter()
    ordered = sorted(tickets, key=lambda p: (p["i"], -p["score"], p["event"]))
    for p in ordered:
        weights = _weights(p)
        i, symbol = p["i"], p["symbol"]
        active = {name: j for name, j in active.items() if j > i}
        reason = "busy" if symbol in active else "capacity" if len(active) >= c.SLOTS else None
        equity = c.CAPITAL + changes[: i + 1].sum()
        if equity <= 0:
            reason = "insolvent"
        if reason:
            skipped.append([p["event"], reason])
            continue

        units = min(
            c.RISK * equity / p["risk"],
            c.CAP * equity / p["price"],
            max(0, 3 * equity - exposure[i]) / p["price"],
        )
        if units <= 0:
            skipped.append([p["event"], "no_margin"])
            continue
        active[symbol] = p["last"]
        price, rate = market[symbol]
        budget = units * p["risk"]
        accepted.append(
            {
                "event": p["event"], "equity": equity, "units": units, "risk": budget,
                "net": budget * p["net_r"], "model": p["model"],
            }
        )
        for weight, leg in zip(weights, p["legs"]):
            j = leg["j"]
            leg_units = units * weight
            leg_budget = budget * weight
            exposure[i:j] += leg_units * price[i:j]
            for key in ("gross", "fees", "friction", "funding", "net"):
                totals[key] += leg_budget * leg[key]
            marks = price[i:j]
            funded = np.cumsum(marks * rate[i:j]) - price[i] * rate[i]
            unrealized = leg_units * (
                p["side"] * (marks - p["price"] - funded)
                - (c.SLIP + c.TAKER) * p["price"]
            )
            changes[i : j + 1] += np.diff(np.r_[0.0, unrealized, leg_budget * leg["net"]])

    equity = c.CAPITAL + np.cumsum(changes)
    assert abs(equity[-1] - c.CAPITAL - totals["net"]) < 1e-6 and exposure[-1] == 0
    assert abs(totals["net"] - totals["gross"] + totals["fees"]
               + totals["friction"] + totals["funding"]) < 1e-6
    dd, high, low = c.drawdown(equity)
    result = {
        "trades": len(accepted), "accepted": accepted, "skips": skipped,
        "end": float(equity[-1]), "max_dd": dd, "peak": int(times[high]),
        "trough": int(times[low]), "peak_equity": float(equity[high]),
        "trough_equity": float(equity[low]), "components": dict(totals),
        "win": sum(item["net"] > 0 for item in accepted),
        "maximum_exposure": float((exposure / equity).max()),
        "threshold": bool(equity[-1] > 100000 and dd < 0.501),
    }
    if sample_at is not None:
        result["sampled_equity"] = equity[sample_at]
    return result
