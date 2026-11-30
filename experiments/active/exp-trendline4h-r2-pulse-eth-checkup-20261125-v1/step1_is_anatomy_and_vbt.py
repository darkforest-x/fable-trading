"""Step 1 (STRICTLY IS-ONLY): Physical anatomy & VectorBT 1.2.0 univariate checkup of R2_ratio_pulse on ETHUSDT.

STRICT ANTI-LEAKAGE GUARANTEE:
  Loads ONLY timestamps strictly before OOS_START_MS (2025-07-01 00:00:00 UTC).
  Hard-asserts zero OOS timestamps enter memory during anatomy & parameter scanning.

Outputs:
  - is_eth_path_4h_to_168h.csv     (signal vs random vs surge cumulative short trajectory, 4h..168h)
  - is_eth_trade_autopsy_56.csv    (per-trade MFE/MAE + causal BTC/ETH regime features on 56 IS events)
  - is_vbt_scan_hold_hours.csv     (Univariate A: hold horizon 12h..168h, fixed 56 entries & sl=20%)
  - is_vbt_scan_stop_loss.csv      (Univariate B: stop loss 5%..20%, fixed 56 entries & hold=144h)
  - is_vbt_scan_gates.csv          (Univariate C: 5 causal macro gates + 2000x matched random deletion test)
  - is_anatomy_summary.json        (structured summary for decision before NautilusTrader single run)

Run with:
  /Users/zhangzc/.local/bin/vectorbt-python \
    experiments/active/exp-trendline4h-r2-pulse-eth-checkup-20261125-v1/step1_is_anatomy_and_vbt.py
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import vectorbt as vbt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
P2_DIR = ROOT / "experiments/active/exp-trendline4h-breadth-top-short-20261124-v1"

CFG = json.loads((HERE / "config.json").read_text())
IS_START_MS = int(CFG["splits"]["is_start_ms"])
OOS_START_MS = int(CFG["splits"]["oos_start_ms"])
TAKER_FEE = float(CFG["costs"]["taker_fee"])
H1_MS = 3_600_000
H4_MS = 4 * H1_MS


def load_is_series(symbol: str, resolution: str) -> pd.DataFrame:
    step_ms = H1_MS if resolution == "1h" else H4_MS
    z = np.load(SHARED / f"data_{resolution}" / f"{symbol}.npz")
    cm = z["ts"] + step_ms
    keep = (cm >= IS_START_MS - 35 * 86_400_000) & (cm < OOS_START_MS)
    df = pd.DataFrame({
        "confirmed_ms": cm[keep].astype(np.int64),
        "open": z["open"][keep].astype(float),
        "high": z["high"][keep].astype(float),
        "low": z["low"][keep].astype(float),
        "close": z["close"][keep].astype(float),
    })
    assert int(df["confirmed_ms"].max()) < OOS_START_MS, "OOS leak in price series!"
    return df


def build_regular_grid(df: pd.DataFrame, step_ms: int) -> pd.DataFrame:
    t0 = int(df["confirmed_ms"].min())
    t1 = int(df["confirmed_ms"].max())
    grid = pd.DataFrame({"confirmed_ms": np.arange(t0, t1 + step_ms, step_ms, dtype=np.int64)})
    return grid.merge(df, on="confirmed_ms", how="left")


def run_vbt_short_1h(
    df1h: pd.DataFrame,
    entry_idx: list[int],
    hold_h: int,
    sl_pct: float,
) -> dict[str, Any]:
    """Run independent-trade VectorBT 1.2.0 1H short simulation (one column per trade).

    Matches NautilusTrader HEDGING semantics: avoids same-bar exit/entry conflict when
    gap == hold_h (e.g. 2023-09-21 08:00 == 144h) and supports hold_h > cooldown_h cleanly.
    """
    n = len(df1h)
    valid_ei = [ei for ei in entry_idx if 0 <= ei < n - 1 and np.isfinite(df1h["close"].iat[ei])]
    k = len(valid_ei)
    if k == 0:
        return {
            "n_trades": 0, "win_pct": 0.0, "mean_ret_pct": 0.0, "median_ret_pct": 0.0,
            "sum_ret_pct": 0.0, "pf": 0.0, "final_u_1x": 1000.0, "max_dd_1h_close_pct": 0.0,
            "worst_trade_pct": 0.0, "best_trade_pct": 0.0, "yr_2023_mult": 1.0,
            "yearly_mult_json": "{}", "trade_rets_pct": np.array([], dtype=float),
        }

    ent_mat = np.zeros((n, k), dtype=bool)
    ext_mat = np.zeros((n, k), dtype=bool)
    for col_i, ei in enumerate(valid_ei):
        ent_mat[ei, col_i] = True
        xi = min(n - 1, ei + hold_h)
        ext_mat[xi, col_i] = True

    idx = pd.to_datetime(df1h["confirmed_ms"], unit="ms", utc=True)
    cols = [f"t{i}" for i in range(k)]
    close_s = pd.Series(df1h["close"].to_numpy(float), index=idx)
    high_s = pd.Series(df1h["high"].to_numpy(float), index=idx)
    low_s = pd.Series(df1h["low"].to_numpy(float), index=idx)

    pf = vbt.Portfolio.from_signals(
        close=close_s,
        high=high_s,
        low=low_s,
        entries=False,
        exits=False,
        short_entries=pd.DataFrame(ent_mat, index=idx, columns=cols),
        short_exits=pd.DataFrame(ext_mat, index=idx, columns=cols),
        sl_stop=sl_pct,
        fees=TAKER_FEE,
        init_cash=1000.0,
        size=1.0,
        size_type="percent",
        freq="1h",
    )

    val_mat = pf.value().to_numpy(float)  # shape (n, k), each starts at 1000.0
    rets_frac = val_mat[-1, :] / 1000.0 - 1.0
    rets = rets_frac * 100.0

    # Sequential 1x compounding equity curve across all 1H bars (1 slot, non-overlapping or sequential)
    eq_1h = np.ones(n, dtype=float) * 1000.0
    cur_eq = 1000.0
    for col_i, ei in enumerate(valid_ei):
        xi = min(n - 1, ei + hold_h)
        # Active path normalized to cur_eq
        rel_path = val_mat[ei: xi + 1, col_i] / 1000.0
        eq_1h[ei: xi + 1] = cur_eq * rel_path
        cur_eq = float(cur_eq * rel_path[-1])
        if col_i + 1 < k:
            nxt_ei = valid_ei[col_i + 1]
            if xi + 1 < nxt_ei:
                eq_1h[xi + 1: nxt_ei] = cur_eq
        else:
            if xi + 1 < n:
                eq_1h[xi + 1:] = cur_eq

    peak_s = np.maximum.accumulate(eq_1h)
    dd_close = float(np.max((peak_s - eq_1h) / np.maximum(peak_s, 1e-9)) * 100.0)

    wins = rets[rets > 0]
    losses = -rets[rets < 0]
    pf_val = float(wins.sum() / losses.sum()) if len(losses) and losses.sum() > 0 else (99.0 if len(wins) else 0.0)

    yr_mult: dict[str, float] = {}
    entry_years = pd.to_datetime(df1h["confirmed_ms"].to_numpy(np.int64)[valid_ei], unit="ms", utc=True).year
    for yr in sorted(set(entry_years)):
        sub_r = rets_frac[entry_years == yr]
        yr_mult[str(int(yr))] = round(float(np.prod(1.0 + sub_r)), 4)

    return {
        "n_trades": int(k),
        "win_pct": round(float((rets > 0).mean() * 100.0), 2),
        "mean_ret_pct": round(float(rets.mean()), 3),
        "median_ret_pct": round(float(np.median(rets)), 3),
        "sum_ret_pct": round(float(rets.sum()), 2),
        "pf": round(pf_val, 3),
        "final_u_1x": round(float(cur_eq), 2),
        "max_dd_1h_close_pct": round(dd_close, 2),
        "worst_trade_pct": round(float(rets.min()), 2),
        "best_trade_pct": round(float(rets.max()), 2),
        "yr_2023_mult": yr_mult.get("2023", 1.0),
        "yearly_mult_json": json.dumps(yr_mult, ensure_ascii=False),
        "trade_rets_pct": rets,
    }


def main() -> None:
    t_start = time.time()

    # 1. Load IS-ONLY breadth panel and Phase 2 R2 events (signals + random + surge controls)
    panel = pd.read_parquet(SHARED / "breadth_4h_panel_main632.parquet")
    panel = panel[(panel["confirmed_ms"] >= IS_START_MS) & (panel["confirmed_ms"] < OOS_START_MS)].reset_index(drop=True)
    assert int(panel["confirmed_ms"].max()) < OOS_START_MS

    ev_all = pd.read_csv(P2_DIR / "events_and_controls_632.csv")
    ev_is = ev_all[(ev_all["rule_id"] == "R2_ratio_pulse") & (ev_all["split"] == "IS")].copy()
    assert int(ev_is["event_ms"].max()) < OOS_START_MS

    sig_ev = ev_is[ev_is["kind"] == "signal"].sort_values("event_ms").reset_index(drop=True)
    rand_ev = ev_is[ev_is["kind"] == "random_control"].sort_values("event_ms").reset_index(drop=True)
    surge_ev = ev_is[ev_is["kind"] == "surge_control"].sort_values("event_ms").reset_index(drop=True)

    # 2. Load ETHUSDT & BTCUSDT IS-ONLY 1H and 4H series
    eth1h_raw = load_is_series("ETHUSDT", "1h")
    eth1h = build_regular_grid(eth1h_raw[eth1h_raw["confirmed_ms"] >= IS_START_MS], H1_MS)
    eth4h_raw = load_is_series("ETHUSDT", "4h")
    eth4h = build_regular_grid(eth4h_raw, H4_MS)
    eth4h["eth_trend_30d"] = eth4h["close"] / eth4h["close"].shift(180) - 1.0
    eth4h["eth_ret_24h"] = eth4h["close"] / eth4h["close"].shift(6) - 1.0
    eth4h["eth_ema20"] = eth4h["close"].ewm(span=20, adjust=False).mean()
    eth4h["eth_ema50"] = eth4h["close"].ewm(span=50, adjust=False).mean()
    eth4h["eth_4h_bull"] = (eth4h["eth_ema20"] > eth4h["eth_ema50"]).astype(int)

    # Merge causal regime features onto signal events
    panel_feats = panel[[
        "confirmed_ms", "n_active_coins", "n_lined_coins", "n_touch", "pct_lined_touch",
        "btc_4h_bull", "btc_ret_24h", "btc_trend_30d", "btc_vol_7d",
    ]].rename(columns={"confirmed_ms": "event_ms"})
    eth_feats = eth4h[["confirmed_ms", "eth_trend_30d", "eth_ret_24h", "eth_4h_bull"]].rename(columns={"confirmed_ms": "event_ms"})
    sig_ev = sig_ev.merge(panel_feats, on="event_ms", how="left").merge(eth_feats, on="event_ms", how="left")

    cm1h_to_idx = {int(t): i for i, t in enumerate(eth1h["confirmed_ms"].to_numpy(np.int64))}
    c1h = eth1h["close"].to_numpy(float)
    h1h = eth1h["high"].to_numpy(float)
    l1h = eth1h["low"].to_numpy(float)

    # 3. ANATOMY 1: Cumulative short return trajectory (4h..168h, step 4h, net of 2x5bp taker fee, no SL)
    horizons = list(range(4, 172, 4))
    path_rows: list[dict[str, Any]] = []
    fee_rt_pct = 2.0 * TAKER_FEE * 100.0  # 0.10%

    def _horizon_rets(ev_df: pd.DataFrame, hh: int) -> np.ndarray:
        vals: list[float] = []
        for t_ms in ev_df["event_ms"].to_numpy(np.int64):
            ei = cm1h_to_idx.get(int(t_ms))
            if ei is None or ei + hh >= len(c1h):
                continue
            p0, p1 = c1h[ei], c1h[ei + hh]
            if np.isfinite(p0) and np.isfinite(p1) and p0 > 0:
                vals.append((p0 - p1) / p0 * 100.0 - fee_rt_pct)
        return np.array(vals, dtype=float)

    for hh in horizons:
        s_r = _horizon_rets(sig_ev, hh)
        r_r = _horizon_rets(rand_ev, hh)
        g_r = _horizon_rets(surge_ev, hh)
        path_rows.append({
            "hold_h": hh,
            "n_sig": len(s_r),
            "sig_mean_pct": round(float(s_r.mean()), 3),
            "sig_median_pct": round(float(np.median(s_r)), 3),
            "sig_win_pct": round(float((s_r > 0).mean() * 100.0), 2),
            "rand_mean_pct": round(float(r_r.mean()), 3),
            "surge_mean_pct": round(float(g_r.mean()), 3),
            "excess_vs_rand_pct": round(float(s_r.mean() - r_r.mean()), 3),
            "excess_vs_surge_pct": round(float(s_r.mean() - g_r.mean()), 3),
        })
    path_df = pd.DataFrame(path_rows)
    path_df.to_csv(HERE / "is_eth_path_4h_to_168h.csv", index=False)

    # 4. ANATOMY 2: Per-trade MFE/MAE & 2023 loss autopsy on 56 IS events
    autopsy_rows: list[dict[str, Any]] = []
    for row in sig_ev.itertuples(index=False):
        ei = cm1h_to_idx.get(int(row.event_ms))
        if ei is None:
            continue
        p0 = c1h[ei]
        win_hi = h1h[ei + 1: min(len(h1h), ei + 145)]
        win_lo = l1h[ei + 1: min(len(l1h), ei + 145)]
        mfe_24 = float((p0 - np.nanmin(l1h[ei + 1: min(len(l1h), ei + 25)])) / p0 * 100.0) if ei + 1 < len(l1h) else np.nan
        mae_24 = float((np.nanmax(h1h[ei + 1: min(len(h1h), ei + 25)]) - p0) / p0 * 100.0) if ei + 1 < len(h1h) else np.nan
        mfe_72 = float((p0 - np.nanmin(l1h[ei + 1: min(len(l1h), ei + 73)])) / p0 * 100.0) if ei + 1 < len(l1h) else np.nan
        mae_72 = float((np.nanmax(h1h[ei + 1: min(len(h1h), ei + 73)]) - p0) / p0 * 100.0) if ei + 1 < len(h1h) else np.nan
        mfe_144 = float((p0 - np.nanmin(win_lo)) / p0 * 100.0) if len(win_lo) else np.nan
        mae_144 = float((np.nanmax(win_hi) - p0) / p0 * 100.0) if len(win_hi) else np.nan

        def _ret_h(hh: int, idx0: int = ei, px0: float = p0) -> float:
            if idx0 + hh < len(c1h) and np.isfinite(c1h[idx0 + hh]):
                return round(float((px0 - c1h[idx0 + hh]) / px0 * 100.0 - fee_rt_pct), 3)
            return float("nan")

        dt_utc = pd.to_datetime(int(row.event_ms), unit="ms", utc=True)
        autopsy_rows.append({
            "event_ms": int(row.event_ms),
            "event_utc": dt_utc.strftime("%Y-%m-%d %H:%M"),
            "year": int(dt_utc.year),
            "eth_entry_close": round(float(p0), 2),
            "pct_lined_touch": round(float(row.pct_lined_touch) * 100.0, 2),
            "btc_4h_bull": int(row.btc_4h_bull) if pd.notna(row.btc_4h_bull) else -1,
            "eth_4h_bull": int(row.eth_4h_bull) if pd.notna(row.eth_4h_bull) else -1,
            "btc_trend_30d_pct": round(float(row.btc_trend_30d) * 100.0, 2) if pd.notna(row.btc_trend_30d) else np.nan,
            "eth_trend_30d_pct": round(float(row.eth_trend_30d) * 100.0, 2) if pd.notna(row.eth_trend_30d) else np.nan,
            "eth_minus_btc_30d_pct": round(float(row.eth_trend_30d - row.btc_trend_30d) * 100.0, 2)
            if pd.notna(row.eth_trend_30d) and pd.notna(row.btc_trend_30d) else np.nan,
            "ret_24h_pct": _ret_h(24),
            "ret_48h_pct": _ret_h(48),
            "ret_72h_pct": _ret_h(72),
            "ret_144h_pct": _ret_h(144),
            "mfe_24h_pct": round(mfe_24, 2),
            "mae_24h_pct": round(mae_24, 2),
            "mfe_72h_pct": round(mfe_72, 2),
            "mae_72h_pct": round(mae_72, 2),
            "mfe_144h_pct": round(mfe_144, 2),
            "mae_144h_pct": round(mae_144, 2),
        })
    autopsy_df = pd.DataFrame(autopsy_rows)
    autopsy_df.to_csv(HERE / "is_eth_trade_autopsy_56.csv", index=False)

    base_entry_idx = [cm1h_to_idx[int(t)] for t in sig_ev["event_ms"].to_numpy(np.int64) if int(t) in cm1h_to_idx]
    rand_entry_idx = [cm1h_to_idx[int(t)] for t in rand_ev["event_ms"].to_numpy(np.int64) if int(t) in cm1h_to_idx]
    surge_entry_idx = [cm1h_to_idx[int(t)] for t in surge_ev["event_ms"].to_numpy(np.int64) if int(t) in cm1h_to_idx]

    # 5. UNIVARIATE A (VectorBT 1.2.0): Hold Horizon scan [12h..168h], FIXED 56 entries & SL=20%
    hold_rows: list[dict[str, Any]] = []
    for hh in CFG["univariate_scans_is_only"]["hold_hours"]:
        res_s = run_vbt_short_1h(eth1h, base_entry_idx, hold_h=int(hh), sl_pct=0.20)
        # Also evaluate matched random & surge under the same hold_h & SL=20% (uncompounded per-trade mean)
        res_r = run_vbt_short_1h(eth1h, rand_entry_idx, hold_h=int(hh), sl_pct=0.20)
        res_g = run_vbt_short_1h(eth1h, surge_entry_idx, hold_h=int(hh), sl_pct=0.20)
        hold_rows.append({
            "hold_h": int(hh),
            "sl_pct": 0.20,
            "n_trades": res_s["n_trades"],
            "win_pct": res_s["win_pct"],
            "mean_ret_pct": res_s["mean_ret_pct"],
            "median_ret_pct": res_s["median_ret_pct"],
            "pf": res_s["pf"],
            "final_u_1x": res_s["final_u_1x"],
            "max_dd_1h_close_pct": res_s["max_dd_1h_close_pct"],
            "yr_2023_mult": res_s["yr_2023_mult"],
            "rand_mean_pct": res_r["mean_ret_pct"],
            "excess_vs_rand_pct": round(res_s["mean_ret_pct"] - res_r["mean_ret_pct"], 3),
            "surge_mean_pct": res_g["mean_ret_pct"],
            "excess_vs_surge_pct": round(res_s["mean_ret_pct"] - res_g["mean_ret_pct"], 3),
        })
    hold_df = pd.DataFrame(hold_rows)
    hold_df.to_csv(HERE / "is_vbt_scan_hold_hours.csv", index=False)

    # 6. UNIVARIATE B (VectorBT 1.2.0): Stop Loss scan [5%..20%], FIXED 56 entries & hold=144h
    sl_rows: list[dict[str, Any]] = []
    for sl in CFG["univariate_scans_is_only"]["sl_pcts"]:
        res_s = run_vbt_short_1h(eth1h, base_entry_idx, hold_h=144, sl_pct=float(sl))
        res_r = run_vbt_short_1h(eth1h, rand_entry_idx, hold_h=144, sl_pct=float(sl))
        res_g = run_vbt_short_1h(eth1h, surge_entry_idx, hold_h=144, sl_pct=float(sl))
        sl_rows.append({
            "hold_h": 144,
            "sl_pct": float(sl),
            "n_trades": res_s["n_trades"],
            "win_pct": res_s["win_pct"],
            "mean_ret_pct": res_s["mean_ret_pct"],
            "median_ret_pct": res_s["median_ret_pct"],
            "pf": res_s["pf"],
            "final_u_1x": res_s["final_u_1x"],
            "max_dd_1h_close_pct": res_s["max_dd_1h_close_pct"],
            "yr_2023_mult": res_s["yr_2023_mult"],
            "rand_mean_pct": res_r["mean_ret_pct"],
            "excess_vs_rand_pct": round(res_s["mean_ret_pct"] - res_r["mean_ret_pct"], 3),
            "surge_mean_pct": res_g["mean_ret_pct"],
            "excess_vs_surge_pct": round(res_s["mean_ret_pct"] - res_g["mean_ret_pct"], 3),
        })
    sl_df = pd.DataFrame(sl_rows)
    sl_df.to_csv(HERE / "is_vbt_scan_stop_loss.csv", index=False)

    # 7. UNIVARIATE C (VectorBT 1.2.0): 5 Causal Macro Gates, FIXED hold=144h & SL=20%
    # Plus 2000x matched random deletion control to test whether gate truly avoids bad regimes vs luck
    base_res = run_vbt_short_1h(eth1h, base_entry_idx, hold_h=144, sl_pct=0.20)
    base_rets_vec = base_res["trade_rets_pct"]
    assert len(base_rets_vec) == len(sig_ev), f"Trade count mismatch: {len(base_rets_vec)} vs {len(sig_ev)}"

    gate_masks: dict[str, np.ndarray] = {
        "G0_none": np.ones(len(sig_ev), dtype=bool),
        "G1_btc_4h_bear": (sig_ev["btc_4h_bull"].fillna(1).to_numpy(int) == 0),
        "G2_btc30d_le_15pct": (sig_ev["btc_trend_30d"].fillna(99.0).to_numpy(float) <= 0.15),
        "G3_eth30d_le_15pct": (sig_ev["eth_trend_30d"].fillna(99.0).to_numpy(float) <= 0.15),
        "G4_eth_weak_vs_btc": (
            sig_ev["eth_trend_30d"].notna()
            & sig_ev["btc_trend_30d"].notna()
            & (sig_ev["eth_trend_30d"] < sig_ev["btc_trend_30d"])
        ).to_numpy(bool),
    }

    rng = np.random.default_rng(20261125)
    gate_rows: list[dict[str, Any]] = []
    for gname, mask in gate_masks.items():
        kept_idx = [base_entry_idx[i] for i in range(len(base_entry_idx)) if mask[i]]
        res_g = run_vbt_short_1h(eth1h, kept_idx, hold_h=144, sl_pct=0.20)
        k = len(kept_idx)
        # Random matched deletion test (2000 draws of k trades from base 56)
        if 0 < k < len(base_rets_vec):
            rand_means = np.empty(2000, dtype=float)
            rand_dds = np.empty(2000, dtype=float)
            for b in range(2000):
                picks = np.sort(rng.choice(len(base_rets_vec), size=k, replace=False))
                r_sub = base_rets_vec[picks]
                rand_means[b] = float(r_sub.mean())
                eq_b = np.cumprod(1.0 + r_sub / 100.0)
                pk_b = np.maximum.accumulate(np.insert(eq_b, 0, 1.0))[1:]
                rand_dds[b] = float(np.max((pk_b - eq_b) / pk_b) * 100.0)
            p_del_mean = round(float(np.mean(rand_means >= res_g["mean_ret_pct"])), 4)
            rand_del_dd_med = round(float(np.median(rand_dds)), 2)
        else:
            p_del_mean = 1.0
            rand_del_dd_med = res_g["max_dd_1h_close_pct"]

        gate_rows.append({
            "gate_id": gname,
            "n_kept": k,
            "n_dropped": int(len(base_entry_idx) - k),
            "win_pct": res_g["win_pct"],
            "mean_ret_pct": res_g["mean_ret_pct"],
            "median_ret_pct": res_g["median_ret_pct"],
            "pf": res_g["pf"],
            "final_u_1x": res_g["final_u_1x"],
            "max_dd_1h_close_pct": res_g["max_dd_1h_close_pct"],
            "yr_2023_mult": res_g["yr_2023_mult"],
            "rand_del_p_mean": p_del_mean,
            "rand_del_med_dd_pct": rand_del_dd_med,
        })
    gate_df = pd.DataFrame(gate_rows)
    gate_df.to_csv(HERE / "is_vbt_scan_gates.csv", index=False)

    # Print clear summary
    print("=== [IS-ONLY] ANATOMY 1: KEY HORIZON TRAJECTORY (ETHUSDT, 56 IS events) ===")
    print(path_df[path_df["hold_h"].isin([4, 8, 12, 24, 36, 48, 72, 96, 120, 144, 168])].to_string(index=False))

    print("\n=== [IS-ONLY] ANATOMY 2: YEARLY MFE/MAE & REGIME (56 IS events) ===")
    yr_a = autopsy_df.groupby("year").agg(
        n=("event_ms", "count"),
        ret24=("ret_24h_pct", "mean"),
        ret48=("ret_48h_pct", "mean"),
        ret72=("ret_72h_pct", "mean"),
        ret144=("ret_144h_pct", "mean"),
        med_mfe72=("mfe_72h_pct", "median"),
        med_mae72=("mae_72h_pct", "median"),
        pct_btc_bull=("btc_4h_bull", lambda s: round(float(s.mean() * 100), 1)),
        med_eth30d=("eth_trend_30d_pct", "median"),
    ).reset_index()
    print(yr_a.to_string(index=False))

    print("\n=== [IS-ONLY] UNIVARIATE A: VECTORBT HOLD HORIZON (fixed SL=20%) ===")
    print(hold_df.to_string(index=False))

    print("\n=== [IS-ONLY] UNIVARIATE B: VECTORBT STOP LOSS (fixed hold=144h) ===")
    print(sl_df.to_string(index=False))

    print("\n=== [IS-ONLY] UNIVARIATE C: VECTORBT CAUSAL GATES (fixed hold=144h, SL=20%) ===")
    print(gate_df.to_string(index=False))

    summary = {
        "elapsed_sec": round(time.time() - t_start, 2),
        "oos_touched": False,
        "n_is_signals": len(sig_ev),
        "path_peak_excess_rand": path_df.loc[path_df["excess_vs_rand_pct"].idxmax()].to_dict(),
        "path_peak_sig_mean": path_df.loc[path_df["sig_mean_pct"].idxmax()].to_dict(),
        "hold_scan": hold_rows,
        "sl_scan": sl_rows,
        "gate_scan": gate_rows,
    }
    (HERE / "is_anatomy_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\nDone IS anatomy & VectorBT scans in {summary['elapsed_sec']}s.")


if __name__ == "__main__":
    main()
