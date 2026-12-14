"""Native 5m OHLC replay of the registered 632 M1-D entry schedules.

Only Nautilus decides fills, pending cancellations on Mid, and bracket exits.
Matching is conditional on fill. Control draws use the same relative bracket,
horizon, 24h RV, time phase and entry fee as the corresponding real trade.
"""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import lru_cache
import hashlib
import json
import os

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_ote import (
    CFG,
    CUT,
    END,
    H,
    M5,
    OUT,
    SOURCE,
    START,
    tools,
)
from yoyo.research_workspace.m1d_body import sample_indices, volatility_bins

CACHE = OUT / "batches"
MAKER, TAKER = 0.0002, 0.0005
LT = lru_cache(None)(tools)


def valid(px, mid, stop, tick):
    return 0.004 <= (stop - px) / px <= 0.12 and min(stop - px, px - mid) >= tick * (
        1 - 1e-7
    )


def prepare(row, arm, cm, close):
    """One candidate per arm. Revisions are scheduled after completed quarters."""
    start, last = map(int, cm.searchsorted([row.confirm_ms, row.end_ms]))
    if (
        cm[start] != row.confirm_ms
        or cm[last] != row.end_ms
        or close[start] != row.confirm_px
    ):
        raise ValueError("Clock or confirmation changed")
    audit = dict(
        event=row.event,
        arm=arm,
        symbol=row.symbol,
        week_key=row.week_key,
        split=row.split,
        review=row.review,
        confirm_ms=row.confirm_ms,
        status="no_rejection",
        end_ms=row.end_ms,
        short_end=row.short_end,
    )
    mode = "limit" if arm in "BC" else "market"
    levels = getattr(row, arm)
    expire = min(start + 144, last - 1)
    if mode == "market":
        if levels < 0:
            return audit, None
        i = start + 3 * (levels + 1)
        px = close[i]
        if not start < i <= expire or cm[i] % 900000:
            raise ValueError("Rejection clock")
        if arm == "D":
            if not 0 <= row.touch <= levels:
                raise ValueError("OTE touch order")
            audit.update(
                anchor_ms=cm[start + 3 * row.touch],
                anchor_low=row.bases[row.touch] * row.tick,
            )
    else:
        i = start
        px = round(int(levels[0]) * row.tick, row.dec)
        if px - close[i] < row.tick * (1 - 1e-7):
            audit["status"] = "not_resting"
            return audit, None
    if not valid(px, row.mid, row.stop, row.tick):
        audit["status"] = "risk"
        return audit, None
    changes = []
    if mode == "limit":
        for n in np.flatnonzero(np.diff(levels)) + 1:
            at = int(start + n * 3)
            if at >= expire:
                break
            price = round(int(levels[n]) * row.tick, row.dec)
            if not valid(price, row.mid, row.stop, row.tick):
                changes.append(dict(bar_i=at, action="cancel", status="amended_risk"))
                break
            changes.append(dict(bar_i=at, action="modify", entry=price, stop=row.stop))
    audit.update(status="submitted", submitted_ms=cm[i], initial_price=px)
    return audit, dict(
        event=row.event,
        arm=arm,
        draw=0,
        order_mode=mode,
        entry_i=i,
        end_i=last,
        expire_i=expire,
        entry=px,
        stop=row.stop,
        mid=row.mid,
        opp=row.opp,
        changes=changes,
    )


def tape_indices(orders, cm, prices, *, compact=True):
    """Keep every pending print and every possible static order event.

    After the last possible submission or edit, a leg only has a fixed stop,
    a fixed target and an expiry. Each price can trigger at most once. Keep
    the first possible print for EACH level independently, plus its neighbors
    and the terminal bar. No ordering, fills or prices are inferred here.
    Do not use for trails, break-even, MFE or any path-dependent features.
    """
    keep = np.zeros(len(cm), dtype=bool)
    for o in orders:
        a, b = o["entry_i"], o["end_i"]
        if cm[b] - cm[a] != (b - a) * M5:
            raise ValueError("Gap inside order")
        fixed = o["expire_i"] if o["order_mode"] == "limit" else a
        if not compact:
            fixed = b
        keep[a : fixed + 1] = True
        keep[b - 1 : b + 1] = True
        sl = slice(fixed + 1, b + 1)
        for possible in (
            prices[1][sl] >= o["stop"],
            prices[2][sl] <= o["mid"],
            prices[2][sl] <= o["opp"],
        ):
            if possible.any():
                j = fixed + 1 + int(possible.argmax())
                keep[j - 1 : j + 2] = True
    return np.flatnonzero(keep)


