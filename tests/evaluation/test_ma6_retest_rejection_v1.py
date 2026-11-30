"""Tests for yoyo.evaluation.ma6_retest_rejection_v1 (causal signals, zero-lookahead, Nautilus Lv1 fees)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from yoyo.evaluation import ma6_retest_rejection_v1 as rr


def _base_cfg(tmp_path: Path | None = None) -> dict:
    cfg = rr.load_config(rr.DEFAULT_CONFIG)
    if tmp_path is not None:
        cfg = json.loads(json.dumps(cfg))
        cfg["data"]["base_5m_series"] = str(tmp_path / "base")
        cfg["data"]["tail_5m_series"] = str(tmp_path / "tail")
        cfg["controls"]["per_signal"] = 2
    return cfg


def _make_dense_5m_series(
    periods: int = 860,
    start: str = "2024-06-01T00:00:00Z",
    side: int = -1,
    active_break: bool = True,
    break_i: int = 760,
) -> pd.DataFrame:
    """Build deterministic gap-free 5m series that tangles 6 MAs then breaks out and retest-rejects."""
    t0 = int(pd.Timestamp(start).value // 10**6)
    ts = np.arange(periods, dtype=np.int64) * 300_000 + t0
    i = np.arange(periods, dtype=float)
    # Oscillate smoothly around 100.00 so all 6 MAs weave and compress tightly with frequent pair flips.
    wave = 0.06 * np.sin(2.0 * np.pi * i / 8.0) + 0.03 * np.sin(2.0 * np.pi * i / 13.0)
    close = np.round(100.0 + wave, 2)
    open_ = np.roll(close, 1)
    open_[0] = 100.0
    high = np.round(np.maximum(open_, close) + 0.04, 2)
    low = np.round(np.minimum(open_, close) - 0.04, 2)
    vol = np.full(periods, 1000.0)

    b = break_i
    if side == -1:
        # Ensure bar b-1 finishes at/inside ribbon so bar b is a clean first downside cross.
        open_[b - 1], close[b - 1] = 100.00, 100.03
        high[b - 1], low[b - 1] = 100.06, 99.96
        # Breakout bar b: clean close below ribbon + optional active volume surge.
        open_[b] = 100.02
        close[b] = 99.10
        high[b] = 100.05
        low[b] = 99.05
        vol[b] = 3000.0 if active_break else 1000.0
        # Retest-rejection bar b+1: wick rebounds inside MA ribbon (~99.95), closes red well below ribbon.
        open_[b + 1] = 99.20
        high[b + 1] = 99.98
        low[b + 1] = 98.95
        close[b + 1] = 99.00
        # Following bars drift lower to allow 2R target or 1R+EMA20 trail to trigger cleanly.
        for k in range(b + 2, periods):
            step = k - (b + 1)
            px = max(85.0, 99.00 - 0.25 * step)
            open_[k] = round(px + 0.08, 2)
            close[k] = round(px, 2)
            high[k] = round(px + 0.12, 2)
            low[k] = round(px - 0.10, 2)
    else:
        open_[b - 1], close[b - 1] = 100.00, 99.97
        high[b - 1], low[b - 1] = 100.04, 99.94
        open_[b] = 99.98
        close[b] = 100.90
        high[b] = 100.95
        low[b] = 99.95
        vol[b] = 3000.0 if active_break else 1000.0
        open_[b + 1] = 100.80
        low[b + 1] = 100.02
        high[b + 1] = 101.05
        close[b + 1] = 101.00
        for k in range(b + 2, periods):
            step = k - (b + 1)
            px = min(120.0, 101.00 + 0.25 * step)
            open_[k] = round(px - 0.08, 2)
            close[k] = round(px, 2)
            high[k] = round(px + 0.10, 2)
            low[k] = round(px - 0.12, 2)

    return pd.DataFrame({
        "ts": ts,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
    })


def test_detect_synthetic_retest_rejection_short_and_long():
    cfg = _base_cfg()
    for side in (-1, 1):
        raw = _make_dense_5m_series(side=side, active_break=True)
        tick, dec = rr.infer_tick(raw[["open", "high", "low", "close"]].to_numpy(float))
        assert tick == 0.01 and dec == 2
        bars, f = rr.prepare_tf_features(raw, 5, cfg)
        cands = rr.detect_tf_candidates(bars, f, 5, cfg, tick, dec)
        hits_at_761 = [c for c in cands if c["signal_i"] == 761 and c["side"] == side]
        assert len(hits_at_761) == 1
        hit = hits_at_761[0]
        assert hit["break_i"] == 760
        assert hit["retest_lag"] == 1
        assert hit["arm_mid"] is True
        assert hit["arm_tight"] is True
        assert hit["arm_active"] is True
        if side == -1:
            assert hit["stop_px"] > max(raw.loc[761, "high"], f["rope_hi"].iloc[761])
        else:
            assert hit["stop_px"] < min(raw.loc[761, "low"], f["rope_lo"].iloc[761])


def test_invalidation_blocks_retest_after_opposite_ribbon_cross():
    cfg = _base_cfg()
    raw = _make_dense_5m_series(side=-1, active_break=True)
    # Force bar 761 to reverse completely and close well above rope_hi (~100.05) -> invalidates break 760.
    raw.loc[761, ["open", "high", "low", "close"]] = [99.20, 100.80, 99.15, 100.60]
    # Bar 762 falls back below ribbon without a valid dense knot right before 762 (past_width got blown up).
    raw.loc[762, ["open", "high", "low", "close"]] = [100.55, 100.58, 98.90, 99.00]
    tick, dec = rr.infer_tick(raw[["open", "high", "low", "close"]].to_numpy(float))
    bars, f = rr.prepare_tf_features(raw, 5, cfg)
    cands = rr.detect_tf_candidates(bars, f, 5, cfg, tick, dec)
    assert all(c["break_i"] != 760 for c in cands)


def test_future_mutation_zero_lookahead():
    cfg = _base_cfg()
    t0 = int(pd.Timestamp("2024-05-01T00:00:00Z").value // 10**6)
    periods = 2600
    ts = np.arange(periods, dtype=np.int64) * 300_000 + t0
    i = np.arange(periods, dtype=float)
    wave = 0.05 * np.sin(2.0 * np.pi * i / 8.0) + 0.025 * np.sin(2.0 * np.pi * i / 13.0)
    close = np.round(100.0 + wave, 2)
    open_ = np.roll(close, 1)
    open_[0] = 100.0
    high = np.round(np.maximum(open_, close) + 0.04, 2)
    low = np.round(np.minimum(open_, close) - 0.04, 2)
    vol = np.full(periods, 1000.0)

    # 5m signal at bar 760 -> 761 (then returns smoothly before bar 1200 so 15m settles back into dense weave).
    open_[759], close[759], high[759], low[759] = 100.00, 100.03, 100.06, 99.96
    open_[760], close[760], high[760], low[760] = 100.02, 99.10, 100.05, 99.05
    vol[760] = 3000.0
    open_[761], high[761], low[761], close[761] = 99.20, 99.98, 98.95, 99.00

    # 15m signal at aligned bar 2250..2252 (break) -> 2253..2255 (retest & reject).
    open_[2249], close[2249], high[2249], low[2249] = 100.00, 100.02, 100.05, 99.97
    open_[2250], close[2250], high[2250], low[2250] = 100.01, 99.80, 100.04, 99.75
    open_[2251], close[2251], high[2251], low[2251] = 99.80, 99.40, 99.82, 99.35
    open_[2252], close[2252], high[2252], low[2252] = 99.40, 99.00, 99.45, 98.95
    vol[2250:2253] = 2500.0
    open_[2253], high[2253], low[2253], close[2253] = 99.02, 99.95, 98.98, 99.50
    open_[2254], high[2254], low[2254], close[2254] = 99.50, 99.60, 99.05, 99.10
    open_[2255], high[2255], low[2255], close[2255] = 99.10, 99.15, 98.95, 99.00

    raw = pd.DataFrame({"ts": ts, "open": open_, "high": high, "low": low, "close": close, "volume": vol})
    cut_idx = 2280
    cut_ts = int(raw.loc[cut_idx, "ts"])

    mutated = raw.copy()
    mutated.loc[mutated["ts"] > cut_ts, ["open", "high", "low", "close"]] *= 3.5
    mutated.loc[mutated["ts"] > cut_ts, "volume"] *= 20.0

    for tf_min in (5, 15):
        bars_a, f_a = rr.prepare_tf_features(raw, tf_min, cfg)
        bars_b, f_b = rr.prepare_tf_features(mutated, tf_min, cfg)
        c_a = rr.detect_tf_candidates(bars_a, f_a, tf_min, cfg, 0.01, 2)
        c_b = rr.detect_tf_candidates(bars_b, f_b, tf_min, cfg, 0.01, 2)
        cut_close_ms = cut_ts + 300_000
        before_a = [c for c in c_a if c["close_ms"] <= cut_close_ms]
        before_b = [c for c in c_b if c["close_ms"] <= cut_close_ms]
        assert len(before_a) >= 1, f"expected at least one {tf_min}m signal before cutoff"
        assert before_a == before_b

        mask_a = (bars_a.index.to_numpy(np.int64) + tf_min * 60_000) <= cut_close_ms
        np.testing.assert_allclose(f_a.loc[mask_a, "e20"], f_b.loc[mask_a, "e20"], equal_nan=True)
        np.testing.assert_allclose(f_a.loc[mask_a, "past_width"], f_b.loc[mask_a, "past_width"], equal_nan=True)


def test_merge_and_nautilus_end_to_end_5m_and_15m_lv1_fees(tmp_path: Path):
    base_dir = tmp_path / "base"
    tail_dir = tmp_path / "tail"
    base_dir.mkdir(parents=True)
    tail_dir.mkdir(parents=True)

    # Create a 2800-bar 5m dataset (2024-05-01 ~ 2024-05-10), split across base & tail with overlap.
    t0 = int(pd.Timestamp("2024-05-01T00:00:00Z").value // 10**6)
    periods = 2800
    ts = np.arange(periods, dtype=np.int64) * 300_000 + t0
    i = np.arange(periods, dtype=float)
    wave = 0.05 * np.sin(2.0 * np.pi * i / 8.0) + 0.025 * np.sin(2.0 * np.pi * i / 13.0)
    close = np.round(100.0 + wave, 2)
    open_ = np.roll(close, 1)
    open_[0] = 100.0
    high = np.round(np.maximum(open_, close) + 0.04, 2)
    low = np.round(np.minimum(open_, close) - 0.04, 2)
    vol = np.full(periods, 1000.0)

    # Plant a clean 15m short setup starting around 5m bar 2250 (aligned to 15m bucket, t0 + 2250*300s is multiple of 900s).
    # First 15m bar [2250, 2251, 2252] closes sharply below ribbon; next 15m bar [2253, 2254, 2255] retests & rejects.
    open_[2250], close[2250] = 100.01, 99.80
    high[2250], low[2250] = 100.04, 99.75
    open_[2251], close[2251] = 99.80, 99.40
    high[2251], low[2251] = 99.82, 99.35
    open_[2252], close[2252] = 99.40, 99.00
    high[2252], low[2252] = 99.45, 98.95
    vol[2250:2253] = 2500.0

    # Retest-rejection 15m bar [2253..2255]: opens near 99.0, wicks back up to 99.95, closes red at 99.00.
    open_[2253], high[2253], low[2253], close[2253] = 99.02, 99.95, 98.98, 99.50
    open_[2254], high[2254], low[2254], close[2254] = 99.50, 99.60, 99.05, 99.10
    open_[2255], high[2255], low[2255], close[2255] = 99.10, 99.15, 98.95, 99.00

    # Sustained follow-through downward to clear 5R and trigger BE + EMA20 trailing stop later.
    for k in range(2256, 2500):
        px = max(85.0, 99.00 - 0.12 * (k - 2255))
        open_[k] = round(px + 0.05, 2)
        close[k] = round(px, 2)
        high[k] = round(px + 0.08, 2)
        low[k] = round(px - 0.05, 2)
    # Bounce sharply up above EMA20 after 2500 to verify flip_at_close exits trailing trade.
    for k in range(2500, periods):
        px = min(98.0, 85.0 + 0.40 * (k - 2499))
        open_[k] = round(px - 0.05, 2)
        close[k] = round(px, 2)
        high[k] = round(px + 0.10, 2)
        low[k] = round(px - 0.08, 2)

    df = pd.DataFrame({"ts": ts, "open": open_, "high": high, "low": low, "close": close, "volume": vol})
    df.iloc[:2400].to_csv(base_dir / "TESTUSDT.csv.gz", index=False, compression="gzip")
    df.iloc[2350:].to_csv(tail_dir / "TESTUSDT.csv.gz", index=False, compression="gzip")

    cfg = _base_cfg(tmp_path)
    cfg["data"]["warmup_start"] = "2024-05-01T00:00:00Z"
    cfg["data"]["start"] = "2024-05-01T00:00:00Z"
    cfg["data"]["end"] = "2024-05-12T00:00:00Z"

    merged = rr.load_merged_5m(
        "TESTUSDT",
        base_dir,
        tail_dir,
        int(pd.Timestamp(cfg["data"]["warmup_start"]).value // 10**6),
        int(pd.Timestamp(cfg["data"]["end"]).value // 10**6),
    )
    assert len(merged) == periods

    sym, out_df, st = rr.process_symbol(("TESTUSDT", ["2024-05"], cfg))
    assert sym == "TESTUSDT"
    assert not out_df.empty
    assert st["unique_execs"] > 0

    m15_tp2 = out_df.loc[(out_df["tf_min"] == 15) & (out_df["arm"] == "arm_mid") & (out_df["exit_mode"] == "tp_2r") & (out_df["side"] == -1)]
    assert not m15_tp2.empty
    row_tp2 = m15_tp2.iloc[0]
    assert row_tp2["exit_reason"] == "target"
    assert abs(row_tp2["gross_r"] - 2.0) < 1e-6
    assert 0.0 < row_tp2["fee_r"] < 0.25
    assert abs(row_tp2["net_r"] - (2.0 - row_tp2["fee_r"])) < 1e-6
    assert row_tp2["controls_valid"] == 2

    m15_trail = out_df.loc[(out_df["tf_min"] == 15) & (out_df["arm"] == "arm_mid") & (out_df["exit_mode"] == "be1_ema20_trail") & (out_df["side"] == -1)]
    assert not m15_trail.empty
    row_tr = m15_trail.iloc[0]
    assert row_tr["exit_reason"] in ("flip_at_close", "flip_stop")
    assert row_tr["net_r"] > 2.0
