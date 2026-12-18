"""Reconcile independent native fills to a finite, marked Playbook ledger.

~/.local/bin/nautilus-python -m yoyo.research_workspace.spike_goal.capital <directory>
Two equal legs. No bar-based matching or synthetic trades in the portfolio ledger.
"""
import gzip
import hashlib
import json
import platform
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .observe import FIVE, PERIODS, RUNTIME, sha

FILES = {"reviews": "79622ad7851b09f9cb79c2999fa38da26d91a2f5086488b1d8415516cd2a87a4",
         "funding": "6a0a9232b032a4c3038535602ab8a1c602c83fa064ac95f988e5a59de098b823"}
TAKER, MAKER, SLIP = .0005, .0002, .0005
CAPITAL, RISK, CAP, SLOTS = 1000., .01, .75, 2
TICK = 1e-7


def read(path, name):
    f = path / f"okx5-{name}.json.gz"
    if sha(f) != FILES[name]:
        raise ValueError(f"Changed {name} archive")
    with gzip.open(f) as stream:
        return json.load(stream)


def bars(sym, start, end):
    """Original OKX 5m prices indexed by completed close, with one day for trailing volatility."""
    db = RUNTIME / "full-history" / (sym + ".sqlite3")
    left = start - 289 * FIVE
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        arr = np.array(conn.execute("SELECT t,o,h,l,c FROM candles WHERE period='5m' AND t>=? AND t<? ORDER BY t",
                                    (left, end)).fetchall(), dtype="<f8")
    assert np.array_equal(arr[:, 0], np.arange(left, end, FIVE))
    t, o, h, l, c = arr.T
    assert np.isfinite(arr).all() and (l > 0).all()
    assert (l <= np.minimum(o,c)).all() and (h >= np.maximum(o,c)).all()
    return pd.DataFrame(arr[:, 1:], index=pd.to_datetime(t.astype("int64")+FIVE, unit="ms", utc=True),
                        columns=["open", "high", "low", "close"]), hashlib.sha256(arr.tobytes()).hexdigest()