def replay(orders, cm, prices, tick, *, compact=True):
    """Send complete pending windows and static bracket events to Nautilus."""
    from yoyo.layers.l3_backtest.nautilus_independent import ExitPolicy, run_native

    if not orders:
        return {}, {}
    ix = tape_indices(orders, cm, prices, compact=compact)

    def local(i):
        j = int(ix.searchsorted(i))
        if ix[j] != i:
            raise ValueError("Missing scheduled close")
        return j

    entries, edits = [], []
    for n, o in enumerate(orders):
        a, b = local(o["entry_i"]), local(o["end_i"])
        for leg in ("mid", "opp"):
            key = f"t{n}_{leg}"
            entries.append(
                dict(
                    trade_id=key,
                    entry_i=a,
                    end_i=b,
                    side=-1,
                    order_mode=o["order_mode"],
                    expire_i=local(o["expire_i"]) if o["order_mode"] == "limit" else b,
                    entry=o["entry"],
                    stop=o["stop"],
                    risk=o["stop"] - o["entry"],
                    target_price=o[leg],
                    cancel_boundary=o["mid"] if o["order_mode"] == "limit" else np.nan,
                )
            )
            for change in o["changes"]:
                edits.append(dict(change, trade_id=key, bar_i=local(change["bar_i"])))
    frame = pd.DataFrame(
        {
            k: v[ix]
            for k, v in zip(["open", "high", "low", "close"], prices, strict=True)
        },
        index=pd.to_datetime(cm[ix], unit="ms", utc=True),
    )
    policy = ExitPolicy(
        trail_arm_r=float("inf"),
        opposite_hour_exit=False,
        round_trip_cost=0.0,
        target_from_entry=True,
        intrabar_path="OHLC",
        monotone_segments=True,
        fill_maker_fee=MAKER,
        fill_taker_fee=TAKER,
    )
    result, _, audit = run_native(
        frame,
        np.full(len(ix), np.nan),
        np.zeros(len(ix)),
        pd.DataFrame(entries),
        policy,
        tick=tick,
        symbol="TKN",
        execution_minutes=5,
        entry_order_mode="limit",
        entry_updates=pd.DataFrame(edits) if edits else None,
        batch_bars=12000 if len(ix) > 16000 else None,
    )
    if (
        audit["version"] != "1.231.0"
        or audit["positions"] != len(result)
        or audit["fills"] != 2 * len(result)
    ):
        raise ValueError("Native reconciliation failed")
    # A same-segment entry stop can close before the target is submitted.
    # Flag the full OHLC ambiguity independently, without changing execution.
    if len(result):
        ex = ix[result.exit_i.to_numpy(dtype=int)]
        result["ambiguous"] = (prices[1][ex] >= result.stop.to_numpy()) & (
            prices[2][ex] <= result.target_price.to_numpy()
        )
    opts = {a["trade_id"]: a for a in audit["opportunities"]}
    fills = {r.trade_id: r for r in result.itertuples()}
    counts = {}
    for u in audit["pending_amendments"]:
        counts[u["trade_id"]] = counts.get(u["trade_id"], 0) + 1
    status, rows = {}, {}
    for n, o in enumerate(orders):
        keys = [f"t{n}_{leg}" for leg in ("mid", "opp")]
        if o["order_mode"] == "limit":
            left, right = (opts[k] for k in keys)
            if any(
                left.get(f) != right.get(f) for f in ["status", "fill_i", "cancelled_i"]
            ):
                raise ValueError("Asymmetric execution")
            status[n] = dict(
                status=left["status"],
                amendments=counts.get(keys[0], 0),
                cancel_ms=cm[ix[left["cancelled_i"]]]
                if "cancelled_i" in left
                else None,
            )
            if left["status"] != "filled":
                continue
        else:
            status[n] = dict(status="filled", amendments=0)
        pair = [fills[k] for k in keys]
        if pair[0].entry_i != pair[1].entry_i or pair[0].entry != pair[1].entry:
            raise ValueError("Inconsistent leg fill")
        rows[n] = [(r, int(ix[r.entry_i]), int(ix[r.exit_i])) for r in pair]
    if len(fills) != 2 * len(rows):
        raise ValueError("Missing leg")
    return status, rows


