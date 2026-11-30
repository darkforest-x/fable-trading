"""Unit & NautilusTrader 1.231.0 parity tests for Phase 3 US-open clock microstructure study.

Run with:
  /Users/zhangzc/.local/bin/nautilus-python -m pytest tests/test_phase3_us_open_clock.py -v
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
P3_DIR = ROOT / "experiments/active/exp-us-open-clock-microstructure-20261124-v1"
for _p in (ROOT, SHARED, P3_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lib_trendline as lt
import ny_clock_calendar as nyc
import phase3a_microstructure_and_is_lock as p3a
import phase3b_oos_nautilus_eval as p3b

from yoyo.layers.l3_backtest.nautilus_independent import run_native


def test_ny_clock_dst_transitions_and_offsets() -> None:
    """Verify exact EDT/EST wall-clock conversions including spring-forward & fall-back days."""
    cal = nyc.build_ny_calendar("2024-03-08", "2024-11-05")
    by_d = cal.set_index("ny_date")

    # Standard winter day (EST = UTC-5): 09:30 ET == 14:30 UTC
    r_est = by_d.loc["2024-03-08"]
    assert not bool(r_est["is_dst"])
    assert float(r_est["utc_offset_hours"]) == -5.0
    assert pd.Timestamp(int(r_est["ny_0930_ms"]), unit="ms", tz="UTC").strftime("%H:%M") == "14:30"
    assert (int(r_est["ny_0930_ms"]) - int(r_est["ny_0000_ms"])) == 9.5 * 3600 * 1000

    # Spring-forward Sunday 2024-03-10: 02:00 -> 03:00 ET, so 00:00..09:30 ET is exactly 8.5 hours!
    r_spf = by_d.loc["2024-03-10"]
    assert bool(r_spf["is_dst"])
    assert float(r_spf["utc_offset_hours"]) == -4.0
    assert pd.Timestamp(int(r_spf["ny_0930_ms"]), unit="ms", tz="UTC").strftime("%H:%M") == "13:30"
    assert (int(r_spf["ny_0930_ms"]) - int(r_spf["ny_0000_ms"])) == 8.5 * 3600 * 1000

    # Fall-back Sunday 2024-11-03: 02:00 -> 01:00 ET, so 00:00..09:30 ET is exactly 10.5 hours!
    r_fb = by_d.loc["2024-11-03"]
    assert not bool(r_fb["is_dst"])
    assert float(r_fb["utc_offset_hours"]) == -5.0
    assert (int(r_fb["ny_0930_ms"]) - int(r_fb["ny_0000_ms"])) == 10.5 * 3600 * 1000


def test_nyse_holidays_half_days_and_macro_disentanglement() -> None:
    """Verify 2020-2026 NYSE closures (incl. Juneteenth start 2022 & Carter funeral), early closes, and macro tags."""
    cal = nyc.build_ny_calendar("2020-03-01", "2026-10-27")
    by_d = cal.set_index("ny_date")

    # Special closure: Jimmy Carter National Day of Mourning (2025-01-09)
    assert bool(by_d.loc["2025-01-09", "is_nyse_holiday"])
    assert not bool(by_d.loc["2025-01-09", "is_nyse_open"])

    # New Year's Day 2022 fell on Saturday -> NYSE does NOT close on Friday 2021-12-31
    assert not bool(by_d.loc["2021-12-31", "is_nyse_holiday"])
    assert bool(by_d.loc["2021-12-31", "is_nyse_open"])

    # Juneteenth: NOT a NYSE holiday in 2021; observed Monday 2022-06-20 starting 2022
    assert not bool(by_d.loc["2021-06-18", "is_nyse_holiday"])
    assert bool(by_d.loc["2022-06-20", "is_nyse_holiday"])

    # Christmas Eve 2021 was Friday -> full Christmas observed closure (NOT early close!)
    assert bool(by_d.loc["2021-12-24", "is_nyse_holiday"])
    assert not bool(by_d.loc["2021-12-24", "is_nyse_half_day"])
    # Christmas Eve 2024 (Tue) & 2025 (Wed) -> 13:00 ET early close half-days
    assert bool(by_d.loc["2024-12-24", "is_nyse_half_day"])
    assert bool(by_d.loc["2025-12-24", "is_nyse_half_day"])
    assert bool(by_d.loc["2025-07-03", "is_nyse_half_day"])

    # Good Friday 2020-04-10: NYSE closed, yet BLS published CPI at 08:30 ET!
    assert bool(by_d.loc["2020-04-10", "is_nyse_holiday"])
    assert bool(by_d.loc["2020-04-10", "is_cpi"])
    assert not bool(by_d.loc["2020-04-10", "is_clean_nyse_day"])

    # Verified BLS CPI/PPI exact release dates (regression guards against off-by-one/omitted OOS dates):
    # - Feb 2020 CPI: Wed 2020-03-11 (not 03-10)
    assert bool(by_d.loc["2020-03-11", "is_cpi"]) and not bool(by_d.loc["2020-03-10", "is_cpi"])
    # - 2025 OOS CPIs: Jul 15, Aug 12, Sep 11, Dec 18 (not Jul 11, Aug 13, Sep 10 CPI, or omitted Dec 18)
    for d_ok in ("2025-07-15", "2025-08-12", "2025-09-11", "2025-12-18"):
        assert bool(by_d.loc[d_ok, "is_cpi"])
        assert not bool(by_d.loc[d_ok, "is_clean_nyse_day"])
    for d_bad in ("2025-07-11", "2025-08-13", "2025-09-10"):
        assert not bool(by_d.loc[d_bad, "is_cpi"])
    assert bool(by_d.loc["2025-09-10", "is_ppi"])
    # - Nov 2025 PPI was delayed to 2026-01-14 (NOT published on 2025-12-11)
    assert not bool(by_d.loc["2025-12-11", "is_ppi"])
    assert bool(by_d.loc["2026-01-14", "is_ppi"])

    # Clean NYSE days strictly exclude weekends, holidays, half-days, macro 08:30, and FOMC
    clean = cal[cal["is_clean_nyse_day"]]
    assert not clean["is_weekend"].any()
    assert not clean["is_nyse_holiday"].any()
    assert not clean["is_nyse_half_day"].any()
    assert not clean["is_macro_0830"].any()
    assert not clean["is_fomc"].any()


def test_classify_timestamps_ny_session_boundaries() -> None:
    """Verify exact NY session mapping at boundary timestamps in both EDT and EST."""
    cal = nyc.build_ny_calendar("2024-01-10", "2024-07-10")
    ts_list = [
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 1, 55),   # asia
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 2, 0),    # europe
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 8, 30),   # pre_us
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 9, 30),   # us_open
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 11, 30),  # us_mid
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 16, 0),   # us_after
        nyc.ny_local_to_utc_ms(date(2024, 7, 1), 19, 0),   # asia
    ]
    res = nyc.classify_timestamps_ny(np.array(ts_list, dtype=np.int64), cal)
    assert res["ny_session"].tolist() == [
        "asia_1900_0200",
        "europe_0200_0800",
        "pre_us_0800_0930",
        "us_open_0930_1130",
        "us_mid_1130_1600",
        "us_after_1600_1900",
        "asia_1900_0200",
    ]


def test_matched_random_deletion_control_behavior() -> None:
    """Verify same-month same-direction random equal-count deletion catches real filters & rejects noise."""
    rng = np.random.default_rng(42)
    n = 200
    t0 = lt.IS_START_MS
    cm = t0 + np.arange(n, dtype=np.int64) * 12 * lt.H1_MS
    sides = np.where(np.arange(n) % 2 == 0, 1, -1)
    # Create a clear bad subset of 40 trades with -1.5R vs good trades +0.4R
    bad_mask = np.zeros(n, dtype=bool)
    bad_mask[::5] = True
    net_r = np.where(bad_mask, -1.5, 0.4) + rng.normal(0.0, 0.1, size=n)
    df = pd.DataFrame({"confirm_close_ms": cm, "side": sides, "net_r": net_r})

    res_good = p3a.matched_random_deletion_test(df, bad_mask, n_mc=500, seed=123)
    assert res_good["n_drop"] == 40 and res_good["n_keep"] == 160
    assert res_good["excess_vs_rand_del_r"] > 0.30
    assert res_good["rand_del_p_one"] == 0.0
    assert res_good["day_boot_delta_p"] < 0.01

    # Purely uninformative mask on i.i.d. returns should not beat random deletion
    df_null = pd.DataFrame({"confirm_close_ms": cm, "side": sides, "net_r": rng.normal(0.0, 1.0, size=n)})
    res_null = p3a.matched_random_deletion_test(df_null, bad_mask, n_mc=500, seed=123)
    assert abs(res_null["excess_vs_rand_del_r"]) < 0.5
    assert res_null["rand_del_p_one"] > 0.05


def test_phase3_nautilus_stophunt_ohlc_vs_olhc_and_ae_timeout_parity() -> None:
    """Verify Phase 3 Stop-Hunt OHLC vs OLHC divergence & AE-vs-US timeout exit in NautilusTrader 1.231.0."""
    n = 30
    t0 = lt.IS_START_MS
    cm = t0 + (np.arange(n, dtype=np.int64) + 1) * lt.M5_MS
    o = np.full(n, 100.0)
    h = np.full(n, 100.4)
    l = np.full(n, 99.6)
    c = np.full(n, 100.0)
    # Bar 4 hits BOTH short stop (101.0) and short 2R TP (98.0)
    o[4], h[4], l[4], c[4] = 100.0, 101.5, 97.5, 99.0
    # Bar 25 closes at 103.0 for AE-vs-US long timeout check
    o[25], h[25], l[25], c[25] = 102.5, 103.5, 102.0, 103.0

    frame = pd.DataFrame(
        {"open": o, "high": h, "low": l, "close": c},
        index=pd.to_datetime(cm, unit="ms", utc=True),
    )

    e_sh = pd.DataFrame([{
        "trade_id": "sh_dual",
        "entry_i": 1,
        "side": -1,
        "entry": 100.0,
        "stop": 101.0,
        "risk": 1.0,
        "target_price": 98.0,
        "end_i": 10,
    }])
    res_oh, _, _ = run_native(
        frame, np.full(n, np.nan), np.zeros(n), e_sh, p3b.SH_POLICY_OHLC,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )
    res_ol, _, _ = run_native(
        frame, np.full(n, np.nan), np.zeros(n), e_sh, p3b.SH_POLICY_OLHC,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )
    # Short: OHLC hits high=101.5 (SL=101 -> reason=1); OLHC hits low=97.5 (TP=98 -> reason=4, maker exit!)
    assert int(res_oh["reason"].iat[0]) == 1 and int(res_oh["ambiguous"].iat[0]) == 1
    assert int(res_ol["reason"].iat[0]) == 4 and int(res_ol["ambiguous"].iat[0]) == 1
    # Verify exact OKX Lv1 maker (2bp) + taker (5bp) = 7bp fee on limit TP win:
    # Gross = +200bp, fees = 5bp entry + 2bp exit (on exit notional 98/100) -> ~+193.04bp
    assert 192.8 < float(res_ol["net_notional_bp"].iat[0]) < 193.4

    # AE-vs-US horizon timeout trade (entry bar 10 at 100.0, exit bar 25 at 103.0 -> +300bp gross - ~10.15bp taker fees)
    e_ae = pd.DataFrame([{
        "trade_id": "ae_to",
        "entry_i": 10,
        "side": 1,
        "entry": 100.0,
        "stop": 95.0,
        "risk": 5.0,
        "end_i": 25,
    }])
    res_ae, _, _ = run_native(
        frame, np.full(n, np.nan), np.zeros(n), e_ae, p3b.HORIZON_STOP_POLICY,
        tick=0.01, symbol="TKN", execution_minutes=5, entry_order_mode="market",
    )
    assert int(res_ae["reason"].iat[0]) == 0
    assert float(res_ae["exit_price"].iat[0]) == 103.0
    assert 289.5 < float(res_ae["net_notional_bp"].iat[0]) < 290.2
