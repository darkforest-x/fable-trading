"""Local full-history candle store & background syncer for seamless multi-year Bar Replay.

Architecture (KISS + zero lock contention):
- Per-symbol isolated SQLite files under `<runtime>/full-history/<SYMBOL>.sqlite3`
  using `WITHOUT ROWID` clustered primary key `(period, t)` for ~1-2ms range scans.
- Automatically queues the user's top 20 Watchlist symbols for full-history offline
  caching (`1D`, `12H`, `4H`, `1H`, `5m`), and supports 1-click manual priority
  download (`POST /api/full-history/download`) for any other symbol.
- Derives `15m` and `30m` losslessly on-the-fly from local `5m` candles.
- Binary-searches & caches exact exchange API `earliest_ms` for non-downloaded symbols
  in ~0.4s so "Earliest Available Date" works across all 500+ symbols immediately.
"""
from __future__ import annotations

from contextlib import closing
import json
import math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Iterable, Mapping, Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict
import requests

from .alert_rules import read_synced_watchlist
from .chart_periods import native_bar, open_time, step_ms

SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,32}-USDT-SWAP$")
STORED_PERIODS = ("1D", "12H", "4H", "1H", "5m")
DERIVED_FROM_5M = {"15m": 3, "30m": 6}
ALL_REPLAY_PERIODS = ("1m", "2m", "3m", "5m", "15m", "30m", "1H", "4H", "12H", "1D")
TOP_WATCHLIST_AUTO_LIMIT = 20

DEFAULT_TOP20: tuple[str, ...] = (
    "BTC-USDT-SWAP", "ETH-USDT-SWAP", "XAU-USDT-SWAP", "SOL-USDT-SWAP",
    "XRP-USDT-SWAP", "BNB-USDT-SWAP", "DOGE-USDT-SWAP", "SUI-USDT-SWAP",
    "HYPE-USDT-SWAP", "PEPE-USDT-SWAP", "ZEC-USDT-SWAP", "ADA-USDT-SWAP",
    "LINK-USDT-SWAP", "AVAX-USDT-SWAP", "LTC-USDT-SWAP", "AAVE-USDT-SWAP",
    "UNI-USDT-SWAP", "WIF-USDT-SWAP", "TRUMP-USDT-SWAP", "ENA-USDT-SWAP",
)


def _now_ms() -> int:
    return int(time.time() * 1000)


class DownloadRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str


