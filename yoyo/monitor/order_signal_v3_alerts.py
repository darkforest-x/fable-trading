"""24h causal closed-bar alert engine for Order Signal V3.0 (做单指标 V3.0).

Runs `order_signal_v3.compute_order_signal_v3` on closed `5m` and `15m` bars for:
- Built-in rule `order_signal_v3` (default OFF, Watchlist top 50, forward-only)
- Custom condition alerts with `kind == "order_v3"` (single symbol or Watchlist)

Supported curated signal tiers (multi-selectable):
- `agg_perfect`: ⭐聚多/聚空 (18-line VWAP RR >= 3.0)
- `agg`:         🔥聚多/聚空 (all 18-line VWAP aggregated signals, subsumes `agg_perfect`)
- `spa`:         SPA 完美多/空 (Steven PA 9+1 filtered)
- `real`:        Real 多/空 (35m >=5 highlights within 2% after DT confirm)

Zero idle CPU / zero idle network requests when all V3.0 rules are disabled.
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
from typing import Any, Callable, Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query
import requests

from yoyo.data.candle_hub import validate
from .alert_rules import (
    ORDER_V3_SIGNAL_LABELS,
    SYMBOL_RE,
    VALID_ORDER_V3_SIGNALS,
    VALID_ORDER_V3_TIMEFRAMES,
    is_rule_allowed,
    read_enabled_custom_alerts,
    read_synced_watchlist_ordered,
    record_alert_trigger,
    record_custom_alert_hit,
)
from .bark import SERVER as BARK_SERVER, credentials as bark_credentials
from .chart_periods import candles as parse_candles, native_bar, open_time, step_ms
from .full_history_store import DEFAULT_TOP20, FullHistoryStore, aggregate_5m_candles
from .okx import OKX
from .order_signal_v3 import PERIOD_SECONDS, compute_order_signal_v3, evaluate_latest_closed_bar
from .telegram import credentials as tg_credentials

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
FRESH_MS = 30 * 60_000
CLOSE_SETTLE_MS = 3_500
DATABASE = "order-v3-alerts.sqlite3"
MAX_WATCHLIST_SYMBOLS = 50
M5_HISTORY_BARS = 1200  # ~4.17 days -> 400 x 15m bars + 24h cooldown + VWAP warmup
H1_HISTORY_BARS = 260   # >= 144 EMA warmup for Steven PA HTF filter
MAX_CACHED_SYMBOLS = 90


def signal_matches_filter(signal_kind: str, allowed_signals: Iterable[str]) -> bool:
    """Return True if an emitted V3.0 signal kind matches the user's selected tiers."""
    allowed = set(allowed_signals)
    if signal_kind == "agg_perfect":
        return "agg_perfect" in allowed or "agg" in allowed
    if signal_kind == "agg":
        return "agg" in allowed
    return signal_kind in allowed


def dedup_group_for_signal(signal_kind: str) -> str:
    """Collapse `agg` and `agg_perfect` into one dedup bucket so selecting both never double-pushes."""
    return "agg" if signal_kind in ("agg", "agg_perfect") else signal_kind


def format_order_v3_push(event: Mapping[str, Any]) -> tuple[str, str]:
    coin = str(event["symbol"]).removesuffix("-USDT-SWAP")
    tf = str(event["timeframe"])
    is_long = event["direction"] == "long"
    sig_kind = str(event["signal_kind"])
    sig_title = str(event.get("title") or ORDER_V3_SIGNAL_LABELS.get(sig_kind, sig_kind))
    at_str = (
        datetime.fromtimestamp(int(event["bar_close_ms"]) / 1000.0, tz=timezone.utc)
        .astimezone(SHANGHAI_TZ)
        .strftime("%m-%d %H:%M")
    )
    emoji = "🟢" if is_long else "🔴"
    dir_txt = "做多" if is_long else "做空"
    title = f"{emoji} {coin} · {tf} {sig_title}"

    meta_parts = [f"方向：{dir_txt}", f"收盘：{float(event['close_price']):.6g}"]
    score = event.get("score")
    rr = event.get("rr")
    if isinstance(score, (int, float)) and score is not None:
        meta_parts.append(f"VWAP共振：{int(score)}/18")
    if isinstance(rr, (int, float)) and math.isfinite(float(rr)):
        meta_parts.append(f"RR：{float(rr):.2f}")

    body = " · ".join(meta_parts) + f"\n做单指标 V3.0 · {at_str} 收盘确认"
    return title, body


