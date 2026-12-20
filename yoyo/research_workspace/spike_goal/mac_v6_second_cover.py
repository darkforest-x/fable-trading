"""Attribute archived Spike drawdowns and test one quote-time admission rule.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.mac_v6_second_cover <directory>
Add --no-relay for the separate second-on-second overlap experiment.
Native signed half-leg receipts supply every market path. Only admission can
change. VectorBT compares the paired fixed accounts, with no parameter search.
"""
import argparse
import gzip
import json
from math import fsum, isclose
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

from . import mac_payoff
from . import mac_v6_verify as verify

m = verify.m
MODULE = "yoyo.research_workspace.spike_goal.mac_v6_second_cover"
KEYS = ("8/8@2x1", "4/8@2x7", "2/8@2x19")
CLOCKS = ("all", "matched", "random1", "random2")


def coverage(ticket):
    """Use quote price, side, original stop and TP1 at this close, never future funding."""
    price, side = ticket["price"], ticket["side"]
    stop, first = ticket["stop"], ticket["targets"][0]
    assert side*(first-price) > 0 and side*(price-stop) == ticket["risk"]
    values = mac_payoff.coverage(price, side, stop, first)
    return dict(side=side, price=price, stop=stop, first=first, keep=values["keep"],
                reward=values["reward"], loss=values["risk"])


def attribution(rows, tape, orders, balance, grid, terms):
    """Separate final receipts from level changes between the same portfolio peak and trough."""
    dd, peak, trough = m.c.drawdown(balance)
    index = {t["event"]: t for t in rows}
    active, ledger = {}, []
    for order in orders:
        event, i = order["event"], order["i"]
        row = index[event]
        active = {k: z for k, z in active.items() if z > i}
        assert len(active) < 2 and i == row["i"]
        risk = order["risk"]
        coeff = min(m.c.RISK, m.c.CAP*row["risk"]/row["price"])
        offset = row["offset"]
        path = tape[offset:offset+row["last"]-i+1, 0].cumsum()*(risk/coeff)
        pnl = {k: risk*v for k, v in row["pnl"].items()}
        assert isclose(path[-1], pnl["net"], abs_tol=1e-6)
        start = path[min(peak, row["last"])-i] if peak >= i else 0.
        end = path[min(trough, row["last"])-i] if trough >= i else 0.
        ledger.append(dict(order, time=grid[i], model=row["model"], symbol=row["symbol"],
                           concurrent=next(iter(active), None), terms=terms[event],
                           net_r=row["pnl"]["net"], peak_to_trough=end-start, **pnl))
        active[event] = row["last"]
    assert isclose(fsum(t["net"] for t in ledger), balance[-1]-m.c.CAPITAL, abs_tol=1e-6)
    assert isclose(fsum(t["peak_to_trough"] for t in ledger), balance[trough]-balance[peak],
                   abs_tol=1e-6)
    cohorts = {}
    for name, second in (("first", False), ("second", True)):
        group = [v for v in ledger if (v["concurrent"] is not None) == second]
        sums = {k: fsum(v[k] for v in group) for k in (*m.src.FIELDS, "peak_to_trough")}
        cohorts[name] = dict(n=len(group), win=sum(t["net"] > 0 for t in group),
                             dd_points=-100*sums["peak_to_trough"]/balance[peak], **sums)
    assert isclose(fsum(r["dd_points"] for r in cohorts.values()), dd*100, abs_tol=1e-7)
    return dict(cohorts=cohorts, peak_time=grid[peak], trough_time=grid[trough],
                peak_equity=balance[peak], trough_equity=balance[trough], orders=ledger)


def check_roles(rows, states):
    """Audit no-relay from final release notices first, then original quote priority."""
    events = [(r["last"], 0, 0, r["event"], r) for r in rows]
    events += [(r["i"], 1, -r["score"], r["event"], r) for r in rows]
    seated, funded = {}, {}
    for _, quote, _, event, row in sorted(events):
        if not quote:
            seated.pop(event, None)
            funded.pop(event, None)
            continue
        if row["symbol"] in seated.values() or len(seated) == 2:
            assert states[event] in ("symbol", "capacity")
            continue
        if not row["payer"] or any(funded.values()):
            assert states[event] == "virtual"
        elif states[event] == "budget":
            continue
        else:
            assert states[event] == "funded"
            funded[event] = bool(funded)
        seated[event] = row["symbol"]
    assert not seated and not funded


