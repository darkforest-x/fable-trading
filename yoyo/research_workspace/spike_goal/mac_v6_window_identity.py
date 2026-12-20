"""Audit source identities across independently started historical Mac books.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_window_identity <directory>
Compare calendar and original receipt identities only. Absolute expiry and
confirmation matter. Mutated score fixtures never enter reported accounts.
"""
from collections import Counter
from itertools import combinations
from math import isclose
from pathlib import Path
import sys
import tempfile

from . import mac_v6_room_grid as panel
from . import mac_v6_week_carry as carry

m, h, supply = panel.m, panel.h, carry.core.shared
SOURCE = m.p.ROOT/"exp-spike-mac-v6-week-carry-okx26-20261220-v1"/"okx26-mac-v6-week-carry.json.gz"
SHA = "7fd5bf233b94b274a3192afbfbf30743af489e0743ab88b70dff2284b53c4fe7"


def contract(t, grid):
    """Use the original representative key with an absolute end, never a realized exit."""
    raw = list(m.chain.cc.contract(t))
    assert t["time"] == grid[t["i"]] and t["i"] < raw[2] < len(grid)
    raw[2] = int(grid[raw[2]])
    return tuple(raw)


def native(book, grid):
    out = {}
    for t in book["tickets"]:
        if t["draw"]:
            continue
        k = t["event"]
        assert k not in out and t["i"] < t["last"] <= t["end_i"]
        assert grid[t["i"]-1]+m.o.FIVE == t["time"]
        legs = sorted(t["legs"], key=lambda leg: leg["key"].rsplit("/", 1)[1])
        assert len(legs) == 2 and t["last"] == max(v["j"] for v in legs)
        out[k] = dict(signal=int(grid[t["i"]-1]), contract=contract(t, grid), model=t["model"],
                      score=t["score"], final=int(grid[t["last"]]), net=t["net_r"],
                      legs=[(int(grid[v["j"]]), v["exit_time"], v["reason"], v["exit_price"]) for v in legs])
    return out


def by_contract(index):
    grouped = {v["contract"]: k for k, v in index.items()}
    assert len(grouped) == len(index)
    return grouped


def project(inputs, raw, ranking, ledgers, keys):
    book, broad, _, grid, proof, _, _ = inputs
    actual, calendar = native(broad, grid), native(book, grid)
    assert actual.keys() == raw["evidence"].keys() == raw["detail"]["notices"].keys()
    assert calendar.keys() == proof.keys()
    index = by_contract(calendar)
    by_contract(actual)
    paid = m.policy.shadow.labels(book, proof)
    kept = ranking["proof"]
    assert kept.keys() <= calendar.keys() and set(ranking["paid"]) == paid & kept.keys()
    funded = {k: {v["event"]: v["i"] for v in ledgers[k]["orders"]} for k in keys}
    for key, group in funded.items():
        assert len(group) == ledgers[key]["trades"] and group.keys() <= paid & kept.keys()
        assert all(grid[i] == calendar[k]["contract"][1] for k, i in group.items())
    for k, t in calendar.items():
        assert t["signal"] == proof[k]["signal"]
        if k in kept:
            q, c = kept[k], t["contract"]
            assert q["time"] == c[1] and q["symbol"] == c[0] and q["model"] == t["model"]
            assert float(q["message"]["price"]) == c[4] and q["message"]["side"] == c[3]
            assert float(q["message"]["first"]) == c[6] and q["tp2"] == c[7]
        t.update(ranked=k in kept, payer=k in paid, funded=[key for key in keys if k in funded[key]])
    for k, t in actual.items():
        notice = raw["detail"]["notices"][k]
        assert t["signal"] == raw["evidence"][k]["signal"] and notice["quote"] == t["contract"][1]
        assert t["final"] == notice["final"] and isclose(t["net"], notice["net"], abs_tol=1.e-9)
        alias = t["calendar"] = index.get(t["contract"])
        if alias:
            q = calendar[alias]
            assert t["signal"] == q["signal"]
    return dict(start=int(grid[288]), end=int(grid[-1]), broad=actual, calendar=calendar,
                ranked=len(kept), covered=sum(t["calendar"] is not None for t in actual.values()),
                funded={k: len(group) for k, group in funded.items()})


def compare(a, b):
    """Classify the first difference, including unchanged contracts with revised receipts."""
    if a["signal"] != b["signal"]:
        return "signal"
    left, right = a["contract"], b["contract"]
    if left[:2]+left[3:] != right[:2]+right[3:]:
        return "terms"
    if left[2] != right[2]:
        return "expiry"
    if a["model"] != b["model"] or a["score"] != b["score"]:
        return "metadata"
    if a["legs"] != b["legs"] or a["final"] != b["final"] or abs(a["net"]-b["net"]) > 1.e-9:
        return "receipt"
    return "same"