def combine(order, pair, cm, funding, vol):
    """One independent short, half size per native position, actual fill fees."""
    r, i, _ = pair[0]
    limit = order["arm"] in "BC"
    maker_equiv = limit and order["draw"] > 0
    entry, stop, risk = r.entry, r.stop, r.risk
    meta = dict(
        event=order["event"],
        arm=order["arm"],
        draw=order["draw"],
        entry=entry,
        stop=stop,
        mid=order["mid"],
        opp=order["opp"],
        entry_ms=cm[i],
        end_ms=cm[order["end_i"]],
        vol_bin=vol[i - int(limit)],
        entry_fee="maker_equiv" if maker_equiv else "maker" if limit else "taker",
        ambiguous=False,
        fee_r=0.0,
        gross_r=0.0,
        fund_r=0.0,
        slip10_r=0.0,
        expiry_r=0.0,
    )
    for leg, (fill, _, end) in zip(("mid", "opp"), pair, strict=True):
        if not i <= end <= order["end_i"] or fill.reason not in (0, 1, 4):
            raise ValueError("Unexpected native exit")
        exit_fee = MAKER if fill.reason == 4 else TAKER
        fee = fill.fee_r - ((TAKER - MAKER) * entry / risk if maker_equiv else 0.0)
        expected = (
            (MAKER if limit else TAKER) * entry + exit_fee * fill.exit_price
        ) / risk
        if (
            abs(fee - expected) > 1e-6
            or abs(fill.gross_r - (entry - fill.exit_price) / risk) > 1e-8
        ):
            raise ValueError(("Fill/fee drift", meta, fee, expected))
        meta["gross_r"] += 0.5 * fill.gross_r
        meta["fee_r"] += 0.5 * fee
        meta["expiry_r"] += 0.5 * (fill.gross_r - fee) if fill.reason == 0 else 0.0
        meta["slip10_r"] += (
            0.0005
            * ((0 if limit else entry) + (0 if fill.reason == 4 else fill.exit_price))
            / risk
        )
        cov, cost, _ = LT().compute_trade_real_funding_bp(
            int(cm[i]), int(cm[end]), -1, *funding
        )
        meta["fund_r"] += 0.5 * cost * entry / 10000 / risk if cov else np.nan
        meta["ambiguous"] |= bool(fill.ambiguous)
        meta[leg + "_reason"] = fill.reason
        meta[leg + "_exit"] = fill.exit_price
        meta[leg + "_ms"] = cm[end]
    meta["net_r"] = meta["gross_r"] - meta["fee_r"]
    return meta


