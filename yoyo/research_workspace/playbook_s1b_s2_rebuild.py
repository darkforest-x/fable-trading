"""Validate native first-wave S1-B under the original V2 15m rejection and Mid policy.

Hourly waves come from the checked-out Swift tracker. Original closes never move
to a new wave. Prices and results are reused only for identical order signatures.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from yoyo.research_workspace.m1d_body import sample_indices, volatility_bins
from yoyo.research_workspace.playbook_s1b_s2 import (
    CFG,
    CUT,
    END,
    OUT,
    START,
    STEP,
    D,
    H,
    V,
    bracket,
)

TAIL = json.loads((OUT / "native_check.json").read_text())["end_exclusive"]


def segment(when):
    return "IS" if when < CUT else "OOS" if when < END else "tail"


def gates(waves, btc, groups, confluence):
    """Join the latest closed 4h BTC bar and line visible at MSB confirmation."""
    a = waves[
        (waves.confirm_close_ms >= START) & (waves.confirm_close_ms < TAIL)
    ].copy()
    a["split"] = a.confirm_close_ms.map(segment)
    a["btc_red"] = (a.confirm_close_ms // (4 * H) * (4 * H)).map(btc).eq(True)
    a = a[a.v3_kind.eq("M1-B")].copy()
    a["tl"] = [
        r.symbol in groups
        and confluence(
            groups[r.symbol],
            r.sweep_open_ms,
            r.sweep_extreme,
            r.confirm_close_ms,
            r.confirm_close,
        )
        for r in a.itertuples()
    ]
    return a


def execute(sym, group, tick, dec, archive, months):
    from yoyo.research_workspace.run_m1d_body import lt, v2

    with np.load(D / "data_5m" / (sym + ".npz")) as z:
        ts = z["ts"]
        ts = ts[ts + STEP <= TAIL]
        prices = lt.snap_ohlc_to_tick(
            *(z[k][: len(ts)] for k in ("open", "high", "low", "close")), tick, dec
        )
    cm = ts + STEP
    block = np.r_[0, np.cumsum(np.diff(cm) != STEP)]
    edges = volatility_bins(prices[3], cm, STEP, CFG["vol_edges"])
    eps = tick * (1 - 1e-7)
    audit, actual = [], []
    for r in group.itertuples():
        e = {
            "symbol": sym,
            "week_key": r.week_key,
            "split": r.split,
            "confirm_close_ms": r.confirm_close_ms,
            "sweep_open_ms": r.sweep_open_ms,
            "msb_open_ms": r.msb_open_ms,
            "msb_source": r.msb_source,
            "status": "geometry",
        }
        audit.append(e)
        stop = lt.align_tick(r.sweep_extreme * 1.0015, tick, dec, "ceil")
        edge = lt.align_tick(r.mon_h, tick, dec, "floor")
        mid = lt.align_tick((r.mon_h + r.mon_l) / 2, tick, dec, "ceil")
        opp = lt.align_tick(r.mon_l, tick, dec, "ceil")
        if (
            not 0.004 <= (stop - edge) / edge <= 0.12
            or min(edge - mid, edge - r.confirm_close, r.confirm_close - mid) < eps
        ):
            continue
        e["status"] = "no_data"
        start = cm.searchsorted(r.confirm_close_ms)
        if start >= len(cm) or cm[start] != r.confirm_close_ms:
            continue
        cutoff = TAIL if r.split == "tail" else END
        last = (
            min(
                cm.searchsorted(min(r.expires_ms, cutoff), side="right"),
                block.searchsorted(block[start], side="right"),
            )
            - 1
        )
        if (
            last <= start + 1
            or min(edge - prices[3][start], prices[3][start] - mid) < eps
        ):
            continue
        ev = {
            "side": -1,
            "mon_h": r.mon_h,
            "mon_l": r.mon_l,
            "mid": mid,
            "stop": stop,
            "sweep_extreme": r.sweep_extreme,
        }
        e["status"] = "no_rejection"
        for name, j, px in v2._scan_right_side_triggers(
            ev, start, last, ts, cm, *prices, block, tick
        ):
            if name != "R15m_reject_12h" or j >= last:
                continue
            e["status"] = "rejection_geometry"
            if (
                min(stop - px, px - mid, px - opp) < eps
                or not 0.004 <= (stop - px) / px <= 0.12
            ):
                continue
            key = sym + "_" + r.week_key
            e.update(
                status="fill",
                entry_ms=int(cm[j]),
                end_ms=int(cm[last]),
                entry=px,
                stop=stop,
                target=mid,
                trade_id=key,
                truncated=cm[last] < r.expires_ms,
            )
            actual.append((e, j, last))
    if not actual:
        return audit, []
    blocked = np.zeros(len(cm), bool)
    for e, i, last in actual:
        lo, hi = cm.searchsorted([cm[i] - 24 * H, cm[i] + 24 * H + 1])
        blocked[lo:hi] = True
    orders, meta, results = [], [], {}
    rng = np.random.default_rng(CFG["seed"] + sum(map(ord, sym)))
    for e, i, last in actual:
        left, right = {"IS": (START, CUT), "OOS": (CUT, END), "tail": (END, TAIL)}[
            e["split"]
        ]
        picks = (
            []
            if cm[last] > right or cm[i] >= right
            else sample_indices(
                cm, block, edges, blocked, i, last - i, rng, window=(left, right, right)
            )
        )
        for n, j in enumerate([i, *picks]):
            px = float(prices[3][j])
            st, tp = e["stop"], e["target"]
            if n:
                st, tp = bracket(-1, e["entry"], px, st, tp, tick, dec, lt.align_tick)
            key = e["trade_id"] + f"/{n}"
            end = j + last - i
            rec = {
                "trade_id": key,
                "ref": e["trade_id"],
                "draw": n,
                "symbol": sym,
                "week_key": e["week_key"],
                "split": e["split"],
                "entry": px,
                "entry_ms": cm[j],
                "end_ms": cm[end],
                "vol_bin": edges[j],
                "stop": st,
                "target": tp,
                "source": "native",
            }
            meta.append(rec)
            sig = (int(cm[j]), px, st, tp)
            if not n and sig in archive and e["split"] != "tail":
                old = archive[sig]
                if old["end_i5"] != end:
                    raise ValueError("Archive horizon changed")
                results[key] = old
                rec["source"] = "parent"
            else:
                orders.append(
                    {
                        "trade_id": key,
                        "entry_i": j,
                        "end_i": end,
                        "side": -1,
                        "block": block[j],
                        "entry": px,
                        "stop": st,
                        "risk": st - px,
                        "target_price": tp,
                    }
                )
    if orders:
        res = v2._run_nautilus_market_legs(
            cm, *prices, block, pd.DataFrame(orders), v2.STATIC_POLICY_OHLC, tick
        )
        if len(res) != len(orders) or not res.trade_id.is_unique:
            raise ValueError("Native reconciliation")
        results.update(res.set_index("trade_id").to_dict("index"))
    path = D / "funding_index" / (sym + ".npz")
    ft = fr = np.array([])
    if path.exists():
        with np.load(path) as z:
            ft, fr = z["times"], z["rates"]
    for row in meta:
        fill = results[row["trade_id"]]
        if (
            row["entry_ms"] != fill["entry_ms"]
            or not row["entry_ms"] <= fill["exit_ms"] <= row["end_ms"]
        ):
            raise ValueError("Native time")
        row.update(
            {
                k: fill[k]
                for k in ("gross_r", "fee_r", "net_r", "exit_ms", "reason", "ambiguous")
            }
        )
        cov, cost, _ = lt.compute_trade_real_funding_bp(
            int(row["entry_ms"]), int(row["exit_ms"]), -1, ft, fr, set(months)
        )
        row["fund_r"] = (
            cost * row["entry"] / (row["stop"] - row["entry"]) / 10000
            if cov
            else np.nan
        )
    return audit, meta


def run():
    from yoyo.research_workspace.run_m1d_body import v1

    waves = pd.read_parquet(OUT / "native_waves_632.parquet")
    btc = pd.read_parquet(D / "btc_regime_4h.parquet").set_index("confirmed_ms")
    lines = pd.read_parquet(D / "v19_lines_all680.parquet")
    found = gates(
        waves,
        btc.btc_4h_ema20 < btc.btc_4h_ema50,
        dict(list(lines.groupby("symbol"))),
        v1._check_4h_res_tl_confluence,
    )
    found.to_parquet(OUT / "s1b_gates_632.parquet", index=False)
    eligible = found[found.tl & found.btc_red]
    print(found.groupby("split").size(), eligible.groupby("split").size(), flush=True)
    universe = pd.read_csv(D / "universe_manifest.csv").set_index("symbol")
    months = json.loads((D / "funding_coverage.json").read_text())
    raw = pd.read_parquet(V / "results_v2_632_5m.parquet")
    old = raw[
        (raw.entry_arm == "R15m_reject_12h")
        & (raw.side == -1)
        & (raw.exit_arm == "T1_mid")
    ]
    p = pd.read_parquet(OUT / "labels_632.parquet")
    old = old.merge(
        p[["symbol", "week_key", "side", "mid", "end_i5"]],
        on=["symbol", "week_key", "side"],
        validate="1:1",
    )
    audit, ledger = [], []
    for sym, g in eligible.groupby("symbol"):
        archive = {
            (r["entry_ms"], r["entry"], r["stop"], r["mid"]): r
            for r in old[old.symbol == sym].to_dict("records")
        }
        a, b = execute(
            sym,
            g,
            float(universe.at[sym, "tick"]),
            int(universe.at[sym, "dec"]),
            archive,
            months.get(sym, []),
        )
        audit.extend(a)
        ledger.extend(b)
    df = pd.DataFrame(audit)
    tr = pd.DataFrame(ledger)
    assert (
        len(df) == len(eligible) and (df.status == "fill").sum() == (tr.draw == 0).sum()
    )
    print(pd.crosstab(df.split, df.status), pd.crosstab(tr.split, tr.draw))
    df.to_csv(OUT / "s1b_candidates_632.csv", index=False)
    tr.to_csv(OUT / "s1b_validation_632.csv", index=False)


if __name__ == "__main__":
    run()
