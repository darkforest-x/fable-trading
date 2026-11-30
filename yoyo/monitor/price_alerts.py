"""Custom K-line price alerts with 24h quote monitoring and Telegram/Bark push."""
from __future__ import annotations

import math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Mapping, Optional

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict
import requests

from .bark import SERVER as BARK_SERVER, credentials as bark_credentials
from .telegram import credentials as tg_credentials

SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,32}-USDT-SWAP$")


def _now_ms() -> int:
    return int(time.time() * 1000)


class CreateAlertPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str
    target_price: float
    reference_price: Optional[float] = None
    direction: Optional[str] = None
    note: Optional[str] = ""


class UpdateAlertPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_price: Optional[float] = None
    reference_price: Optional[float] = None
    direction: Optional[str] = None
    note: Optional[str] = None
    enabled: Optional[bool] = None


class PriceAlertService:
    def __init__(self, runtime: Path | str, *, quotes_fn: Optional[Callable[[], Mapping[str, Any]]] = None,
                 sender: Any = None):
        self.runtime = Path(runtime)
        self.database = self.runtime / "price-alerts.sqlite3"
        self.quotes_fn = quotes_fn
        self.sender = sender
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.db: Optional[sqlite3.Connection] = None
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        with self.lock:
            if self.db is None:
                self.runtime.mkdir(parents=True, exist_ok=True)
                self.db = sqlite3.connect(str(self.database), timeout=10, check_same_thread=False)
                self.db.row_factory = sqlite3.Row
                self.db.execute("PRAGMA journal_mode=WAL")
                self.db.executescript("""
                    CREATE TABLE IF NOT EXISTS price_alerts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        symbol TEXT NOT NULL,
                        target_price REAL NOT NULL,
                        direction TEXT NOT NULL,
                        note TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'active',
                        created_ms INTEGER NOT NULL,
                        triggered_ms INTEGER,
                        triggered_price REAL
                    );
                    CREATE INDEX IF NOT EXISTS idx_price_alerts_status
                        ON price_alerts(status, symbol, created_ms DESC);
                """)
                self.db.commit()
            return self.db

    def _init_db(self) -> None:
        self._conn()

    @staticmethod
    def _row_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "symbol": str(row["symbol"]),
            "target_price": float(row["target_price"]),
            "direction": str(row["direction"]),
            "note": str(row["note"] or ""),
            "status": str(row["status"]),
            "created_ms": int(row["created_ms"]),
            "triggered_ms": int(row["triggered_ms"]) if row["triggered_ms"] is not None else None,
            "triggered_price": float(row["triggered_price"]) if row["triggered_price"] is not None else None,
        }

    def _infer_direction(self, symbol: str, target_price: float,
                         reference_price: Optional[float], explicit: Optional[str]) -> str:
        if explicit in ("above", "below"):
            return explicit
        ref = reference_price
        if (ref is None or not math.isfinite(ref) or ref <= 0) and callable(self.quotes_fn):
            try:
                quote = (self.quotes_fn() or {}).get(symbol)
                if isinstance(quote, Mapping) and quote.get("price"):
                    ref = float(quote["price"])
            except Exception:
                ref = None
        if ref is not None and math.isfinite(ref) and ref > 0:
            return "above" if target_price >= ref else "below"
        return "above"

    def list_alerts(self, symbol: Optional[str] = None) -> dict[str, Any]:
        norm_symbol = symbol.strip().upper() if symbol else None
        if norm_symbol and not SYMBOL_RE.fullmatch(norm_symbol):
            raise ValueError("合约代码无效")
        conn = self._conn()
        with self.lock:
            if norm_symbol:
                active_rows = conn.execute(
                    "SELECT * FROM price_alerts WHERE status IN ('active','paused') AND symbol=? ORDER BY created_ms DESC, id DESC",
                    (norm_symbol,),
                ).fetchall()
                triggered_rows = conn.execute(
                    "SELECT * FROM price_alerts WHERE status='triggered' AND symbol=? ORDER BY triggered_ms DESC, id DESC LIMIT 30",
                    (norm_symbol,),
                ).fetchall()
            else:
                active_rows = conn.execute(
                    "SELECT * FROM price_alerts WHERE status IN ('active','paused') ORDER BY created_ms DESC, id DESC LIMIT 200"
                ).fetchall()
                triggered_rows = conn.execute(
                    "SELECT * FROM price_alerts WHERE status='triggered' ORDER BY triggered_ms DESC, id DESC LIMIT 40"
                ).fetchall()
            total_active = conn.execute(
                "SELECT COUNT(*) FROM price_alerts WHERE status='active'"
            ).fetchone()[0]
        items = [self._row_dict(r) for r in [*active_rows, *triggered_rows]]
        return {
            "now_ms": _now_ms(),
            "active_count": int(total_active),
            "items": items,
        }

    def create_alert(self, symbol: str, target_price: float, *,
                     reference_price: Optional[float] = None,
                     direction: Optional[str] = None,
                     note: str = "") -> dict[str, Any]:
        norm = str(symbol or "").strip().upper()
        if not SYMBOL_RE.fullmatch(norm):
            raise ValueError("合约代码无效")
        if not isinstance(target_price, (int, float)) or isinstance(target_price, bool) or not math.isfinite(target_price) or target_price <= 0:
            raise ValueError("警报价格无效")
        dir_val = self._infer_direction(norm, float(target_price), reference_price, direction)
        clean_note = str(note or "").strip()[:80]
        now = _now_ms()
        conn = self._conn()
        with self.lock, conn:
            cursor = conn.execute(
                """INSERT INTO price_alerts(symbol, target_price, direction, note, status, created_ms)
                   VALUES (?, ?, ?, ?, 'active', ?)""",
                (norm, float(target_price), dir_val, clean_note, now),
            )
            row = conn.execute("SELECT * FROM price_alerts WHERE id=?", (cursor.lastrowid,)).fetchone()
        return self._row_dict(row)

    def update_alert(self, alert_id: int, target_price: Optional[float] = None, *,
                     reference_price: Optional[float] = None,
                     direction: Optional[str] = None,
                     note: Optional[str] = None,
                     enabled: Optional[bool] = None) -> dict[str, Any]:
        conn = self._conn()
        with self.lock, conn:
            existing = conn.execute("SELECT * FROM price_alerts WHERE id=?", (int(alert_id),)).fetchone()
            if existing is None:
                raise KeyError("未找到该价格警报")
            symbol = str(existing["symbol"])
            next_price = float(existing["target_price"]) if target_price is None else target_price
            if not isinstance(next_price, (int, float)) or isinstance(next_price, bool) or not math.isfinite(next_price) or next_price <= 0:
                raise ValueError("警报价格无效")
            dir_val = str(existing["direction"]) if (target_price is None and direction is None) else self._infer_direction(symbol, float(next_price), reference_price, direction)
            next_note = str(existing["note"] if note is None else note).strip()[:80]
            if enabled is False:
                next_status = "paused"
            elif enabled is True or target_price is not None:
                next_status = "active"
            else:
                next_status = str(existing["status"])
            conn.execute(
                """UPDATE price_alerts
                   SET target_price=?, direction=?, note=?, status=?, triggered_ms=NULL, triggered_price=NULL
                   WHERE id=?""",
                (float(next_price), dir_val, next_note, next_status, int(alert_id)),
            )
            row = conn.execute("SELECT * FROM price_alerts WHERE id=?", (int(alert_id),)).fetchone()
        return self._row_dict(row)

    def delete_alert(self, alert_id: int) -> bool:
        conn = self._conn()
        with self.lock, conn:
            cur = conn.execute("DELETE FROM price_alerts WHERE id=?", (int(alert_id),))
            return cur.rowcount > 0

    def evaluate_quotes(self, quotes: Optional[Mapping[str, Any]] = None) -> list[dict[str, Any]]:
        source = quotes if quotes is not None else (self.quotes_fn() if callable(self.quotes_fn) else {})
        if not source:
            return []
        conn = self._conn()
        with self.lock:
            active = conn.execute("SELECT * FROM price_alerts WHERE status='active'").fetchall()
        if not active:
            return []
        now = _now_ms()
        triggered: list[dict[str, Any]] = []
        for row in active:
            symbol = str(row["symbol"])
            quote = source.get(symbol)
            if not isinstance(quote, Mapping):
                continue
            price = quote.get("price")
            if not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
                continue
            high = float(quote.get("high") or price)
            low = float(quote.get("low") or price)
            target = float(row["target_price"])
            direction = str(row["direction"])
            hit = (high >= target) if direction == "above" else (low <= target)
            if not hit:
                continue
            with self.lock, conn:
                cur = conn.execute(
                    """UPDATE price_alerts
                       SET status='triggered', triggered_ms=?, triggered_price=?
                       WHERE id=? AND status='active'""",
                    (now, float(price), int(row["id"])),
                )
                if cur.rowcount == 0:
                    continue
                updated = conn.execute("SELECT * FROM price_alerts WHERE id=?", (int(row["id"]),)).fetchone()
            item = self._row_dict(updated)
            triggered.append(item)
            self._push_notification(item)
        return triggered

    def _push_notification(self, alert: Mapping[str, Any]) -> None:
        coin = str(alert["symbol"]).removesuffix("-USDT-SWAP")
        direction = "上穿" if alert.get("direction") == "above" else "下穿"
        target = float(alert["target_price"])
        current = float(alert.get("triggered_price") or target)
        note = str(alert.get("note") or "").strip()
        title = f"⏰ 价格警报 · {coin} {direction} {target:g}"
        body = f"{coin} 现价 {current:g} 已触达目标警报价 {target:g}" + (f" · {note}" if note else "")
        post = self.sender or requests.post
        tg = tg_credentials()
        if tg:
            token, chat_id = tg
            try:
                post(f"https://api.telegram.org/bot{token}/sendMessage",
                     json={"chat_id": chat_id, "text": f"{title}\n{body}"}, timeout=6)
            except Exception:
                pass
        bark_key = bark_credentials(self.runtime / "monday-fib") or bark_credentials(self.runtime)
        if bark_key:
            try:
                post(f"{BARK_SERVER}/push",
                     json={"device_key": bark_key, "title": title, "body": body,
                           "level": "timeSensitive", "sound": "healthnotification", "isArchive": "1"},
                     timeout=6)
            except Exception:
                pass
        from .alert_rules import record_alert_trigger
        dir_txt = "涨破" if alert.get("direction") == "above" else "跌破"
        record_alert_trigger(
            self.runtime,
            dedup_key=f"price:{alert.get('id')}:{alert.get('triggered_ms')}",
            category="price",
            rule_id="price_alert",
            rule_title="单币价格报警",
            symbol=str(alert["symbol"]),
            timeframe="",
            direction="long" if alert.get("direction") == "above" else "short",
            summary=f"{dir_txt} {target:g}" + (f" · {note}" if note else ""),
            price=current,
            level=target,
            event_ms=int(alert.get("triggered_ms") or _now_ms()),
        )

    def _run(self) -> None:
        while not self.stop.is_set():
            try:
                self.evaluate_quotes()
            except Exception:
                pass
            self.stop.wait(1.0)

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, name="price-alerts", daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=2)
        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None


def install(app: FastAPI, service: PriceAlertService) -> None:
    app.state.price_alerts = service

    @app.get("/api/price-alerts")
    def get_price_alerts(symbol: Optional[str] = Query(None, max_length=40)):
        try:
            return service.list_alerts(symbol=symbol)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/price-alerts")
    def create_price_alert(payload: CreateAlertPayload):
        try:
            created = service.create_alert(
                payload.symbol,
                payload.target_price,
                reference_price=payload.reference_price,
                direction=payload.direction,
                note=payload.note or "",
            )
            return {"alert": created, **service.list_alerts()}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.patch("/api/price-alerts/{alert_id}")
    def update_price_alert(alert_id: int, payload: UpdateAlertPayload):
        try:
            updated = service.update_alert(
                alert_id,
                payload.target_price,
                reference_price=payload.reference_price,
                direction=payload.direction,
                note=payload.note,
                enabled=payload.enabled,
            )
            return {"alert": updated, **service.list_alerts()}
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.delete("/api/price-alerts/{alert_id}")
    def delete_price_alert(alert_id: int):
        deleted = service.delete_alert(alert_id)
        if not deleted:
            raise HTTPException(404, "未找到该价格警报")
        return {"deleted": alert_id, **service.list_alerts()}
