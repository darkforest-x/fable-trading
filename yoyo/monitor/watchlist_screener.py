"""Read-only Watchlist screener snapshot aggregating existing monitor state.

Zero extra exchange polling or background threads:
- Instrument category (`1` crypto, `3` stocks/pre-market, `4` commodities) from
  `MondayFibService.instrument_meta` (shared OKX instruments catalog).
- 12H EMA20/50 cloud direction from `cloud-signals.sqlite3` checkpoints.
- 4H / 1H EMA20/50 cloud directions and live V1.9 4H display trendlines from
  `TrendlineBreakFeed.screener_states()`.
- Last-N-days Monday 1.618 touch reclaim outcomes (`1H` / `4H` / `12H`) via
  the shared non-blocking `TouchReclaimReader`.
"""
from __future__ import annotations

from contextlib import closing
import json
import math
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Mapping, Optional

from fastapi import FastAPI, Query

CACHE_TTL_SECONDS = 5.0
DAY_MS = 86_400_000


def _reclaim_code(cell: Optional[Mapping[str, Any]]) -> int:
    if not isinstance(cell, Mapping):
        return 0
    status = cell.get("status")
    if status == "reclaimed":
        return 1
    if status == "not_reclaimed":
        return -1
    return 0


def _read_12h_cloud_directions(cloud_db_path: Path) -> dict[str, int]:
    """Read confirmed 12H EMA20/50 direction per symbol from cloud-signals.sqlite3."""
    if not cloud_db_path.is_file():
        return {}
    out: dict[str, int] = {}
    try:
        with closing(sqlite3.connect(f"file:{cloud_db_path}?mode=ro", uri=True, timeout=2)) as db:
            for sym, raw_state in db.execute(
                "SELECT symbol, ema_state FROM checkpoints WHERE ema_state IS NOT NULL"
            ):
                if not sym or not raw_state:
                    continue
                try:
                    st = json.loads(raw_state)
                except (TypeError, ValueError):
                    continue
                if not isinstance(st, dict) or not st.get("ready"):
                    out[str(sym).upper()] = 0
                    continue
                e20 = st.get("ema20")
                e50 = st.get("ema50")
                if not (isinstance(e20, (int, float)) and isinstance(e50, (int, float))
                        and math.isfinite(e20) and math.isfinite(e50)):
                    out[str(sym).upper()] = 0
                elif e20 > e50:
                    out[str(sym).upper()] = 1
                elif e20 < e50:
                    out[str(sym).upper()] = -1
                else:
                    out[str(sym).upper()] = 0
    except sqlite3.Error:
        return {}
    return out


