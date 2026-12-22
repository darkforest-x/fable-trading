"""24h all-market SPIKE Playbook V3.0 intrabar Supply/Demand zone-touch alert service (Scheme B).

Exact causal Python mirror of Swift `PlaybookModelV3Engine` M1-C / M1-D:
1. Structure discovery (runs after each selected timeframe bar close, default 1H):
   - Uses a single OKX SWAP tickers fetch + NY Monday bounds O(1) pre-filter so only
     symbols whose 24h high/low actually pierced `MonH` or `MonL` fetch candles.
   - Detects fresh causal 2/2 Swing Pivot MSB confirmations (`M1-D` short Supply /
     `M1-C` long Demand) and registers active 12h watch items in SQLite.
2. Real-time intrabar zone-touch trigger (Scheme B, runs every ~8s using live quotes):
   - Zero extra candle requests: compares live prices against active `pending_zones`.
   - Silently invalidates if Mid is hit, stop extreme is breached, or 12h expires.
   - Fires Telegram + Bark + unified `alert_rules` timeline the instant live price
     retests into outer Supply (`price >= bound`, M1-D) or outer Demand
     (`price <= bound`, M1-C), filtered by direction, scope, turnover, and min_score.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
import logging
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable, Mapping, Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Query
import requests

from yoyo.data.candle_hub import validate
from .alert_rules import (
    VALID_PLAYBOOK_V3_TIMEFRAMES,
    is_rule_allowed,
    read_enabled_custom_alerts,
    read_synced_watchlist,
    record_alert_trigger,
    record_custom_alert_hit,
)
from .bark import SERVER as BARK_SERVER, credentials as bark_credentials
from .chart_periods import candles as parse_candles, native_bar, open_time, step_ms
from .monday_chart_levels import MondayChartLevels
from .monday_fib import FRESH_MS, week_window
from .okx import OKX
from .telegram import credentials as tg_credentials

LOG = logging.getLogger(__name__)
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
DATABASE = "playbook-v3-alerts.sqlite3"
TICKER_TTL_MS = 25_000
RETEST_WINDOW_MS = 36 * 3_600_000
TOP20_BASES = frozenset({
    "BTC", "ETH", "SOL", "BNB", "XRP",
    "DOGE", "ADA", "AVAX", "LINK", "DOT",
    "TRX", "LTC", "SUI", "NEAR", "ATOM",
    "UNI", "AAVE", "ARB", "OP", "BCH",
})


def _positive_price(value: object) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value > 0 and math.isfinite(value) else None


def _live_price(quote: object, now: int, confirmed_ms: int) -> Optional[float]:
    """Read MondayFibService's current price or a legacy numeric quote, never a wick."""
    if isinstance(quote, Mapping):
        received = quote.get("received_ms")
        if type(received) is not int or not confirmed_ms <= received <= now or now - received > FRESH_MS:
            return None
        quote = quote.get("price")
    return _positive_price(quote)


def _base_symbol(symbol: str) -> str:
    up = str(symbol or "").upper()
    if "-" in up:
        return up.split("-", 1)[0]
    if up.endswith("USDT"):
        return up[:-4]
    return up


def _fmt_px(val: float) -> str:
    if not math.isfinite(val):
        return "—"
    if val >= 1000:
        return f"{val:.1f}"
    if val >= 10:
        return f"{val:.2f}"
    if val >= 1:
        return f"{val:.3f}"
    return f"{val:.5f}"


def compute_quality_score(
    *,
    is_top20: bool,
    has_pre_fvg: bool,
    swept_1618: bool,
    is_deep: bool,
    is_edge: bool,
    retest_delay_ms: Optional[int],
    has_tl4h: bool = False,
    same_week_resonance: Optional[int] = None,
) -> tuple[int, str]:
    """1:1 causal mirror of Swift `PlaybookModelV3Engine.computeQualityScore`."""
    pts = 45
    if is_deep:
        pts += 15
    elif is_edge:
        pts += 8
    if is_top20:
        pts += 15
    if has_pre_fvg:
        pts += 15
    if retest_delay_ms is not None and 0 <= retest_delay_ms <= 6 * 3_600_000:
        pts += 10
    if has_tl4h:
        pts += 10
    elif swept_1618:
        pts += 5
    if same_week_resonance is not None and same_week_resonance > 0:
        if 5 <= same_week_resonance <= 14:
            pts += 10
        else:
            pts -= 5
    pts = max(0, min(100, pts))
    grade = "S" if pts >= 85 else ("A" if pts >= 70 else ("B" if pts >= 55 else "C"))
    return pts, grade


def _eval_tl_price(tl: Optional[Mapping[str, Any]], t_ms: int) -> Optional[float]:
    if not isinstance(tl, Mapping):
        return None
    try:
        a_ms = float(tl["a_ms"])
        b_ms = float(tl["b_ms"])
        a_px = float(tl["a_price"])
        b_px = float(tl["b_price"])
    except (KeyError, TypeError, ValueError):
        return None
    if b_ms <= a_ms or not (math.isfinite(a_px) and math.isfinite(b_px)) or a_px <= 0 or b_px <= 0:
        return None
    val = a_px + (b_px - a_px) * ((float(t_ms) - a_ms) / (b_ms - a_ms))
    return val if math.isfinite(val) and val > 0 else None


def _has_4h_tl_confluence(
    tl: Optional[Mapping[str, Any]],
    *,
    sweep_open_ms: int,
    sweep_high: float,
    confirm_open_ms: int,
    confirm_close_ms: int,
    confirm_close: float,
) -> bool:
    if not isinstance(tl, Mapping):
        return False
    try:
        born_ms = float(tl["b_ms"])
    except (KeyError, TypeError, ValueError):
        return False
    if born_ms > float(confirm_close_ms):
        return False
    lv_sweep = _eval_tl_price(tl, sweep_open_ms)
    lv_conf = _eval_tl_price(tl, confirm_open_ms)
    if lv_sweep is None or lv_conf is None:
        return False
    return (sweep_high >= lv_sweep * 0.992) and (confirm_close < lv_conf)


def _precompute_causal_swings_22(bars: list[Mapping[str, Any]], step: int) -> tuple[list[bool], list[bool]]:
    n = len(bars)
    is_sh = [False] * n
    is_sl = [False] * n
    if n < 5:
        return is_sh, is_sl
    max_span = 4 * step + 2000
    for p in range(2, n - 2):
        dt = int(bars[p + 2]["time"]) - int(bars[p - 2]["time"])
        if dt <= 0 or dt > max_span:
            continue
        ch = float(bars[p]["high"])
        h_m2, h_m1 = float(bars[p - 2]["high"]), float(bars[p - 1]["high"])
        h_p1, h_p2 = float(bars[p + 1]["high"]), float(bars[p + 2]["high"])
        if ch >= h_m2 and ch >= h_m1 and ch > h_p1 and ch > h_p2 and (ch > h_m2 or ch > h_m1):
            is_sh[p] = True
        cl = float(bars[p]["low"])
        l_m2, l_m1 = float(bars[p - 2]["low"]), float(bars[p - 1]["low"])
        l_p1, l_p2 = float(bars[p + 1]["low"]), float(bars[p + 2]["low"])
        if cl <= l_m2 and cl <= l_m1 and cl < l_p1 and cl < l_p2 and (cl < l_m2 or cl < l_m1):
            is_sl[p] = True
    return is_sh, is_sl


def _latest_confirmed_swing(
    is_swing: list[bool],
    bars: list[Mapping[str, Any]],
    min_p: int,
    max_p: int,
    exclude_ge: int,
    want_max: bool,
) -> Optional[tuple[int, float, str]]:
    if exclude_ge <= 0 or exclude_ge >= len(bars):
        return None
    safe_min = max(0, min_p)
    hi_p = min(max_p, exclude_ge - 1)
    sw22: Optional[tuple[int, float, str]] = None
    if hi_p >= safe_min:
        for p in range(hi_p, safe_min - 1, -1):
            if is_swing[p]:
                sw22 = (p, float(bars[p]["high"] if want_max else bars[p]["low"]), "swing22")
                break

    near_lo = max(max(1, safe_min), exclude_ge - 12)
    near_hi = exclude_ge - 1
    sweep_ref = float(bars[exclude_ge]["low"] if want_max else bars[exclude_ge]["high"])
    if near_hi >= near_lo:
        for p in range(near_hi, near_lo - 1, -1):
            if p - 1 < 0 or p + 1 >= len(bars):
                continue
            if sw22 is not None and p <= sw22[0]:
                break
            if want_max:
                ph = float(bars[p]["high"])
                h_l, h_r = float(bars[p - 1]["high"]), float(bars[p + 1]["high"])
                if ph >= h_l and ph > h_r and (ph > h_l or ph > h_r) and ph > sweep_ref * 1.003:
                    if sw22 is None or ph < sw22[1]:
                        return p, ph, "swing11"
            else:
                pl = float(bars[p]["low"])
                l_l, l_r = float(bars[p - 1]["low"]), float(bars[p + 1]["low"])
                if pl <= l_l and pl < l_r and (pl < l_l or pl < l_r) and pl < sweep_ref * 0.997:
                    if sw22 is None or pl > sw22[1]:
                        return p, pl, "swing11"

    if sw22 is not None:
        return sw22

    fb_lo = max(safe_min, exclude_ge - 6)
    fb_hi = exclude_ge - 1
    if fb_hi >= fb_lo:
        best_p = fb_lo
        best_v = float(bars[fb_lo]["high"] if want_max else bars[fb_lo]["low"])
        for p in range(fb_lo + 1, fb_hi + 1):
            v = float(bars[p]["high"] if want_max else bars[p]["low"])
            if (v > best_v) if want_max else (v < best_v):
                best_v = v
                best_p = p
        return best_p, best_v, "fallback6"
    return None