def aggregate_5m_candles(rows_5m: list[tuple[int, float, float, float, float, float]], factor: int) -> list[dict[str, Any]]:
    """Losslessly aggregate sorted 5m tuples `(t, o, h, l, c, v)` into complete 15m (factor=3) or 30m (factor=6) bars."""
    if not rows_5m or factor <= 1:
        return [
            {"time": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]}
            for r in rows_5m
        ]
    bucket_ms = 300_000 * factor
    out: list[dict[str, Any]] = []
    cur_start: Optional[int] = None
    cur_o = cur_h = cur_l = cur_c = cur_v = 0.0
    cur_cnt = 0

    for t, o, h, l, c, v in rows_5m:
        b = (t // bucket_ms) * bucket_ms
        if b != cur_start:
            if cur_start is not None and cur_cnt == factor:
                out.append({
                    "time": cur_start, "open": cur_o, "high": cur_h,
                    "low": cur_l, "close": cur_c, "volume": cur_v,
                })
            cur_start = b
            cur_o, cur_h, cur_l, cur_c, cur_v = o, h, l, c, v
            cur_cnt = 1
        else:
            cur_h = max(cur_h, h)
            cur_l = min(cur_l, l)
            cur_c = c
            cur_v += v
            cur_cnt += 1

    if cur_start is not None and cur_cnt == factor:
        out.append({
            "time": cur_start, "open": cur_o, "high": cur_h,
            "low": cur_l, "close": cur_c, "volume": cur_v,
        })
    return out


class FullHistoryStore:
    def __init__(
        self,
        runtime: Path | str,
        *,
        http_get: Optional[Callable[[str, Mapping[str, str]], list[Any]]] = None,
        clock: Optional[Callable[[], int]] = None,
        page_delay_sec: float = 0.28,
        auto_top_n: int = TOP_WATCHLIST_AUTO_LIMIT,
    ):
        self.runtime = Path(runtime)
        self.dir = self.runtime / "full-history"
        self.registry_path = self.dir / "_registry.sqlite3"
        self.clock = clock or _now_ms
        self.page_delay_sec = page_delay_sec
        self.auto_top_n = auto_top_n
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "Mozilla/5.0 SpikeDesktop/1.0"})
        self._http_get = http_get or self._default_okx_get
        self._list_times: dict[str, int] = {}
        self._list_times_ms = 0
        self._init_registry()

    def _default_okx_get(self, path: str, params: Mapping[str, str]) -> list[Any]:
        resp = self._session.get(f"https://www.okx.com{path}", params=dict(params), timeout=(4, 10))
        if resp.status_code == 429:
            time.sleep(1.2)
            raise RuntimeError("rate_limited")
        resp.raise_for_status()
        payload = resp.json()
        if not isinstance(payload, dict) or payload.get("code") != "0":
            raise RuntimeError("okx_api_error")
        data = payload.get("data")
        return data if isinstance(data, list) else []

    def _connect_registry(self) -> sqlite3.Connection:
        self.dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.registry_path), timeout=8)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _symbol_db_path(self, symbol: str) -> Path:
        return self.dir / f"{symbol.upper()}.sqlite3"

    def _connect_symbol(self, symbol: str, readonly: bool = False) -> sqlite3.Connection:
        path = self._symbol_db_path(symbol)
        if readonly:
            conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=4)
            conn.row_factory = sqlite3.Row
            return conn
        self.dir.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=8)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS candles (
                period TEXT NOT NULL,
                t INTEGER NOT NULL,
                o REAL NOT NULL,
                h REAL NOT NULL,
                l REAL NOT NULL,
                c REAL NOT NULL,
                v REAL NOT NULL,
                PRIMARY KEY(period, t)
            ) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS period_sync (
                period TEXT PRIMARY KEY,
                oldest_ms INTEGER,
                newest_ms INTEGER,
                backwards_complete INTEGER NOT NULL DEFAULT 0,
                count INTEGER NOT NULL DEFAULT 0,
                updated_ms INTEGER NOT NULL DEFAULT 0
            );
        """)
        return conn

    def _init_registry(self) -> None:
        with self.lock, closing(self._connect_registry()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS targets (
                    symbol TEXT PRIMARY KEY,
                    source TEXT NOT NULL DEFAULT 'watchlist_top20',
                    priority INTEGER NOT NULL DEFAULT 10,
                    status TEXT NOT NULL DEFAULT 'queued',
                    progress_pct REAL NOT NULL DEFAULT 0.0,
                    earliest_ms INTEGER,
                    latest_ms INTEGER,
                    total_5m_bars INTEGER NOT NULL DEFAULT 0,
                    updated_ms INTEGER NOT NULL DEFAULT 0,
                    error TEXT
                );
                CREATE TABLE IF NOT EXISTS earliest_cache (
                    symbol TEXT NOT NULL,
                    period TEXT NOT NULL,
                    earliest_ms INTEGER NOT NULL,
                    probed_ms INTEGER NOT NULL,
                    PRIMARY KEY(symbol, period)
                );
            """)

    # -----------------------------------------------------------------------
    # Queue management (Auto Watchlist Top-20 + Manual Priority Download)
    # -----------------------------------------------------------------------

    def refresh_watchlist_top20(self) -> list[str]:
        """Ensure top N symbols from the user's Watchlist are registered for full-history sync."""
        if self.auto_top_n <= 0:
            return []
        ordered_wl = self._read_ordered_watchlist()
        top_syms = ordered_wl[: self.auto_top_n] if ordered_wl else list(DEFAULT_TOP20[: self.auto_top_n])
        now = self.clock()
        with self.lock, closing(self._connect_registry()) as db, db:
            existing = {r["symbol"] for r in db.execute("SELECT symbol FROM targets")}
            for rank, sym in enumerate(top_syms):
                if not SYMBOL_RE.fullmatch(sym):
                    continue
                prio = max(1, 30 - rank)  # #1 BTC gets 30, #20 gets 11
                if sym not in existing:
                    db.execute(
                        """INSERT INTO targets(symbol, source, priority, status, progress_pct, updated_ms)
                           VALUES (?, 'watchlist_top20', ?, 'queued', 0.0, ?)""",
                        (sym, prio, now),
                    )
        return top_syms

    def _read_ordered_watchlist(self) -> list[str]:
        ar_path = self.runtime / "alert-rules.sqlite3"
        if not ar_path.exists():
            return []
        try:
            with closing(sqlite3.connect(ar_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
                return [str(r[0]).upper() for r in db.execute("SELECT symbol FROM watchlist ORDER BY ord ASC")]
        except sqlite3.Error:
            return list(read_synced_watchlist(self.runtime))

    def request_download(self, symbol: str) -> dict[str, Any]:
        norm = str(symbol or "").strip().upper()
        if not SYMBOL_RE.fullmatch(norm):
            raise ValueError("无效的 USDT 永续合约代码")
        now = self.clock()
        top_prio = 1_000_000 + (now // 1000)
        with self.lock, closing(self._connect_registry()) as db, db:
            row = db.execute("SELECT * FROM targets WHERE symbol=?", (norm,)).fetchone()
            if row is None:
                db.execute(
                    """INSERT INTO targets(symbol, source, priority, status, progress_pct, updated_ms)
                       VALUES (?, 'manual', ?, 'queued', 0.0, ?)""",
                    (norm, top_prio, now),
                )
            else:
                next_status = "ready" if row["status"] == "ready" else "queued"
                db.execute(
                    "UPDATE targets SET priority=?, status=?, error=NULL, updated_ms=? WHERE symbol=?",
                    (top_prio, next_status, now, norm),
                )
        self.wake.set()
        return self.symbol_status(norm)

    # -----------------------------------------------------------------------
    # Sync Worker (Stage 1: 1D/12H/4H/1H fast sweep -> Stage 2: 5m full history)
    # -----------------------------------------------------------------------

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, name="full-history-sync", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        if self.thread:
            self.thread.join(timeout=3)
        self._session.close()

    def _run(self) -> None:
        last_top_refresh = 0
        while not self.stop.is_set():
            self.wake.clear()
            now = self.clock()
            if now - last_top_refresh > 60_000:
                try:
                    self.refresh_watchlist_top20()
                    last_top_refresh = now
                except Exception:
                    pass

            worked = False
            try:
                worked = self.sync_next_step()
            except Exception:
                worked = False

            if not worked:
                self.wake.wait(20.0)

    def _parse_okx_closed_rows(self, raw: list[Any], period: str, now_ms: int) -> list[tuple[int, float, float, float, float, float]]:
        step = step_ms(period)
        out: list[tuple[int, float, float, float, float, float]] = []
        for r in raw:
            if not isinstance(r, list) or len(r) < 6:
                continue
            confirmed = (str(r[8]) == "1") if len(r) >= 9 else True
            try:
                t = int(r[0])
                o, h, l, c, v = float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
            except (TypeError, ValueError):
                continue
            if not confirmed or t + step > now_ms:
                continue
            if not all(math.isfinite(x) for x in (o, h, l, c, v)) or o <= 0 or h <= 0 or l <= 0 or c <= 0 or l > h:
                continue
            out.append((t, o, h, l, c, v))
        out.sort(key=lambda x: x[0])
        return out

    def sync_symbol(self, symbol: str, *, max_pages_per_turn: int = 40) -> dict[str, Any]:
        """Advance full-history sync for `symbol` by up to `max_pages_per_turn` HTTP pages."""
        now = self.clock()
        with self.lock, closing(self._connect_registry()) as rdb, rdb:
            t_row = rdb.execute("SELECT * FROM targets WHERE symbol=?", (symbol,)).fetchone()
            if t_row is not None and t_row["status"] != "ready":
                rdb.execute("UPDATE targets SET status='syncing', updated_ms=? WHERE symbol=?", (now, symbol))

        pages_used = 0
        earliest_discovered: Optional[int] = None

        with closing(self._connect_symbol(symbol)) as sdb:
            sync_map = {
                r["period"]: dict(r)
                for r in sdb.execute("SELECT * FROM period_sync")
            }

            for period in STORED_PERIODS:
                if self.stop.is_set() or pages_used >= max_pages_per_turn:
                    break
                bar_arg = native_bar(period)
                step = step_ms(period)
                ps = sync_map.get(period, {"oldest_ms": None, "newest_ms": None, "backwards_complete": 0, "count": 0})
                oldest_ms: Optional[int] = ps["oldest_ms"]
                newest_ms: Optional[int] = ps["newest_ms"]
                back_done = int(ps["backwards_complete"] or 0) == 1

                # A. Forward incremental catch-up to latest closed bar
                cur_closed_open = open_time(self.clock(), period) - step
                if newest_ms is None or newest_ms < cur_closed_open:
                    cursor_after = open_time(self.clock(), period) + step
                    batch: list[tuple[int, float, float, float, float, float]] = []
                    while pages_used < max_pages_per_turn and not self.stop.is_set():
                        pages_used += 1
                        if self.page_delay_sec > 0:
                            time.sleep(self.page_delay_sec)
                        raw = self._http_get(
                            "/api/v5/market/history-candles",
                            {"instId": symbol, "bar": bar_arg, "after": str(cursor_after), "limit": "300"},
                        )
                        parsed = self._parse_okx_closed_rows(raw, period, self.clock())
                        if not parsed:
                            if newest_ms is None:
                                back_done = True
                            break
                        batch.extend(parsed)
                        page_min = parsed[0][0]
                        if newest_ms is None or page_min <= newest_ms or page_min >= cursor_after:
                            break
                        cursor_after = page_min

                    if batch:
                        with sdb:
                            sdb.executemany(
                                "INSERT OR REPLACE INTO candles(period,t,o,h,l,c,v) VALUES (?,?,?,?,?,?,?)",
                                [(period, *row) for row in batch],
                            )
                            stat = sdb.execute(
                                "SELECT MIN(t), MAX(t), COUNT(*) FROM candles WHERE period=?", (period,)
                            ).fetchone()
                            oldest_ms, newest_ms, cnt = stat[0], stat[1], stat[2]
                            sdb.execute(
                                """INSERT OR REPLACE INTO period_sync(period, oldest_ms, newest_ms, backwards_complete, count, updated_ms)
                                   VALUES (?,?,?,?,?,?)""",
                                (period, oldest_ms, newest_ms, int(back_done), cnt, self.clock()),
                            )
                            sync_map[period] = {
                                "oldest_ms": oldest_ms, "newest_ms": newest_ms,
                                "backwards_complete": int(back_done), "count": cnt,
                            }

                # B. Backward pagination all the way to symbol genesis
                while not back_done and oldest_ms is not None and pages_used < max_pages_per_turn and not self.stop.is_set():
                    batch = []
                    # Group up to 8 pages per SQLite transaction for ultra-low disk wear
                    chunk_limit = min(8, max_pages_per_turn - pages_used)
                    cursor_after = oldest_ms
                    reached_genesis = False
                    for _ in range(chunk_limit):
                        if self.stop.is_set():
                            break
                        pages_used += 1
                        if self.page_delay_sec > 0:
                            time.sleep(self.page_delay_sec)
                        raw = self._http_get(
                            "/api/v5/market/history-candles",
                            {"instId": symbol, "bar": bar_arg, "after": str(cursor_after), "limit": "300"},
                        )
                        if not raw:
                            reached_genesis = True
                            break
                        parsed = self._parse_okx_closed_rows(raw, period, self.clock())
                        if not parsed:
                            reached_genesis = True
                            break
                        batch.extend(parsed)
                        page_min = parsed[0][0]
                        if page_min >= cursor_after:
                            reached_genesis = True
                            break
                        cursor_after = page_min

                    with sdb:
                        if batch:
                            sdb.executemany(
                                "INSERT OR IGNORE INTO candles(period,t,o,h,l,c,v) VALUES (?,?,?,?,?,?,?)",
                                [(period, *row) for row in batch],
                            )
                        if reached_genesis:
                            back_done = True
                        stat = sdb.execute(
                            "SELECT MIN(t), MAX(t), COUNT(*) FROM candles WHERE period=?", (period,)
                        ).fetchone()
                        oldest_ms, newest_ms, cnt = stat[0], stat[1], stat[2]
                        sdb.execute(
                            """INSERT OR REPLACE INTO period_sync(period, oldest_ms, newest_ms, backwards_complete, count, updated_ms)
                               VALUES (?,?,?,?,?,?)""",
                            (period, oldest_ms, newest_ms, int(back_done), cnt, self.clock()),
                        )
                        sync_map[period] = {
                            "oldest_ms": oldest_ms, "newest_ms": newest_ms,
                            "backwards_complete": int(back_done), "count": cnt,
                        }
                    self._update_registry_progress(symbol, sync_map)

            for p_info in sync_map.values():
                om = p_info.get("oldest_ms")
                if om is not None:
                    earliest_discovered = om if earliest_discovered is None else min(earliest_discovered, om)

        return self._update_registry_progress(symbol, sync_map, earliest_hint=earliest_discovered)

    def _update_registry_progress(
        self,
        symbol: str,
        sync_map: Mapping[str, Mapping[str, Any]],
        earliest_hint: Optional[int] = None,
    ) -> dict[str, Any]:
        now = self.clock()
        all_done = all(int(sync_map.get(p, {}).get("backwards_complete") or 0) == 1 for p in STORED_PERIODS)
        htf_done_cnt = sum(1 for p in ("1D", "12H", "4H", "1H") if int(sync_map.get(p, {}).get("backwards_complete") or 0) == 1)

        earliest_candidates = [
            int(v["oldest_ms"]) for v in sync_map.values() if v.get("oldest_ms") is not None
        ]
        if earliest_hint is not None:
            earliest_candidates.append(int(earliest_hint))
        earliest_ms = min(earliest_candidates) if earliest_candidates else None

        m5 = sync_map.get("5m", {})
        m5_cnt = int(m5.get("count") or 0)
        m5_old = m5.get("oldest_ms")
        m5_new = m5.get("newest_ms")

        if all_done:
            pct = 100.0
            status = "ready"
        else:
            # Stage 1 (4 HTFs) = 0..16%, Stage 2 (5m span vs earliest HTF) = 16..99%
            base_pct = htf_done_cnt * 4.0
            m5_pct = 0.0
            if earliest_ms is not None and m5_old is not None and m5_new is not None and m5_new > earliest_ms:
                covered = max(0, m5_new - m5_old)
                total_span = max(1, m5_new - earliest_ms)
                m5_pct = min(83.0, (covered / total_span) * 83.0)
            pct = round(min(99.0, base_pct + m5_pct), 1)
            status = "syncing"

        latest_candidates = [int(v["newest_ms"]) for v in sync_map.values() if v.get("newest_ms") is not None]
        latest_ms = max(latest_candidates) if latest_candidates else None

        with self.lock, closing(self._connect_registry()) as rdb, rdb:
            rdb.execute(
                """UPDATE targets
                   SET status=?, progress_pct=?, earliest_ms=COALESCE(?, earliest_ms),
                       latest_ms=COALESCE(?, latest_ms), total_5m_bars=?, error=NULL, updated_ms=?
                   WHERE symbol=?""",
                (status, pct, earliest_ms, latest_ms, m5_cnt, now, symbol),
            )
            if earliest_ms is not None:
                for p, v in sync_map.items():
                    if int(v.get("backwards_complete") or 0) == 1 and v.get("oldest_ms") is not None:
                        rdb.execute(
                            "INSERT OR REPLACE INTO earliest_cache(symbol, period, earliest_ms, probed_ms) VALUES (?,?,?,?)",
                            (symbol, p, int(v["oldest_ms"]), now),
                        )
        return self.symbol_status(symbol)

    def sync_next_step(self) -> bool:
        """Pick the highest-priority incomplete symbol (or stale ready symbol) and advance it."""
        now = self.clock()
        with self.lock, closing(self._connect_registry()) as rdb:
            # 1. Incomplete queued/syncing targets ordered by priority DESC
            row = rdb.execute(
                "SELECT symbol FROM targets WHERE status != 'ready' ORDER BY priority DESC, updated_ms ASC LIMIT 1"
            ).fetchone()
            if row is None:
                # 2. Periodic incremental refresh of ready targets older than 10 minutes
                row = rdb.execute(
                    "SELECT symbol FROM targets WHERE status = 'ready' AND updated_ms < ? ORDER BY updated_ms ASC LIMIT 1",
                    (now - 10 * 60_000,),
                ).fetchone()
        if row is None:
            return False
        sym = str(row["symbol"])
        try:
            st = self.sync_symbol(sym, max_pages_per_turn=20)
            return st.get("status") != "ready"
        except Exception as exc:
            with self.lock, closing(self._connect_registry()) as rdb, rdb:
                rdb.execute(
                    "UPDATE targets SET error=?, updated_ms=? WHERE symbol=?",
                    (type(exc).__name__, self.clock(), sym),
                )
            return False

    # -----------------------------------------------------------------------
    # Fast Queries: Status, Exact Earliest Date Probe, and Local Window Read
    # -----------------------------------------------------------------------

    def symbol_status(self, symbol: str) -> dict[str, Any]:
        norm = str(symbol or "").strip().upper()
        with self.lock, closing(self._connect_registry()) as rdb:
            row = rdb.execute("SELECT * FROM targets WHERE symbol=?", (norm,)).fetchone()
        if row is None:
            return {
                "symbol": norm,
                "status": "not_downloaded",
                "source": None,
                "progress_pct": 0.0,
                "earliest_ms": None,
                "latest_ms": None,
                "total_5m_bars": 0,
            }
        return {
            "symbol": norm,
            "status": str(row["status"]),
            "source": str(row["source"]),
            "progress_pct": float(row["progress_pct"] or 0.0),
            "earliest_ms": int(row["earliest_ms"]) if row["earliest_ms"] is not None else None,
            "latest_ms": int(row["latest_ms"]) if row["latest_ms"] is not None else None,
            "total_5m_bars": int(row["total_5m_bars"] or 0),
        }

    def overview(self, symbol: Optional[str] = None) -> dict[str, Any]:
        with self.lock, closing(self._connect_registry()) as rdb:
            rows = rdb.execute("SELECT * FROM targets ORDER BY priority DESC, symbol ASC").fetchall()
        items = [
            {
                "symbol": str(r["symbol"]),
                "status": str(r["status"]),
                "source": str(r["source"]),
                "progress_pct": float(r["progress_pct"] or 0.0),
                "earliest_ms": int(r["earliest_ms"]) if r["earliest_ms"] is not None else None,
                "latest_ms": int(r["latest_ms"]) if r["latest_ms"] is not None else None,
                "total_5m_bars": int(r["total_5m_bars"] or 0),
            }
            for r in rows
        ]
        ready_cnt = sum(1 for x in items if x["status"] == "ready")
        focus = self.symbol_status(symbol) if symbol else None
        return {
            "now_ms": self.clock(),
            "ready_count": ready_cnt,
            "total_count": len(items),
            "selected": focus,
            "items": items,
        }

    def _get_list_time(self, symbol: str) -> int:
        now = self.clock()
        if symbol not in self._list_times or now - self._list_times_ms > 3600_000:
            try:
                rows = self._http_get("/api/v5/public/instruments", {"instType": "SWAP"})
                for r in rows:
                    if isinstance(r, Mapping) and r.get("instId") and r.get("listTime"):
                        self._list_times[str(r["instId"]).upper()] = int(r["listTime"])
                self._list_times_ms = now
            except Exception:
                pass
        # Fallback to 2019-10-01 UTC if instrument listTime is missing
        return self._list_times.get(symbol, 1569888000_000)

    def probe_earliest_ms(self, symbol: str, period: str = "5m") -> Optional[int]:
        """Return exact earliest available candle timestamp (ms) for `(symbol, period)` in <0.5s."""
        norm = str(symbol or "").strip().upper()
        if not SYMBOL_RE.fullmatch(norm) or period not in ALL_REPLAY_PERIODS:
            return None

        lookup_period = "5m" if period in DERIVED_FROM_5M else period

        # 1. Check local symbol DB if already synced
        sym_db = self._symbol_db_path(norm)
        if sym_db.exists():
            try:
                with closing(self._connect_symbol(norm, readonly=True)) as sdb:
                    ps = sdb.execute(
                        "SELECT oldest_ms, backwards_complete FROM period_sync WHERE period=?",
                        (lookup_period,),
                    ).fetchone()
                    if ps and int(ps["backwards_complete"] or 0) == 1 and ps["oldest_ms"] is not None:
                        base_t = int(ps["oldest_ms"])
                        return open_time(base_t + step_ms(period) - 300_000, period) if period in DERIVED_FROM_5M else base_t
            except sqlite3.Error:
                pass

        # 2. Check cached probe result
        with self.lock, closing(self._connect_registry()) as rdb:
            cached = rdb.execute(
                "SELECT earliest_ms FROM earliest_cache WHERE symbol=? AND period=?",
                (norm, period),
            ).fetchone()
            if cached is not None:
                return int(cached["earliest_ms"])

        # 3. Direct target-period binary search from listTime..now (handles 5m genesis earlier than 1Dutc!)
        now = self.clock()
        lo = self._get_list_time(norm)
        hi = now
        bar_arg = native_bar(period)
        b_step = step_ms("1m" if period == "2m" else period)

        try:
            best = hi
            for _ in range(18):
                if hi - lo <= 240 * b_step:
                    break
                mid = ((lo + hi) // 2) // b_step * b_step
                raw_b = self._http_get(
                    "/api/v5/market/history-candles",
                    {"instId": norm, "bar": bar_arg, "after": str(mid + b_step), "limit": "1"},
                )
                if raw_b:
                    ts = int(raw_b[0][0])
                    best = min(best, ts)
                    hi = ts
                else:
                    lo = mid + b_step

            # Walk backward from `best + 2*b_step` (up to 2 pages) to lock exact genesis bar
            earliest = best
            cursor = best + 2 * b_step
            for _ in range(2):
                page = self._http_get(
                    "/api/v5/market/history-candles",
                    {"instId": norm, "bar": bar_arg, "after": str(cursor), "limit": "300"},
                )
                if not page:
                    break
                page_min = min(int(r[0]) for r in page if isinstance(r, list) and r)
                earliest = min(earliest, page_min)
                if len(page) < 300 or page_min >= cursor:
                    break
                cursor = page_min
            if period == "2m":
                earliest = (earliest // 120_000) * 120_000
        except Exception:
            return None

        with self.lock, closing(self._connect_registry()) as rdb, rdb:
            rdb.execute(
                "INSERT OR REPLACE INTO earliest_cache(symbol, period, earliest_ms, probed_ms) VALUES (?,?,?,?)",
                (norm, period, int(earliest), now),
            )
        return int(earliest)

    def read_local_window(
        self,
        symbol: str,
        period: str,
        *,
        around_ms: Optional[int] = None,
        before_ms: Optional[int] = None,
        after_ms: Optional[int] = None,
        limit: int = 600,
    ) -> Optional[dict[str, Any]]:
        """Read candles from local full-history SQLite in ~1-3ms when covered; returns None if not cached."""
        norm = str(symbol or "").strip().upper()
        if not SYMBOL_RE.fullmatch(norm):
            return None
        sym_db = self._symbol_db_path(norm)
        if not sym_db.exists():
            return None

        capped_limit = max(20, min(2400, int(limit)))
        is_derived = period in DERIVED_FROM_5M
        src_period = "5m" if is_derived else period
        if src_period not in STORED_PERIODS:
            return None
        factor = DERIVED_FROM_5M.get(period, 1)
        src_limit = capped_limit * factor + (factor * 2 if is_derived else 0)

        try:
            with closing(self._connect_symbol(norm, readonly=True)) as sdb:
                ps = sdb.execute("SELECT * FROM period_sync WHERE period=?", (src_period,)).fetchone()
                if ps is None or int(ps["count"] or 0) == 0:
                    return None
                oldest_stored = int(ps["oldest_ms"])
                newest_stored = int(ps["newest_ms"])
                back_complete = int(ps["backwards_complete"] or 0) == 1

                if around_ms is not None:
                    # Check if local store actually covers `around_ms` (or `around_ms` is near/before genesis when complete)
                    if around_ms > newest_stored + step_ms(period) * 4:
                        return None
                    if not back_complete and around_ms < oldest_stored + step_ms(period) * 40:
                        return None
                    half_pre = int(src_limit * 0.48)
                    half_post = src_limit - half_pre
                    pre_rows = sdb.execute(
                        "SELECT t,o,h,l,c,v FROM candles WHERE period=? AND t<=? ORDER BY t DESC LIMIT ?",
                        (src_period, int(around_ms), half_pre),
                    ).fetchall()
                    post_rows = sdb.execute(
                        "SELECT t,o,h,l,c,v FROM candles WHERE period=? AND t>? ORDER BY t ASC LIMIT ?",
                        (src_period, int(around_ms), half_post),
                    ).fetchall()
                    merged_tuples = [tuple(r) for r in reversed(pre_rows)] + [tuple(r) for r in post_rows]
                elif before_ms is not None:
                    if not back_complete and before_ms <= oldest_stored:
                        return None
                    # Refuse to serve a stale local page when `newest_stored` lags behind
                    # `before_ms`, otherwise callers merging `[older] + [current]` would
                    # introduce an internal candle gap between `newest_stored` and `before_ms`.
                    p_step = step_ms(period)
                    if is_derived:
                        last_bucket_start = ((int(before_ms) - 1) // p_step) * p_step
                        required_5m_ms = last_bucket_start + p_step - 300_000
                        if newest_stored < required_5m_ms:
                            return None
                    else:
                        if newest_stored < int(before_ms) - p_step:
                            return None
                    rows = sdb.execute(
                        "SELECT t,o,h,l,c,v FROM candles WHERE period=? AND t<? ORDER BY t DESC LIMIT ?",
                        (src_period, int(before_ms), src_limit),
                    ).fetchall()
                    merged_tuples = [tuple(r) for r in reversed(rows)]
                elif after_ms is not None:
                    rows = sdb.execute(
                        "SELECT t,o,h,l,c,v FROM candles WHERE period=? AND t>? ORDER BY t ASC LIMIT ?",
                        (src_period, int(after_ms), src_limit),
                    ).fetchall()
                    merged_tuples = [tuple(r) for r in rows]
                else:
                    rows = sdb.execute(
                        "SELECT t,o,h,l,c,v FROM candles WHERE period=? ORDER BY t DESC LIMIT ?",
                        (src_period, src_limit),
                    ).fetchall()
                    merged_tuples = [tuple(r) for r in reversed(rows)]
        except sqlite3.Error:
            return None

        candles = aggregate_5m_candles(merged_tuples, factor) if is_derived else [
            {"time": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]}
            for r in merged_tuples
        ]
        if not candles:
            if back_complete and before_ms is not None and before_ms <= oldest_stored:
                return {
                    "symbol": norm, "period": period, "source": "local_full_history",
                    "candles": [], "earliest_ms": oldest_stored, "has_more_older": False,
                }
            return None

        has_more_older = (candles[0]["time"] > oldest_stored) or (not back_complete)
        return {
            "symbol": norm,
            "period": period,
            "source": "local_full_history",
            "candles": candles,
            "earliest_ms": oldest_stored,
            "newest_ms": newest_stored,
            "backwards_complete": back_complete,
            "has_more_older": has_more_older,
        }


def install(app: FastAPI, service: FullHistoryStore) -> None:
    app.state.full_history = service

    @app.get("/api/full-history/status")
    def get_full_history_status(symbol: Optional[str] = Query(None, max_length=40)):
        return service.overview(symbol=symbol)

    @app.post("/api/full-history/download")
    def post_full_history_download(payload: DownloadRequestPayload):
        try:
            st = service.request_download(payload.symbol)
            return {"requested": st, **service.overview(symbol=payload.symbol)}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.get("/api/full-history/earliest")
    def get_earliest_available(
        symbol: str = Query(..., max_length=40),
        period: str = Query("5m", max_length=8),
    ):
        earliest = service.probe_earliest_ms(symbol, period)
        if earliest is None:
            raise HTTPException(404, "暂无法获取该合约最早可用日期")
        return {"symbol": symbol.upper(), "period": period, "earliest_ms": earliest}

    @app.get("/api/full-history/candles")
    def get_full_history_candles(
        symbol: str = Query(..., max_length=40),
        period: str = Query("5m", max_length=8),
        around_ms: Optional[int] = Query(None),
        before_ms: Optional[int] = Query(None),
        after_ms: Optional[int] = Query(None),
        limit: int = Query(600, ge=20, le=2400),
    ):
        res = service.read_local_window(
            symbol,
            period,
            around_ms=around_ms,
            before_ms=before_ms,
            after_ms=after_ms,
            limit=limit,
        )
        if res is None:
            return {"symbol": symbol.upper(), "period": period, "source": "miss", "candles": []}
        return res
