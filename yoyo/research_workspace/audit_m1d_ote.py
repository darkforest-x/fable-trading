"""Independent prefix, clock and accounting checks for the frozen M1-D study.

Read only raw candles up to each decision for the anchor checks. Later prices
and exits are used exclusively for outcome diagnostics on the native ledger.
"""

from concurrent.futures import ThreadPoolExecutor
import json

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_ote import OUT, SOURCE, H, M5, Q, CUT


def before_touch(low, confirmation, anchor, tick, initial):
    """Return lowest tick from MSB hour and 5m closes through anchor, inclusive."""
    if anchor < confirmation or (anchor - confirmation) % 3:
        raise ValueError("Anchor must be a post-confirmation quarter close")
    prices = low[confirmation + 1 : anchor + 1]
    return (
        min(round(initial / tick), round(prices.min() / tick))
        if len(prices)
        else round(initial / tick)
    )


def raw_check(job):
    symbol, part = job
    with np.load(SOURCE / "data_1h" / f"{symbol}.npz") as z:
        t1, hi1, lo1 = z["ts"], z["high"], z["low"]
    with np.load(SOURCE / "data_5m" / f"{symbol}.npz") as z:
        t = z["ts"] + M5
        o, h, l, c = (z[k] for k in ["open", "high", "low", "close"])
    checked = 0
    for r in part.itertuples():
        sw, bar = t1.searchsorted([r.sweep_ms, r.confirm_ms - H])
        if not (
            sw < bar
            and t1[sw] == r.sweep_ms
            and t1[bar] + H == r.confirm_ms
            and t1[sw] >= r.pivot_ms + H * (2 if r.msb_source == "swing22" else 1)
        ):
            raise ValueError("Invalid pivot visibility")
        start, i = t.searchsorted([r.confirm_ms, r.entry_ms])
        if not (
            t[start] == r.confirm_ms
            and t[i] == r.entry_ms
            and 0 < i - start <= 144
            and t[i] - t[start] == (i - start) * M5
        ):
            raise ValueError("Invalid entry clock")
        tick = r.tick
        peak = round(hi1[sw] / tick)
        price = round(r.entry / tick)
        if r.arm in "AD":
            if t[i] % Q or not (price == round(c[i] / tick) < round(o[i - 2] / tick)):
                raise ValueError("Not a closed red quarter")
            if r.arm == "A":
                if not (
                    round(h[start + 1 : i + 1].max() / tick)
                    >= np.ceil(r.mon_h / tick - 1e-8)
                    > price
                ):
                    raise ValueError("Missing boundary rejection")
                continue
        at = int(t.searchsorted(r.anchor_ms))
        if not (t[at] == r.anchor_ms < t[i] and t[at] % Q == 0):
            raise ValueError("Backdated trigger")
        base = before_touch(l, start, at, tick, lo1[bar])
        if base != round(r.anchor_low / tick):
            raise ValueError("Future low incorporated")
        level = base + ((peak - base) * (705 if r.arm == "C" else 620) + 999) // 1000
        if r.arm in "BC":
            if not (i <= at + 3 and price == level and round(h[i] / tick) >= price):
                raise ValueError("Fill missed its prospective quote")
        else:
            upper = base + (peak - base) * 79 // 100
            if not (
                at + 3 <= i
                and round(h[at + 1 : at + 4].max() / tick) >= level
                and round(l[at + 1 : at + 4].min() / tick) <= upper
                and price < level
            ):
                raise ValueError("Missing OTE rejection")
        checked += 1
    return checked