def _has_fvg(bars: list[Mapping[str, Any]], step: int, i0: int, i1: int, bullish: bool) -> bool:
    lo = max(1, i0)
    hi = min(len(bars) - 2, i1)
    if hi < lo:
        return False
    max_span = 2 * step + 2000
    for k in range(lo, hi + 1):
        dt = int(bars[k + 1]["time"]) - int(bars[k - 1]["time"])
        if dt <= 0 or dt > max_span:
            continue
        if bullish and float(bars[k + 1]["low"]) > float(bars[k - 1]["high"]):
            return True
        if not bullish and float(bars[k + 1]["high"]) < float(bars[k - 1]["low"]):
            return True
    return False


def _compute_ema20_50(bars: list[Mapping[str, Any]]) -> tuple[list[float], list[float]]:
    n = len(bars)
    if n == 0:
        return [], []
    e20 = [0.0] * n
    e50 = [0.0] * n
    k20 = 2.0 / 21.0
    k50 = 2.0 / 51.0
    c0 = float(bars[0]["close"])
    e20[0] = c0
    e50[0] = c0
    for i in range(1, n):
        c = float(bars[i]["close"])
        e20[i] = c * k20 + e20[i - 1] * (1.0 - k20)
        e50[i] = c * k50 + e50[i - 1] * (1.0 - k50)
    return e20, e50


def _classify_m1_kind(
    *,
    is_long: bool,
    swept_1618: bool,
    sweep_idx: int,
    r0: int,
    bars: list[Mapping[str, Any]],
    ema20: list[float],
    ema50: list[float],
    mon_high: float,
    mon_low: float,
    mid: float,
) -> str:
    """1:1 Python mirror of Swift `PlaybookModelV3Engine.classifyM1Kind`."""
    if is_long:
        if swept_1618:
            return "M1-C"
        bull_start = (0 <= r0 < len(ema20)) and (ema20[r0] > ema50[r0])
        visited_upper = False
        stayed_below_mon_h = True
        if 0 <= r0 < sweep_idx <= len(bars):
            for k in range(r0, sweep_idx):
                kh = float(bars[k]["high"])
                if kh > mon_high:
                    stayed_below_mon_h = False
                if kh > mid:
                    visited_upper = True
        return "M1-A" if ((visited_upper and stayed_below_mon_h) or bull_start) else "M1-C"
    else:
        if swept_1618:
            return "M1-D"
        bear_start = (0 <= r0 < len(ema20)) and (ema20[r0] < ema50[r0])
        visited_lower = False
        stayed_above_mon_l = True
        if 0 <= r0 < sweep_idx <= len(bars):
            for k in range(r0, sweep_idx):
                kl = float(bars[k]["low"])
                if kl < mon_low:
                    stayed_above_mon_l = False
                if kl < mid:
                    visited_lower = True
        return "M1-B" if ((visited_lower and stayed_above_mon_l) or bear_start) else "M1-D"


