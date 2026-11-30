"""24h multi-timeframe Stoch(5,3,3) outside-boundary check (✓) / cross (×) alert engine.

Exact 1:1 causal port of `SpikeCloudV19Engine.buildFanshenMarkers` /
`spike_signal_cloud_v1_9.pine`:
- Confirmed closed candle on selected timeframe (`15m`, `30m`, `1H`, `4H`, `12H`, `1D`)
- Skips New York weekend candle opens (`America/New_York` Saturday & Sunday)
- `Stoch(5, 3, 3)`:
  * Bullish green check `✓`: `K > D` and `K_prev <= D_prev` with `K < 20` and `D < 20`,
    and `bar.low < lower_bound`
  * Bearish red cross `×`: `K < D` and `K_prev >= D_prev` with `K > 80` and `D > 80`,
    and `bar.high > upper_bound`
- Supports three boundary modes:
  * `week_1618` (default): NY Monday 1.618 upper/lower rails
  * `month_1618`: NY Month First-Week 1.618 upper/lower rails
  * `monday_hl`: NY Monday high/low boundaries
- Event-driven boundary scheduler + O(1) 24h extrema/turnover pre-filter so idle
  CPU is 0% and each bar close only fetches `limit=16` bars for symbols actually
  trading outside the target boundary.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import datetime, timezone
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
    BOUNDARY_LABELS,
    VALID_BOUNDARIES,
    VALID_TIMEFRAMES,
    is_rule_allowed,
    read_enabled_custom_alerts,
    read_synced_watchlist,
    record_alert_trigger,
    record_custom_alert_hit,
)
from .bark import SERVER as BARK_SERVER, credentials as bark_credentials
from .chart_periods import candles as parse_candles, native_bar, open_time, step_ms
from .monday_chart_levels import MondayChartLevels
from .monday_fib import week_window
from .okx import OKX
from .telegram import credentials as tg_credentials

NY_TZ = ZoneInfo("America/New_York")
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
FRESH_MS = 30 * 60_000
TICKER_TTL_MS = 3 * 60_000
DATABASE = "fanshen-alerts.sqlite3"


def is_ny_weekend(epoch_ms: int) -> bool:
    """Matches Swift `SpikeCloudV19Engine.isNyWeekend`: Saturday(5) or Sunday(6) in America/New_York."""
    dt = datetime.fromtimestamp(epoch_ms / 1000.0, tz=timezone.utc).astimezone(NY_TZ)
    return dt.weekday() in (5, 6)


def compute_stoch_533(bars: list[Mapping[str, Any]]) -> list[tuple[float, float]]:
    """Compute exact (K, D) pairs for Stoch(close, high, low, 5, 3, 3) over sorted candles."""
    n = len(bars)
    nan = float("nan")
    if n < 9:
        return [(nan, nan)] * n

    raw_k = [nan] * n
    for i in range(4, n):
        hi = max(float(bars[j]["high"]) for j in range(i - 4, i + 1))
        lo = min(float(bars[j]["low"]) for j in range(i - 4, i + 1))
        span = hi - lo
        raw_k[i] = ((float(bars[i]["close"]) - lo) / span * 100.0) if span > 1e-12 else 50.0

    k_arr = [nan] * n
    for i in range(6, n):
        a, b, c = raw_k[i - 2], raw_k[i - 1], raw_k[i]
        if math.isfinite(a) and math.isfinite(b) and math.isfinite(c):
            k_arr[i] = (a + b + c) / 3.0

    d_arr = [nan] * n
    for i in range(8, n):
        a, b, c = k_arr[i - 2], k_arr[i - 1], k_arr[i]
        if math.isfinite(a) and math.isfinite(b) and math.isfinite(c):
            d_arr[i] = (a + b + c) / 3.0

    return list(zip(k_arr, d_arr))


def evaluate_closed_bar_fanshen(
    bars: list[Mapping[str, Any]],
    *,
    lower_bound: float,
    upper_bound: float,
    ready_ms: int,
    expires_ms: int,
) -> Optional[dict[str, Any]]:
    """Evaluate the latest closed bar (`bars[-1]`) for a Stoch(5,3,3) ✓ / × signal outside bounds."""
    if len(bars) < 10:
        return None
    if not (math.isfinite(lower_bound) and math.isfinite(upper_bound) and 0 < lower_bound < upper_bound):
        return None

    last = bars[-1]
    bar_t = int(last["time"])
    if not (ready_ms <= bar_t < expires_ms):
        return None
    if is_ny_weekend(bar_t):
        return None

    kd = compute_stoch_533(bars)
    k_prev, d_prev = kd[-2]
    k_now, d_now = kd[-1]
    if not all(math.isfinite(v) for v in (k_prev, d_prev, k_now, d_now)):
        return None

    cross_up = k_now > d_now and k_prev <= d_prev
    cross_down = k_now < d_now and k_prev >= d_prev
    long_sig = cross_up and k_now < 20.0 and d_now < 20.0
    short_sig = cross_down and k_now > 80.0 and d_now > 80.0

    low = float(last["low"])
    high = float(last["high"])
    close = float(last["close"])

    if long_sig and low < lower_bound:
        return {
            "side": "long",
            "glyph": "✓",
            "bar_open_ms": bar_t,
            "extreme_price": low,
            "close_price": close,
            "bound_price": lower_bound,
            "k": round(k_now, 2),
            "d": round(d_now, 2),
        }
    if short_sig and high > upper_bound:
        return {
            "side": "short",
            "glyph": "×",
            "bar_open_ms": bar_t,
            "extreme_price": high,
            "close_price": close,
            "bound_price": upper_bound,
            "k": round(k_now, 2),
            "d": round(d_now, 2),
        }
    return None


def format_fanshen_push(event: Mapping[str, Any]) -> tuple[str, str]:
    coin = str(event["symbol"]).removesuffix("-USDT-SWAP")
    tf = str(event["timeframe"])
    is_long = event["side"] == "long"
    glyph = "✓ 绿勾做多" if is_long else "× 红叉做空"
    b_label = BOUNDARY_LABELS.get(str(event["boundary"]), str(event["boundary"]))
    at_str = datetime.fromtimestamp(int(event["bar_close_ms"]) / 1000.0, tz=timezone.utc).astimezone(SHANGHAI_TZ).strftime("%m-%d %H:%M")
    ext_lbl = "最低" if is_long else "最高"
    title = f"{'🟢' if is_long else '🔴'} {coin} · {tf} 勾叉信号 ({glyph})"
    body = (
        f"边界：{b_label} {float(event['bound_price']):.6g}\n"
        f"{ext_lbl} {float(event['extreme_price']):.6g} · 收盘 {float(event['close_price']):.6g}\n"
        f"Stoch(5,3,3) K={event['k']:.1f} / D={event['d']:.1f} · {at_str} 收盘确认"
    )
    return title, body


class FanshenAlertService:
    def __init__(
        self,
        runtime: Path | str,
        *,
        monday_fib: Any = None,
        month_fib: Any = None,
        client: Optional[OKX] = None,
        sender: Any = None,
        clock: Optional[Callable[[], int]] = None,
    ):
        self.runtime = Path(runtime)
        self.path = self.runtime / DATABASE
        self.monday_fib = monday_fib
        self.month_fib = month_fib
        self.client = client or (monday_fib.client if monday_fib is not None else OKX(runtime=self.runtime))
        self.levels_fallback = MondayChartLevels(self.runtime)
        self.sender = sender or requests.post
        self.clock = clock or self.client.clock
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self._tickers_ms = 0
        self._tickers: dict[str, dict[str, float]] = {}
        # Tracks (timeframe, bar_open_ms, config_signature) already scanned so each close runs once
        self._scanned_slots: set[tuple[str, int, str]] = set()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.runtime.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=8)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self.lock, closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_key TEXT NOT NULL UNIQUE,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    boundary TEXT NOT NULL,
                    side TEXT NOT NULL,
                    glyph TEXT NOT NULL,
                    bar_open_ms INTEGER NOT NULL,
                    bar_close_ms INTEGER NOT NULL,
                    extreme_price REAL NOT NULL,
                    close_price REAL NOT NULL,
                    bound_price REAL NOT NULL,
                    k REAL NOT NULL,
                    d REAL NOT NULL,
                    telegram TEXT NOT NULL DEFAULT 'skipped',
                    bark TEXT NOT NULL DEFAULT 'skipped',
                    created_ms INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_fanshen_events_close
                    ON events(bar_close_ms DESC, id DESC);
            """)

    def notify_config_changed(self) -> None:
        self.wake.set()

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, name="fanshen-alerts", daemon=True)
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
                self.scan_due()
            except Exception:
                pass
            self.wake.wait(5.0)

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

    def _all_universe_symbols(self, tickers: Mapping[str, Any]) -> list[str]:
        if self.monday_fib is not None:
            with self.monday_fib.lock:
                if self.monday_fib.symbols:
                    return list(self.monday_fib.symbols)
        if tickers:
            return sorted(tickers.keys())
        try:
            rows = self.client.instruments()
            return sorted(r["instId"] for r in rows if str(r.get("instId", "")).endswith("-USDT-SWAP"))
        except Exception:
            return []

    def _resolve_bounds(self, symbol: str, boundary: str, bar_open_ms: int) -> Optional[tuple[float, float, int, int]]:
        """Return (lower_bound, upper_bound, ready_ms, expires_ms) for symbol & boundary mode."""
        if boundary in ("week_1618", "monday_hl"):
            lvl: Optional[Mapping[str, Any]] = None
            wk = week_window(bar_open_ms)["week"]
            if self.monday_fib is not None:
                with self.monday_fib.lock:
                    cand = self.monday_fib.levels.get(symbol)
                    if cand and cand.get("state") == "ready" and cand.get("week") == wk:
                        lvl = dict(cand)
            if lvl is None:
                try:
                    read = self.levels_fallback.read(symbol, bar_open_ms)
                    if read and read.get("state") == "ready":
                        lvl = {
                            "state": "ready",
                            "high": read.get("high"),
                            "low": read.get("low"),
                            "upper": read.get("upper"),
                            "lower": read.get("lower"),
                            "end": read.get("end_ms"),
                            "expires": read.get("expires_ms"),
                        }
                except Exception:
                    lvl = None
            if not lvl:
                return None
            lo = lvl.get("low") if boundary == "monday_hl" else lvl.get("lower")
            hi = lvl.get("high") if boundary == "monday_hl" else lvl.get("upper")
            ready = lvl.get("end")
            expires = lvl.get("expires")
            if not all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (lo, hi, ready, expires)):
                return None
            return float(lo), float(hi), int(ready), int(expires)

        if boundary == "month_1618" and self.month_fib is not None:
            with self.month_fib.lock:
                anc = self.month_fib._anchors.get(symbol)
                anc = dict(anc) if isinstance(anc, Mapping) else None
            if not anc or anc.get("state") != "ready":
                return None
            lo, hi = anc.get("lower"), anc.get("upper")
            ready, expires = anc.get("ready_ms"), anc.get("expires_ms")
            if not all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (lo, hi, ready, expires)):
                return None
            return float(lo), float(hi), int(ready), int(expires)

        return None

    def _collect_active_tasks(self, now: int) -> dict[tuple[str, str], dict[str, Any]]:
        """Group active requirements by (timeframe, boundary) so each bar close is evaluated once."""
        tasks: dict[tuple[str, str], dict[str, Any]] = {}

        global_on, g_params = is_rule_allowed(self.runtime, "fanshen_markers", default_enabled=False)
        if global_on:
            b_mode = str(g_params.get("boundary") or "week_1618")
            if b_mode in VALID_BOUNDARIES:
                for tf in g_params.get("timeframes", ["1H", "4H"]):
                    if tf in VALID_TIMEFRAMES:
                        slot = tasks.setdefault((tf, b_mode), {"global": None, "custom": []})
                        slot["global"] = g_params

        for c_item in read_enabled_custom_alerts(self.runtime, kind="fanshen"):
            b_mode = str(c_item.get("boundary") or "week_1618")
            if b_mode not in VALID_BOUNDARIES:
                continue
            for tf in c_item.get("timeframes", []):
                if tf in VALID_TIMEFRAMES:
                    slot = tasks.setdefault((tf, b_mode), {"global": None, "custom": []})
                    slot["custom"].append(c_item)

        return tasks

    def scan_due(self, now_override: Optional[int] = None) -> list[dict[str, Any]]:
        now = int(now_override if now_override is not None else self.clock())
        tasks = self._collect_active_tasks(now)
        if not tasks:
            return []

        due_tasks: list[tuple[str, str, int, int, dict[str, Any], str]] = []
        for (tf, boundary), spec in tasks.items():
            step = step_ms(tf)
            cur_open = open_time(now, tf)
            target_open = cur_open - step
            target_close = target_open + step
            # Wait 2.5s after exact close so exchange REST candles have settled `confirm='1'`
            if not (target_close + 2_500 <= now <= target_close + FRESH_MS):
                continue
            sig_parts = []
            if spec["global"] is not None:
                gp = spec["global"]
                sig_parts.append(f"G:{gp.get('scope')}:{gp.get('min_turnover_musd')}:{gp.get('direction')}")
            for ci in spec["custom"]:
                sig_parts.append(f"C:{ci['id']}:{ci['activated_ms']}")
            sig = "|".join(sorted(sig_parts))
            if (tf, target_open, sig) in self._scanned_slots:
                continue
            due_tasks.append((tf, boundary, target_open, target_close, spec, sig))

        if not due_tasks:
            return []

        tickers = self._refresh_tickers(now)
        universe = self._all_universe_symbols(tickers)
        watchlist = read_synced_watchlist(self.runtime)
        quotes: dict[str, Any] = {}
        if self.monday_fib is not None:
            with self.monday_fib.lock:
                quotes = dict(self.monday_fib.quotes)

        fired_events: list[dict[str, Any]] = []
        for tf, boundary, target_open, target_close, spec, sig in due_tasks:
            if is_ny_weekend(target_open):
                self._scanned_slots.add((tf, target_open, sig))
                continue

            # Determine candidate symbol set & O(1) boundary pre-filter
            candidates: dict[str, tuple[float, float, int, int]] = {}
            gp = spec["global"]
            custom_list: list[dict[str, Any]] = spec["custom"]

            potential_syms: set[str] = set()
            if gp is not None:
                if gp.get("scope") == "watchlist":
                    potential_syms.update(watchlist)
                else:
                    min_tv = float(gp.get("min_turnover_musd") or 0.0)
                    for s in universe:
                        if min_tv <= 0 or (tickers.get(s, {}).get("turnover_musd", 0.0) >= min_tv):
                            potential_syms.add(s)

            for ci in custom_list:
                c_scope = ci["target_scope"]
                if c_scope == "symbol" and ci["symbol"]:
                    potential_syms.add(ci["symbol"].upper())
                elif c_scope == "watchlist":
                    potential_syms.update(watchlist)
                elif c_scope == "all":
                    min_tv = float(ci.get("min_turnover_musd") or 0.0)
                    for s in universe:
                        if min_tv <= 0 or (tickers.get(s, {}).get("turnover_musd", 0.0) >= min_tv):
                            potential_syms.add(s)

            for sym in sorted(potential_syms):
                bounds = self._resolve_bounds(sym, boundary, target_open)
                if bounds is None:
                    continue
                lo_b, hi_b, ready_ms, expires_ms = bounds
                if not (ready_ms <= target_open < expires_ms):
                    continue
                # Fast O(1) 24h extrema pre-filter (safe for all timeframes <= 1D)
                tk = tickers.get(sym)
                qt = quotes.get(sym)
                if tk is not None:
                    obs_hi = max(tk["high24h"], float(qt["high"]) if isinstance(qt, Mapping) and qt.get("high") else 0.0)
                    obs_lo = min(tk["low24h"], float(qt["low"]) if isinstance(qt, Mapping) and qt.get("low") else obs_hi)
                    # Keep 0.2% safety margin around bounds so ticker rounding never misses a wick
                    if obs_hi < hi_b * 0.998 and obs_lo > lo_b * 1.002:
                        continue
                candidates[sym] = bounds

            lagging_any = False

            def check_one(sym_and_bounds: tuple[str, tuple[float, float, int, int]]):
                sym, (lo_b, hi_b, r_ms, e_ms) = sym_and_bounds
                bar_arg = native_bar(tf)
                raw = self.client.get("/api/v5/market/candles", {"instId": sym, "bar": bar_arg, "limit": "16"})
                read_now = int(self.clock())
                step = step_ms(tf)
                closed_map = {
                    t: r for t, r in validate(raw, bar_arg, read_now).items()
                    if r[8] == "1" and t + step <= read_now
                }
                series = parse_candles(closed_map, tf)
                if not series or int(series[-1]["time"]) < target_open:
                    return ("lagging", sym, None)
                # Slice up to exact `target_open` in case a newer bar closed mid-scan
                exact_series = [b for b in series if int(b["time"]) <= target_open]
                if len(exact_series) < 10 or int(exact_series[-1]["time"]) != target_open:
                    return ("insufficient", sym, None)
                hit = evaluate_closed_bar_fanshen(
                    exact_series,
                    lower_bound=lo_b,
                    upper_bound=hi_b,
                    ready_ms=r_ms,
                    expires_ms=e_ms,
                )
                return ("ok", sym, hit)

            if candidates:
                with ThreadPoolExecutor(max_workers=4, thread_name_prefix="fanshen-check") as pool:
                    futures = [pool.submit(check_one, item) for item in candidates.items()]
                    for fut in as_completed(futures):
                        if self.stop.is_set():
                            break
                        try:
                            state, sym, hit = fut.result()
                        except Exception:
                            continue
                        if state == "lagging":
                            lagging_any = True
                            continue
                        if not hit:
                            continue
                        ev = self._admit_and_deliver(
                            symbol=sym,
                            timeframe=tf,
                            boundary=boundary,
                            bar_close_ms=target_close,
                            hit=hit,
                            tickers=tickers,
                            watchlist=watchlist,
                        )
                        if ev is not None:
                            fired_events.append(ev)

            # Only mark slot complete once exchange candles caught up to `target_open`
            if not lagging_any:
                self._scanned_slots.add((tf, target_open, sig))
                if len(self._scanned_slots) > 512:
                    # Trim oldest slots
                    self._scanned_slots = set(sorted(self._scanned_slots, key=lambda x: x[1])[-256:])

        return fired_events

    def _admit_and_deliver(
        self,
        *,
        symbol: str,
        timeframe: str,
        boundary: str,
        bar_close_ms: int,
        hit: Mapping[str, Any],
        tickers: Mapping[str, Mapping[str, float]],
        watchlist: set[str],
    ) -> Optional[dict[str, Any]]:
        side = str(hit["side"])
        tv_musd = tickers.get(symbol, {}).get("turnover_musd")

        # Re-verify exact rule & custom alert eligibility (including `activated_ms` cutover!)
        global_matched = False
        g_on, gp = is_rule_allowed(self.runtime, "fanshen_markers", event_ms=bar_close_ms, default_enabled=False)
        if g_on:
            if (
                timeframe in gp.get("timeframes", [])
                and gp.get("boundary") == boundary
                and gp.get("direction", "both") in ("both", side)
                and (gp.get("scope") != "watchlist" or symbol in watchlist)
                and (
                    float(gp.get("min_turnover_musd") or 0.0) <= 0
                    or tv_musd is None
                    or tv_musd >= float(gp.get("min_turnover_musd") or 0.0)
                )
            ):
                global_matched = True

        custom_hits: list[dict[str, Any]] = []
        for ci in read_enabled_custom_alerts(self.runtime, kind="fanshen"):
            if ci["activated_ms"] > 0 and bar_close_ms <= ci["activated_ms"]:
                continue
            if timeframe not in ci["timeframes"] or ci["boundary"] != boundary:
                continue
            if ci["direction"] not in ("both", side):
                continue
            c_scope = ci["target_scope"]
            if c_scope == "symbol" and ci["symbol"].upper() != symbol:
                continue
            if c_scope == "watchlist" and symbol not in watchlist:
                continue
            min_tv = float(ci.get("min_turnover_musd") or 0.0)
            if min_tv > 0 and tv_musd is not None and tv_musd < min_tv:
                continue
            custom_hits.append(ci)

        if not global_matched and not custom_hits:
            return None

        event_key = f"{symbol}:{timeframe}:{boundary}:{hit['bar_open_ms']}:{side}"
        now = int(self.clock())
        with self.lock, closing(self._connect()) as db, db:
            cur = db.execute(
                """INSERT OR IGNORE INTO events(
                       event_key, symbol, timeframe, boundary, side, glyph,
                       bar_open_ms, bar_close_ms, extreme_price, close_price,
                       bound_price, k, d, telegram, bark, created_ms
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'pending','pending',?)""",
                (
                    event_key,
                    symbol,
                    timeframe,
                    boundary,
                    side,
                    str(hit["glyph"]),
                    int(hit["bar_open_ms"]),
                    int(bar_close_ms),
                    float(hit["extreme_price"]),
                    float(hit["close_price"]),
                    float(hit["bound_price"]),
                    float(hit["k"]),
                    float(hit["d"]),
                    now,
                ),
            )
            if cur.rowcount == 0:
                return None
            row_id = cur.lastrowid

        event_dict = {
            "id": int(row_id),
            "event_key": event_key,
            "symbol": symbol,
            "timeframe": timeframe,
            "boundary": boundary,
            "side": side,
            "glyph": str(hit["glyph"]),
            "bar_open_ms": int(hit["bar_open_ms"]),
            "bar_close_ms": int(bar_close_ms),
            "extreme_price": float(hit["extreme_price"]),
            "close_price": float(hit["close_price"]),
            "bound_price": float(hit["bound_price"]),
            "k": float(hit["k"]),
            "d": float(hit["d"]),
        }

        title, body = format_fanshen_push(event_dict)
        notes = [c["note"] for c in custom_hits if c.get("note")]
        if notes:
            body = body + f"\n备注：{notes[0]}"

        tg = tg_credentials()
        bk = bark_credentials(self.runtime / "monday-fib") or bark_credentials(self.runtime)
        tg_status = "no_channel"
        bk_status = "no_channel"

        if tg:
            try:
                r = self.sender(
                    f"https://api.telegram.org/bot{tg[0]}/sendMessage",
                    json={"chat_id": tg[1], "text": f"{title}\n{body}", "disable_web_page_preview": True},
                    timeout=(6, 15),
                )
                ok = r.status_code == 200 and isinstance(r.json(), dict) and r.json().get("ok") is True
                tg_status = "sent" if ok else ("unknown" if r.status_code >= 500 else "failed")
            except Exception:
                tg_status = "unknown"

        if bk:
            try:
                r = self.sender(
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
                ok = r.status_code == 200 and isinstance(r.json(), dict) and r.json().get("code") == 200
                bk_status = "sent" if ok else ("unknown" if r.status_code >= 500 else "failed")
            except Exception:
                bk_status = "unknown"

        with self.lock, closing(self._connect()) as db, db:
            db.execute("UPDATE events SET telegram=?, bark=? WHERE id=?", (tg_status, bk_status, row_id))

        if custom_hits:
            record_custom_alert_hit(self.runtime, [c["id"] for c in custom_hits], bar_close_ms)

        b_label = BOUNDARY_LABELS.get(boundary, boundary)
        glyph_txt = "绿勾 ✓ (做多)" if side == "long" else "红叉 × (做空)"
        record_alert_trigger(
            self.runtime,
            dedup_key=f"fanshen:{event_key}",
            category="fanshen",
            rule_id="fanshen_markers",
            rule_title=f"勾叉信号 · {timeframe}",
            symbol=symbol,
            timeframe=timeframe,
            direction=side,
            summary=f"{glyph_txt} · {b_label} · 收盘 {float(hit['close_price']):.6g}",
            price=float(hit["close_price"]),
            level=float(hit["bound_price"]),
            event_ms=bar_close_ms,
        )
        event_dict["telegram"] = tg_status
        event_dict["bark"] = bk_status
        return event_dict

    def list_events(self, limit: int = 80, timeframe: Optional[str] = None) -> dict[str, Any]:
        with self.lock, closing(self._connect()) as db:
            if timeframe and timeframe in VALID_TIMEFRAMES:
                rows = db.execute(
                    "SELECT * FROM events WHERE timeframe=? ORDER BY bar_close_ms DESC, id DESC LIMIT ?",
                    (timeframe, max(1, min(200, int(limit)))),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM events ORDER BY bar_close_ms DESC, id DESC LIMIT ?",
                    (max(1, min(200, int(limit))),),
                ).fetchall()
        items = [
            {
                "id": int(r["id"]),
                "event_key": str(r["event_key"]),
                "symbol": str(r["symbol"]),
                "timeframe": str(r["timeframe"]),
                "boundary": str(r["boundary"]),
                "boundary_label": BOUNDARY_LABELS.get(str(r["boundary"]), str(r["boundary"])),
                "side": str(r["side"]),
                "glyph": str(r["glyph"]),
                "bar_open_ms": int(r["bar_open_ms"]),
                "bar_close_ms": int(r["bar_close_ms"]),
                "extreme_price": float(r["extreme_price"]),
                "close_price": float(r["close_price"]),
                "bound_price": float(r["bound_price"]),
                "k": float(r["k"]),
                "d": float(r["d"]),
                "telegram": str(r["telegram"]),
                "bark": str(r["bark"]),
                "created_ms": int(r["created_ms"]),
            }
            for r in rows
        ]
        return {"now_ms": int(self.clock()), "items": items}


def install(app: FastAPI, service: FanshenAlertService) -> None:
    app.state.fanshen_alerts = service

    @app.get("/api/fanshen-alerts")
    def get_fanshen_alerts(limit: int = Query(80, ge=1, le=200), timeframe: Optional[str] = Query(None, max_length=8)):
        return service.list_events(limit=limit, timeframe=timeframe)