def clock(times, price):
    """Trailing 288 returns through the executed 5m close, with the original Playbook edges."""
    v = np.log(pd.Series(price)).diff().pow(2).rolling(288).sum().pow(.5)
    rv = np.searchsorted([.02,.04,.08,.16], v, side="right")
    rv[~v.notna().to_numpy()] = -1
    local = pd.to_datetime(times, unit="ms", utc=True).tz_convert("America/New_York")
    return np.column_stack([local.hour//6, local.minute, rv])


def random_clocks(i, span, keys, rng):
    """Match horizon, local six-hour block, minute and RV within 30 days. Do not overlap the event."""
    options = np.arange(max(289, i-8640), min(len(keys)-span, i+8641))
    good = options[(np.abs(options-i) > span) & (keys[options] == keys[i]).all(axis=1)]
    return rng.choice(good, size=min(len(good), 2), replace=False).tolist()


def first_events(rows):
    seen = set()
    for r in sorted(rows, key=lambda a: (a["t"], -(a.get("score") or 0), a["event"])):
        if "levels" in r and r["event"] not in seen:
            seen.add(r["event"])
            yield r


def orders(events, frame, times, rng, precision=7):
    keys = clock(times, frame.close.values)
    parents, legs = {}, []
    for row in events:
        i, end = map(int, times.searchsorted([row["entry_time"], row["expires"]]))
        assert times[i] == row["entry_time"] and times[end] == row["expires"]
        assert frame.close.iat[i] == row["entry"] and i < end and keys[i,2] >= 0
        span = end-i
        linked = random_clocks(i, span, keys, rng)
        for draw, j in enumerate([i]+linked):
            price = float(frame.close.iat[j])
            stop, tp1, tp2 = [round(x*price/row["entry"], precision) if x is not None else None for x in row["levels"]]
            side = row["side"]
            risk = side*(price-stop)
            assert risk > 0 and side*(tp1-price) > 0
            key = f"{row['event']}/{draw}"
            parents[key] = dict(event=row["event"], model=row["model"], symbol=row["symbol"], score=row["score"],
                                draw=draw, matches=len(linked), i=j, end_i=j+span, time=int(times[j]),
                                side=side, price=price, risk=risk, stop=stop, targets=[tp1,tp2])
            for part, target in enumerate([tp1,tp2]):
                legs.append(dict(trade_id=key+f"/{part}", parent_id=key, entry_i=j, end_i=j+span, side=side,
                                 entry=price, risk=risk, stop=stop, target_price=target if target else np.nan))
    return parents, legs


def native(frame, legs, symbol, tick=TICK):
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native
    policy = ExitPolicy(opposite_hour_exit=False, round_trip_cost=0., target_from_entry=True,
                        target_breakeven=True, intrabar_path="OHLC", monotone_segments=True,
                        fill_maker_fee=MAKER, fill_taker_fee=TAKER)
    rows, fills, audit = run_native(frame, np.full(len(frame), np.nan), np.zeros(len(frame)),
                                    pd.DataFrame(legs), policy, tick=tick, symbol=symbol.split("-")[0])
    if len(rows) != len(legs) or audit["native_fixed_target_accounting_checked"] != len(legs):
        raise ValueError("Native accounting incomplete")
    assert len(fills) == 2*len(rows)
    return rows, audit


def reconcile(parents, rows, times, prices, funding):
    """Assign realized native costs to equal half-legs. Funding times follow the original desk protocol."""
    for r in rows.itertuples():
        p = parents[r.parent_id]
        i, j = p["i"], int(r.exit_i)
        exit_time = int(pd.Timestamp(r.exit_time).value//1000000)
        assert times[i] <= exit_time <= times[j] <= times[p["end_i"]]
        assert np.isclose(r.entry, p["price"]) and r.risk == p["risk"]
        fee = (r.entry*TAKER + r.exit_price*(MAKER if r.reason == 4 else TAKER))/r.risk
        assert abs(fee-r.fee_r) < 1e-5
        friction = SLIP*(r.entry + r.exit_price*(r.reason != 4))/r.risk
        fid = np.flatnonzero((times > times[i]) & (times <= exit_time) & (funding != 0))
        cost = r.side*float(np.dot(prices[fid],funding[fid]))/r.risk
        p.setdefault("legs",[]).append(dict(key=r.trade_id, j=j, exit_time=exit_time, reason=int(r.reason),
                                          exit_price=r.exit_price, gross=r.gross_r, fees=r.fee_r, friction=friction,
                                          funding=cost, net=r.net_r-friction-cost, ambiguous=int(r.ambiguous)))
    for p in parents.values():
        assert len(p["legs"]) == 2
        p["last"] = max(leg["j"] for leg in p["legs"])
        p["net_r"] = sum(leg["net"] for leg in p["legs"])/2

def drawdown(curve):
    peaks = np.maximum.accumulate(curve)
    dd = 1 - curve/peaks
    trough = int(dd.argmax())
    high = int(curve[:trough+1].argmax())
    return float(dd[trough]), high, trough


def allocate(tickets, market, times, *, sample_at=None):
    """Size at each actual admission from already marked equity, never eventual trade outcome.

    Valuation is a vector sum of native leg cashflows and 5m closing marks, not an order engine.
    For the same timestamp, prior exits are booked before entries. No frozen account balance is used.
    """
    changes = np.zeros(len(times))
    exposure = np.zeros(len(times))
    active = {}
    accepted, skipped = [], []
    totals = Counter()
    for p in sorted(tickets, key=lambda p: (p["i"], -p["score"], p["event"])):
        i, s = p["i"], p["symbol"]
        active = {name:j for name,j in active.items() if j > i}
        reason = "busy" if s in active else "capacity" if len(active) >= SLOTS else None
        equity = CAPITAL + changes[:i+1].sum()
        if equity <= 0:
            reason = "insolvent"
        if reason:
            skipped.append([p["event"],reason])
            continue
        # Preserve the lower existing M1 exposure preset. No sizing search.
        units = min(RISK*equity/p["risk"], CAP*equity/p["price"],
                    max(0,3*equity-exposure[i])/p["price"])
        if units <= 0:
            skipped.append([p["event"],"no_margin"])
            continue
        active[s] = p["last"]
        price, rate = market[s]
        budget = units*p["risk"]
        accepted.append(dict(event=p["event"], equity=equity, units=units, risk=budget,
                             net=budget*p["net_r"], model=p["model"]))
        for leg in p["legs"]:
            j = leg["j"]
            exposure[i:j] += units/2 * price[i:j]
            for k in ("gross","fees","friction","funding","net"):
                totals[k] += budget/2 * leg[k]
            marks = price[i:j]
            funded = np.cumsum(marks*rate[i:j]) - price[i]*rate[i]
            unrealized = units/2*(p["side"]*(marks-p["price"]-funded) - (SLIP+TAKER)*p["price"])
            changes[i:j+1] += np.diff(np.r_[0., unrealized, budget/2*leg["net"]])
    equity = CAPITAL + np.cumsum(changes)
    assert abs(equity[-1]-CAPITAL-totals["net"]) < 1e-6 and exposure[-1] == 0
    assert abs(totals["net"]-totals["gross"]+totals["fees"]+totals["friction"]+totals["funding"]) < 1e-6
    dd, high, low = drawdown(equity)
    result = dict(trades=len(accepted), accepted=accepted, skips=skipped, end=float(equity[-1]),
                max_dd=dd, peak=int(times[high]), trough=int(times[low]), peak_equity=float(equity[high]),
                trough_equity=float(equity[low]), components=dict(totals), win=sum(a["net"]>0 for a in accepted),
                maximum_exposure=float((exposure/equity).max()), threshold=bool(equity[-1]>100000 and dd<.501))
    if sample_at is not None:
        result["sampled_equity"] = equity[sample_at]
    return result


def period(name, data, fees):
    start, end = PERIODS[name]
    rng = np.random.default_rng(20261219)
    reviews = [r for b in data["batches"] if b["period"] == name for r in b["rows"]]
    events = list(first_events(reviews))
    instruments, market, tickets = {}, {}, []
    times = np.arange(start-288*FIVE, end+FIVE, FIVE)
    for sym in data["symbols"][1:]:
        frame, digest = bars(sym, start, end)
        assert np.array_equal(frame.index.as_unit("ms").asi8, times)
        price = frame.close.values
        ticks = [(t,r) for t,r in fees[sym]["ticks"] if start <= t <= end]
        assert ticks[0][0]==start and ticks[-1][0]==end
        assert max(b[0]-a[0] for a,b in zip(ticks,ticks[1:])) <= 28800000
        rate = np.zeros(len(times))
        for t, r in ticks:
            k = times.searchsorted(t)
            assert times[k] == t
            rate[k] = r
        market[sym] = price, rate
        parents, legs = orders([r for r in events if r["symbol"] == sym], frame, times, rng)
        item = dict(ohlc_sha256=digest, bars=len(frame), legs=len(legs))
        instruments[sym] = item
        if not legs:
            continue
        res, audit = native(frame, legs, sym)
        reconcile(parents, res, times, price, rate)
        tickets.extend(parents.values())
        item["audit"] = {k:audit[k] for k in ("version","positions","fills","native_fixed_target_accounting_checked")}
    observed = [p for p in tickets if not p["draw"]]
    matched = [p for p in observed if p["matches"] == 2]
    accounts = {"all":allocate(observed, market, times), "matched":allocate(matched, market, times)}
    for draw in (1,2):
        controls = [p for p in tickets if p["draw"] == draw and p["matches"] == 2]
        assert len(controls) == len(matched)
        accounts[f"random{draw}"] = allocate(controls, market, times)
    return dict(window=[start,end], reviews=len(reviews), eligible=sum("levels" in r for r in reviews),
                distinct=len(observed), matched=len(matched), instruments=instruments,
                accounts=accounts, tickets=tickets)


def pack(result):
    def native_number(x):
        if isinstance(x, np.generic):
            return x.item()
        raise TypeError(type(x).__name__)

    content = json.dumps(result, allow_nan=False, separators=(",",":"), default=native_number)
    return gzip.compress(content.encode(), mtime=0)


def main(path):
    out = path / "okx5-capital.json.gz"
    if out.exists():
        raise FileExistsError(out)
    d, f = read(path, "reviews"), read(path, "funding")
    assert {k:tuple(v) for k,v in d["windows"].items()} == PERIODS
    result = dict(created=datetime.now(timezone.utc).isoformat(), inputs=FILES,
                  versions=[platform.python_version(),np.__version__,pd.__version__], periods={})
    for name in PERIODS:
        p = period(name,d,f["data"])
        print(name, p["distinct"], p["matched"], {k:(v["trades"],v["end"],v["max_dd"])
              for k,v in p["accounts"].items()}, flush=True)
        result["periods"][name] = p
    payload = pack(result)
    with out.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