class WatchlistScreener:
    """In-memory short-TTL aggregator for `/api/watchlist-screener`."""

    def __init__(
        self,
        runtime: Path | str,
        *,
        monday_fib: Any,
        trendline_breaks: Any,
        touch_reclaim_reader: Any = None,
        playbook_v3_alerts: Any = None,
        clock: Any = None,
    ):
        self.runtime = Path(runtime)
        self.monday_fib = monday_fib
        self.trendline_breaks = trendline_breaks
        self.touch_reclaim_reader = touch_reclaim_reader
        self.playbook_v3_alerts = playbook_v3_alerts
        self.clock = clock or (lambda: int(time.time() * 1000))
        self.lock = threading.Lock()
        self._cache: dict[int, tuple[float, dict[str, Any]]] = {}

    def _now_ms(self) -> int:
        try:
            return int(self.clock())
        except Exception:
            return int(time.time() * 1000)

    def _instrument_meta(self) -> dict[str, dict[str, str]]:
        if self.monday_fib is None:
            return {}
        lock = getattr(self.monday_fib, "lock", None)
        if lock is not None:
            with lock:
                meta = dict(getattr(self.monday_fib, "instrument_meta", {}) or {})
                symbols = tuple(getattr(self.monday_fib, "symbols", ()) or ())
        else:
            meta = dict(getattr(self.monday_fib, "instrument_meta", {}) or {})
            symbols = tuple(getattr(self.monday_fib, "symbols", ()) or ())
        if not meta and symbols:
            for sym in symbols:
                meta[str(sym).upper()] = {"cat": "1", "rule": "normal"}
        return meta

    def _monday_reclaims(self, now_ms: int, days: int) -> dict[str, list[dict[str, Any]]]:
        book = getattr(self.monday_fib, "book", None) if self.monday_fib is not None else None
        if book is None:
            return {}
        since_ms = now_ms - days * DAY_MS
        try:
            if hasattr(book, "records_since"):
                raw_rows = book.records_since(since_ms)
            else:
                raw_rows = [
                    r for r in book.records(limit=1000)
                    if int(r.get("candle_ms") or r.get("observed_ms") or 0) >= since_ms
                ]
        except Exception:
            return {}

        events = []
        for raw in raw_rows:
            row = dict(raw)
            sym = str(row.get("symbol") or "").upper()
            side = row.get("side")
            if not sym or side not in {"upper", "lower"}:
                continue
            ts = int(row.get("candle_ms") or row.get("observed_ms") or 0)
            if ts < since_ms:
                continue
            row["symbol"] = sym
            row["event_id"] = f"{row.get('week', '')}|{sym}|{side}"
            events.append(row)

        if not events:
            return {}

        reader = self.touch_reclaim_reader
        if reader is not None:
            try:
                projected = reader.project(events, now_ms)
            except Exception:
                projected = events
        else:
            projected = events

        by_symbol: dict[str, list[dict[str, Any]]] = {}
        for ev in projected:
            sym = ev["symbol"]
            ts = int(ev.get("candle_ms") or ev.get("observed_ms") or 0)
            reclaims = ev.get("reclaims") or {}
            by_symbol.setdefault(sym, []).append({
                "s": "u" if ev["side"] == "upper" else "l",
                "t": ts,
                "r1": _reclaim_code(reclaims.get("1H")),
                "r4": _reclaim_code(reclaims.get("4H")),
                "r12": _reclaim_code(reclaims.get("12H")),
            })
        for rows in by_symbol.values():
            rows.sort(key=lambda item: item["t"], reverse=True)
        return by_symbol

    def snapshot(self, *, days: int = 3, bypass_cache: bool = False) -> dict[str, Any]:
        days = max(1, min(7, int(days)))
        mono = time.monotonic()
        if not bypass_cache:
            with self.lock:
                cached = self._cache.get(days)
                if cached is not None and mono - cached[0] < CACHE_TTL_SECONDS:
                    return cached[1]

        now_ms = self._now_ms()
        inst_meta = self._instrument_meta()
        cloud_12h = _read_12h_cloud_directions(self.runtime / "cloud-signals.sqlite3")
        tl_states = (
            self.trendline_breaks.screener_states()
            if self.trendline_breaks is not None and hasattr(self.trendline_breaks, "screener_states")
            else {}
        )
        monday_mr = self._monday_reclaims(now_ms, days)
        pv3_states = (
            self.playbook_v3_alerts.screener_states(now_ms)
            if self.playbook_v3_alerts is not None and hasattr(self.playbook_v3_alerts, "screener_states")
            else {}
        )

        all_symbols = sorted(set(inst_meta) | set(cloud_12h) | set(tl_states) | set(monday_mr) | set(pv3_states))
        items: dict[str, dict[str, Any]] = {}
        c12_ready = 0
        c4_ready = 0
        c1_ready = 0
        tl_active = 0
        mr_events = 0
        pv3_active = 0

        for sym in all_symbols:
            meta = inst_meta.get(sym)
            c12 = int(cloud_12h.get(sym, 0))
            tl_info = tl_states.get(sym) or {}
            c4 = int(tl_info.get("c4", 0))
            c1 = int(tl_info.get("c1", 0))
            tl = tl_info.get("tl")
            mr = monday_mr.get(sym)
            pv3 = pv3_states.get(sym)

            if c12 != 0:
                c12_ready += 1
            if c4 != 0:
                c4_ready += 1
            if c1 != 0:
                c1_ready += 1
            if tl is not None:
                tl_active += 1
            if mr:
                mr_events += len(mr)
            if pv3 is not None:
                pv3_active += 1

            entry: dict[str, Any] = {
                "cat": meta["cat"] if meta else "1",
                "rule": meta["rule"] if meta else "normal",
                "c12": c12,
                "c4": c4,
                "c1": c1,
            }
            if tl is not None:
                entry["tl"] = tl
            if mr:
                entry["mr"] = mr
            if pv3 is not None:
                entry["pv3"] = pv3
            items[sym] = entry

        payload = {
            "schema": "watchlist_screener.v1",
            "now_ms": now_ms,
            "days": days,
            "coverage": {
                "symbols": len(all_symbols),
                "cloud_12h": c12_ready,
                "cloud_4h": c4_ready,
                "cloud_1h": c1_ready,
                "trendlines_active": tl_active,
                "monday_touches": mr_events,
                "playbook_v3": pv3_active,
            },
            "items": items,
        }
        with self.lock:
            self._cache[days] = (mono, payload)
        return payload


def install(app: FastAPI, screener: WatchlistScreener) -> None:
    app.state.watchlist_screener = screener

    @app.get("/api/watchlist-screener")
    def get_watchlist_screener(days: int = Query(3, ge=1, le=7)):
        return screener.snapshot(days=days)