def detect_m1_full_state(
    bars: list[Mapping[str, Any]],
    *,
    step: int,
    mon_high: float,
    mon_low: float,
    upper_1618: float,
    lower_1618: float,
    start_ms: int,
    ready_ms: int,
    expires_ms: int,
    symbol: str,
    timeframe: str,
    week_key: str,
    now_ms: int,
    deep_ratio: float = 0.30,
    tl_info: Optional[Mapping[str, Any]] = None,
    btc_dir: int = 0,
) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
    """Run exact causal M1-A/B/C/D + M2-A/D + M4-A tracker and return (pending_zones, latest_radar_state)."""
    span = mon_high - mon_low
    if len(bars) < 12 or span <= 0 or mon_low <= 0 or (span / mon_low) < 0.004:
        return [], None
    mid = 0.5 * (mon_high + mon_low)

    r0 = next((i for i, b in enumerate(bars) if ready_ms <= int(b["time"]) < expires_ms), None)
    if r0 is None:
        return [], None
    r1 = r0
    while r1 + 1 < len(bars) and int(bars[r1 + 1]["time"]) < expires_ms:
        r1 += 1
    range_start_idx = next((i for i, b in enumerate(bars) if int(b["time"]) >= start_ms), max(0, r0 - 24))
    min_pivot_idx = max(2, range_start_idx)

    is_sh, is_sl = _precompute_causal_swings_22(bars, step)
    ema20, ema50 = _compute_ema20_50(bars)
    is_top20 = _base_symbol(symbol) in TOP20_BASES

    short_st: dict[str, Any] = {"armed": False, "inside": 0, "sweeping": False, "confirmed_idx": None, "skipped": False}
    long_st: dict[str, Any] = {"armed": False, "inside": 0, "sweeping": False, "confirmed_idx": None, "skipped": False}
    short_confirmed: list[dict[str, Any]] = []
    long_confirmed: list[dict[str, Any]] = []

    for i in range(r0, r1 + 1):
        b = bars[i]
        bt = int(b["time"])
        bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
        if bt + step > expires_ms + 1000:
            break

        # ---- M1-D Short ----
        if short_st["confirmed_idx"] is not None:
            if bl <= mid:
                short_st["hit_mid"] = True
            if bh >= short_st["sweep_ext"] * 1.0015:
                short_st["invalidated"] = True
                if short_confirmed:
                    short_confirmed[-1]["invalidated"] = True
            if i >= short_st["confirmed_idx"] + 4 and bh > mon_high and (short_st.get("invalidated") or short_st.get("hit_mid")):
                short_st = {"armed": True, "inside": 2, "sweeping": False, "confirmed_idx": None, "skipped": False}
        elif short_st["skipped"]:
            if bh <= mon_high and bc < mon_high:
                short_st = {"armed": True, "inside": 2, "sweeping": False, "confirmed_idx": None, "skipped": False}

        if short_st["confirmed_idx"] is None and not short_st["skipped"]:
            if not short_st["armed"]:
                if bh <= mon_high and bc < mon_high:
                    short_st["inside"] += 1
                if bl <= mon_high - 0.15 * span or short_st["inside"] >= 1:
                    short_st["armed"] = True
            if short_st["armed"]:
                if bh > mon_high and (not short_st["sweeping"] or bh > short_st.get("sweep_ext", -1.0)):
                    sw = _latest_confirmed_swing(is_sl, bars, min_pivot_idx, i - 2, i, want_max=False)
                    if sw and sw[1] < bh:
                        hit16 = bh > upper_1618
                        short_st.update({
                            "sweeping": True,
                            "sweep_idx": i,
                            "sweep_ext": bh,
                            "swept_1618": hit16,
                            "anchor": upper_1618 if hit16 else mon_high,
                            "msb_idx": sw[0],
                            "msb_price": sw[1],
                            "msb_source": sw[2],
                        })
                if short_st["sweeping"] and i > short_st["sweep_idx"]:
                    if bc < short_st["msb_price"] and bc < short_st["sweep_ext"]:
                        if bc > mid:
                            short_st["confirmed_idx"] = i
                            short_st["hit_mid"] = False
                            short_st["invalidated"] = False
                            short_confirmed.append(dict(short_st))
                        else:
                            short_st["skipped"] = True

        # ---- M1-C Long ----
        if long_st["confirmed_idx"] is not None:
            if bh >= mid:
                long_st["hit_mid"] = True
            if bl <= long_st["sweep_ext"] * 0.9985:
                long_st["invalidated"] = True
                if long_confirmed:
                    long_confirmed[-1]["invalidated"] = True
            if i >= long_st["confirmed_idx"] + 4 and bl < mon_low and (long_st.get("invalidated") or long_st.get("hit_mid")):
                long_st = {"armed": True, "inside": 2, "sweeping": False, "confirmed_idx": None, "skipped": False}
        elif long_st["skipped"]:
            if bl >= mon_low and bc > mon_low:
                long_st = {"armed": True, "inside": 2, "sweeping": False, "confirmed_idx": None, "skipped": False}

        if long_st["confirmed_idx"] is None and not long_st["skipped"]:
            if not long_st["armed"]:
                if bl >= mon_low and bc > mon_low:
                    long_st["inside"] += 1
                if bh >= mon_low + 0.15 * span or long_st["inside"] >= 1:
                    long_st["armed"] = True
            if long_st["armed"]:
                if bl < mon_low and (not long_st["sweeping"] or bl < long_st.get("sweep_ext", float("inf"))):
                    sw = _latest_confirmed_swing(is_sh, bars, min_pivot_idx, i - 2, i, want_max=True)
                    if sw and sw[1] > bl:
                        hit16 = bl < lower_1618
                        long_st.update({
                            "sweeping": True,
                            "sweep_idx": i,
                            "sweep_ext": bl,
                            "swept_1618": hit16,
                            "anchor": lower_1618 if hit16 else mon_low,
                            "msb_idx": sw[0],
                            "msb_price": sw[1],
                            "msb_source": sw[2],
                        })
                if long_st["sweeping"] and i > long_st["sweep_idx"]:
                    if bc > long_st["msb_price"] and bc > long_st["sweep_ext"]:
                        if bc < mid:
                            long_st["confirmed_idx"] = i
                            long_st["hit_mid"] = False
                            long_st["invalidated"] = False
                            long_confirmed.append(dict(long_st))
                        else:
                            long_st["skipped"] = True

    active: list[dict[str, Any]] = []
    radar_cands: list[tuple[int, int, dict[str, Any]]] = []

    for side_str, waves in (("short", short_confirmed), ("long", long_confirmed)):
        if not waves:
            continue
        w = waves[-1]
        is_long = (side_str == "long")
        swp_idx = int(w["sweep_idx"])
        kind = _classify_m1_kind(
            is_long=is_long, swept_1618=bool(w["swept_1618"]), sweep_idx=swp_idx,
            r0=r0, bars=bars, ema20=ema20, ema50=ema50,
            mon_high=mon_high, mon_low=mon_low, mid=mid,
        )
        c_idx = int(w["confirmed_idx"])
        c_open = int(bars[c_idx]["time"])
        c_close = c_open + step
        deadline = min(expires_ms, c_close + RETEST_WINDOW_MS)
        bound = float(w["anchor"])
        ext = float(w["sweep_ext"])
        msb_p = float(w["msb_price"])
        if is_long:
            v1_ceil = bound + span * 0.15
            raw_hi = min(max(bound, msb_p), v1_ceil)
            zone_hi = max(raw_hi, ext + span * 0.08)
            zone_lo = min(ext, zone_hi)
            zone_hi = max(ext, zone_hi)
            opp_target = mon_high
        else:
            v1_floor = bound - span * 0.15
            raw_lo = max(min(bound, msb_p), v1_floor)
            zone_lo = min(raw_lo, ext - span * 0.08)
            zone_hi = max(zone_lo, ext)
            zone_lo = min(zone_lo, ext)
            opp_target = mon_low

        stop_px = ext * (0.9985 if is_long else 1.0015)
        hard_stop_px = ext * (0.985 if is_long else 1.015)
        risk_pct = abs(bound - stop_px) / max(bound, 1e-9)
        if risk_pct < 0.002 or risk_pct > 0.16:
            continue

        deep_px = (bound - deep_ratio * (bound - ext)) if is_long else (bound + deep_ratio * (ext - bound))
        fvg_pre = _has_fvg(bars, step, max(min_pivot_idx, swp_idx - 6), swp_idx, bullish=(not is_long))
        has_tl4h = (not is_long) and _has_4h_tl_confluence(
            tl_info,
            sweep_open_ms=int(bars[swp_idx]["time"]),
            sweep_high=ext,
            confirm_open_ms=c_open,
            confirm_close_ms=c_close,
            confirm_close=float(bars[c_idx]["close"]),
        )
        btc_aligned = (btc_dir == 1) if is_long else (btc_dir == -1)

        # Check post-confirm closed bars: did it trigger, invalidate, or stay waiting?
        hit_invalid = False
        touched_zone = False
        touched_deep = False
        trigger_delay_ms = 0
        for k in range(c_idx + 1, r1 + 1):
            kb = bars[k]
            kt = int(kb["time"])
            if kt + step > deadline + 1000:
                break
            kh, kl, kc = float(kb["high"]), float(kb["low"]), float(kb["close"])
            if is_long:
                if kl <= zone_hi:
                    touched_zone = True
                    trigger_delay_ms = max(0, kt - c_close)
                    if kl <= deep_px:
                        touched_deep = True
                if kh >= opp_target or kc < stop_px or kl <= hard_stop_px:
                    hit_invalid = True
                    break
            else:
                if kh >= zone_lo:
                    touched_zone = True
                    trigger_delay_ms = max(0, kt - c_close)
                    if kh >= deep_px:
                        touched_deep = True
                if kl <= opp_target or kc > stop_px or kh >= hard_stop_px:
                    hit_invalid = True
                    break

        est_score, _ = compute_quality_score(
            is_top20=is_top20,
            has_pre_fvg=fvg_pre,
            swept_1618=bool(w["swept_1618"]),
            is_deep=touched_deep,
            is_edge=(touched_zone and not touched_deep),
            retest_delay_ms=(trigger_delay_ms if touched_zone else None),
            has_tl4h=has_tl4h,
        )
        if touched_zone and not hit_invalid:
            radar_cands.append((100, c_close, {
                "symbol": symbol, "kind": kind, "side": side_str, "stage": "triggered",
                "score": est_score, "timeframe": timeframe, "week_key": week_key,
                "zone_low": zone_lo, "zone_high": zone_hi, "msb_price": msb_p,
                "has_tl4h": has_tl4h, "btc_aligned": btc_aligned,
            }))
        elif not touched_zone and not hit_invalid and now_ms < deadline:
            radar_cands.append((90, c_close, {
                "symbol": symbol, "kind": kind, "side": side_str, "stage": "msb_wait",
                "score": est_score, "timeframe": timeframe, "week_key": week_key,
                "zone_low": zone_lo, "zone_high": zone_hi, "msb_price": msb_p,
                "has_tl4h": has_tl4h, "btc_aligned": btc_aligned,
            }))
            active.append({
                "pending_key": f"{symbol}:{timeframe}:{c_open}:{kind}",
                "symbol": symbol,
                "timeframe": timeframe,
                "week_key": week_key,
                "kind": kind,
                "side": side_str,
                "confirm_open_ms": c_open,
                "confirm_close_ms": c_close,
                "confirm_close_price": float(bars[c_idx]["close"]),
                "zone_low": zone_lo,
                "zone_high": zone_hi,
                "bound_price": zone_hi if is_long else zone_lo,
                "sweep_extreme": ext,
                "deep_price": deep_px,
                "stop_price": stop_px,
                "mid_price": mid,
                "opp_target": opp_target,
                "msb_price": msb_p,
                "swept_1618": bool(w["swept_1618"]),
                "has_pre_fvg": fvg_pre,
                "is_top20": is_top20,
                "has_tl4h": has_tl4h,
                "btc_aligned": btc_aligned,
                "expires_ms": deadline,
            })

    # Also capture live `.watching` sweeps (swept MonH/MonL/±1.618, awaiting MSB break!) for Watchlist Screener
    for side_str, st_obj in (("short", short_st), ("long", long_st)):
        if st_obj.get("sweeping") and st_obj.get("confirmed_idx") is None and not st_obj.get("skipped"):
            is_long = (side_str == "long")
            swp_idx = int(st_obj["sweep_idx"])
            kind = _classify_m1_kind(
                is_long=is_long, swept_1618=bool(st_obj.get("swept_1618")), sweep_idx=swp_idx,
                r0=r0, bars=bars, ema20=ema20, ema50=ema50,
                mon_high=mon_high, mon_low=mon_low, mid=mid,
            )
            fvg_pre = _has_fvg(bars, step, max(min_pivot_idx, swp_idx - 6), swp_idx, bullish=(not is_long))
            w_score, _ = compute_quality_score(
                is_top20=is_top20, has_pre_fvg=fvg_pre, swept_1618=bool(st_obj.get("swept_1618")),
                is_deep=False, is_edge=False, retest_delay_ms=None,
            )
            swp_t = int(bars[swp_idx]["time"])
            radar_cands.append((60, swp_t, {
                "symbol": symbol, "kind": kind, "side": side_str, "stage": "watching",
                "score": w_score, "timeframe": timeframe, "week_key": week_key,
                "zone_low": None, "zone_high": None, "msb_price": float(st_obj["msb_price"]),
                "has_tl4h": False, "btc_aligned": (btc_dir == 1) if is_long else (btc_dir == -1),
            }))

    # ---- M2-A / M2-D (Causal 4H Resistance Trendline Break / Retest / Fakeout, 1:1 mirror of Swift) ----
    if isinstance(tl_info, Mapping):
        try:
            tl_born_ms = float(tl_info["b_ms"])
        except (KeyError, TypeError, ValueError):
            tl_born_ms = float("inf")
        first_break: Optional[int] = None
        for i in range(r0, r1 + 1):
            bt = int(bars[i]["time"])
            if bt >= tl_born_ms:
                tlp = _eval_tl_price(tl_info, bt)
                if tlp is not None and float(bars[i]["close"]) > tlp * 1.0015:
                    first_break = i
                    break
        if first_break is not None:
            bi = first_break
            post_high = float(bars[bi]["high"])
            retest_idx: Optional[int] = None
            retest_low = float("inf")
            micro_msb_idx: Optional[int] = None
            fakeout_idx: Optional[int] = None
            bi_low = float(bars[bi]["low"])
            for k in range(bi + 1, r1 + 1):
                bt = int(bars[k]["time"])
                tlp = _eval_tl_price(tl_info, bt)
                if tlp is None:
                    continue
                kh, kl, kc = float(bars[k]["high"]), float(bars[k]["low"]), float(bars[k]["close"])
                if fakeout_idx is None and kc < tlp * 0.994 and kc < bi_low:
                    fakeout_idx = k
                if retest_idx is None and kl <= tlp * 1.016 and kc >= tlp * 0.993:
                    retest_idx = k
                    retest_low = kl
                elif retest_idx is not None:
                    if kl < retest_low and kc >= tlp * 0.993:
                        retest_low = kl
                        retest_idx = k
                    if k > retest_idx and micro_msb_idx is None and kc > post_high:
                        micro_msb_idx = k
                if retest_idx is None and kh > post_high:
                    post_high = kh
            if fakeout_idx is not None and micro_msb_idx is None:
                fi = fakeout_idx
                tl_fi = _eval_tl_price(tl_info, int(bars[fi]["time"])) or bi_low
                m2d_score, _ = compute_quality_score(
                    is_top20=is_top20, has_pre_fvg=False, swept_1618=False,
                    is_deep=False, is_edge=True, retest_delay_ms=None, has_tl4h=True,
                )
                radar_cands.append((78, int(bars[fi]["time"]) + step, {
                    "symbol": symbol, "kind": "M2-D", "side": "short", "stage": "triggered",
                    "score": m2d_score, "timeframe": timeframe, "week_key": week_key,
                    "zone_low": min(bi_low, tl_fi), "zone_high": post_high, "msb_price": bi_low,
                    "has_tl4h": True, "btc_aligned": (btc_dir == -1),
                }))
            elif fakeout_idx is None:
                if micro_msb_idx is not None and retest_idx is not None:
                    m2a_score, _ = compute_quality_score(
                        is_top20=is_top20, has_pre_fvg=False, swept_1618=False,
                        is_deep=False, is_edge=True, retest_delay_ms=None, has_tl4h=True,
                    )
                    radar_cands.append((84, int(bars[micro_msb_idx]["time"]) + step, {
                        "symbol": symbol, "kind": "M2-A", "side": "long", "stage": "triggered",
                        "score": m2a_score, "timeframe": timeframe, "week_key": week_key,
                        "zone_low": retest_low, "zone_high": max(post_high, retest_low * 1.01), "msb_price": post_high,
                        "has_tl4h": True, "btc_aligned": (btc_dir == 1),
                    }))
                else:
                    m2w_score, _ = compute_quality_score(
                        is_top20=is_top20, has_pre_fvg=False, swept_1618=False,
                        is_deep=False, is_edge=False, retest_delay_ms=None, has_tl4h=True,
                    )
                    tl_last = _eval_tl_price(tl_info, int(bars[r1]["time"]))
                    radar_cands.append((58, int(bars[bi]["time"]), {
                        "symbol": symbol, "kind": "M2-A", "side": "long", "stage": "watching",
                        "score": m2w_score, "timeframe": timeframe, "week_key": week_key,
                        "zone_low": tl_last, "zone_high": post_high if tl_last is not None else None,
                        "msb_price": post_high, "has_tl4h": True, "btc_aligned": (btc_dir == 1),
                    }))

    # ---- M4-A (Causal Panic Flush + 2/2 Swing High Bounce + Higher Low + MSB Break) ----
    flush_idx = r0
    for i in range(r0 + 1, r1 + 1):
        if float(bars[i]["low"]) < float(bars[flush_idx]["low"]):
            flush_idx = i
    flush_low = float(bars[flush_idx]["low"])
    pre_start = max(0, flush_idx - 24)
    pre_high = max(float(bars[k]["high"]) for k in range(pre_start, flush_idx + 1))
    flush_drop_pct = (pre_high - flush_low) / max(pre_high, 1e-9) * 100.0
    if flush_drop_pct >= 5.5 and flush_low < mon_low and r1 >= flush_idx + 5:
        bhi_idx: Optional[int] = None
        if flush_idx + 2 <= r1 - 2:
            for p in range(flush_idx + 2, r1 - 1):
                if is_sh[p] and float(bars[p]["high"]) >= flush_low * 1.018:
                    bhi_idx = p
                    break
        if bhi_idx is not None and bhi_idx + 2 < r1:
            b_hi = float(bars[bhi_idx]["high"])
            hl_idx: Optional[int] = None
            hl_val = float("inf")
            msb_brk: Optional[int] = None
            for k in range(bhi_idx + 1, r1 + 1):
                if msb_brk is None:
                    kl = float(bars[k]["low"])
                    if kl <= flush_low * 1.001:
                        hl_idx = None
                        break
                    if kl < hl_val:
                        hl_val = kl
                        hl_idx = k
                    if hl_idx is not None and k > hl_idx and hl_val <= b_hi - 0.30 * (b_hi - flush_low) and float(bars[k]["close"]) > b_hi:
                        msb_brk = k
            if hl_idx is not None and msb_brk is not None:
                m4_invalid = any(float(bars[k]["close"]) < hl_val for k in range(msb_brk + 1, r1 + 1))
                last_close_px = float(bars[r1]["close"])
                if last_close_px < b_hi - 0.35 * (b_hi - hl_val):
                    m4_invalid = True
                if not m4_invalid:
                    z_hi = min(b_hi, hl_val + max(b_hi - flush_low, span * 0.25) * 0.45)
                    m4_score, _ = compute_quality_score(
                        is_top20=is_top20, has_pre_fvg=False, swept_1618=False,
                        is_deep=False, is_edge=True, retest_delay_ms=None,
                    )
                    radar_cands.append((86, int(bars[msb_brk]["time"]) + step, {
                        "symbol": symbol, "kind": "M4-A", "side": "long", "stage": "triggered",
                        "score": m4_score, "timeframe": timeframe, "week_key": week_key,
                        "zone_low": hl_val, "zone_high": z_hi, "msb_price": b_hi,
                        "has_tl4h": False, "btc_aligned": (btc_dir == 1),
                    }))

    chosen_radar: Optional[dict[str, Any]] = None
    if radar_cands:
        radar_cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
        chosen_radar = radar_cands[0][2]
    return active, chosen_radar


