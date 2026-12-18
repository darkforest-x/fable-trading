"""Measure path extension from archived Mac V3 confirmations on local OKX candles.

Run .venv/bin/python -m yoyo.research_workspace.playbook_recovery.extension --out <dir>.
All intervals start at an observed close. Touch times denote 5m opens and close times
denote 15m ends. No orders or PnL. Immutable levels persist even across a week change.
"""
import argparse
import hashlib
import json
import platform
from pathlib import Path

import numpy as np
import pandas as pd

from . import replay

SOURCE = Path("experiments/active/exp-playbook-v4-v3-recovery-okx26-20261218-v1/okx26-events.json")
EXPECTED = "2c7eb08a1be6c501b80c81ddca7351a6b2c9f8cb70713b8e53f9e0719eb1cee9"
NAMES = ("v4_high", "v3_mid", "monday_high")


def targets(r):
    """Use the original V4 range and NY Monday levels available by the V3 close."""
    return np.array([r["high"], (r["mon_high"] + r["mon_low"]) / 2, r["mon_high"]])


def first_time(times, mask):
    indices = np.flatnonzero(mask)
    return int(times[indices[0]]) if len(indices) else None


def measure(path, levels, extreme):
    """First 5m high and strict 15m close per level, with a separate sweep clock."""
    if len(path) == 0 or len(path) % 3 or path[0, 0] % 900:
        raise ValueError("Expected complete closed 15m intervals")
    t, _, h, l, c, _ = path.T
    sweep = first_time(t, l <= extreme)
    end = t[2::3] + 300
    result = {"sweep": sweep, "max": float(h.max()), "min": float(l.min()), "last": float(c[-1])}
    for name, level in zip(NAMES, levels):
        touch = first_time(t, h >= level)
        close = first_time(end, c[2::3] > level)
        result[name] = {
            "touch": touch, "close": close,
            "touch_first": touch is not None and (sweep is None or touch < sweep),
            "dual": touch is not None and touch == sweep,
            # The close is observable at the start of the NEXT 5m bar.
            "close_first": close is not None and (sweep is None or close <= sweep),
        }
    return result


def controls(q, keys, j, start, t4, until):
    """All equal-weight clock matches excluding overlap with [t4, until)."""
    t = q[j, 0] + 900
    if keys[j, 2] < 0 or until <= t:
        raise ValueError("Invalid clock or horizon")
    idx = np.arange(max(0, j - 676), min(len(q), j + 677))
    times = q[idx, 0] + 900
    finish = times + until - t
    return idx[(keys[idx] == keys[j]).all(axis=1) & (times > start) &
               (finish <= q[-1, 0] + 900) & ((times >= until) | (finish <= t4))]


def window(m, q, keys, start, r, until):
    t = r["t3"]
    if until <= t or until > replay.END:
        return None
    j = (t - int(m[0, 0])) // 900 - 1
    length = (until - t) // 300
    levels = targets(r)

    def path(k):
        i = (k + 1) * 3
        scale = q[k, 4] / q[j, 4]
        return measure(m[i:i + length], levels * scale, r["extreme"] * scale)

    observed = path(j)
    observed["until"] = until
    options = controls(q, keys, j, start, r["t4"], until)
    random = [path(k) for k in options]
    observed["controls"] = len(random)
    if random:
        for name in NAMES:
            for stat in ("touch_first", "close_first", "dual"):
                observed[name]["random_" + stat] = sum(x[name][stat] for x in random) / len(random)
        observed["random_all"] = sum(all(x[name]["touch_first"] for name in NAMES)
                                     for x in random) / len(random)
    return observed


def event(m, q, keys, start, r):
    base = int(m[0, 0])
    i4, i3 = [(r[key] - base) // 300 for key in ("t4", "t3")]
    assert i4 < i3 and m[i4 - 1, 4] == r["from4"]["price"]
    assert replay.wait_labels(m[i4:i3], r)["lost_closes"] == r["lost_closes"]
    assert m[(r["pivot"] - base) // 300, 3] == r["extreme"]
    levels = targets(r)
    row = {k: r[k] for k in ("symbol", "sample", "t4", "t3", "week_end", "pivot", "extreme",
                              "low", "mid", "mon_low", "v3_bound", "kind3", "lost_closes", "wait_bars")}
    row.update(price=float(m[i3 - 1, 4]), levels=dict(zip(NAMES, levels.tolist())),
               wait=measure(m[i4:i3], levels, r["extreme"]),
               original_mon_low=r["kind3"] == "M1-C" and r["v3_bound"] == r["mon_low"])
    assert row["wait"]["sweep"] is None
    for key, until in (("after", r["t3"] + replay.DAY), ("common", r["t4"] + replay.DAY),
                       ("week", r["week_end"])):
        row[key] = window(m, q, keys, start, r, until)
    # Reconcile with the prior study wherever its shorter target was still open.
    for key, old in (("after", "from3"), ("common", "remaining")):
        if r.get(old):
            assert row[key]["controls"] == r[old]["controls"] and row["price"] == r[old]["price"]
    return row


def rates(rows, key, name, kind):
    """Do not count a target already reached during the wait as a fresh level."""
    group = [r[key] for r in rows if r[key] and r["wait"][name][kind] is None]
    pairs = [p for p in group if p["controls"]]
    stat = kind + "_first"
    return dict(n=len(group), hits=sum(p[name][stat] for p in group),
                dual=sum(p[name]["dual"] for p in group) if kind == "touch" else None,
                matched_n=len(pairs), matched_hits=sum(p[name][stat] for p in pairs),
                random=sum(p[name]["random_" + stat] for p in pairs) / len(pairs) if pairs else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    out = args.out / "okx26-targets.json"
    if out.exists():
        raise FileExistsError(out)
    raw = SOURCE.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED
    parent = json.loads(raw)
    assert parent["cutoff"] == replay.END
    cases = [r for r in parent["events"] if r.get("state") == "later"]
    assert len({(r["symbol"], r["pivot"]) for r in cases}) == len(cases) == 17
    rows = []
    for sym in sorted({r["symbol"] for r in cases}):
        m, q, h, start, drift = replay.load(sym)
        coverage = parent["coverage"][sym]
        assert (start, len(m), len(h), drift) == (coverage["start"], coverage["n5"],
                                                  coverage["n1h"], coverage["mismatched_hours"])
        keys = replay.clock(q)
        for r in cases:
            if r["symbol"] != sym:
                continue
            assert not any(r["ready"] - 65 * replay.DAY <= x < max(r["week_end"], r["t3"] + replay.DAY)
                           for x in drift)
            rows.append(event(m, q, keys, start, r))
    rows.sort(key=lambda r: r["t3"])
    new = [r for r in rows if r["sample"] != "review"]
    assert len(new) == 16
    summary = {key: {name: {kind: rates(new, key, name, kind) for kind in ("touch", "close")}
                     for name in NAMES} for key in ("after", "common", "week")}
    result = dict(source=str(SOURCE), source_sha256=EXPECTED, cutoff=replay.END,
                  timestamps="UTC seconds, 5m bar opens for touches and 15m ends for closes",
                  generated=pd.Timestamp.now(tz="UTC").isoformat(),
                  versions=[platform.python_version(), np.__version__, pd.__version__],
                  expansion=summary, events=rows)
    args.out.mkdir(parents=True, exist_ok=True)
    with out.open("x") as f:
        json.dump(result, f, allow_nan=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
