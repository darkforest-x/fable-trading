"""Forward paper accounts for V1.9 4H trendline L3 (long), S1 (short), and B3 (post-alarm resonance long).

Accounts (all paper-only, starting independently from 1,000 USDT on enablement):
  - live-tl4h-combo (track 9360): L3 1H-cloud long + S1 4H-reclaim 5R short, equal-risk 1.5%/trade,
    max 6 slots, max 0.75x equity notional per slot, 3x leverage.
  - live-tl4h-l3 (track 9460): L3 1H-cloud long only (control leg sharing exact L3 entries and sizing).
  - live-tl4h-b3 (track 9560): Three-step resonance B3 long (within 72h of a real spike-alerts lower-band
    crash alarm + BTC 4H green cloud + liquidity-ranked 1H breakout of 4H trendline, excluding stablecoins,
    1.2% equal-risk, max 2 entries per rolling 24h, max 6 slots, 1H cloud / 240h exit).

Live universe & data discipline:
  - Read-only reuse of TrendlineBreakFeed's live OKX USDT swap scan, SpikeAlert's SQLite ledger, and shared public OKX client.
  - Liquidity gate: 24h OKX SWAP turnover (volCcy24h * last) >= 5,000,000 USDT; BTC-USDT-SWAP excluded
    (BTC serves as the 4H cloud regime filter); live-tl4h-b3 additionally excludes stablecoin swaps.
  - Fees: OKX USDT swap Lv1 (maker 2bp on S1 5R limit TP; taker 5bp on market entries and stop/cloud/time exits).
  - Notifications: one Telegram/Bark message per signal event (combining combo/l3/b3 status) and per close;
    uncertain outcomes are marked unknown and never retried.
  - Paper only: no private API key or order endpoint is ever called.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import json
import logging
import math
from pathlib import Path
import sqlite3
import threading
from zoneinfo import ZoneInfo

from fastapi.responses import JSONResponse
import numpy as np
import pandas as pd
import requests

from . import trendline_break_rules as rules
from .trendline_break_feed import _unpack as unpack_bars

LOG = logging.getLogger("fable.monitor.trendline_l3s1_paper")

H1_MS = 3_600_000
H4_MS = 4 * H1_MS
DAY_MS = 86_400_000
SHANGHAI = ZoneInfo("Asia/Shanghai")

COMBO_TRACK = "live-tl4h-combo"
L3_TRACK = "live-tl4h-l3"
B3_TRACK = "live-tl4h-b3"
ALL_TRACKS = (COMBO_TRACK, L3_TRACK, B3_TRACK)
TRACK_IDS = {COMBO_TRACK: 9360, L3_TRACK: 9460, B3_TRACK: 9560}
ID_OFFSETS = {COMBO_TRACK: 9_360_000_000, L3_TRACK: 9_460_000_000, B3_TRACK: 9_560_000_000}

START_EQUITY = 1000.0
MAX_SLOTS = 6
RISK_PCT = 0.015
B3_RISK_PCT = 0.012
MAX_SLOT_NOTIONAL_X = 0.75
LEVERAGE = 3.0
MIN_STOP_FRAC = 0.004
MAX_STOP_FRAC = 0.065
B3_MIN_STOP_FRAC = 0.01
B3_MAX_STOP_FRAC = 0.25
B3_ALARM_WINDOW_MS = 72 * H1_MS
B3_BURST_CAP_24H = 2
L3_MAX_HOLD_MS = 240 * H1_MS
S1_MAX_HOLD_MS = 336 * H1_MS
S1_TP_R = 5.0
S1_WATCH_4H_BARS = 30
S1_MAX_RUNUP = 0.065
MIN_VOL24H_USDT = 5_000_000.0
MAKER_BP = 2.0
TAKER_BP = 5.0
SIGNAL_MAX_AGE_MS = 6 * H1_MS  # ignore stale historical events on cold start / restart
TICKER_TTL_MS = 60_000

# Stablecoin & fiat-pegged bases excluded from live-tl4h-b3 (owner 2026-11-30: exclude stablecoins only; keep equity/commodity swaps).
STABLECOIN_BASES = frozenset({
    "USDC", "FDUSD", "TUSD", "BUSD", "USDP", "DAI", "EUR", "AEUR",
    "USDE", "XUSD", "BFUSD", "USD1", "RLUSD", "USDT", "PYUSD",
})


def _bj(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000.0, SHANGHAI).strftime("%m-%d %H:%M")


def _base(symbol: str) -> str:
    return symbol.split("-")[0]


def is_stablecoin_swap(symbol: str) -> bool:
    return _base(str(symbol or "").strip().upper()) in STABLECOIN_BASES


def _ema_bull(closes: list[float]) -> bool | None:
    if len(closes) < 55:
        return None
    s = pd.Series(closes, dtype=float)
    e20 = float(s.ewm(span=20, adjust=False).mean().iloc[-1])
    e50 = float(s.ewm(span=50, adjust=False).mean().iloc[-1])
    if not (math.isfinite(e20) and math.isfinite(e50)):
        return None
    return e20 > e50


def _ema_series_bull(closes: list[float]) -> list[bool]:
    s = pd.Series(closes, dtype=float)
    e20 = s.ewm(span=20, adjust=False).mean().to_numpy(float)
    e50 = s.ewm(span=50, adjust=False).mean().to_numpy(float)
    return [bool(a > b) for a, b in zip(e20, e50)]


def _clamp_stop(entry: float, raw_stop: float, side: int) -> tuple[float, float]:
    min_d = MIN_STOP_FRAC * entry
    max_d = MAX_STOP_FRAC * entry
    if side == 1:
        dist = max(min_d, min(max_d, entry - raw_stop))
        stop = entry - dist
    else:
        dist = max(min_d, min(max_d, raw_stop - entry))
        stop = entry + dist
    return stop, abs(entry - stop)


def _rule_payload(track_key: str) -> dict:
    is_combo = track_key == COMBO_TRACK
    is_b3 = track_key == B3_TRACK
    if is_b3:
        return {
            "track": track_key,
            "paper_only": True,
            "start_equity": START_EQUITY,
            "slots": MAX_SLOTS,
            "risk_pct": B3_RISK_PCT * 100.0,
            "max_slot_notional_x": MAX_SLOT_NOTIONAL_X,
            "leverage": LEVERAGE,
            "min_vol24h_usdt": MIN_VOL24H_USDT,
            "maker_bp": MAKER_BP,
            "taker_bp": TAKER_BP,
            "l3_max_hold_h": 240,
            "alarm_window_h": 72,
            "burst_cap_24h": B3_BURST_CAP_24H,
            "min_stop_pct": B3_MIN_STOP_FRAC * 100.0,
            "max_stop_pct": B3_MAX_STOP_FRAC * 100.0,
            "exclude_stablecoins": True,
            "s1_enabled": False,
            "s1_tp_r": None,
            "s1_max_hold_h": None,
            "universe": "OKX USDT 永续合约（24h 成交额 ≥ 500 万 U，排除稳定币与 BTC）",
            "source": "exp-breadth-alarm-then-1h-break-long-20261126-v1",
        }
    return {
        "track": track_key,
        "paper_only": True,
        "start_equity": START_EQUITY,
        "slots": MAX_SLOTS,
        "risk_pct": RISK_PCT * 100.0,
        "max_slot_notional_x": MAX_SLOT_NOTIONAL_X,
        "leverage": LEVERAGE,
        "min_vol24h_usdt": MIN_VOL24H_USDT,
        "maker_bp": MAKER_BP,
        "taker_bp": TAKER_BP,
        "l3_max_hold_h": 240,
        "s1_enabled": is_combo,
        "s1_tp_r": S1_TP_R if is_combo else None,
        "s1_max_hold_h": 336 if is_combo else None,
        "universe": "OKX USDT 永续合约（24h 成交额 ≥ 500 万 U，排除 BTC）",
        "source": "exp-trendline4h-reclaim-matrix-20261123-v1; exp-trendline4h-opt-ablation-20261123-v1",
    }


class TrendlineL3S1AccountView:
    """Thin per-account adapter matching ReclaimPaper.extra_accounts interface."""

    def __init__(self, engine: "TrendlineL3S1Paper", track_key: str):
        self.engine = engine
        self.track_key = track_key

    def paper_track(self, quotes=None, detail=True, today=False, day_start_ms=None):
        return self.engine.paper_track(self.track_key, quotes=quotes, detail=detail, today=today, day_start_ms=day_start_ms)

    def paper_analytics(self, quotes, now, days, connected):
        return self.engine.paper_analytics(self.track_key, quotes, now, days, connected)

    def paper_history(self, tab, scope, q, offset, limit, sort, day_start_ms):
        return self.engine.paper_history(self.track_key, tab, scope, q, offset, limit, sort, day_start_ms)

    def saved_position(self, position_id):
        return self.engine.saved_position(self.track_key, position_id)


class TrendlineL3S1Paper:
    def __init__(
        self,
        runtime,
        client,
        trendline_feed=None,
        *,
        clock=None,
        telegram_creds=None,
        bark_key=None,
        sender=None,
        quotes=None,
    ):
        from yoyo.monitor import bark, telegram

        self.runtime = Path(runtime)
        self.path = self.runtime / "trendline-l3s1-paper.sqlite3"
        self.trendline_db = self.runtime / "trendline-break-feed.sqlite3"
        self.spike_alert_db = self.runtime / "spike-alerts.sqlite3"
        self.client = client
        self.trendline_feed = trendline_feed
        self.clock = clock or client.clock
        self.telegram_creds = telegram_creds if telegram_creds is not None else telegram.credentials()
        self.bark_key = bark_key if bark_key is not None else bark.credentials(self.runtime)
        self.sender = sender or requests.post
        self.quotes = quotes or (lambda: {})

        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.error: str | None = None
        self.write_lock = threading.Lock()

        self._tickers_ms = 0
        self._vol24h_usdt: dict[str, float] = {}
        self._last_prices: dict[str, float] = {}
        self._last_s1_h4_boundary = 0
        self._btc_bull_cache: tuple[int, bool | None] = (0, None)
        self._last_step_ms = 0

        self.runtime.mkdir(parents=True, exist_ok=True)
        now = int(self.clock())
        with self.db() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS accounts (
                    track TEXT PRIMARY KEY,
                    equity REAL NOT NULL,
                    started_ms INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY,
                    signal_key TEXT NOT NULL UNIQUE,
                    tag TEXT NOT NULL,
                    side INTEGER NOT NULL,
                    symbol TEXT NOT NULL,
                    confirmed_ms INTEGER NOT NULL,
                    candle_ms INTEGER NOT NULL,
                    entry REAL NOT NULL,
                    stop REAL NOT NULL,
                    target REAL,
                    risk REAL NOT NULL,
                    stop_pct REAL NOT NULL,
                    vol24h_usdt REAL,
                    btc_bull INTEGER,
                    own_bull INTEGER,
                    a_ms INTEGER,
                    a_price REAL,
                    b_ms INTEGER,
                    b_price REAL,
                    status TEXT NOT NULL,
                    reason TEXT,
                    created_ms INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS positions (
                    id INTEGER PRIMARY KEY,
                    track TEXT NOT NULL,
                    signal_id INTEGER NOT NULL,
                    tag TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side INTEGER NOT NULL,
                    taken INTEGER NOT NULL,
                    skip_reason TEXT,
                    margin REAL NOT NULL,
                    notional REAL NOT NULL,
                    entry_ms INTEGER NOT NULL,
                    entry REAL NOT NULL,
                    stop REAL NOT NULL,
                    target REAL,
                    risk REAL NOT NULL,
                    exit_due_ms INTEGER NOT NULL,
                    exit_ms INTEGER,
                    exit_price REAL,
                    gross_bp REAL,
                    fee_bp REAL,
                    net_bp REAL,
                    pnl REAL,
                    stage TEXT NOT NULL,
                    reason TEXT,
                    last_bar_ms INTEGER NOT NULL,
                    a_ms INTEGER,
                    a_price REAL,
                    b_ms INTEGER,
                    b_price REAL,
                    UNIQUE(track, signal_id)
                );
                CREATE TABLE IF NOT EXISTS notices (
                    id INTEGER PRIMARY KEY,
                    signal_key TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL,
                    telegram TEXT,
                    bark TEXT,
                    error TEXT,
                    created_ms INTEGER NOT NULL,
                    UNIQUE(signal_key, kind)
                );
                CREATE INDEX IF NOT EXISTS idx_tl4h_pos_track ON positions(track, stage, entry_ms DESC);
                CREATE INDEX IF NOT EXISTS idx_tl4h_sig_time ON signals(confirmed_ms DESC);
            """)
            for tk in ALL_TRACKS:
                db.execute(
                    "INSERT OR IGNORE INTO accounts (track, equity, started_ms) VALUES (?, ?, ?)",
                    (tk, START_EQUITY, now),
                )
            for ch in ("telegram", "bark"):
                db.execute(f"UPDATE notices SET {ch}='unknown' WHERE {ch}='attempting'")

    def view(self, track_key: str) -> TrendlineL3S1AccountView:
        if track_key not in TRACK_IDS:
            raise ValueError(f"unknown_tl4h_track:{track_key}")
        return TrendlineL3S1AccountView(self, track_key)

    @contextmanager
    def db(self):
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # ---- public market data helpers -------------------------------------------------------------------------
    def refresh_tickers(self, now: int) -> None:
        if now - self._tickers_ms < TICKER_TTL_MS and self._vol24h_usdt:
            return
        try:
            rows = self.client.get("/api/v5/market/tickers", {"instType": "SWAP"})
        except Exception as exc:
            LOG.warning("Failed to refresh OKX SWAP tickers: %s", exc)
            return
        vol_map: dict[str, float] = {}
        px_map: dict[str, float] = {}
        for r in rows or []:
            inst = str(r.get("instId") or "")
            if not inst.endswith("-USDT-SWAP"):
                continue
            try:
                last = float(r.get("last") or 0)
                vol_ccy = float(r.get("volCcy24h") or 0)
            except (TypeError, ValueError):
                continue
            if math.isfinite(last) and last > 0:
                px_map[inst] = last
                if math.isfinite(vol_ccy) and vol_ccy >= 0:
                    vol_map[inst] = vol_ccy * last
        if vol_map:
            self._vol24h_usdt = vol_map
            self._last_prices = px_map
            self._tickers_ms = now

    def _get_bars(self, symbol: str, timeframe: str, limit: int = 180) -> list[dict]:
        """Read-only lookup from TrendlineBreakFeed in-memory cache first, fallback to public OKX client."""
        now = int(self.clock())
        step = H4_MS if timeframe == "4H" else H1_MS
        expected = (now // step) * step - step
        if self.trendline_feed is not None:
            try:
                with self.trendline_feed.lock:
                    packed = (self.trendline_feed._bars.get(symbol) or {}).get(timeframe)
                bars = unpack_bars(packed)
                if bars and bars[-1]["t"] >= expected - step and len(bars) >= min(limit, 80):
                    return [b for b in bars if b["t"] + step <= now]
            except Exception:
                pass
        try:
            bars, _ = self.client.candles(symbol, timeframe, limit=limit)
            return [b for b in bars if b["t"] + step <= now]
        except Exception:
            return []

    def _btc_4h_bull(self, now: int) -> bool | None:
        boundary = (now // H4_MS) * H4_MS
        if self._btc_bull_cache[0] == boundary and self._btc_bull_cache[1] is not None:
            return self._btc_bull_cache[1]
        bars = self._get_bars("BTC-USDT-SWAP", "4H", limit=180)
        bars = [b for b in bars if b["t"] + H4_MS <= boundary]
        bull = _ema_bull([float(b["c"]) for b in bars])
        if bull is not None:
            self._btc_bull_cache = (boundary, bull)
        return bull

    def _read_recent_1h_breaks(self, since_ms: int) -> list[dict]:
        if not self.trendline_db.is_file():
            return []
        try:
            conn = sqlite3.connect(f"file:{self.trendline_db}?mode=ro", uri=True, timeout=5)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    "SELECT symbol, confirmed_ms, payload FROM events WHERE confirmed_ms >= ? ORDER BY confirmed_ms ASC, symbol ASC",
                    (since_ms,),
                ).fetchall()
            finally:
                conn.close()
        except Exception as exc:
            LOG.warning("Read trendline-break-feed sqlite failed: %s", exc)
            return []
        out = []
        for r in rows:
            try:
                p = json.loads(r["payload"])
            except Exception:
                continue
            if p.get("kind") == "break" and p.get("timeframe", "1H") == "1H" and p.get("prebreak_low") is not None:
                out.append(p)
        return out

    def _scan_s1_reclaims(self, now: int, min_confirmed_ms: int) -> list[dict]:
        """Evaluate S1 (4H break -> reclaim below line within 30 4H bars, peak_hi <= +6.5%) once per closed 4H bar."""
        boundary = (now // H4_MS) * H4_MS
        if boundary <= self._last_s1_h4_boundary or self.trendline_feed is None:
            return []
        # Wait 45s after 4H boundary so TrendlineBreakFeed finishes updating closed 4H bars
        if now - boundary < 45_000:
            return []

        with self.trendline_feed.lock:
            symbols = [
                sym for sym, item in self.trendline_feed._bars.items()
                if item.get("4H") is not None and sym != "BTC-USDT-SWAP"
            ]
        found: list[dict] = []
        for sym in symbols:
            vol = self._vol24h_usdt.get(sym)
            if vol is not None and vol < MIN_VOL24H_USDT:
                continue
            with self.trendline_feed.lock:
                packed4 = (self.trendline_feed._bars.get(sym) or {}).get("4H")
            raw4 = unpack_bars(packed4)
            if len(raw4) < 80 or raw4[-1]["t"] + H4_MS < boundary:
                continue
            bars4 = [
                {"time": int(b["t"]), "open": float(b["o"]), "high": float(b["h"]), "low": float(b["l"]), "close": float(b["c"])}
                for b in raw4 if b["t"] + H4_MS <= boundary
            ]
            closed4 = rules._closed_bars(bars4, H4_MS, boundary)
            if len(closed4) < 80:
                continue
            atr4 = rules._pine_atr(closed4)
            lines = rules._lines_by_contiguous_4h_segment(closed4, boundary)
            ts4 = [b.time for b in closed4]
            idx4 = {t: i for i, t in enumerate(ts4)}

            for ln in lines:
                i_known = idx4.get(ln.known_ms)
                if i_known is None or ln.retired_ms is None:
                    continue
                i_ret = idx4.get(ln.retired_ms)
                if i_ret is None or i_ret <= 0:
                    continue
                ret_bar = i_ret - 1
                lv_ret = ln.level_at_time(ts4[ret_bar])
                is_4h_break = (
                    ln.touch_until_ms is None
                    and math.isfinite(float(atr4[ret_bar]))
                    and closed4[ret_bar].close > lv_ret + 0.15 * float(atr4[ret_bar])
                )
                if not is_4h_break:
                    continue
                peak_hi = max(closed4[k].high for k in range(max(i_known, ret_bar - 1), ret_bar + 1))
                for j in range(i_ret, min(len(closed4), i_ret + S1_WATCH_4H_BARS)):
                    peak_hi = max(peak_hi, closed4[j].high)
                    lv_j = ln.level_at_time(ts4[j])
                    if lv_j <= 0 or (peak_hi / lv_j - 1.0) > S1_MAX_RUNUP:
                        break
                    if closed4[j].close < lv_j:
                        rec_close_ms = ts4[j] + H4_MS
                        if rec_close_ms >= min_confirmed_ms and boundary - SIGNAL_MAX_AGE_MS <= rec_close_ms <= boundary:
                            entry = float(closed4[j].close)
                            raw_stop = max(peak_hi, entry + 0.5 * float(atr4[j]))
                            stop, risk = _clamp_stop(entry, raw_stop, -1)
                            target = entry - S1_TP_R * risk
                            if risk > 0 and target > 0:
                                found.append({
                                    "signal_key": f"S1|{sym}|{ln.a.time}|{ln.b.time}|{rec_close_ms}",
                                    "tag": "S1",
                                    "side": -1,
                                    "symbol": sym,
                                    "confirmed_ms": rec_close_ms,
                                    "candle_ms": ts4[j],
                                    "entry": entry,
                                    "stop": stop,
                                    "target": target,
                                    "risk": risk,
                                    "a_ms": ln.a.time,
                                    "a_price": ln.a.price,
                                    "b_ms": ln.b.time,
                                    "b_price": ln.b.price,
                                })
                        break

        self._last_s1_h4_boundary = boundary
        return found

    # ---- core step ------------------------------------------------------------------------------------------
    def _ingest_l3_signals(self, now: int, started_ms: int) -> list[dict]:
        since = max(started_ms, now - SIGNAL_MAX_AGE_MS)
        breaks = self._read_recent_1h_breaks(since)
        if not breaks:
            return []
        btc_bull = self._btc_4h_bull(now)
        candidates: list[dict] = []
        for ev in breaks:
            sym = str(ev.get("symbol") or "")
            if not sym.endswith("-USDT-SWAP") or sym == "BTC-USDT-SWAP":
                continue
            confirmed_ms = int(ev["confirmed_ms"])
            if confirmed_ms < started_ms or now - confirmed_ms > SIGNAL_MAX_AGE_MS:
                continue
            signal_key = f"L3|{sym}|{int(ev['a_ms'])}|{int(ev['b_ms'])}|{confirmed_ms}"
            with self.db() as db:
                if db.execute("SELECT 1 FROM signals WHERE signal_key=?", (signal_key,)).fetchone():
                    continue
            vol = self._vol24h_usdt.get(sym)
            if vol is not None and vol < MIN_VOL24H_USDT:
                self._record_filtered_signal(signal_key, "L3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                                             float(ev["close"]), float(ev["prebreak_low"]), None, vol, btc_bull, None,
                                             ev, "low_liquidity", f"24h成交额 {vol/1e6:.1f}M < 5M")
                continue
            bars1 = self._get_bars(sym, "1H", limit=150)
            bars1_upto = [b for b in bars1 if b["t"] + H1_MS <= confirmed_ms]
            own_bull = _ema_bull([float(b["c"]) for b in bars1_upto])
            if own_bull is None or btc_bull is None:
                continue
            if not (own_bull and btc_bull):
                reason = "btc_4h_bear" if not btc_bull else "own_1h_bear"
                self._record_filtered_signal(signal_key, "L3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                                             float(ev["close"]), float(ev["prebreak_low"]), None, vol, btc_bull, own_bull,
                                             ev, "filtered", reason)
                continue
            entry = float(ev["close"])
            stop, risk = _clamp_stop(entry, float(ev["prebreak_low"]), 1)
            candidates.append({
                "signal_key": signal_key,
                "tag": "L3",
                "side": 1,
                "symbol": sym,
                "confirmed_ms": confirmed_ms,
                "candle_ms": int(ev["candle_ms"]),
                "entry": entry,
                "stop": stop,
                "target": None,
                "risk": risk,
                "vol24h_usdt": vol,
                "btc_bull": btc_bull,
                "own_bull": own_bull,
                "a_ms": int(ev["a_ms"]),
                "a_price": float(ev["a_price"]),
                "b_ms": int(ev["b_ms"]),
                "b_price": float(ev["b_price"]),
            })
        return candidates

    def _latest_lower_alarm_ms(self, at_ms: int) -> int | None:
        """Read-only lookup of the most recent real lower-band crash alarm <= at_ms from spike-alerts.sqlite3."""
        if not self.spike_alert_db.is_file():
            return None
        try:
            conn = sqlite3.connect(f"file:{self.spike_alert_db}?mode=ro", uri=True, timeout=5)
            conn.row_factory = sqlite3.Row
            try:
                row = conn.execute(
                    "SELECT MAX(last_ms) AS m FROM alerts WHERE side='lower' AND test=0 AND last_ms <= ?",
                    (int(at_ms),),
                ).fetchone()
                return int(row["m"]) if row and row["m"] is not None else None
            finally:
                conn.close()
        except Exception as exc:
            LOG.warning("Read spike-alerts sqlite failed: %s", exc)
            return None

    def _ingest_b3_signals(self, now: int, started_ms: int) -> list[dict]:
        """Evaluate B3 three-step resonance (<=72h post-alarm + BTC 4H bull + 1H break, ex-stablecoin, liquidity-ranked)."""
        since = max(started_ms, now - SIGNAL_MAX_AGE_MS)
        breaks = self._read_recent_1h_breaks(since)
        if not breaks:
            return []
        btc_bull = self._btc_4h_bull(now)
        candidates: list[dict] = []
        for ev in breaks:
            sym = str(ev.get("symbol") or "")
            if not sym.endswith("-USDT-SWAP") or sym == "BTC-USDT-SWAP":
                continue
            confirmed_ms = int(ev["confirmed_ms"])
            if confirmed_ms < started_ms or now - confirmed_ms > SIGNAL_MAX_AGE_MS:
                continue
            signal_key = f"B3|{sym}|{int(ev['a_ms'])}|{int(ev['b_ms'])}|{confirmed_ms}"
            with self.db() as db:
                if db.execute("SELECT 1 FROM signals WHERE signal_key=?", (signal_key,)).fetchone():
                    continue
                # Deduplicate same symbol within 24h (matching step1_align_alarms_and_breaks.py)
                dup24 = db.execute(
                    "SELECT 1 FROM signals WHERE tag='B3' AND symbol=? AND confirmed_ms > ? AND confirmed_ms < ? LIMIT 1",
                    (sym, confirmed_ms - DAY_MS, confirmed_ms),
                ).fetchone()
                if dup24:
                    continue

            entry = float(ev["close"])
            raw_stop = float(ev["prebreak_low"])
            vol = self._vol24h_usdt.get(sym)

            if is_stablecoin_swap(sym):
                self._record_filtered_signal(
                    signal_key, "B3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                    entry, raw_stop, None, vol, btc_bull, None, ev, "stablecoin", "稳定币排除", clamp=False,
                )
                continue
            if vol is not None and vol < MIN_VOL24H_USDT:
                self._record_filtered_signal(
                    signal_key, "B3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                    entry, raw_stop, None, vol, btc_bull, None, ev, "low_liquidity", f"24h成交额 {vol/1e6:.1f}M < 5M", clamp=False,
                )
                continue
            risk = entry - raw_stop
            risk_frac = (risk / entry) if entry > 0 else 0.0
            if entry <= 0 or risk <= 0 or not (B3_MIN_STOP_FRAC <= risk_frac <= B3_MAX_STOP_FRAC):
                self._record_filtered_signal(
                    signal_key, "B3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                    entry, raw_stop, None, vol, btc_bull, None, ev, "filtered", "risk_out_of_bounds", clamp=False,
                )
                continue
            alarm_ms = self._latest_lower_alarm_ms(confirmed_ms)
            if alarm_ms is None or confirmed_ms - alarm_ms > B3_ALARM_WINDOW_MS:
                self._record_filtered_signal(
                    signal_key, "B3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                    entry, raw_stop, None, vol, btc_bull, None, ev, "no_recent_alarm", "no_recent_alarm", clamp=False,
                )
                continue
            if btc_bull is None:
                continue
            if not btc_bull:
                self._record_filtered_signal(
                    signal_key, "B3", 1, sym, confirmed_ms, int(ev["candle_ms"]),
                    entry, raw_stop, None, vol, btc_bull, None, ev, "filtered", "btc_4h_bear", clamp=False,
                )
                continue

            bars1 = self._get_bars(sym, "1H", limit=150)
            bars1_upto = [b for b in bars1 if b["t"] + H1_MS <= confirmed_ms]
            own_bull = _ema_bull([float(b["c"]) for b in bars1_upto]) if bars1_upto else None
            candidates.append({
                "signal_key": signal_key,
                "tag": "B3",
                "side": 1,
                "symbol": sym,
                "confirmed_ms": confirmed_ms,
                "candle_ms": int(ev["candle_ms"]),
                "entry": entry,
                "stop": raw_stop,
                "target": None,
                "risk": risk,
                "vol24h_usdt": vol,
                "btc_bull": btc_bull,
                "own_bull": own_bull,
                "a_ms": int(ev["a_ms"]),
                "a_price": float(ev["a_price"]),
                "b_ms": int(ev["b_ms"]),
                "b_price": float(ev["b_price"]),
            })
        # Liquidity priority within the same confirmation bar (highest 24h USDT volume first)
        candidates.sort(key=lambda c: (int(c["confirmed_ms"]), -(float(c["vol24h_usdt"] or 0.0)), str(c["symbol"])))
        return candidates

    def _record_filtered_signal(self, signal_key, tag, side, sym, confirmed_ms, candle_ms,
                                entry, raw_stop, target, vol, btc_bull, own_bull, ev, status, reason, *, clamp: bool = True):
        if clamp:
            stop, risk = _clamp_stop(entry, raw_stop, side)
        else:
            stop = float(raw_stop)
            risk = max(0.0, side * (entry - stop))
        stop_pct = round(risk / entry * 100.0, 2) if entry > 0 else 0.0
        now = int(self.clock())
        with self.db() as db:
            db.execute("""
                INSERT OR IGNORE INTO signals
                (signal_key, tag, side, symbol, confirmed_ms, candle_ms, entry, stop, target, risk, stop_pct,
                 vol24h_usdt, btc_bull, own_bull, a_ms, a_price, b_ms, b_price, status, reason, created_ms)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                signal_key, tag, side, sym, confirmed_ms, candle_ms, entry, stop, target, risk, stop_pct,
                vol, None if btc_bull is None else int(btc_bull), None if own_bull is None else int(own_bull),
                int(ev["a_ms"]), float(ev["a_price"]), int(ev["b_ms"]), float(ev["b_price"]),
                status, reason, now,
            ))

    def _admit_candidate(self, cand: dict, *, grouped_notices: dict | None = None) -> None:
        now = int(self.clock())
        stop_pct = round(cand["risk"] / cand["entry"] * 100.0, 2)
        vol = cand.get("vol24h_usdt", self._vol24h_usdt.get(cand["symbol"]))
        with self.db() as db:
            cur = db.execute("""
                INSERT OR IGNORE INTO signals
                (signal_key, tag, side, symbol, confirmed_ms, candle_ms, entry, stop, target, risk, stop_pct,
                 vol24h_usdt, btc_bull, own_bull, a_ms, a_price, b_ms, b_price, status, reason, created_ms)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                cand["signal_key"], cand["tag"], cand["side"], cand["symbol"], cand["confirmed_ms"], cand["candle_ms"],
                cand["entry"], cand["stop"], cand["target"], cand["risk"], stop_pct,
                vol, None if cand.get("btc_bull") is None else int(cand["btc_bull"]),
                None if cand.get("own_bull") is None else int(cand["own_bull"]),
                cand["a_ms"], cand["a_price"], cand["b_ms"], cand["b_price"], "qualified", None, now,
            ))
            if cur.rowcount == 0:
                return
            sig_id = int(cur.lastrowid)

            if cand["tag"] == "B3":
                target_tracks = (B3_TRACK,)
            elif cand["tag"] == "L3":
                target_tracks = (COMBO_TRACK, L3_TRACK)
            else:
                target_tracks = (COMBO_TRACK,)

            decisions: list[str] = []
            any_notify = False
            for tk in target_tracks:
                acct = db.execute("SELECT equity, started_ms FROM accounts WHERE track=?", (tk,)).fetchone()
                if not acct or cand["confirmed_ms"] < int(acct["started_ms"]):
                    continue
                eq = float(acct["equity"])
                open_rows = db.execute("SELECT symbol FROM positions WHERE track=? AND stage='holding' AND taken=1", (tk,)).fetchall()
                open_syms = {r["symbol"] for r in open_rows}
                skip_reason = None
                if eq <= 1.0:
                    skip_reason = "depleted"
                elif cand["symbol"] in open_syms:
                    skip_reason = "duplicate_symbol"
                elif len(open_rows) >= MAX_SLOTS:
                    skip_reason = "slots_full"
                elif tk == B3_TRACK:
                    taken_24h = db.execute(
                        "SELECT COUNT(*) c FROM positions WHERE track=? AND taken=1 AND entry_ms > ? AND entry_ms <= ?",
                        (tk, cand["confirmed_ms"] - DAY_MS, cand["confirmed_ms"]),
                    ).fetchone()["c"]
                    if int(taken_24h) >= B3_BURST_CAP_24H:
                        skip_reason = "burst_cap_24h"

                exit_due = cand["confirmed_ms"] + (L3_MAX_HOLD_MS if cand["tag"] in ("L3", "B3") else S1_MAX_HOLD_MS)
                if skip_reason is not None:
                    db.execute("""
                        INSERT OR IGNORE INTO positions
                        (track, signal_id, tag, symbol, side, taken, skip_reason, margin, notional,
                         entry_ms, entry, stop, target, risk, exit_due_ms, stage, last_bar_ms, a_ms, a_price, b_ms, b_price)
                        VALUES (?,?,?,?,?,0,?,0,0,?,?,?,?,?,?,'skipped',?,?,?,?,?)
                    """, (
                        tk, sig_id, cand["tag"], cand["symbol"], cand["side"], skip_reason,
                        cand["confirmed_ms"], cand["entry"], cand["stop"], cand["target"], cand["risk"], exit_due,
                        cand["confirmed_ms"], cand["a_ms"], cand["a_price"], cand["b_ms"], cand["b_price"],
                    ))
                    reason_cn = {
                        "slots_full": "满仓6槽",
                        "duplicate_symbol": "同币持仓中",
                        "depleted": "净值不足",
                        "burst_cap_24h": "24h限开2笔已满",
                    }.get(skip_reason, skip_reason)
                    decisions.append(f"{tk}: 未开({reason_cn})")
                    any_notify = True
                    continue

                tk_risk_pct = B3_RISK_PCT if tk == B3_TRACK else RISK_PCT
                risk_frac = max(cand["risk"] / cand["entry"], 1e-4)
                notional = min((eq * tk_risk_pct) / risk_frac, eq * MAX_SLOT_NOTIONAL_X)
                margin = notional / LEVERAGE
                db.execute("""
                    INSERT OR IGNORE INTO positions
                    (track, signal_id, tag, symbol, side, taken, skip_reason, margin, notional,
                     entry_ms, entry, stop, target, risk, exit_due_ms, stage, last_bar_ms, a_ms, a_price, b_ms, b_price)
                    VALUES (?,?,?,?,?,1,NULL,?,?,?,?,?,?,?,?, 'holding', ?,?,?,?,?)
                """, (
                    tk, sig_id, cand["tag"], cand["symbol"], cand["side"], margin, notional,
                    cand["confirmed_ms"], cand["entry"], cand["stop"], cand["target"], cand["risk"], exit_due,
                    cand["confirmed_ms"], cand["a_ms"], cand["a_price"], cand["b_ms"], cand["b_price"],
                ))
                decisions.append(f"{tk}: 开仓 名义 {notional:.1f}U (保证金 {margin:.1f}U)")
                any_notify = True

            if any_notify:
                if grouped_notices is not None and cand["side"] == 1:
                    ev_key = f"BRK|{cand['symbol']}|{cand['a_ms']}|{cand['b_ms']}|{cand['confirmed_ms']}"
                    grp = grouped_notices.setdefault(ev_key, {
                        "cand": cand,
                        "vol": vol,
                        "tags": [],
                        "decisions": [],
                    })
                    if cand["tag"] not in grp["tags"]:
                        grp["tags"].append(cand["tag"])
                    grp["decisions"].extend(decisions)
                else:
                    dir_txt = f"做多({cand['tag']})" if cand["side"] == 1 else "做空(S1)"
                    tp_txt = f" | 5R止盈 {cand['target']:.6g}" if cand["target"] else " | 1H云带/240h退出"
                    vol_txt = f" | 24h量 {vol/1e6:.1f}M" if vol else ""
                    msg = (
                        f"[模拟 · 4H趋势线] {_base(cand['symbol'])} {dir_txt} ({_bj(cand['confirmed_ms'])})\n"
                        f"开仓 {cand['entry']:.6g} | 止损 {cand['stop']:.6g} (-{stop_pct:.2f}%){tp_txt}{vol_txt}\n"
                        + " · ".join(decisions)
                    )
                    self._queue_notice(db, cand["signal_key"], "open", msg, now)

    def _advance_open_positions(self, now: int) -> None:
        with self.db() as db:
            open_rows = [dict(r) for r in db.execute("SELECT * FROM positions WHERE stage='holding' AND taken=1 ORDER BY entry_ms ASC, id ASC")]
        if not open_rows:
            return
        by_sym: dict[str, list[dict]] = {}
        for row in open_rows:
            by_sym.setdefault(row["symbol"], []).append(row)

        for sym, pos_list in by_sym.items():
            bars1 = self._get_bars(sym, "1H", limit=360)
            if not bars1:
                continue
            ema_bulls = _ema_series_bull([float(b["c"]) for b in bars1])
            for pos in pos_list:
                self._advance_one(pos, bars1, ema_bulls, now)

    def _advance_one(self, pos: dict, bars1: list[dict], ema_bulls: list[bool], now: int) -> None:
        entry_ms = int(pos["entry_ms"])
        last_bar_ms = int(pos["last_bar_ms"])
        side = int(pos["side"])
        entry = float(pos["entry"])
        stop = float(pos["stop"])
        target = float(pos["target"]) if pos["target"] is not None else None
        due_ms = int(pos["exit_due_ms"])

        exit_reason = None
        exit_price = None
        exit_ms = None
        newest_processed = last_bar_ms

        for idx, b in enumerate(bars1):
            t_open = int(b["t"])
            t_close = t_open + H1_MS
            if t_open < entry_ms or t_close <= last_bar_ms:
                continue
            newest_processed = t_close
            if pos["tag"] in ("L3", "B3"):
                if float(b["l"]) <= stop:
                    exit_reason, exit_price, exit_ms = "sl", stop, t_close
                    break
                if idx >= 50 and not ema_bulls[idx]:
                    exit_reason, exit_price, exit_ms = "h1_cloud", float(b["c"]), t_close
                    break
                if t_close >= due_ms:
                    exit_reason, exit_price, exit_ms = "time_240h", float(b["c"]), t_close
                    break
            else:
                # S1 conservative order: stop before TP on same-bar ambiguity
                if float(b["h"]) >= stop:
                    exit_reason, exit_price, exit_ms = "sl", stop, t_close
                    break
                if target is not None and float(b["l"]) <= target:
                    exit_reason, exit_price, exit_ms = "tp_5r", target, t_close
                    break
                if t_close >= due_ms:
                    exit_reason, exit_price, exit_ms = "time_336h", float(b["c"]), t_close
                    break

        if exit_reason is None:
            if newest_processed > last_bar_ms:
                with self.db() as db:
                    db.execute("UPDATE positions SET last_bar_ms=? WHERE id=? AND stage='holding'", (newest_processed, pos["id"]))
            return

        gross_bp = side * (exit_price - entry) / entry * 10_000.0
        exit_fee_bp = MAKER_BP if exit_reason == "tp_5r" else TAKER_BP
        fee_bp = TAKER_BP + exit_fee_bp
        net_bp = gross_bp - fee_bp
        pnl = float(pos["notional"]) * (net_bp / 10_000.0)
        if pnl < -float(pos["margin"]):
            pnl = -float(pos["margin"])

        with self.db() as db:
            cur = db.execute("""
                UPDATE positions
                   SET stage='closed', exit_ms=?, exit_price=?, gross_bp=?, fee_bp=?, net_bp=?, pnl=?, reason=?, last_bar_ms=?
                 WHERE id=? AND stage='holding'
            """, (exit_ms, exit_price, gross_bp, fee_bp, net_bp, pnl, exit_reason, exit_ms, pos["id"]))
            if cur.rowcount == 0:
                return
            acct = db.execute("SELECT equity FROM accounts WHERE track=?", (pos["track"],)).fetchone()
            new_eq = max(0.0, float(acct["equity"]) + pnl)
            db.execute("UPDATE accounts SET equity=? WHERE track=?", (new_eq, pos["track"]))

            reason_cn = {"sl": "止损", "h1_cloud": "1H云带翻红", "tp_5r": "5R止盈", "time_240h": "240h到期", "time_336h": "336h到期"}.get(exit_reason, exit_reason)
            msg = (
                f"[模拟平仓 · {pos['track']}] {_base(pos['symbol'])} {'多' if side == 1 else '空'} · {reason_cn} ({_bj(exit_ms)})\n"
                f"开 {entry:.6g} → 平 {exit_price:.6g} | 净 {net_bp/100:+.2f}% ({pnl:+.2f}U) | 净值 {new_eq:.2f}U"
            )
            self._queue_notice(db, f"pos-{pos['id']}", "close", msg, now)

    # ---- single-attempt notifications -----------------------------------------------------------------------
    def _queue_notice(self, db, signal_key: str, kind: str, text: str, now: int) -> None:
        db.execute(
            "INSERT OR IGNORE INTO notices (signal_key, kind, text, telegram, bark, created_ms) VALUES (?,?,?,?,?,?)",
            (
                signal_key, kind, text,
                "pending" if self.telegram_creds else "no_channel",
                "pending" if self.bark_key else "no_channel",
                now,
            ),
        )

    def _mark_notice(self, notice_id: int, channel: str, state: str, error: str | None = None) -> None:
        with self.db() as db:
            db.execute(f"UPDATE notices SET {channel}=?, error=COALESCE(?, error) WHERE id=?", (state, error, notice_id))

    def flush_notices(self) -> None:
        from .alert_rules import is_rule_allowed, record_alert_trigger
        with self.db() as db:
            pending = [dict(r) for r in db.execute("SELECT * FROM notices WHERE telegram='pending' OR bark='pending' ORDER BY id")]
        for n in pending:
            allowed, _ = is_rule_allowed(self.runtime, "paper_live_tl4h", event_ms=n.get("created_ms"))
            if not allowed:
                if n["telegram"] == "pending":
                    self._mark_notice(n["id"], "telegram", "skipped")
                if n["bark"] == "pending":
                    self._mark_notice(n["id"], "bark", "skipped")
                continue
            delivered = False
            if n["telegram"] == "pending" and self.telegram_creds:
                self._mark_notice(n["id"], "telegram", "attempting")
                try:
                    r = self.sender(
                        "https://api.telegram.org/bot" + self.telegram_creds[0] + "/sendMessage",
                        json={"chat_id": self.telegram_creds[1], "text": n["text"], "disable_web_page_preview": True},
                        timeout=10,
                    )
                    ok = r.status_code == 200 and r.json().get("ok") is True
                    self._mark_notice(n["id"], "telegram", "sent" if ok else ("unknown" if r.status_code >= 500 else "failed"))
                    delivered = delivered or ok
                except Exception as exc:
                    self._mark_notice(n["id"], "telegram", "unknown", f"telegram {type(exc).__name__}")
            if n["bark"] == "pending" and self.bark_key:
                self._mark_notice(n["id"], "bark", "attempting")
                try:
                    title, _, body = n["text"].partition("\n")
                    r = self.sender(
                        f"https://api.day.app/{self.bark_key}/",
                        json={"title": title, "body": body or title, "level": "critical", "volume": 10, "sound": "healthnotification", "call": "1", "isArchive": "1"},
                        timeout=10,
                    )
                    ok = r.status_code == 200 and r.json().get("code") == 200
                    self._mark_notice(n["id"], "bark", "sent" if ok else ("unknown" if r.status_code >= 500 else "failed"))
                    delivered = delivered or ok
                except Exception as exc:
                    self._mark_notice(n["id"], "bark", "unknown", f"bark {type(exc).__name__}")
            if delivered:
                first_line = (n["text"] or "").splitlines()[0]
                record_alert_trigger(
                    self.runtime,
                    dedup_key=f"tl4h-paper:{n['id']}",
                    category="paper",
                    rule_id="paper_live_tl4h",
                    rule_title="4H 趋势线模拟盘 (live-tl4h)",
                    symbol="BTC-USDT-SWAP",
                    timeframe="1H",
                    direction="long",
                    summary=first_line,
                    event_ms=int(n.get("created_ms") or self.clock()),
                )

    # ---- lifecycle ------------------------------------------------------------------------------------------
    def step(self) -> None:
        with self.write_lock:
            now = int(self.clock())
            self.refresh_tickers(now)
            self._advance_open_positions(now)
            with self.db() as db:
                rows = {r["track"]: int(r["started_ms"]) for r in db.execute("SELECT track, started_ms FROM accounts").fetchall()}
            l3s1_started = min([rows.get(COMBO_TRACK, now), rows.get(L3_TRACK, now)])
            b3_started = rows.get(B3_TRACK, now)
            grouped_notices: dict[str, dict] = {}
            for cand in self._ingest_l3_signals(now, l3s1_started):
                self._admit_candidate(cand, grouped_notices=grouped_notices)
            for cand in self._ingest_b3_signals(now, b3_started):
                self._admit_candidate(cand, grouped_notices=grouped_notices)
            if grouped_notices:
                with self.db() as db:
                    for ev_key, grp in grouped_notices.items():
                        cand = grp["cand"]
                        vol = grp["vol"]
                        stop_pct = round(cand["risk"] / cand["entry"] * 100.0, 2) if cand["entry"] > 0 else 0.0
                        tag_str = "+".join(grp["tags"])
                        vol_txt = f" | 24h量 {vol/1e6:.1f}M" if vol else ""
                        msg = (
                            f"[模拟 · 4H趋势线] {_base(cand['symbol'])} 做多({tag_str}) ({_bj(cand['confirmed_ms'])})\n"
                            f"开仓 {cand['entry']:.6g} | 止损 {cand['stop']:.6g} (-{stop_pct:.2f}%) | 1H云带/240h退出{vol_txt}\n"
                            + " · ".join(grp["decisions"])
                        )
                        self._queue_notice(db, ev_key, "open", msg, now)
            for cand in self._scan_s1_reclaims(now, l3s1_started):
                self._admit_candidate(cand)
            self.flush_notices()
            self._last_step_ms = now

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, name="trendline-l3s1-paper", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=3)

    def _run(self) -> None:
        while not self.stop.is_set():
            try:
                self.step()
                self.error = None
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                LOG.exception("TrendlineL3S1Paper step failed")
            self.stop.wait(30)

    # ---- paper-page read model (compatible with ReclaimPaper.extra_accounts) --------------------------------
    def _paper_row(self, track_key: str, p: dict, quotes=None) -> dict:
        tid = TRACK_IDS[track_key]
        off = ID_OFFSETS[track_key]
        closed = p["stage"] == "closed"
        skipped = p["stage"] == "skipped"
        entry = float(p["entry"])
        stop = float(p["stop"])
        stop_pct = round(abs(entry - stop) / entry * 100.0, 2) if entry > 0 else None
        row = {
            "id": off + int(p["id"]),
            "track": tid,
            "tl4h": True,
            "signal_id": off + int(p["signal_id"]),
            "symbol": p["symbol"],
            "side": int(p["side"]),
            "tag": p["tag"],
            "entry": entry,
            "target": float(p["target"]) if p["target"] is not None else None,
            "fill_ms": int(p["entry_ms"]),
            "decision_ms": int(p["exit_due_ms"]),
            "stage": "closed" if closed else ("skipped" if skipped else "holding"),
            "be_from_ms": None,
            "backstop": stop,
            "stop_pct": stop_pct,
            "be_price": None,
            "parent_id": None,
            "taken": int(p["taken"]),
            "notional": float(p["notional"]),
            "remaining_notional": None,
            "margin_usdt": float(p["margin"]),
            "realized_pnl": 0.0,
            "close_revision": 0,
            "exit_ms": int(p["exit_ms"]) if p["exit_ms"] is not None else None,
            "exit_price": float(p["exit_price"]) if p["exit_price"] is not None else None,
            "reason": p["reason"] if closed else p["skip_reason"],
            "gross_bp": float(p["gross_bp"]) if p["gross_bp"] is not None else None,
            "fee_bp": float(p["fee_bp"]) if p["fee_bp"] is not None else None,
            "net_bp": float(p["net_bp"]) if p["net_bp"] is not None else None,
            "net_slip_bp": float(p["net_bp"]) if p["net_bp"] is not None else None,
            "pnl": float(p["pnl"]) if p["pnl"] is not None else None,
            "note": p["skip_reason"] if skipped else p["tag"],
            "score": None,
            "ema_order": None,
            "score_basis": None,
            "exits": [],
            "error": None,
        }
        if not closed and not skipped:
            q = (quotes or {}).get(p["symbol"]) or {}
            mark = q.get("price") or self._last_prices.get(p["symbol"])
            row["mark"] = mark
            row["quote_ms"] = q.get("received_ms") or self._tickers_ms
            if isinstance(mark, (int, float)) and mark > 0:
                ubp = int(p["side"]) * (mark - entry) / entry * 10_000.0
                row["unrealized_bp"] = ubp
                row["unrealized_pnl"] = float(p["notional"]) * (ubp / 10_000.0)
            else:
                row["unrealized_bp"] = None
                row["unrealized_pnl"] = None
        return row

    def _paper_signal(self, track_key: str, s: dict) -> dict:
        off = ID_OFFSETS[track_key]
        return {
            "id": off + int(s["id"]),
            "symbol": s["symbol"],
            "side": int(s["side"]),
            "tag": s["tag"],
            "candle_ms": int(s["confirmed_ms"]),
            "observed_ms": int(s["created_ms"]),
            "level": float(s["entry"]),
            "entry": float(s["entry"]),
            "stop": float(s["stop"]),
            "target": float(s["target"]) if s["target"] is not None else None,
            "stop_pct": float(s["stop_pct"]),
            "vol24h_usdt": float(s["vol24h_usdt"]) if s["vol24h_usdt"] is not None else None,
            "btc_bull": None if s["btc_bull"] is None else bool(s["btc_bull"]),
            "own_bull": None if s["own_bull"] is None else bool(s["own_bull"]),
            "status": s["status"],
            "reason": s["reason"],
            "taken": 1 if s["status"] == "qualified" else 0,
            "score": None,
            "tl4h": True,
        }

    def _sig_where_for_track(self, track_key: str, *, prefix: str = "WHERE") -> str:
        if track_key == B3_TRACK:
            return f"{prefix} tag='B3'"
        if track_key == L3_TRACK:
            return f"{prefix} tag='L3'"
        return f"{prefix} tag IN ('L3','S1')"

    def paper_track(self, track_key: str, quotes=None, detail=True, today=False, day_start_ms=None):
        now = int(self.clock())
        with self.db() as db:
            acct = dict(db.execute("SELECT * FROM accounts WHERE track=?", (track_key,)).fetchone())
            rows = [dict(r) for r in db.execute("SELECT * FROM positions WHERE track=? ORDER BY entry_ms DESC, id DESC", (track_key,))]
            sig_filter = self._sig_where_for_track(track_key, prefix="WHERE")
            signals = [dict(r) for r in db.execute(f"SELECT * FROM signals {sig_filter} ORDER BY confirmed_ms DESC LIMIT 100")]
        shaped = [self._paper_row(track_key, p, quotes) for p in rows]
        open_rows = [r for r in shaped if r["stage"] == "holding"]
        closed = [r for r in shaped if r["stage"] == "closed"]
        closed.sort(key=lambda r: (r["exit_ms"] or 0, r["id"]), reverse=True)
        funded_closed = [r for r in closed if r["taken"] == 1]
        mean = lambda xs: sum(xs) / len(xs) if xs else None
        latest = next((r for r in sorted(shaped, key=lambda r: (r["fill_ms"], r["id"]), reverse=True) if r["taken"] == 1), None)
        track = {
            "confirm_minutes": None,
            "rule": track_key,
            "equity": float(acct["equity"]),
            "start_equity": START_EQUITY,
            "started_ms": int(acct["started_ms"]),
            "open": open_rows,
            "closed": closed[:100] if detail else [],
            "pending_adds": [],
            "latest_funded": latest,
            "stats": {
                "shadow_closed": len(closed),
                "shadow_mean_net_bp": mean([r["net_bp"] for r in closed if r["net_bp"] is not None]),
                "taken_closed": len(funded_closed),
                "wins": sum(1 for r in funded_closed if (r["pnl"] or 0) > 0),
                "mean_net_bp": mean([r["net_bp"] for r in funded_closed if r["net_bp"] is not None]),
            },
        }
        if today and day_start_ms is not None:
            track["record_closed"] = closed[:100] if detail else []
        if not detail:
            track["detail_omitted"] = True
        eligible = sum(
            1 for sym, v in self._vol24h_usdt.items()
            if sym != "BTC-USDT-SWAP"
            and v >= MIN_VOL24H_USDT
            and (track_key != B3_TRACK or not is_stablecoin_swap(sym))
        )
        extra_cfg: dict = {}
        if track_key == B3_TRACK:
            latest_alarm = self._latest_lower_alarm_ms(now)
            extra_cfg["latest_alarm_ms"] = latest_alarm
            extra_cfg["in_alarm_72h"] = bool(latest_alarm is not None and 0 <= now - latest_alarm <= B3_ALARM_WINDOW_MS)
        config = dict(
            _rule_payload(track_key),
            signals=[self._paper_signal(track_key, s) for s in signals],
            now_ms=now,
            btc_4h_bull=self._btc_bull_cache[1],
            eligible_symbols=eligible,
            **extra_cfg,
        )
        return track, config

    def paper_analytics(self, track_key: str, quotes, now, days, connected):
        from .reclaim_analytics import build_analytics

        with self.db() as db:
            acct = dict(db.execute("SELECT * FROM accounts WHERE track=?", (track_key,)).fetchone())
            rows = [dict(r) for r in db.execute("SELECT * FROM positions WHERE track=? AND taken=1", (track_key,))]
        positions = [self._paper_row(track_key, p, quotes) for p in rows]
        account = {
            "track": TRACK_IDS[track_key],
            "started_ms": int(acct["started_ms"]),
            "equity": float(acct["equity"]),
            "start_equity": START_EQUITY,
            "refills": [],
        }
        return build_analytics(positions, [], account, quotes, now, days, connected)

    def paper_history(self, track_key: str, tab, scope, q, offset, limit, sort, day_start_ms):
        needle = q.strip().upper()
        reverse = sort != "time_asc"
        with self.db() as db:
            if tab == "events":
                sig_filter = self._sig_where_for_track(track_key, prefix="AND")
                items = [
                    self._paper_signal(track_key, dict(r))
                    for r in db.execute(f"SELECT * FROM signals WHERE confirmed_ms < ? {sig_filter}", (day_start_ms,))
                ]
                items = [r for r in items if not needle or needle in r["symbol"]]
                items.sort(key=lambda r: (r["candle_ms"], r["id"]), reverse=reverse)
            else:
                rows = [
                    self._paper_row(track_key, dict(r))
                    for r in db.execute("SELECT * FROM positions WHERE track=? AND stage='closed' AND exit_ms < ?", (track_key, day_start_ms))
                ]
                if scope == "funded":
                    rows = [r for r in rows if r["taken"] == 1]
                elif scope == "shadow":
                    rows = [r for r in rows if r["taken"] == 0]
                items = [r for r in rows if not needle or needle in r["symbol"]]
                items.sort(key=lambda r: (r["exit_ms"] or 0, r["id"]), reverse=reverse)
        total = len(items)
        return {
            "track": track_key,
            "tab": tab,
            "scope": scope,
            "q": q,
            "sort": sort,
            "offset": offset,
            "limit": limit,
            "total": total,
            "has_more": offset + limit < total,
            "rows": items[offset: offset + limit],
            "day_start_ms": day_start_ms,
        }

    def saved_position(self, track_key: str, position_id: int) -> dict | None:
        raw_id = int(position_id) - ID_OFFSETS[track_key]
        if raw_id <= 0:
            return None
        with self.db() as db:
            row = db.execute("SELECT * FROM positions WHERE id=? AND track=?", (raw_id, track_key)).fetchone()
        if row is None:
            return None
        return self._paper_row(track_key, dict(row), self.quotes())

    def snapshot(self) -> dict:
        quotes = self.quotes() or {}
        tracks_out = {}
        for tk in ALL_TRACKS:
            tr, cfg = self.paper_track(tk, quotes=quotes, detail=True)
            tracks_out[tk] = {"account": tr, "config": cfg}
        with self.db() as db:
            notices = [dict(r) for r in db.execute("SELECT * FROM notices ORDER BY id DESC LIMIT 30")]
        return {
            "paper_only": True,
            "now_ms": int(self.clock()),
            "last_step_ms": self._last_step_ms,
            "btc_4h_bull": self._btc_bull_cache[1],
            "eligible_symbols": sum(1 for sym, v in self._vol24h_usdt.items() if sym != "BTC-USDT-SWAP" and v >= MIN_VOL24H_USDT),
            "tracks": tracks_out,
            "notices": notices,
            "worker": {"alive": bool(self.thread and self.thread.is_alive()), "error": self.error},
        }


def install(app, paper: TrendlineL3S1Paper) -> None:
    @app.get("/api/trendline-l3s1-paper")
    def trendline_l3s1_snapshot():
        return JSONResponse(paper.snapshot())