def worker(job):
    sym, events, months, signature = job
    dest = CACHE / (sym + ".parquet")
    if dest.exists():
        if set(pd.read_parquet(dest, columns=["signature"]).signature) != {signature}:
            raise ValueError("Stale cache")
        return
    tick, dec = float(events.tick.iat[0]), int(events.dec.iat[0])
    with np.load(SOURCE / "data_5m" / f"{sym}.npz") as z:
        cm = z["ts"] + M5
        prices = LT().snap_ohlc_to_tick(
            *(z[k] for k in ("open", "high", "low", "close")), tick, dec
        )
    ft = fr = np.array([])
    p = SOURCE / "funding_index" / f"{sym}.npz"
    if p.exists():
        with np.load(p) as z:
            ft, fr = z["times"], z["rates"]
    funding = ft, fr, set(months)
    block = np.r_[0, np.cumsum(np.diff(cm) != M5)]
    close = prices[3]
    vol = volatility_bins(close, cm, M5, CFG["vol_edges"])
    before = np.r_[-1, vol[:-1]]
    blocked = np.zeros(len(cm), bool)
    records, orders, details = [], [], []
    for r in events.itertuples():
        for arm in "ABCD":
            audit, o = prepare(r, arm, cm, close)
            records.append(audit)
            if o:
                orders.append(o)
                details.append((r, audit))
    statuses, pairs = replay(orders, cm, prices, tick)
    ledger, refs = [], []
    for n, data in statuses.items():
        r, audit = details[n]
        audit.update(data)
        if n not in pairs:
            continue
        o = orders[n]
        row = combine(o, pairs[n], cm, funding, vol)
        i = pairs[n][0][1]
        if o["order_mode"] == "limit":
            # Reconcile the native match to the level visible BEFORE the fill bar.
            q = (i - o["entry_i"] - 1) // 3
            px = round(int(getattr(r, o["arm"])[q]) * tick, dec)
            audit.update(
                anchor_ms=cm[o["entry_i"] + 3 * q], anchor_low=r.bases[q] * tick
            )
            if abs(row["entry"] - px) > tick * 1e-7 or audit["anchor_ms"] >= cm[i]:
                raise ValueError(
                    ("Noncausal entry", sym, r.event, o["arm"], cm[i], px, row["entry"])
                )
            audit["fill_bar_mid"] = bool(prices[2][i] <= r.mid)
        audit.update(entry_ms=cm[i], entry=row["entry"])
        a, b = cm.searchsorted([cm[i] - 24 * H, cm[i] + 24 * H + 1])
        blocked[a:b] = True
        ledger.append(row)
    for row in ledger:
        i, last = cm.searchsorted([row["entry_ms"], row["end_ms"]])
        v = before if row["arm"] in "BC" else vol
        rng = np.random.default_rng(CFG["seed"] + int(row["event"]) * 100000 + int(i))
        picks = sample_indices(
            cm, block, v, blocked, i, last - i, rng, window=(START, CUT, END)
        )
        for draw, j in enumerate(picks, 1):
            px = close[j]

            def scale(name):
                return LT().align_tick(
                    px * (row[name] / row["entry"]),
                    tick,
                    dec,
                    "ceil" if name == "stop" else "floor",
                )

            st, mid, opp = map(scale, ["stop", "mid", "opp"])
            if not (st > px > mid >= opp > 0 and v[j] == row["vol_bin"]):
                raise ValueError("Control mismatch")
            refs.append(
                dict(
                    event=row["event"],
                    arm=row["arm"],
                    draw=draw,
                    entry_i=j,
                    end_i=j + last - i,
                    entry=px,
                    stop=st,
                    mid=mid,
                    opp=opp,
                    changes=[],
                    order_mode="market",
                )
            )
    _, matched = replay(refs, cm, prices, tick)
    for n, ref in enumerate(refs):
        ledger.append(combine(ref, matched[n], cm, funding, vol))
    result = pd.concat(
        [
            pd.DataFrame(records).assign(kind="opportunity"),
            pd.DataFrame(ledger).assign(kind="trade"),
        ],
        ignore_index=True,
    )
    result["signature"] = signature
    temp = dest.with_suffix(".partial")
    result.to_parquet(temp, index=False)
    temp.replace(dest)


def run():
    import nautilus_trader

    if nautilus_trader.__version__ != "1.231.0":
        raise ValueError("Nautilus version changed")
    CACHE.mkdir(exist_ok=True)
    src = OUT / "schedule_632.parquet"
    s = pd.read_parquet(src)
    months = json.loads((SOURCE / "funding_coverage.json").read_text())
    sig = hashlib.sha256(
        src.read_bytes() + (OUT / "config.json").read_bytes()
    ).hexdigest()
    jobs = [(sym, g, months.get(sym, []), sig) for sym, g in s.groupby("symbol")]
    jobs.sort(key=lambda item: -len(item[1]))
    with ProcessPoolExecutor(max_workers=int(os.getenv("OTE_WORKERS", "6"))) as pool:
        queued = {pool.submit(worker, j): j[0] for j in jobs}
        for n, task in enumerate(as_completed(queued), 1):
            if task.exception():
                for t in queued:
                    t.cancel()
                print("failed", queued[task], flush=True)
                task.result()
            if n % 25 == 0 or n == len(jobs):
                print("completed", n, len(jobs), flush=True)
    df = pd.concat(
        [pd.read_parquet(CACHE / (j[0] + ".parquet")) for j in jobs], ignore_index=True
    )
    a = df[df.kind == "opportunity"].dropna(axis=1, how="all").copy()
    b = df[df.kind == "trade"].dropna(axis=1, how="all").copy()
    b["draw"] = b.draw.astype(int)
    b["ambiguous"] = b.ambiguous.astype(bool)
    if (
        len(a) != 4 * len(s)
        or a.duplicated(["event", "arm"]).any()
        or b.duplicated(["event", "arm", "draw"]).any()
    ):
        raise ValueError("Ledger identity")
    if set(map(tuple, a[a.status == "filled"][["event", "arm"]].values)) != set(
        map(tuple, b[b.draw == 0][["event", "arm"]].values)
    ):
        raise ValueError("Fill reconciliation")
    a["review"] = a.review.astype(bool)
    a.to_parquet(OUT / "opportunities_632.parquet", index=False)
    b.to_parquet(OUT / "ledger_632.parquet", index=False)
    print(pd.crosstab(a.status, a.arm), pd.crosstab(b.draw, b.arm))


if __name__ == "__main__":
    run()