def compare(folder, rows, tape, grid, key, terms, bars=None, releases=None, stress=False, *, arm="cover"):
    import pandas as pd
    import vectorbt as vbt
    fraction, config = key.split("@")
    scale = int(config.split("x")[1])
    assert key in KEYS
    assert arm in ("cover", "no_relay")
    keep = {k: t["keep"] for k, t in terms.items()} if arm == "cover" else None
    stats = {}

    def apply(clock, enabled):
        gate = dict(second_eligible=keep if enabled else None, no_relay=bool(enabled and arm == "no_relay"))
        nav, nominal, orders, states = m.weights(rows, tape, len(clock), 2, scale,
                                                 variant=fraction, **gate)
        if gate["no_relay"]:
            check_roles(rows, states)
        summary = m.metrics(rows, nav, nominal, orders, states, 2, scale)
        assert not summary["insolvent"]
        if not stress:
            summary["veto"] = [r["event"] for r in rows
                               if r["payer"] and states[r["event"]] == "virtual"]
            summary["audit"] = m.audit(rows, tape, grid, config, orders, folder/"risk",
                                       folder/"seat", fraction, **gate)
            summary.update(attribution(rows, tape, orders, nav, grid, terms))
            if bars is not None:
                summary["intrabar"] = m.intrabar(nav, orders, releases, bars)
                assert summary["intrabar"]["wick_dd"] >= summary["max_dd"]-1e-9
        stats[arm if enabled else "base"] = summary
        return nav[:, None]

    indicator = vbt.IndicatorFactory(input_names=["clock"], param_names=["enabled"],
                                     output_names=["balance"]).from_apply_func(apply)
    frame = indicator.run(pd.Series(grid), [0, 1]).balance
    returns = frame.vbt.to_returns().vbt.returns(freq="5min")
    np.testing.assert_allclose(-returns.max_drawdown(), [r["max_dd"] for r in stats.values()], atol=1e-9)
    np.testing.assert_allclose(returns.total()+1, [r["end"]/m.c.CAPITAL for r in stats.values()], atol=1e-9)
    return stats


def check_original(actual, prior, original):
    for k in ("status", "trades", "win", "high", "low"):
        assert actual[k] == prior[k]
    for k in ("max_dd", "end", "turnover", "maximum_nominal"):
        assert isclose(actual[k], prior[k], rel_tol=1e-10, abs_tol=1e-8)
    for k in m.src.FIELDS:
        assert isclose(actual["components"][k], prior["components"][k], abs_tol=1e-6)
    if original is not None:
        assert len(original) == actual["trades"]
        for v, ref in zip(actual["orders"], original, strict=True):
            assert (v["event"], v["i"]) == (ref["event"], ref["i"])
            assert isclose(v["equity"], ref.get("nav", ref.get("equity")), abs_tol=1e-6)
            for k in ("risk", "units", "net"):
                assert isclose(v[k], ref[k], abs_tol=1e-6)


def evaluate(folder, arm):
    import pandas as pd
    import vectorbt as vbt
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    seat = m.p.archive(m.SOURCE, m.SHA)
    runtime = [sys.version.split()[0], vbt.__version__, np.__version__, pd.__version__]
    assert runtime == scan["runtime"]
    assert scan["locked"] == KEYS[1] == m.pick({n: scan["periods"][n] for n in m.EARLIER})
    result = dict(runtime=runtime, periods={}, admission=arm)
    for name in m.EARLIER + m.LATER:
        meta = json.loads(gzip.decompress((folder/f"{name}-terms.gz").read_bytes()))
        groups = json.loads((folder/f"{name}.json").read_bytes())
        with np.load(folder/f"{name}-stress.npz", allow_pickle=False) as z:
            bars = dict(z)
        out = result["periods"][name] = {}
        with np.load(folder/f"{name}.npz", allow_pickle=False) as tapes:
            grid = tapes["grid"]
            for label in CLOCKS:
                rows = groups[label]
                terms = meta["terms"][label]
                assert {v["event"] for v in rows} == terms.keys()
                records = out[label] = {}
                for key in KEYS:
                    data = compare(folder, rows, tapes[label], grid, key, terms,
                                   bars if label == "all" else None, meta["releases"], arm=arm)
                    ref = scan["periods"][name][label][key]
                    prior = seat["periods"][name]["accounts"][label]["2"]["accepted"] if key == KEYS[0] else None
                    if label == "all" and key != KEYS[0]:
                        prior = scan["receipts"][name].get(key)
                    check_original(data["base"], ref, prior)
                    adverse = label+"_adverse"
                    alt = (compare(folder, groups[adverse], tapes[adverse], grid, key, terms, stress=True, arm=arm)
                           if adverse in groups else data)
                    for method, account in data.items():
                        account["stress"] = {k: alt[method][k] for k in ("end", "max_dd", "trades")}
                    assert data["base"]["stress"] == ref["stress"]
                    records[key] = data
        print(name, [(k, round(v[arm]["end"], 2), round(v[arm]["max_dd"]*100, 2))
                     for k, v in out["all"].items()], flush=True)
    (folder/"output.gz").write_bytes(m.c.pack(result))