def differences(left, right, field):
    a, b = left[field], right[field]
    x, y = by_contract(a), by_contract(b)
    same_ids = sorted(a.keys() & b.keys())
    counts, rows = Counter(), {}
    for k in same_ids:
        reason = compare(a[k], b[k])
        counts[reason] += 1
        if reason != "same":
            rec = dict(reason=reason, exit_changed=a[k]["final"] != b[k]["final"],
                       net_changed=abs(a[k]["net"]-b[k]["net"]) > 1.e-9)
            if reason == "expiry":
                rec["cut"] = a[k]["contract"][2] == left["end"] < b[k]["contract"][2]
            rows[k] = rec
    aliases = sorted((x[c], y[c]) for c in x.keys() & y.keys() if x[c] != y[c])
    return dict(shared=len(same_ids), by_contract=len(x.keys() & y.keys()), counts=dict(counts),
                changes=rows, relabeled=aliases)


def audit_picks(periods, windows, proof, expected):
    """Evaluate each earlier-only prefix, then perturb all not-yet-ended score tables."""
    assert h.folds(periods, windows, proof) == expected
    output = {}
    for test, ref in expected.items():
        first = min(v["signal"] for v in proof[test]["proof"].values())
        ended = sorted((n for n, (_, t) in windows.items() if t <= windows[test][0]),
                       key=lambda n: windows[n][1])[-3:]
        assert len(ended) == 3 and ended == ref["history"] and windows[ended[-1]][1] < first
        prefix = h.select({n: periods[n] for n in ended}, {n: windows[n] for n in [*ended, test]}, test, first)
        assert all(prefix[k] == ref[k] for k in prefix)
        changed = dict(periods)
        count = 0
        for n, (_, end) in windows.items():
            if end <= windows[test][0]:
                continue
            # Invert the future ordering and remove the future DD barrier for this test fixture only.
            fixture = {key: dict(t, end=1./(1.+t["end"]), max_dd=0.) for key, t in periods[n]["all"].items()}
            changed[n] = dict(periods[n], all=fixture)
            count += len(fixture)
        assert count > 0 and h.folds(changed, windows, proof)[test]["key"] == ref["key"]
        output[test] = dict(prefix, mutated=count)
    return output


def main(root):
    target = root/"okx26-mac-v6-window-identity.json.gz"
    if target.exists():
        raise FileExistsError(target)
    base = m.frozen.extra.frozen
    files = [(SOURCE, SHA), (panel.SOURCE, panel.SHA), (panel.ORIGINAL, panel.DIGEST),
             (h.verify.FILE, h.verify.DIGEST), (base.SOURCE, base.SHA), (h.SOURCE, h.SHA),
             (supply.ledgers.SOURCE, supply.ledgers.SHA), (m.policy.weeks.SOURCE, m.policy.weeks.SHA)]
    trace, screen, original, scan, ref, earliest, ledgers, daily = [m.p.archive(*pair) for pair in files]
    result, start = m.policy.weeks.watch.prior.baseline()
    assert all(all(doc[k] == result[k] for k in ("versions", "costs", "risk"))
               for doc in (trace, screen, original, earliest, ledgers, daily))
    assert trace["windows"] == screen["windows"] == original["windows"]
    assert original["inherited"] == h.verify.DIGEST
    sources = dict(trace["sources"])
    for f in map(Path, (__file__, carry.__file__, m.__file__, m.chain.cc.__file__, m.policy.shadow.__file__,
                        supply.__file__, h.__file__, panel.__file__)):
        assert sources.setdefault(f.name, m.o.sha(f)) == m.o.sha(f)
    result.update(windows=trace["windows"], sources=sources, keys=screen["keys"],
                  inputs=list(dict.fromkeys([*trace["inputs"], *(v for _, v in files)])))
    periods = result["periods"]
    with tempfile.TemporaryDirectory() as tmp:
        for name in h.NAMES:
            if name == h.prior.NAME:
                inputs = supply.earliest(Path(tmp))
                accounts = earliest["accounts"]["all"]
            else:
                raw, _, broad, market, grid = start(name)
                book = m.policy.weeks.recover(raw, broad, daily["periods"][name]["added"])
                inputs = book, broad, market, grid, ref["periods"][name]["proof"], None, None
                accounts = {k: q["base"] for k, q in ledgers["periods"][name]["all"].items()}
            ranking = screen["selection"][name]["clocks"]["all"]
            period = project(inputs, trace["invitations"][name], ranking, accounts, result["keys"])
            assert [period["start"], period["end"]] == result["windows"][name]
            periods[name] = period
            print(name, len(period["broad"]), len(period["calendar"]), period["covered"], flush=True)
    result["pairs"] = {a+"/"+b: {field: differences(periods[a], periods[b], field)
                                  for field in ("broad", "calendar")} for a, b in combinations(h.NAMES, 2)}
    data = {**original["periods"], **scan["periods"]}
    result["locks"] = audit_picks(data, result["windows"], ref["periods"], original["folds"])
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