def detect_active_m1_setups(
    bars: list[Mapping[str, Any]],
    *,
    step: int,
    mon_high: float,
    mon_low: float,
    upper_1618: float,
    lower_1618: float,
    start_ms: int,
    ready_ms: int,
    expires_ms: int,
    symbol: str,
    timeframe: str,
    week_key: str,
    now_ms: int,
    deep_ratio: float = 0.30,
) -> list[dict[str, Any]]:
    """Backward-compatible wrapper returning live waiting zones only."""
    zones, _ = detect_m1_full_state(
        bars,
        step=step,
        mon_high=mon_high,
        mon_low=mon_low,
        upper_1618=upper_1618,
        lower_1618=lower_1618,
        start_ms=start_ms,
        ready_ms=ready_ms,
        expires_ms=expires_ms,
        symbol=symbol,
        timeframe=timeframe,
        week_key=week_key,
        now_ms=now_ms,
        deep_ratio=deep_ratio,
    )
    return zones


class PlaybookV3AlertService:
    """24h all-market Scheme-B intrabar Supply/Demand touch alert service."""

    def __init__(
        self,
        runtime: Path | str,
        *,
        monday_fib: Any = None,
        quotes_fn: Optional[Callable[[], Mapping[str, float | Mapping[str, Any]]]] = None,
        trendline_states_fn: Optional[Callable[[], Mapping[str, Any]]] = None,
        client: Optional[OKX] = None,
        clock: Optional[Callable[[], int]] = None,
        sender: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.runtime = Path(runtime)
        self.monday_fib = monday_fib
        self.quotes_fn = quotes_fn
        self.trendline_states_fn = trendline_states_fn
        self.client = client or OKX()
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.sender = sender or requests.post
        self.levels_fallback = MondayChartLevels(self.runtime, client=self.client)
        self.db_path = self.runtime / DATABASE
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self._scanned_slots: set[str] = set()
        self._tickers: dict[str, dict[str, float]] = {}
        self._tickers_ms = 0
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.db_path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def _init_db(self) -> None:
        with self.lock, closing(self._connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS pending_zones (
                    pending_key TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    week_key TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    side TEXT NOT NULL,
                    confirm_open_ms INTEGER NOT NULL,
                    confirm_close_ms INTEGER NOT NULL,
                    zone_low REAL NOT NULL,
                    zone_high REAL NOT NULL,
                    bound_price REAL NOT NULL,
                    sweep_extreme REAL NOT NULL,
                    deep_price REAL NOT NULL,
                    stop_price REAL NOT NULL,
                    mid_price REAL NOT NULL,
                    opp_target REAL NOT NULL,
                    msb_price REAL NOT NULL,
                    swept_1618 INTEGER NOT NULL DEFAULT 0,
                    has_pre_fvg INTEGER NOT NULL DEFAULT 0,
                    is_top20 INTEGER NOT NULL DEFAULT 0,
                    has_tl4h INTEGER NOT NULL DEFAULT 0,
                    btc_aligned INTEGER NOT NULL DEFAULT 0,
                    resonance INTEGER NOT NULL DEFAULT 0,
                    expires_ms INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'watching',
                    triggered_ms INTEGER,
                    triggered_price REAL,
                    score INTEGER,
                    grade TEXT,
                    telegram TEXT,
                    bark TEXT,
                    created_ms INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pv3_status_exp
                    ON pending_zones(status, expires_ms);
                CREATE TABLE IF NOT EXISTS live_radar_states (
                    symbol TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    side TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 45,
                    timeframe TEXT NOT NULL DEFAULT '1H',
                    week_key TEXT NOT NULL DEFAULT '',
                    zone_low REAL,
                    zone_high REAL,
                    msb_price REAL,
                    tl4h INTEGER NOT NULL DEFAULT 0,
                    btc_aligned INTEGER NOT NULL DEFAULT 0,
                    resonance INTEGER NOT NULL DEFAULT 0,
                    updated_ms INTEGER NOT NULL
                );
            """)
            self._ensure_columns(db, "pending_zones", {
                "has_tl4h": "INTEGER NOT NULL DEFAULT 0",
                "btc_aligned": "INTEGER NOT NULL DEFAULT 0",
                "resonance": "INTEGER NOT NULL DEFAULT 0",
            })
            self._ensure_columns(db, "live_radar_states", {
                "zone_low": "REAL",
                "zone_high": "REAL",
                "msb_price": "REAL",
                "tl4h": "INTEGER NOT NULL DEFAULT 0",
                "btc_aligned": "INTEGER NOT NULL DEFAULT 0",
                "resonance": "INTEGER NOT NULL DEFAULT 0",
            })

    @staticmethod
    def _ensure_columns(db: sqlite3.Connection, table: str, cols: Mapping[str, str]) -> None:
        existing = {str(r[1]) for r in db.execute(f"PRAGMA table_info({table})").fetchall()}
        for name, ddl in cols.items():
            if name not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")

    def _read_tl_states(self) -> dict[str, dict[str, Any]]:
        if not callable(self.trendline_states_fn):
            return {}
        try:
            raw = self.trendline_states_fn()
            return dict(raw) if isinstance(raw, Mapping) else {}
        except Exception:
            return {}

    def _read_btc_macro_dir(self, tl_states: Mapping[str, Any]) -> int:
        try:
            from .watchlist_screener import _read_12h_cloud_directions
            c12 = _read_12h_cloud_directions(self.runtime / "cloud-signals.sqlite3")
            d12 = int(c12.get("BTC-USDT-SWAP", 0))
            if d12 != 0:
                return d12
        except Exception:
            pass
        btc_tl = tl_states.get("BTC-USDT-SWAP")
        if isinstance(btc_tl, Mapping):
            c4 = int(btc_tl.get("c4") or 0)
            if c4 != 0:
                return c4
            return int(btc_tl.get("c1") or 0)
        return 0

    def _is_stock_symbol(self, symbol: str) -> bool:
        if self.monday_fib is None:
            return False
        try:
            lock = getattr(self.monday_fib, "lock", None)
            if lock is not None:
                with lock:
                    meta = (getattr(self.monday_fib, "instrument_meta", {}) or {}).get(str(symbol).upper())
            else:
                meta = (getattr(self.monday_fib, "instrument_meta", {}) or {}).get(str(symbol).upper())
            return isinstance(meta, Mapping) and str(meta.get("cat") or "") == "3"
        except Exception:
            return False

    def _same_week_resonance(self, db: sqlite3.Connection, week_key: str, cutoff_ms: int) -> dict[str, int]:
        """Count distinct confirmed M1 crypto symbols in the same week/side (excludes M4/watching/stock swaps)."""
        counts = {"long": 0, "short": 0}
        if not week_key:
            return counts
        for row in db.execute(
            """SELECT symbol, side
               FROM live_radar_states
               WHERE week_key=? AND updated_ms >= ?
                 AND kind LIKE 'M1-%'
                 AND stage IN ('msb_wait', 'triggered')""",
            (week_key, cutoff_ms),
        ).fetchall():
            sym = str(row["symbol"]).upper()
            side_k = str(row["side"])
            if side_k in counts and not self._is_stock_symbol(sym):
                counts[side_k] += 1
        return counts

    def notify_config_changed(self) -> None:
        self.wake.set()

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, name="playbook-v3-alerts", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=3)

    def _run(self) -> None:
        while not self.stop.is_set():
            self.wake.clear()
            try:
                self.tick()
            except Exception as exc:
                LOG.error("Playbook poll failed (%s)", type(exc).__name__)
            self.wake.wait(8.0)

    def _refresh_tickers(self, now: int) -> dict[str, dict[str, float]]:
        if now - self._tickers_ms < TICKER_TTL_MS and self._tickers:
            return self._tickers
        try:
            rows = self.client.get("/api/v5/market/tickers", {"instType": "SWAP"})
        except Exception:
            return self._tickers
        parsed: dict[str, dict[str, float]] = {}
        for r in rows or []:
            inst = str(r.get("instId") or "")
            if not inst.endswith("-USDT-SWAP"):
                continue
            try:
                last = float(r.get("last") or 0)
                hi24 = float(r.get("high24h") or last)
                lo24 = float(r.get("low24h") or last)
                vol_ccy = float(r.get("volCcy24h") or 0)
            except (TypeError, ValueError):
                continue
            if math.isfinite(last) and last > 0:
                parsed[inst] = {
                    "last": last,
                    "high24h": hi24 if math.isfinite(hi24) and hi24 > 0 else last,
                    "low24h": lo24 if math.isfinite(lo24) and lo24 > 0 else last,
                    "turnover_musd": (vol_ccy * last / 1_000_000.0) if math.isfinite(vol_ccy) and vol_ccy >= 0 else 0.0,
                }
        if parsed:
            self._tickers = parsed
            self._tickers_ms = now
        return self._tickers

    def _collect_requirements(self) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]], set[str]]:
        global_on, g_params = is_rule_allowed(self.runtime, "playbook_v3_retest_15m", default_enabled=True)
        customs = read_enabled_custom_alerts(self.runtime, kind="playbook_v3")
        tfs: set[str] = set()
        if global_on:
            for tf in g_params.get("timeframes", ["1H"]):
                if tf in VALID_PLAYBOOK_V3_TIMEFRAMES:
                    tfs.add(tf)
        for c in customs:
            for tf in c.get("timeframes", []):
                if tf in VALID_PLAYBOOK_V3_TIMEFRAMES:
                    tfs.add(tf)
        return (g_params if global_on else None), customs, tfs

    def _resolve_monday(self, symbol: str, bar_open_ms: int) -> Optional[dict[str, Any]]:
        wk = week_window(bar_open_ms)["week"]
        if self.monday_fib is not None:
            with self.monday_fib.lock:
                cand = self.monday_fib.levels.get(symbol)
                if cand and cand.get("state") == "ready" and cand.get("week") == wk:
                    return {
                        "week": wk,
                        "high": float(cand["high"]),
                        "low": float(cand["low"]),
                        "upper": float(cand["upper"]),
                        "lower": float(cand["lower"]),
                        "start_ms": int(cand["start"]),
                        "ready_ms": int(cand["end"]),
                        "expires_ms": int(cand["expires"]),
                    }
        try:
            read = self.levels_fallback.read(symbol, bar_open_ms)
            if read and read.get("state") == "ready":
                return {
                    "week": str(read.get("week") or wk),
                    "high": float(read["high"]),
                    "low": float(read["low"]),
                    "upper": float(read["upper"]),
                    "lower": float(read["lower"]),
                    "start_ms": int(read["start_ms"]),
                    "ready_ms": int(read["end_ms"]),
                    "expires_ms": int(read["expires_ms"]),
                }
        except Exception:
            pass
        return None

    def _all_universe_symbols(self, tickers: Mapping[str, Any]) -> list[str]:
        if self.monday_fib is not None:
            with self.monday_fib.lock:
                if self.monday_fib.symbols:
                    return list(self.monday_fib.symbols)
        return sorted(tickers.keys())

    def tick(self, now_override: Optional[int] = None) -> list[dict[str, Any]]:
        now = int(now_override if now_override is not None else self.clock())
        g_params, customs, active_tfs = self._collect_requirements()
        if g_params is None and not customs:
            return []

        tickers = self._refresh_tickers(now)
        # Step 1: Discover newly confirmed 2/2 Swing MSB structures once per closed bar slot
        self._scan_due_structures(now, g_params, customs, active_tfs, tickers)
        # Step 2: Real-time Scheme-B intrabar Supply/Demand touch check (0 extra candle requests!)
        # A full scan can outlast the ticker cache and new quotes may arrive during it.
        touch_ms = now if now_override is not None else int(self.clock())
        return self._evaluate_live_zone_touches(
            touch_ms, g_params, customs, tickers, ticker_ms=self._tickers_ms,
        )

    def _scan_due_structures(
        self,
        now: int,
        g_params: Optional[dict[str, Any]],
        customs: list[dict[str, Any]],
        active_tfs: set[str],
        tickers: Mapping[str, dict[str, float]],
    ) -> None:
        watchlist = set(read_synced_watchlist(self.runtime))
        all_syms = self._all_universe_symbols(tickers)
        tl_states = self._read_tl_states()
        btc_dir = self._read_btc_macro_dir(tl_states)

        for tf in sorted(active_tfs):
            step = step_ms(tf)
            cur_open = open_time(now, tf)
            target_open = cur_open - step
            target_close = target_open + step
            # Allow initial warm scan on startup + fresh scan right after bar close (5s settle)
            slot_key = f"{tf}:{target_open}"
            if slot_key in self._scanned_slots:
                continue
            if now < target_close + 4_000:
                continue

            # Determine target universe for this tf
            need_all = (g_params is not None and tf in g_params.get("timeframes", ["1H"]) and g_params.get("scope", "all") == "all")
            if not need_all:
                need_all = any(c.get("target_scope") == "all" and tf in c.get("timeframes", []) for c in customs)

            candidates: set[str] = set()
            if need_all:
                candidates.update(all_syms)
            else:
                if g_params is not None and tf in g_params.get("timeframes", ["1H"]):
                    candidates.update(watchlist)
                for c in customs:
                    if tf not in c.get("timeframes", []):
                        continue
                    if c.get("target_scope") == "watchlist":
                        candidates.update(watchlist)
                    elif c.get("target_scope") == "symbol" and c.get("symbol"):
                        candidates.add(str(c["symbol"]).upper())

            # Cold-start warmup guard: when scanning the full universe, wait until monday_fib finishes loading its weekly bounds
            if need_all and self.monday_fib is not None:
                with self.monday_fib.lock:
                    total_u = len(getattr(self.monday_fib, "symbols", ()) or ())
                    ready_u = sum(1 for v in (getattr(self.monday_fib, "levels", {}) or {}).values() if v.get("state") == "ready")
                if total_u == 0 or (total_u >= 50 and ready_u < min(50, total_u // 2)):
                    continue

            # O(1) 24h extrema pre-filter: include symbols that either pierced MonH/MonL
            # OR pierced an active 4H resistance trendline (so M2-A/M2-D are also covered!)
            filtered: list[tuple[str, dict[str, Any]]] = []
            for sym in sorted(candidates):
                lvl = self._resolve_monday(sym, target_open)
                if not lvl or target_open < lvl["ready_ms"] or target_open >= lvl["expires_ms"]:
                    continue
                tk = tickers.get(sym)
                if tk is not None:
                    pierced_mon = (tk["high24h"] > lvl["high"] or tk["low24h"] < lvl["low"])
                    pierced_tl = False
                    if not pierced_mon:
                        tl_entry = (tl_states.get(sym) or {}).get("tl")
                        tl_now = _eval_tl_price(tl_entry, now)
                        if tl_now is not None and tk["high24h"] >= tl_now * 0.995:
                            pierced_tl = True
                    if not pierced_mon and not pierced_tl:
                        continue
                filtered.append((sym, lvl))

            bar_code = native_bar(tf)
            limit = "160" if tf in ("15m", "30m") else "120"

            def fetch_and_detect(item: tuple[str, dict[str, Any]]) -> tuple[str, list[dict[str, Any]], Optional[dict[str, Any]]]:
                sym, lvl = item
                try:
                    raw = self.client.get("/api/v5/market/candles", {"instId": sym, "bar": bar_code, "limit": limit})
                    validated = validate(raw, bar_code, now)
                    bars = [b for b in parse_candles(validated, tf) if int(b["time"]) + step <= now]
                    if len(bars) < 12:
                        return sym, [], None
                    tl_entry = (tl_states.get(sym) or {}).get("tl")
                    zones, radar_st = detect_m1_full_state(
                        bars,
                        step=step,
                        mon_high=lvl["high"],
                        mon_low=lvl["low"],
                        upper_1618=lvl["upper"],
                        lower_1618=lvl["lower"],
                        start_ms=lvl["start_ms"],
                        ready_ms=lvl["ready_ms"],
                        expires_ms=lvl["expires_ms"],
                        symbol=sym,
                        timeframe=tf,
                        week_key=lvl["week"],
                        now_ms=now,
                        tl_info=tl_entry,
                        btc_dir=btc_dir,
                    )
                    return sym, zones, radar_st
                except Exception:
                    return sym, [], None

            found: list[dict[str, Any]] = []
            radar_updates: dict[str, Optional[dict[str, Any]]] = {}
            if filtered:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    futs = [pool.submit(fetch_and_detect, it) for it in filtered]
                    for f in as_completed(futs):
                        try:
                            sym_res, z_list, r_st = f.result()
                            found.extend(z_list)
                            radar_updates[sym_res] = r_st
                        except Exception:
                            pass

            if found or (radar_updates and tf == "1H"):
                with self.lock, closing(self._connect()) as db, db:
                    for item in found:
                        db.execute(
                            """INSERT OR IGNORE INTO pending_zones(
                                   pending_key, symbol, timeframe, week_key, kind, side,
                                   confirm_open_ms, confirm_close_ms, zone_low, zone_high,
                                   bound_price, sweep_extreme, deep_price, stop_price, mid_price,
                                   opp_target, msb_price, swept_1618, has_pre_fvg, is_top20,
                                   has_tl4h, btc_aligned, expires_ms, status, created_ms
                               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'watching',?)""",
                            (
                                item["pending_key"], item["symbol"], item["timeframe"], item["week_key"],
                                item["kind"], item["side"], item["confirm_open_ms"], item["confirm_close_ms"],
                                item["zone_low"], item["zone_high"], item["bound_price"], item["sweep_extreme"],
                                item["deep_price"], item["stop_price"], item["mid_price"], item["opp_target"],
                                item["msb_price"], int(item["swept_1618"]), int(item["has_pre_fvg"]),
                                int(item["is_top20"]), int(bool(item.get("has_tl4h"))),
                                int(bool(item.get("btc_aligned"))), item["expires_ms"], now,
                            ),
                        )
                    if radar_updates and tf == "1H":
                        active_weeks: set[str] = set()
                        for sym_u, r_st in radar_updates.items():
                            if r_st is not None:
                                wk_u = str(r_st.get("week_key") or "")
                                if wk_u:
                                    active_weeks.add(wk_u)
                                db.execute(
                                    """INSERT OR REPLACE INTO live_radar_states(
                                           symbol, kind, side, stage, score, timeframe, week_key,
                                           zone_low, zone_high, msb_price, tl4h, btc_aligned, resonance, updated_ms
                                       ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                                    (
                                        sym_u, r_st["kind"], r_st["side"], r_st["stage"],
                                        int(r_st["score"]), r_st["timeframe"], wk_u,
                                        r_st.get("zone_low"), r_st.get("zone_high"), r_st.get("msb_price"),
                                        int(bool(r_st.get("has_tl4h"))), int(bool(r_st.get("btc_aligned"))),
                                        0, now,
                                    ),
                                )
                            else:
                                db.execute("DELETE FROM live_radar_states WHERE symbol=?", (sym_u,))
                        # Expire stale radar rows older than 36h
                        db.execute("DELETE FROM live_radar_states WHERE updated_ms < ?", (now - RETEST_WINDOW_MS,))
                        # Update same-week causal resonance counts & apply resonance bonus/penalty when >=2 active symbols exist
                        for wk_u in active_weeks:
                            res_map = self._same_week_resonance(db, wk_u, now - RETEST_WINDOW_MS)
                            total_wk = res_map["long"] + res_map["short"]
                            for side_k, cnt in res_map.items():
                                if cnt <= 0:
                                    continue
                                delta = 0
                                if total_wk >= 2:
                                    delta = 10 if (5 <= cnt <= 14) else -5
                                db.execute(
                                    """UPDATE live_radar_states
                                       SET resonance=?,
                                           score=MAX(0, MIN(100, score + ?))
                                       WHERE week_key=? AND side=? AND resonance=0""",
                                    (cnt, delta, wk_u, side_k),
                                )
                                db.execute(
                                    """UPDATE pending_zones
                                       SET resonance=?
                                       WHERE week_key=? AND side=? AND status='watching'""",
                                    (cnt, wk_u, side_k),
                                )
            # Cold-start race guard: never lock `slot_key` when all-market scan ran before monday_fib/tickers finished warming up!
            if filtered or (not need_all and not candidates):
                self._scanned_slots.add(slot_key)
                if len(self._scanned_slots) > 400:
                    self._scanned_slots = set(sorted(self._scanned_slots)[-200:])

    def _evaluate_live_zone_touches(
        self,
        now: int,
        g_params: Optional[dict[str, Any]],
        customs: list[dict[str, Any]],
        tickers: Mapping[str, dict[str, float]],
        *,
        ticker_ms: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        with self.lock, closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM pending_zones WHERE status='watching'").fetchall()
        if not rows:
            return []

        try:
            live_quotes = dict(self.quotes_fn() or {}) if callable(self.quotes_fn) else {}
        except Exception as exc:
            LOG.warning("Playbook quote snapshot unavailable (%s)", type(exc).__name__)
            live_quotes = {}
        watchlist = set(read_synced_watchlist(self.runtime))
        delivered: list[dict[str, Any]] = []
        for r in rows:
            sym = r["symbol"]
            try:
                ev = self._evaluate_zone_touch(
                    r, now, live_quotes.get(sym), tickers.get(sym), ticker_ms,
                    watchlist, g_params, customs,
                )
                if ev is not None:
                    delivered.append(ev)
            except Exception as exc:
                # Do not expose credentials or request payloads in worker logs.
                LOG.error("Playbook zone %s failed (%s)", r["pending_key"], type(exc).__name__)
        return delivered

    def _evaluate_zone_touch(
        self,
        r: sqlite3.Row,
        now: int,
        quote: object,
        ticker: Optional[Mapping[str, float]],
        ticker_ms: Optional[int],
        watchlist: set[str],
        g_params: Optional[dict[str, Any]],
        customs: list[dict[str, Any]],
    ) -> Optional[dict[str, Any]]:
        pkey = str(r["pending_key"])
        sym = str(r["symbol"])
        tf = str(r["timeframe"])
        side = str(r["side"])
        if now >= int(r["expires_ms"]):
            self._mark_status(pkey, "expired")
            return None

        confirmed_ms = int(r["confirm_close_ms"])
        px = _live_price(quote, now, confirmed_ms)
        if px is None and ticker:
            # A failed REST refresh can leave an old snapshot in the cache.
            asof = now if ticker_ms is None else ticker_ms
            if confirmed_ms <= asof <= now and now - asof < TICKER_TTL_MS:
                px = _positive_price(ticker.get("last"))
        if px is None:
            return None

        opp_target = float(r["opp_target"])
        sweep_ext = float(r["sweep_extreme"])
        bound = float(r["bound_price"])
        deep_px = float(r["deep_price"])

        if side == "long":
            if px >= opp_target:
                self._mark_status(pkey, "hit_opp")
                return None
            if px <= sweep_ext * 0.985:
                self._mark_status(pkey, "stopped")
                return None
            touched = px <= bound
            is_deep = px <= deep_px
        else:
            if px <= opp_target:
                self._mark_status(pkey, "hit_opp")
                return None
            if px >= sweep_ext * 1.015:
                self._mark_status(pkey, "stopped")
                return None
            touched = px >= bound
            is_deep = px >= deep_px

        if not touched:
            return None

        delay_ms = max(0, now - int(r["confirm_close_ms"]))
        has_tl4h = bool(r["has_tl4h"]) if "has_tl4h" in r.keys() else False
        btc_aligned = bool(r["btc_aligned"]) if "btc_aligned" in r.keys() else False
        res_cnt = int(r["resonance"] or 0) if "resonance" in r.keys() else 0
        # Re-check live same-week resonance when multiple symbols are active in the week
        wk_key = str(r["week_key"] or "")
        use_res: Optional[int] = None
        if wk_key:
            with self.lock, closing(self._connect()) as db:
                rmap = self._same_week_resonance(db, wk_key, now - RETEST_WINDOW_MS)
            tot_wk = rmap["long"] + rmap["short"]
            cur_side_cnt = rmap.get(side, 0)
            if cur_side_cnt > 0:
                res_cnt = cur_side_cnt
            if tot_wk >= 2 and res_cnt > 0:
                use_res = res_cnt

        score, grade = compute_quality_score(
            is_top20=bool(r["is_top20"]),
            has_pre_fvg=bool(r["has_pre_fvg"]),
            swept_1618=bool(r["swept_1618"]),
            is_deep=is_deep,
            is_edge=not is_deep,
            retest_delay_ms=delay_ms,
            has_tl4h=has_tl4h,
            same_week_resonance=use_res,
        )

        # Check global rule & custom rules
        tv_musd = float((ticker or {}).get("turnover_musd", 0.0))
        g_ok = False
        if g_params is not None:
            rule_ok, live_gp = is_rule_allowed(self.runtime, "playbook_v3_retest_15m", event_ms=now, default_enabled=True)
            if rule_ok:
                gp = live_gp or g_params
                g_tfs = gp.get("timeframes", ["1H"])
                g_dir = str(gp.get("direction") or "both")
                g_scope = str(gp.get("scope") or "all")
                g_tv = float(gp.get("min_turnover_musd") or 0.0)
                g_min_score = int(gp.get("min_score") or 0)
                if (
                    tf in g_tfs
                    and (g_dir == "both" or g_dir == side)
                    and ((g_scope == "all" and not self._is_stock_symbol(sym)) or (g_scope != "all" and sym in watchlist))
                    and (g_tv <= 0 or tv_musd >= g_tv)
                    and score >= g_min_score
                ):
                    g_ok = True

        c_hits: list[dict[str, Any]] = []
        for c in customs:
            if now <= int(c.get("activated_ms") or 0):
                continue
            if tf not in c.get("timeframes", []):
                continue
            c_dir = str(c.get("direction") or "both")
            if c_dir != "both" and c_dir != side:
                continue
            c_scope = str(c.get("target_scope") or "symbol")
            if c_scope == "symbol" and str(c.get("symbol") or "").upper() != sym:
                continue
            if c_scope == "watchlist" and sym not in watchlist:
                continue
            c_tv = float(c.get("min_turnover_musd") or 0.0)
            if c_scope == "all" and c_tv > 0 and tv_musd < c_tv:
                continue
            c_hits.append(c)

        if not g_ok and not c_hits:
            # Touched zone but filtered out by user settings -> mark consumed to avoid endless re-eval
            self._mark_status(pkey, "filtered")
            return None

        return self._deliver_touch(
            r, px=px, is_deep=is_deep, score=score, grade=grade, now=now, custom_hits=c_hits,
            has_tl4h=has_tl4h, btc_aligned=btc_aligned, resonance=res_cnt,
        )

    def _mark_status(self, pending_key: str, status: str) -> None:
        with self.lock, closing(self._connect()) as db, db:
            db.execute("UPDATE pending_zones SET status=? WHERE pending_key=?", (status, pending_key))

    def _deliver_touch(
        self,
        r: sqlite3.Row,
        *,
        px: float,
        is_deep: bool,
        score: int,
        grade: str,
        now: int,
        custom_hits: list[dict[str, Any]],
        has_tl4h: bool = False,
        btc_aligned: bool = False,
        resonance: int = 0,
    ) -> Optional[dict[str, Any]]:
        pkey = str(r["pending_key"])
        with self.lock, closing(self._connect()) as db, db:
            cur = db.execute(
                """UPDATE pending_zones
                   SET status='triggered', triggered_ms=?, triggered_price=?, score=?, grade=?, resonance=?
                   WHERE pending_key=? AND status='watching'""",
                (now, px, score, grade, int(resonance), pkey),
            )
            if cur.rowcount == 0:
                return None

        sym = str(r["symbol"])
        coin = _base_symbol(sym)
        tf = str(r["timeframe"])
        kind = str(r["kind"])
        side = str(r["side"])
        zone_name = "Demand" if side == "long" else "Supply"
        action_txt = "回踩 Demand" if side == "long" else "反抽 Supply"
        emoji = "🟢" if side == "long" else "🔴"
        depth_tag = " · Deep≥30%" if is_deep else ""
        factor_bits: list[str] = []
        if has_tl4h:
            factor_bits.append("TL4H共振")
        if btc_aligned:
            factor_bits.append("BTC绿云" if side == "long" else "BTC红云")
        if resonance >= 2:
            if 5 <= resonance <= 14:
                factor_bits.append(f"同周{resonance}币共振")
            elif resonance < 5:
                factor_bits.append(f"孤狼({resonance}币)")
            else:
                factor_bits.append(f"拥挤({resonance}币)")
        factor_suffix = (" · " + " · ".join(factor_bits)) if factor_bits else ""
        title = f"{emoji} {coin} [{grade}·{score}] · {tf} {kind} {action_txt}"
        body = (
            f"现价 {_fmt_px(px)} 触及 {zone_name} ({_fmt_px(float(r['zone_low']))}–{_fmt_px(float(r['zone_high']))}){depth_tag}{factor_suffix}\n"
            f"30%线 {_fmt_px(float(r['deep_price']))} · 止损 {_fmt_px(float(r['stop_price']))} · 看 Mid {_fmt_px(float(r['mid_price']))} / TP {_fmt_px(float(r['opp_target']))}"
        )
        notes = [c["note"] for c in custom_hits if c.get("note")]
        if notes:
            body = body + f"\n备注：{notes[0]}"

        tg = tg_credentials()
        bk = bark_credentials(self.runtime / "monday-fib") or bark_credentials(self.runtime)
        tg_status = "no_channel"
        bk_status = "no_channel"

        if tg:
            try:
                resp = self.sender(
                    f"https://api.telegram.org/bot{tg[0]}/sendMessage",
                    json={"chat_id": tg[1], "text": f"{title}\n{body}", "disable_web_page_preview": True},
                    timeout=(6, 15),
                )
                ok = resp.status_code == 200 and isinstance(resp.json(), dict) and resp.json().get("ok") is True
                tg_status = "sent" if ok else ("unknown" if resp.status_code >= 500 else "failed")
            except Exception:
                tg_status = "unknown"

        if bk:
            try:
                resp = self.sender(
                    f"{BARK_SERVER}/push",
                    json={
                        "device_key": bk,
                        "title": title,
                        "body": body,
                        "level": "timeSensitive",
                        "sound": "healthnotification",
                        "isArchive": "1",
                    },
                    timeout=(6, 15),
                )
                ok = resp.status_code == 200 and isinstance(resp.json(), dict) and resp.json().get("code") == 200
                bk_status = "sent" if ok else ("unknown" if resp.status_code >= 500 else "failed")
            except Exception:
                bk_status = "unknown"

        with self.lock, closing(self._connect()) as db, db:
            db.execute("UPDATE pending_zones SET telegram=?, bark=? WHERE pending_key=?", (tg_status, bk_status, pkey))

        if custom_hits:
            record_custom_alert_hit(self.runtime, [c["id"] for c in custom_hits], now)

        record_alert_trigger(
            self.runtime,
            dedup_key=f"pv3touch:{pkey}",
            category="playbook_v3_retest",
            rule_id="playbook_v3_retest_15m",
            rule_title=f"SPIKE V3.0 · {tf}",
            symbol=sym,
            timeframe=tf,
            direction=side,
            summary=f"[{grade}·{score}] {kind} {action_txt} {_fmt_px(px)} ({zone_name} {_fmt_px(float(r['zone_low']))}–{_fmt_px(float(r['zone_high']))}){factor_suffix}",
            price=px,
            level=float(r["bound_price"]),
            event_ms=now,
        )
        return {
            "pending_key": pkey,
            "symbol": sym,
            "timeframe": tf,
            "kind": kind,
            "side": side,
            "price": px,
            "score": score,
            "grade": grade,
            "has_tl4h": has_tl4h,
            "btc_aligned": btc_aligned,
            "resonance": resonance,
            "telegram": tg_status,
            "bark": bk_status,
        }

    def screener_states(self, now_ms: Optional[int] = None) -> dict[str, dict[str, Any]]:
        """Return lightweight all-market V3.0 model states for `/api/watchlist-screener`."""
        now = int(now_ms if now_ms is not None else self.clock())
        cutoff = now - RETEST_WINDOW_MS
        out: dict[str, dict[str, Any]] = {}

        def _pack(
            *,
            kind: str,
            side: str,
            stage: str,
            score: int,
            tf: str,
            zl: Any = None,
            zh: Any = None,
            msb: Any = None,
            tl4h: int = 0,
            btc_ok: int = 0,
            res: int = 0,
        ) -> dict[str, Any]:
            item: dict[str, Any] = {
                "k": kind,
                "s": side,
                "st": stage,
                "sc": int(score),
                "tf": tf,
            }
            if zl is not None and math.isfinite(float(zl)) and float(zl) > 0:
                item["zl"] = float(zl)
            if zh is not None and math.isfinite(float(zh)) and float(zh) > 0:
                item["zh"] = float(zh)
            if msb is not None and math.isfinite(float(msb)) and float(msb) > 0:
                item["msb"] = float(msb)
            if int(tl4h or 0) > 0:
                item["tl"] = 1
            if int(btc_ok or 0) > 0:
                item["btc"] = 1
            if int(res or 0) > 0:
                item["res"] = int(res)
            return item

        try:
            with self.lock, closing(self._connect()) as db:
                # 1) Latest live_radar_states (watching / msb_wait / triggered across M1/M2/M4)
                for r in db.execute(
                    """SELECT symbol, kind, side, stage, score, timeframe,
                              zone_low, zone_high, msb_price, tl4h, btc_aligned, resonance
                       FROM live_radar_states WHERE updated_ms >= ?""",
                    (cutoff,),
                ).fetchall():
                    sym = str(r["symbol"]).upper()
                    out[sym] = _pack(
                        kind=str(r["kind"]),
                        side=str(r["side"]),
                        stage=str(r["stage"]),
                        score=int(r["score"] or 45),
                        tf=str(r["timeframe"] or "1H"),
                        zl=r["zone_low"],
                        zh=r["zone_high"],
                        msb=r["msb_price"],
                        tl4h=int(r["tl4h"] or 0),
                        btc_ok=int(r["btc_aligned"] or 0),
                        res=int(r["resonance"] or 0),
                    )
                # 2) Overlay any active watching/recently triggered pending_zones so alerts and screener never drift
                for r in db.execute(
                    """SELECT symbol, kind, side, status, score, timeframe, is_top20, has_pre_fvg, swept_1618,
                              zone_low, zone_high, msb_price, has_tl4h, btc_aligned, resonance
                       FROM pending_zones
                       WHERE (status='watching' AND expires_ms > ?)
                          OR (status='triggered' AND triggered_ms >= ?)
                       ORDER BY confirm_close_ms ASC""",
                    (now, cutoff),
                ).fetchall():
                    sym = str(r["symbol"]).upper()
                    st = "triggered" if r["status"] == "triggered" else "msb_wait"
                    has_tl = bool(r["has_tl4h"])
                    res_val = int(r["resonance"] or 0)
                    sc = int(r["score"]) if r["score"] is not None else compute_quality_score(
                        is_top20=bool(r["is_top20"]),
                        has_pre_fvg=bool(r["has_pre_fvg"]),
                        swept_1618=bool(r["swept_1618"]),
                        is_deep=False, is_edge=False, retest_delay_ms=None,
                        has_tl4h=has_tl,
                        same_week_resonance=(res_val if res_val >= 2 else None),
                    )[0]
                    out[sym] = _pack(
                        kind=str(r["kind"]),
                        side=str(r["side"]),
                        stage=st,
                        score=sc,
                        tf=str(r["timeframe"] or "1H"),
                        zl=r["zone_low"],
                        zh=r["zone_high"],
                        msb=r["msb_price"],
                        tl4h=1 if has_tl else 0,
                        btc_ok=int(r["btc_aligned"] or 0),
                        res=res_val,
                    )
        except Exception:
            return out
        return out

    def status_snapshot(self, limit: int = 80) -> dict[str, Any]:
        with self.lock, closing(self._connect()) as db:
            watching = db.execute(
                "SELECT * FROM pending_zones WHERE status='watching' ORDER BY confirm_close_ms DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
            triggered = db.execute(
                "SELECT * FROM pending_zones WHERE status='triggered' ORDER BY triggered_ms DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
        return {
            "watching_count": len(watching),
            "watching": [dict(r) for r in watching],
            "recent_triggered": [dict(r) for r in triggered],
        }


def install(app: FastAPI, service: PlaybookV3AlertService) -> None:
    app.state.playbook_v3_alerts = service

    @app.get("/api/playbook-v3-alerts")
    def get_playbook_v3_alerts(limit: int = Query(80, ge=1, le=200)):
        return service.status_snapshot(limit=limit)