def verify(opps, ledger, gates):
    actual = ledger[ledger.draw == 0].copy()
    ctrls = ledger[ledger.draw > 0]
    ref = ctrls.merge(
        actual, on=["event", "arm"], suffixes=("_c", "_r"), validate="m:1"
    )
    time, other = ref.entry_ms_r, ref.entry_ms_c
    if not (
        (time % H == other % H)
        & (time // (6 * H) % 4 == other // (6 * H) % 4)
        & ((time - other).abs() <= 720 * H)
        & ((time - other).abs() > 24 * H)
        & ((time < CUT) == (other < CUT))
        & (ref.vol_bin_c == ref.vol_bin_r)
        & (ref.end_ms_r - time == ref.end_ms_c - other)
    ).all():
        raise ValueError("Control clock mismatch")
    for leg in ["mid", "opp"]:
        reason = ledger[leg + "_reason"]
        if not (
            ledger.loc[reason == 0, leg + "_ms"] == ledger.loc[reason == 0, "end_ms"]
        ).all():
            raise ValueError("Unexpected terminal liquidation")
        np.testing.assert_allclose(
            ledger.loc[reason == 4, leg + "_exit"],
            ledger.loc[reason == 4, leg],
            rtol=1e-12,
        )
    raw = (ledger.entry - (ledger.mid_exit + ledger.opp_exit) / 2) / (
        ledger.stop - ledger.entry
    )
    np.testing.assert_allclose(raw - ledger.fee_r, ledger.net_r, atol=1e-8, rtol=0)
    joined = opps[opps.status == "filled"].merge(
        gates[["event", "sweep_ms", "pivot_ms", "msb_source", "tick", "mon_h"]],
        on="event",
        validate="m:1",
    )
    with ThreadPoolExecutor(max_workers=3) as pool:
        n = sum(pool.map(raw_check, joined.groupby("symbol")))
    if n != int(actual.arm.isin(["B", "C", "D"]).sum()):
        raise ValueError("Missing audit rows")
    return dict(
        native_trades=len(actual),
        native_controls=len(ctrls),
        raw_anchor_checks=n,
        raw_fill_checks=len(joined),
        amended_limits=int((joined.amendments > 0).sum()),
        fill_bar_mid=int(joined.fill_bar_mid.eq(True).sum()),
        ambiguous=int(actual.ambiguous.sum()),
        status="passed",
    )


def diagnostics(opps, ledger):
    controls = ledger[ledger.draw > 0].groupby(["event", "arm"]).net_r.mean()
    trades = ledger[ledger.draw == 0].join(
        controls.rename("random"), on=["event", "arm"]
    )
    x = opps[~opps.review][["event", "arm", "split", "week_key", "short_end"]].merge(
        trades, on=["event", "arm"], how="left", validate="1:1"
    )
    rows = []
    for period, g in x.groupby("split"):
        for arm, b in g.groupby("arm"):
            by_week = b.groupby("week_key").net_r.sum()
            valid = b.random.notna()
            rows.append(
                dict(
                    split=period,
                    arm=arm,
                    net_sum=b.net_r.sum(),
                    control_per_trade=b.random.mean(),
                    paired_real_per_trade=b.loc[valid, "net_r"].mean(),
                    no_best_week_sum=b.net_r.sum() - by_week.max(),
                    no_worst_week_sum=b.net_r.sum() - by_week.min(),
                    full_horizon_sum=b.loc[~b.short_end, "net_r"].sum(),
                    no_expiry_sum=(b.net_r - b.expiry_r).sum(),
                    after_slip_per_event=(b.net_r - b.slip10_r).sum() / len(b),
                    full_horizon_n=int((~b.short_end).sum()),
                )
            )
    pd.DataFrame(rows).to_csv(
        OUT / "sensitivity_632.csv", index=False, float_format="%.9f"
    )


def run():
    opps = pd.read_parquet(OUT / "opportunities_632.parquet")
    ledger = pd.read_parquet(OUT / "ledger_632.parquet")
    gates = pd.read_parquet(OUT / "gates_632.parquet")
    audit = verify(opps, ledger, gates)
    diagnostics(opps, ledger)
    audit.update(
        waves=len(gates),
        symbols=gates.symbol.nunique(),
        gates=gates.gate.value_counts().to_dict(),
        eligible_symbols=opps.symbol.nunique(),
        main_symbols=opps.loc[~opps.review, "symbol"].nunique(),
    )
    (OUT / "audit_632.json").write_text(json.dumps(audit, indent=2) + "\n")
    print(audit)


if __name__ == "__main__":
    run()