def main(root, arm):
    slug = "no-relay" if arm == "no_relay" else "second-cover"
    target = root/f"okx26-mac-v6-{slug}.json.gz"
    if target.exists():
        raise FileExistsError(target)
    seat = m.p.archive(m.SOURCE, m.SHA)
    scan = m.p.archive(verify.FILE, verify.DIGEST)
    original = m.p.archive(m.rule.archive.SOURCE, m.rule.archive.SHA)
    fixed = m.p.archive(m.rule.clock.SOURCE, m.rule.clock.SHA)
    daily = m.p.archive(m.policy.weeks.SOURCE, m.policy.weeks.SHA)
    base = m.p.archive(m.frozen.extra.frozen.SOURCE, m.frozen.extra.frozen.SHA)
    result, start = m.policy.weeks.watch.prior.baseline()
    assert result["risk"] == scan["reference_risk"] == seat["reference_risk"]
    assert all(result[k] == scan[k] == seat[k] for k in ("versions", "costs"))
    assert result["costs"] == [m.c.MAKER, m.c.TAKER, m.c.SLIP]
    assert m.SHA in scan["inputs"]
    assert {k: tuple(v) for k, v in scan["windows"].items()} == m.chain.WINDOWS
    sources = dict(scan["sources"])
    for path in map(Path, [m.src.__file__, m.RULE, mac_payoff.__file__, m.c.__file__]):
        assert sources[path.name] == m.o.sha(path)
    sources.update({p.name: m.o.sha(p) for p in map(Path, [__file__, m.__file__, verify.__file__])})
    result.update(inputs=[*scan["inputs"], verify.DIGEST], sources=sources, keys=KEYS,
                  windows=m.chain.WINDOWS, stress_bars={}, counts={}, max_dd=m.src.MAX_DD, target=m.TARGET)
    closed = {k: (end, fixed["periods"][k]["contributions"])
              for k, (_, end) in m.rule.source.WINDOWS.items() if k != "recent"}
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        obs, seat_exe = m.rule.clock.build(folder), m.policy.shadow.seat.build(folder)
        m.swift(folder)
        for name in m.EARLIER + m.LATER:
            inputs = start(name)
            day = daily["periods"][name]
            prep = m.src.prepare(folder, name, inputs, day, base["periods"][name]["proof"],
                                 original["periods"][name], closed, obs, seat_exe)
            assert all(v == seat["periods"][name][k] for k, v in prep.items())
            result["counts"][name] = {k: v for k, v in prep.items() if k != "reference"}
            result["stress_bars"][name] = m.ranges(inputs, folder, name)
            if name in m.LATER:
                assert result["stress_bars"][name] == scan["stress_bars"][name]
            raw, _, broad, _, grid = inputs
            book = m.policy.weeks.recover(raw, broad, day["added"])
            terms, releases = {}, {}
            for label, items in m.chain.cc.groups(book["tickets"]):
                terms[label] = {t["event"]: coverage(t) for t in items}
                assert len(terms[label]) == len(items)
                if label == "all":
                    releases = {t["event"]: dict(i=t["i"], symbol=t["symbol"], side=t["side"],
                                release=[l["j"] for l in t["legs"]]) for t in items}
            groups = json.loads((folder/f"{name}.json").read_bytes())
            for label in CLOCKS:
                selected = {}
                for row in groups[label]:
                    term = terms[label][row["event"]]
                    assert row["price"] == term["price"] and row["risk"] == abs(term["price"]-term["stop"])
                    selected[row["event"]] = term
                terms[label] = selected
            (folder/f"{name}-terms.gz").write_bytes(m.c.pack(dict(terms=terms, releases=releases)))
            print("verified V5", name, result["counts"][name], flush=True)
        flag = ["--no-relay"] if arm == "no_relay" else []
        subprocess.run([m.src.VBT, "-m", MODULE, "--vectorbt", *flag, folder], check=True)
        result.update(json.loads(gzip.decompress((folder/"output.gz").read_bytes())))
    with target.open("xb") as stream:
        stream.write(m.c.pack(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectorbt", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--no-relay", action="store_true")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    run = evaluate if args.vectorbt else main
    run(args.directory, "no_relay" if args.no_relay else "cover")
