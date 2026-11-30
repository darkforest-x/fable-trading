"""Read-only HTTP server for ~/spike-journal/dist + `/api/candles` relay (127.0.0.1:8792).

Provides:
- Static file serving for `~/spike-journal/dist`
- Read-only `GET /api/candles?instId=...&bar=...&entry_ms=...&exit_ms=...`
  which fetches real historical OHLCV from OKX (`/api/v5/market/candles` & `history-candles`),
  computes EMA20 and EMA60, and caches permanently under `~/spike-journal/cache/candles/`.
"""
from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlencode, urlparse
import urllib.request

BAR_STEPS_MS = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "1H": 3_600_000,
    "4H": 14_400_000,
}

INST_RE = re.compile(r"^[A-Z0-9-]{3,40}$")


def choose_default_bar(entry_ms: int, exit_ms: int) -> str:
    dur = max(0, exit_ms - entry_ms)
    if dur <= 45 * 60_000:
        return "1m"
    if dur <= 4 * 3600_000:
        return "5m"
    if dur <= 20 * 3600_000:
        return "15m"
    if dur <= 96 * 3600_000:
        return "1H"
    return "4H"


def _compute_emas(candles: list[dict[str, float]]) -> None:
    k20 = 2.0 / 21.0
    k60 = 2.0 / 61.0
    e20: float | None = None
    e60: float | None = None
    for c in candles:
        px = c["close"]
        e20 = px if e20 is None else (px * k20 + e20 * (1.0 - k20))
        e60 = px if e60 is None else (px * k60 + e60 * (1.0 - k60))
        c["ema20"] = e20
        c["ema60"] = e60