class OrderSignalV3AlertService:
    def __init__(
        self,
        runtime: Path | str,
        *,
        full_history: Optional[FullHistoryStore] = None,
        client: Optional[OKX] = None,
        sender: Any = None,
        clock: Optional[Callable[[], int]] = None,
    ):
        self.runtime = Path(runtime)
        self.path = self.runtime / DATABASE
        self.full_history = full_history
        self.client = client or OKX(runtime=self.runtime)
        self.sender = sender or requests.post
        self.clock = clock or self.client.clock
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread: Optional[threading.Thread] = None
        # In-memory closed candle cache: (symbol, period) -> list[dict(time, open, high, low, close, volume)]
        self._bar_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
        # Tracks (timeframe, target_open_ms, config_signature) already evaluated completely
        self._scanned_slots: set[tuple[str, int, str]] = set()
        self._last_lagging = False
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
                    signal_kind TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    bar_open_ms INTEGER NOT NULL,
                    bar_close_ms INTEGER NOT NULL,
                    close_price REAL NOT NULL,
                    score INTEGER,
                    rr REAL,
                    title TEXT NOT NULL,
                    telegram TEXT NOT NULL DEFAULT 'skipped',
                    bark TEXT NOT NULL DEFAULT 'skipped',
                    created_ms INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_order_v3_events_close
                    ON events(bar_close_ms DESC, id DESC);
            """)

    def notify_config_changed(self) -> None:
        self.wake.set()

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, name="order-v3-alerts", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=3)

    def _next_wait_seconds(self) -> float:
        tasks = self._collect_active_tasks()
        if not tasks:
            return 300.0
        if self._last_lagging:
            return 3.0
        now = int(self.clock())
        soonest_ms = 300_000
        for tf in tasks.keys():
            step = step_ms(tf)
            next_close = open_time(now, tf) + step + CLOSE_SETTLE_MS
            delta = next_close - now
            if delta < soonest_ms:
                soonest_ms = delta
        return max(1.0, min(60.0, soonest_ms / 1000.0))

    def _run(self) -> None:
        while not self.stop.is_set():
            self.wake.clear()
            try:
                self.scan_due()
            except Exception:
                pass
            wait_sec = self._next_wait_seconds()
            self.wake.wait(wait_sec)

    def _watchlist_top50(self) -> list[str]:
        ordered = read_synced_watchlist_ordered(self.runtime)
        source = ordered if ordered else list(DEFAULT_TOP20)
        out: list[str] = []
        seen: set[str] = set()
        for s in source:
            sym = str(s).strip().upper()
            if sym not in seen and SYMBOL_RE.fullmatch(sym):
                seen.add(sym)
                out.append(sym)
                if len(out) >= MAX_WATCHLIST_SYMBOLS:
                    break
        return out

    def _collect_active_tasks(self) -> dict[str, dict[str, Any]]:
        """Group active V3.0 requirements by timeframe (`5m` / `15m`)."""
        tasks: dict[str, dict[str, Any]] = {}

        global_on, g_params = is_rule_allowed(self.runtime, "order_signal_v3", default_enabled=False)
        if global_on:
            for tf in g_params.get("timeframes", ["5m", "15m"]):
                if tf in VALID_ORDER_V3_TIMEFRAMES:
                    slot = tasks.setdefault(tf, {"global": None, "custom": []})
                    slot["global"] = g_params

        for c_item in read_enabled_custom_alerts(self.runtime, kind="order_v3"):
            for tf in c_item.get("timeframes", []):
                if tf in VALID_ORDER_V3_TIMEFRAMES:
                    slot = tasks.setdefault(tf, {"global": None, "custom": []})
                    slot["custom"].append(c_item)

        return tasks

    def _parse_okx_rows(self, raw: Any, period: str, now_ms: int) -> list[dict[str, Any]]:
        bar_arg = native_bar(period)
        step = step_ms(period)
        closed_map = {
            t: r
            for t, r in validate(raw, bar_arg, now_ms).items()
            if r[8] == "1" and t + step <= now_ms
        }
        return parse_candles(closed_map, period)

    def _fetch_closed_series(
        self,
        symbol: str,
        period: str,
        target_count: int,
        min_required_open: Optional[int],
    ) -> tuple[str, list[dict[str, Any]]]:
        """Fetch sorted closed candles for `(symbol, period)` reusing cache + FullHistoryStore."""
        cache_key = (symbol, period)
        step = step_ms(period)
        bar_arg = native_bar(period)
        merged: dict[int, dict[str, Any]] = {}

        with self.lock:
            cached = self._bar_cache.get(cache_key)
            if cached:
                for b in cached:
                    merged[int(b["time"])] = b

        # Seed from local FullHistoryStore if cache is cold or too short
        if len(merged) < target_count and self.full_history is not None:
            try:
                local = self.full_history.read_local_window(symbol, period, limit=target_count)
                if local and isinstance(local.get("candles"), list):
                    for b in local["candles"]:
                        merged[int(b["time"])] = b
            except Exception:
                pass

        # Fetch latest closed candles from OKX (incremental when cache is warm)
        read_now = int(self.clock())
        max_cached_t = max(merged.keys()) if merged else 0
        gap_bars = ((read_now - max_cached_t) // step) + 4 if max_cached_t > 0 else target_count
        latest_limit = min(300, max(12, int(gap_bars))) if len(merged) >= target_count // 2 else 300

        raw_latest = self.client.get(
            "/api/v5/market/candles",
            {"instId": symbol, "bar": bar_arg, "limit": str(latest_limit)},
        )
        for b in self._parse_okx_rows(raw_latest, period, int(self.clock())):
            merged[int(b["time"])] = b

        # Backfill older pages via history-candles if still below target_count (max 4 pages)
        pages = 0
        while len(merged) < target_count and pages < 4 and merged:
            oldest_t = min(merged.keys())
            raw_hist = self.client.get(
                "/api/v5/market/history-candles",
                {"instId": symbol, "bar": bar_arg, "after": str(oldest_t), "limit": "300"},
            )
            older_bars = self._parse_okx_rows(raw_hist, period, int(self.clock()))
            added = 0
            for b in older_bars:
                t_val = int(b["time"])
                if t_val < oldest_t and t_val not in merged:
                    merged[t_val] = b
                    added += 1
            pages += 1
            if added == 0 or len(older_bars) < 20:
                break

        series = [merged[t] for t in sorted(merged.keys())]
        if len(series) > target_count + 60:
            series = series[-(target_count + 60):]

        with self.lock:
            self._bar_cache[cache_key] = series
            if len(self._bar_cache) > MAX_CACHED_SYMBOLS * 2:
                # Evict oldest inserted keys
                drop_n = len(self._bar_cache) - MAX_CACHED_SYMBOLS * 2
                for k in list(self._bar_cache.keys())[:drop_n]:
                    self._bar_cache.pop(k, None)

        if min_required_open is not None:
            if not series or int(series[-1]["time"]) < min_required_open:
                return "lagging", series
            exact = [b for b in series if int(b["time"]) <= min_required_open]
            if not exact or int(exact[-1]["time"]) != min_required_open:
                return "insufficient", exact
            return "ok", exact

        return "ok", series

    def scan_due(self, now_override: Optional[int] = None) -> list[dict[str, Any]]:
        now = int(now_override if now_override is not None else self.clock())
        tasks = self._collect_active_tasks()
        if not tasks:
            self._last_lagging = False
            return []

        due_slots: dict[str, tuple[int, int, dict[str, Any], str]] = {}
        for tf, spec in tasks.items():
            step = step_ms(tf)
            cur_open = open_time(now, tf)
            target_open = cur_open - step
            target_close = target_open + step
            if not (target_close + CLOSE_SETTLE_MS <= now <= target_close + FRESH_MS):
                continue

            # Forward-only pre-check: skip slot if every enabled rule was activated at or after target_close
            any_eligible_time = False
            g_on, _ = is_rule_allowed(self.runtime, "order_signal_v3", event_ms=target_close, default_enabled=False)
            if g_on and spec["global"] is not None:
                any_eligible_time = True
            for ci in spec["custom"]:
                if ci["activated_ms"] == 0 or target_close > ci["activated_ms"]:
                    any_eligible_time = True
                    break
            if not any_eligible_time:
                continue

            sig_parts = []
            if spec["global"] is not None:
                gp = spec["global"]
                sigs = ",".join(sorted(str(x) for x in gp.get("signals", [])))
                sig_parts.append(f"G:{gp.get('scope')}:{gp.get('direction')}:{sigs}")
            for ci in spec["custom"]:
                sigs = ",".join(sorted(str(x) for x in ci.get("signals", [])))
                sig_parts.append(f"C:{ci['id']}:{ci['activated_ms']}:{sigs}")
            sig = "|".join(sorted(sig_parts))
            if (tf, target_open, sig) in self._scanned_slots:
                continue
            due_slots[tf] = (target_open, target_close, spec, sig)

        if not due_slots:
            self._last_lagging = False
            return []

        watchlist_list = self._watchlist_top50()
        watchlist_set = set(watchlist_list)

        # Build per-symbol evaluation map: symbol -> list of (tf, target_open, target_close)
        symbol_tfs: dict[str, list[tuple[str, int, int]]] = {}
        for tf, (target_open, target_close, spec, _sig) in due_slots.items():
            syms: set[str] = set()
            if spec["global"] is not None:
                syms.update(watchlist_list)
            for ci in spec["custom"]:
                c_scope = ci["target_scope"]
                if c_scope == "symbol" and ci["symbol"]:
                    syms.add(str(ci["symbol"]).upper())
                elif c_scope == "watchlist":
                    syms.update(watchlist_list)
            for sym in sorted(syms):
                symbol_tfs.setdefault(sym, []).append((tf, target_open, target_close))

        lagging_tfs: set[str] = set()
        fired_events: list[dict[str, Any]] = []

        def check_symbol(item: tuple[str, list[tuple[str, int, int]]]):
            sym, tf_jobs = item
            # The required closed 5m bar open covering all due timeframes for this symbol
            need_m5_open = max(t_close - 300_000 for (_tf, _t_open, t_close) in tf_jobs)
            m5_state, m5_bars = self._fetch_closed_series(sym, "5m", M5_HISTORY_BARS, need_m5_open)
            if m5_state == "lagging":
                return ("lagging", sym, [tf for tf, _, _ in tf_jobs], [])
            if m5_state != "ok" or len(m5_bars) < 120:
                return ("insufficient", sym, [], [])

            # 1H candles for HTF EMA60 & SPA EMA144 (only need bars closed up to latest target_close)
            max_close = max(t_close for _, _, t_close in tf_jobs)
            _h1_state, h1_raw = self._fetch_closed_series(sym, "1H", H1_HISTORY_BARS, None)
            h1_bars = [b for b in h1_raw if int(b["time"]) + 3_600_000 <= max_close]

            hits_out: list[tuple[str, int, int, dict[str, Any]]] = []
            for tf, t_open, t_close in tf_jobs:
                m5_slice = [b for b in m5_bars if int(b["time"]) <= t_close - 300_000]
                if not m5_slice or int(m5_slice[-1]["time"]) != t_close - 300_000:
                    continue
                if tf == "5m":
                    eval_bars = m5_slice
                elif tf == "15m":
                    tuples_5m = [
                        (int(b["time"]), float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"]), float(b["volume"]))
                        for b in m5_slice
                    ]
                    eval_bars = aggregate_5m_candles(tuples_5m, 3)
                    if not eval_bars or int(eval_bars[-1]["time"]) != t_open:
                        continue
                else:
                    continue

                if len(eval_bars) < 60:
                    continue
                h1_slice = [b for b in h1_bars if int(b["time"]) + 3_600_000 <= t_close]
                signals = evaluate_latest_closed_bar(
                    sym,
                    eval_bars,
                    tf,
                    m5_candles=m5_slice,
                    h1_candles=h1_slice if h1_slice else None,
                )
                for ev in signals:
                    hits_out.append((tf, t_open, t_close, ev))

            # Gentle pacing between symbols to keep peak CPU smooth & avoid thermal spikes
            if not self.stop.is_set() and len(symbol_tfs) > 4:
                time.sleep(0.08)

            return ("ok", sym, [], hits_out)

        if symbol_tfs:
            # Sequential scan with brief yield between symbols avoids Python GIL contention
            # with FastAPI HTTP handlers and keeps host CPU & thermals calm.
            for item in symbol_tfs.items():
                if self.stop.is_set():
                    break
                try:
                    state, sym, lag_list, hits_out = check_symbol(item)
                except Exception:
                    continue
                if state == "lagging":
                    lagging_tfs.update(lag_list)
                    continue
                for tf, t_open, t_close, sig_ev in hits_out:
                    delivered = self._admit_and_deliver(
                        symbol=sym,
                        timeframe=tf,
                        bar_open_ms=t_open,
                        bar_close_ms=t_close,
                        hit=sig_ev,
                        watchlist=watchlist_set,
                    )
                    if delivered is not None:
                        fired_events.append(delivered)

        self._last_lagging = bool(lagging_tfs)
        for tf, (target_open, _target_close, _spec, sig) in due_slots.items():
            if tf not in lagging_tfs:
                self._scanned_slots.add((tf, target_open, sig))
        if len(self._scanned_slots) > 512:
            self._scanned_slots = set(sorted(self._scanned_slots, key=lambda x: x[1])[-256:])

        return fired_events

    def _admit_and_deliver(
        self,
        *,
        symbol: str,
        timeframe: str,
        bar_open_ms: int,
        bar_close_ms: int,
        hit: Mapping[str, Any],
        watchlist: set[str],
    ) -> Optional[dict[str, Any]]:
        signal_kind = str(hit["signal_kind"])
        direction = str(hit["direction"])
        close_price = float(hit["price"])
        sig_title = str(hit.get("title") or ORDER_V3_SIGNAL_LABELS.get(signal_kind, signal_kind))
        score_val = hit.get("score")
        rr_val = hit.get("rr")

        global_matched = False
        g_on, gp = is_rule_allowed(self.runtime, "order_signal_v3", event_ms=bar_close_ms, default_enabled=False)
        if g_on:
            if (
                timeframe in gp.get("timeframes", [])
                and gp.get("direction", "both") in ("both", direction)
                and symbol in watchlist
                and signal_matches_filter(signal_kind, gp.get("signals", []))
            ):
                global_matched = True

        custom_hits: list[dict[str, Any]] = []
        for ci in read_enabled_custom_alerts(self.runtime, kind="order_v3"):
            if ci["activated_ms"] > 0 and bar_close_ms <= ci["activated_ms"]:
                continue
            if timeframe not in ci["timeframes"]:
                continue
            if ci["direction"] not in ("both", direction):
                continue
            if not signal_matches_filter(signal_kind, ci.get("signals", [])):
                continue
            c_scope = ci["target_scope"]
            if c_scope == "symbol" and str(ci["symbol"]).upper() != symbol:
                continue
            if c_scope == "watchlist" and symbol not in watchlist:
                continue
            if c_scope == "all":
                continue
            custom_hits.append(ci)

        if not global_matched and not custom_hits:
            return None

        sig_group = dedup_group_for_signal(signal_kind)
        event_key = f"{symbol}:{timeframe}:{sig_group}:{bar_open_ms}:{direction}"
        now = int(self.clock())
        with self.lock, closing(self._connect()) as db, db:
            cur = db.execute(
                """INSERT OR IGNORE INTO events(
                       event_key, symbol, timeframe, signal_kind, direction,
                       bar_open_ms, bar_close_ms, close_price, score, rr, title,
                       telegram, bark, created_ms
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,'pending','pending',?)""",
                (
                    event_key,
                    symbol,
                    timeframe,
                    signal_kind,
                    direction,
                    int(bar_open_ms),
                    int(bar_close_ms),
                    close_price,
                    int(score_val) if score_val is not None else None,
                    float(rr_val) if rr_val is not None and math.isfinite(float(rr_val)) else None,
                    sig_title,
                    now,
                ),
            )
            if cur.rowcount == 0:
                return None
            row_id = cur.lastrowid

        event_dict: dict[str, Any] = {
            "id": int(row_id),
            "event_key": event_key,
            "symbol": symbol,
            "timeframe": timeframe,
            "signal_kind": signal_kind,
            "signal_label": ORDER_V3_SIGNAL_LABELS.get(signal_kind, signal_kind),
            "direction": direction,
            "bar_open_ms": int(bar_open_ms),
            "bar_close_ms": int(bar_close_ms),
            "close_price": close_price,
            "score": int(score_val) if score_val is not None else None,
            "rr": float(rr_val) if rr_val is not None and math.isfinite(float(rr_val)) else None,
            "title": sig_title,
        }

        title, body = format_order_v3_push(event_dict)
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

        summary_parts = [sig_title, f"收盘 {close_price:.6g}"]
        if rr_val is not None and math.isfinite(float(rr_val)):
            summary_parts.append(f"RR {float(rr_val):.2f}")
        record_alert_trigger(
            self.runtime,
            dedup_key=f"order_v3:{event_key}",
            category="order_v3",
            rule_id="order_signal_v3",
            rule_title=f"做单 V3 · {timeframe}",
            symbol=symbol,
            timeframe=timeframe,
            direction=direction,
            summary=" · ".join(summary_parts),
            price=close_price,
            level=None,
            event_ms=bar_close_ms,
        )
        event_dict["telegram"] = tg_status
        event_dict["bark"] = bk_status
        return event_dict

    def list_events(self, limit: int = 80, timeframe: Optional[str] = None) -> dict[str, Any]:
        capped = max(1, min(200, int(limit)))
        with self.lock, closing(self._connect()) as db:
            if timeframe and timeframe in VALID_ORDER_V3_TIMEFRAMES:
                rows = db.execute(
                    "SELECT * FROM events WHERE timeframe=? ORDER BY bar_close_ms DESC, id DESC LIMIT ?",
                    (timeframe, capped),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM events ORDER BY bar_close_ms DESC, id DESC LIMIT ?",
                    (capped,),
                ).fetchall()
        items = [
            {
                "id": int(r["id"]),
                "event_key": str(r["event_key"]),
                "symbol": str(r["symbol"]),
                "timeframe": str(r["timeframe"]),
                "signal_kind": str(r["signal_kind"]),
                "signal_label": ORDER_V3_SIGNAL_LABELS.get(str(r["signal_kind"]), str(r["signal_kind"])),
                "direction": str(r["direction"]),
                "bar_open_ms": int(r["bar_open_ms"]),
                "bar_close_ms": int(r["bar_close_ms"]),
                "close_price": float(r["close_price"]),
                "score": int(r["score"]) if r["score"] is not None else None,
                "rr": float(r["rr"]) if r["rr"] is not None else None,
                "title": str(r["title"]),
                "telegram": str(r["telegram"]),
                "bark": str(r["bark"]),
                "created_ms": int(r["created_ms"]),
            }
            for r in rows
        ]
        return {"now_ms": int(self.clock()), "items": items}

    def compute_overlay(
        self,
        symbol: str,
        period: str = "15m",
        *,
        ultra_short_filter_hours: int = 24,
        vwap_mult: float = 1.28,
    ) -> dict[str, Any]:
        """Compute read-only Order Signal V3.0 chart overlays (signals, M12 pivot S/R, Osc badge)."""
        sym = str(symbol or "").strip().upper()
        if not SYMBOL_RE.fullmatch(sym):
            raise HTTPException(422, "无效合约名称")
        if period not in PERIOD_SECONDS:
            raise HTTPException(422, f"不支持的周期：{period}")
        now_ms = int(self.clock())
        cache_key = (sym, period, int(ultra_short_filter_hours), round(float(vwap_mult), 3))
        if not hasattr(self, "_overlay_cache"):
            self._overlay_cache: dict[tuple[Any, ...], tuple[int, dict[str, Any]]] = {}
        with self.lock:
            hit = self._overlay_cache.get(cache_key)
            if hit and now_ms - hit[0] < 12_000:
                return hit[1]

        target_bars = 420 if period in ("1m", "3m", "5m", "15m") else 320
        _, primary = self._fetch_closed_series(sym, period, target_bars, None)
        if len(primary) < 20:
            return {"symbol": sym, "period": period, "now_ms": now_ms, "agg": [], "spa": [], "real": [], "sr_lines": [], "osc_badge": None}

        m5_bars: Optional[list[dict[str, Any]]] = None
        h1_bars: Optional[list[dict[str, Any]]] = None
        if period != "5m":
            _, m5_bars = self._fetch_closed_series(sym, "5m", 600, None)
        if period != "1H":
            _, h1_bars = self._fetch_closed_series(sym, "1H", 220, None)

        res = compute_order_signal_v3(
            sym,
            primary,
            period,
            m5_candles=m5_bars,
            h1_candles=h1_bars,
            ultra_short_filter_hours=max(1, min(72, int(ultra_short_filter_hours))),
            vwap_mult=max(0.5, min(3.5, float(vwap_mult))),
        )

        # Compute M12 pivot(20, 20) support/resistance dashed lines + latest Osc momentum badge
        sr_lines: list[dict[str, Any]] = []
        n = len(primary)
        piv_len = 20
        if n >= piv_len * 2 + 1:
            last_t = int(primary[-1]["time"])
            hi_vals = [float(b["high"]) for b in primary]
            lo_vals = [float(b["low"]) for b in primary]
            res_pts: list[tuple[int, float]] = []
            sup_pts: list[tuple[int, float]] = []
            for idx in range(piv_len, n - piv_len):
                h = hi_vals[idx]
                if all(h >= hi_vals[j] for j in range(idx - piv_len, idx)) and all(h > hi_vals[j] for j in range(idx + 1, idx + piv_len + 1)):
                    res_pts.append((int(primary[idx]["time"]), h))
                l = lo_vals[idx]
                if all(l <= lo_vals[j] for j in range(idx - piv_len, idx)) and all(l < lo_vals[j] for j in range(idx + 1, idx + piv_len + 1)):
                    sup_pts.append((int(primary[idx]["time"]), l))
            for st, px in res_pts[-4:]:
                sr_lines.append({"start_ms": st, "end_ms": last_t, "price": px, "is_resistance": True})
            for st, px in sup_pts[-4:]:
                sr_lines.append({"start_ms": st, "end_ms": last_t, "price": px, "is_resistance": False})

        osc_badge: Optional[dict[str, Any]] = None
        if n >= 14:
            closes = [float(b["close"]) for b in primary[-20:]]
            lo_w, hi_w = min(closes), max(closes)
            pct = ((closes[-1] - lo_w) / (hi_w - lo_w) * 100.0) if hi_w > lo_w else 50.0
            osc_badge = {
                "time_ms": int(primary[-1]["time"]),
                "price": float(primary[-1]["close"]),
                "value": round(pct, 1),
            }

        payload = {
            "symbol": sym,
            "period": period,
            "now_ms": now_ms,
            "agg": res.get("agg", []),
            "spa": res.get("spa", []),
            "real": res.get("real", []),
            "sr_lines": sr_lines,
            "osc_badge": osc_badge,
        }
        with self.lock:
            if len(self._overlay_cache) > 64:
                self._overlay_cache.clear()
            self._overlay_cache[cache_key] = (now_ms, payload)
        return payload


def install(app: FastAPI, service: OrderSignalV3AlertService) -> None:
    app.state.order_v3_alerts = service

    @app.get("/api/order-v3-alerts")
    def get_order_v3_alerts(
        limit: int = Query(80, ge=1, le=200),
        timeframe: Optional[str] = Query(None, max_length=8),
    ):
        return service.list_events(limit=limit, timeframe=timeframe)

    @app.get("/api/order-signal-v3/overlay")
    def get_order_v3_overlay(
        symbol: str = Query(..., max_length=40),
        period: str = Query("15m", max_length=8),
        ultra_short_filter_hours: int = Query(24, ge=1, le=72),
        vwap_mult: float = Query(1.28, ge=0.5, le=3.5),
    ):
        return service.compute_overlay(
            symbol,
            period,
            ultra_short_filter_hours=ultra_short_filter_hours,
            vwap_mult=vwap_mult,
        )