def fetch_monday_and_monthly_levels(inst_id: str, ts_ms: int, cache_dir: Path) -> dict[str, object]:
    """Fetch or compute New York Monday Range and Month First Week Range levels."""
    try:
        from yoyo.monitor.monday_fib import week_window
        from yoyo.monitor.month_first_week_1618 import month_window
        w = week_window(ts_ms)
        m = month_window(ts_ms)
    except Exception:
        return {"monday": None, "monthly": None}

    levels_cache_dir = cache_dir.parent / "levels"
    levels_cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = levels_cache_dir / f"levels_{inst_id}_{w['week']}_{m['month']}.json"
    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("monday"):
                return data
        except Exception:
            pass

    mon_res = None
    try:
        url_mon = f"https://www.okx.com/api/v5/market/history-candles?instId={inst_id}&bar=1H&after={w['end'] + 3600000}&limit=35"
        req = urllib.request.Request(url_mon, headers={"User-Agent": "SpikeJournal/4.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read()).get("data", [])
        mon_bars = [r for r in data if w["start"] <= int(r[0]) < w["end"]]
        if mon_bars:
            h = max(float(r[2]) for r in mon_bars)
            l = min(float(r[3]) for r in mon_bars)
            span = h - l
            mon_res = {
                "week": w["week"],
                "high": round(h, 4),
                "low": round(l, 4),
                "mid": round((h + l) / 2.0, 4),
                "upper": round(h + 0.618 * span, 4),
                "lower": round(l - 0.618 * span, 4),
            }
    except Exception:
        pass

    month_res = None
    try:
        url_month = f"https://www.okx.com/api/v5/market/history-candles?instId={inst_id}&bar=4H&after={m['ready_ms'] + 3600000}&limit=55"
        req = urllib.request.Request(url_month, headers={"User-Agent": "SpikeJournal/4.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read()).get("data", [])
        m_bars = [r for r in data if m["start_ms"] <= int(r[0]) < m["ready_ms"]]
        if m_bars:
            h = max(float(r[2]) for r in m_bars)
            l = min(float(r[3]) for r in m_bars)
            span = h - l
            month_res = {
                "month": m["month"],
                "high": round(h, 4),
                "low": round(l, 4),
                "mid": round((h + l) / 2.0, 4),
                "upper": round(h + 0.618 * span, 4),
                "lower": round(l - 0.618 * span, 4),
            }
    except Exception:
        pass

    result = {"monday": mon_res, "monthly": month_res}
    if mon_res or month_res:
        cache_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def fetch_tv_candles(
    inst_id: str,
    bar: str,
    entry_ms: int,
    exit_ms: int,
    cache_dir: Path,
) -> dict[str, object]:
    levels = fetch_monday_and_monthly_levels(inst_id, entry_ms, cache_dir)
    if not INST_RE.fullmatch(inst_id):
        raise ValueError("Invalid instId")
    if bar == "auto" or bar not in BAR_STEPS_MS:
        bar = choose_default_bar(entry_ms, exit_ms)
    step_ms = BAR_STEPS_MS[bar]

    start_ms = entry_ms - 85 * step_ms
    end_ms = max(exit_ms, entry_ms + 4 * step_ms) + 28 * step_ms
    bucket = end_ms // step_ms

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"tv_{inst_id}_{bar}_{bucket}.json"
    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("candles"):
                data["levels"] = levels
                return data
        except Exception:
            pass

    by_time: dict[int, dict[str, float]] = {}
    for endpoint in ("candles", "history-candles"):
        cursor = end_ms
        for _ in range(2):
            try:
                params = {
                    "instId": inst_id,
                    "bar": bar,
                    "after": str(cursor),
                    "limit": "100",
                }
                url = f"https://www.okx.com/api/v5/market/{endpoint}?" + urlencode(params)
                req = urllib.request.Request(url, headers={"User-Agent": "SpikeJournal/4.0"})
                with urllib.request.urlopen(req, timeout=7) as resp:
                    body = json.loads(resp.read())
                rows = body.get("data") or []
                if not rows:
                    break
                for r in rows:
                    t_ms = int(r[0])
                    if t_ms > end_ms:
                        continue
                    t_sec = t_ms // 1000
                    by_time[t_sec] = {
                        "time": t_sec,
                        "open": float(r[1]),
                        "high": float(r[2]),
                        "low": float(r[3]),
                        "close": float(r[4]),
                        "volume": float(r[5] or 0.0),
                    }
                oldest_ms = int(rows[-1][0])
                if oldest_ms <= start_ms or len(rows) < 100:
                    break
                cursor = oldest_ms
            except Exception:
                break
        if len(by_time) >= 15:
            break

    candles = [by_time[k] for k in sorted(by_time.keys())]
    if candles:
        _compute_emas(candles)
        result = {
            "instId": inst_id,
            "bar": bar,
            "step_sec": step_ms // 1000,
            "candles": candles,
            "levels": levels,
        }
        cache_file.write_text(json.dumps(result), encoding="utf-8")
        return result

    return {"instId": inst_id, "bar": bar, "step_sec": step_ms // 1000, "candles": [], "levels": levels}


_SYNC_LOCK = threading.Lock()
_LAST_SYNC_RESULT: dict[str, Any] = {"status": "idle", "message": "尚未触发同步"}


def _perform_sync() -> dict[str, Any]:
    global _LAST_SYNC_RESULT
    if not _SYNC_LOCK.acquire(blocking=False):
        return {"status": "busy", "message": "已有同步任务正在进行中，请稍候"}
    try:
        from yoyo.journal_blog.__main__ import build_journal_blog

        res_meta = build_journal_blog()
        res = {
            "status": "ok",
            "message": "实盘交割与复盘已成功同步并重新构建",
            "total_trades": res_meta.get("total_closed_trades"),
            "daily_posts": res_meta.get("daily_posts_count"),
            "sync_time": datetime.now(timezone.utc).isoformat(),
        }
        _LAST_SYNC_RESULT = res
        return res
    except Exception as exc:
        res = {"status": "error", "message": str(exc)}
        _LAST_SYNC_RESULT = res
        return res
    finally:
        _SYNC_LOCK.release()


class JournalStaticHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".html": "text/html; charset=utf-8",
        ".svg": "image/svg+xml",
        ".json": "application/json; charset=utf-8",
        ".xml": "application/rss+xml; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
    }

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/sync":
            self._handle_sync()
            return
        self.send_error(404, "Not Found")

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/candles":
            self._handle_candles(parsed.query)
            return
        if parsed.path == "/api/sync":
            self._handle_sync()
            return
        super().do_GET()

    def _handle_sync(self) -> None:
        res = _perform_sync()
        raw_bytes = json.dumps(res, ensure_ascii=False).encode("utf-8")
        status_code = 200 if res.get("status") in ("ok", "busy") else 500
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw_bytes)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(raw_bytes)

    def _handle_candles(self, query_str: str) -> None:
        try:
            qs = parse_qs(query_str)
            inst_id = (qs.get("instId", [""])[0] or "").strip().upper()
            if inst_id and not inst_id.endswith("-SWAP"):
                inst_id = f"{inst_id}-SWAP"
            bar = (qs.get("bar", ["auto"])[0] or "auto").strip()
            entry_ms = int(float(qs.get("entry_ms", ["0"])[0]))
            exit_ms = int(float(qs.get("exit_ms", ["0"])[0]))
            if entry_ms <= 0 or exit_ms <= 0:
                raise ValueError("Missing entry_ms or exit_ms")
            cache_dir = Path(self.directory).parent / "cache" / "candles"
            payload = fetch_tv_candles(inst_id, bar, entry_ms, exit_ms, cache_dir)
            raw_bytes = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.end_headers()
            self.wfile.write(raw_bytes)
        except Exception as exc:
            err_bytes = json.dumps({"error": str(exc), "candles": []}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(err_bytes)))
            self.end_headers()
            self.wfile.write(err_bytes)

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cache-Control", "public, max-age=60")
        super().end_headers()

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve ~/spike-journal/dist + /api/candles on loopback.")
    parser.add_argument(
        "--dist",
        type=Path,
        default=Path.home() / "spike-journal" / "dist",
        help="Static dist directory",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8792)
    args = parser.parse_args()
    dist_dir = args.dist.expanduser().resolve()
    dist_dir.mkdir(parents=True, exist_ok=True)
    handler = partial(JournalStaticHandler, directory=str(dist_dir))
    httpd = ThreadingHTTPServer((args.host, args.port), handler)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
