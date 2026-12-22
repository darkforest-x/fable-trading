"""Unified alert rule registry, custom condition alerts, and trigger timeline.

Provides a lightweight control & visibility plane (`alert-rules.sqlite3`) over
all existing and new monitor alert producers without rewriting their ledgers:
- Built-in strategy/signal rules with human-readable trigger formulas, switches,
  and fine-grained parameters (timeframes, boundary mode, scope, min turnover).
- User-created custom condition alerts (per-symbol, Watchlist, or full-market).
- Watchlist sync from SpikeDesktop so 24h background workers know the user's list.
- Forward-only `activated_ms` cutover on re-enable (never replays historical bars).
- Read-only fallback when `alert-rules.sqlite3` is absent so isolated unit tests
  of legacy modules keep their exact default behavior.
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
from pydantic import BaseModel, ConfigDict, Field, StrictBool

DATABASE = "alert-rules.sqlite3"
SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,32}-USDT-SWAP$")

VALID_TIMEFRAMES = ("15m", "30m", "1H", "4H", "12H", "1D")
VALID_PLAYBOOK_V3_TIMEFRAMES = ("15m", "30m", "1H", "2H", "4H")
VALID_TOUCH_TIMEFRAMES = ("5m", "15m", "1H")
VALID_ORDER_V3_TIMEFRAMES = ("5m", "15m")
VALID_ORDER_V3_SIGNALS = ("agg_perfect", "agg", "spa", "real")
VALID_BOUNDARIES = ("week_1618", "monday_hl")
VALID_SCOPES = ("all", "watchlist")
VALID_CUSTOM_SCOPES = ("symbol", "watchlist", "all")
VALID_DIRECTIONS = ("both", "long", "short")
VALID_CUSTOM_KINDS = ("fanshen", "order_v3", "tl4h_break", "tl4h_touch", "cloud_12h", "playbook_v3")

ORDER_V3_SIGNAL_LABELS = {
    "agg_perfect": "⭐聚(RR≥3)",
    "agg": "🔥聚(全)",
    "spa": "SPA完美",
    "real": "Real多/空",
}

BOUNDARY_LABELS = {
    "week_1618": "周 1.618 外",
    "monday_hl": "周一高低点外",
}

DIRECTION_LABELS = {
    "both": "双向",
    "long": "仅做多 ✓",
    "short": "仅做空 ×",
}

CUSTOM_KIND_LABELS = {
    "fanshen": "1.618 勾叉信号 (✓/×)",
    "order_v3": "做单指标 V3.0",
    "tl4h_break": "4H 趋势线 · 1H 上破",
    "tl4h_touch": "4H 趋势线 · 盘中触达",
    "cloud_12h": "12H 云带插针收回",
    "playbook_v3": "SPIKE 模型标注 V3.0",
}

BUILTIN_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "fanshen_markers",
        "group": "signal",
        "group_label": "技术信号",
        "title": "1.618 勾叉信号 (✓ / ×)",
        "condition_summary": "K线收盘确认：超选定边界 + Stoch(5,3,3) <20金叉✓(多) / >80死叉×(空)，过滤纽约周末",
        "default_enabled": False,
        "default_params": {
            "timeframes": ["1H", "4H"],
            "boundary": "week_1618",
            "scope": "all",
            "min_turnover_musd": 5.0,
            "direction": "both",
        },
        "options": {
            "timeframes": list(VALID_TIMEFRAMES),
            "boundaries": list(VALID_BOUNDARIES),
            "scopes": list(VALID_SCOPES),
            "directions": list(VALID_DIRECTIONS),
            "turnover_presets": [0.0, 2.0, 5.0, 20.0],
        },
    },
    {
        "id": "order_signal_v3",
        "group": "signal",
        "group_label": "技术信号",
        "title": "做单指标 V3.0 精选信号",
        "condition_summary": "收盘确认：13路共振 + 多周期滤网，精选 ⭐聚(RR≥3) / 🔥聚 / SPA完美 / Real",
        "default_enabled": False,
        "default_params": {
            "timeframes": ["5m", "15m"],
            "signals": ["agg_perfect", "spa", "real"],
            "scope": "watchlist",
            "direction": "both",
        },
        "options": {
            "timeframes": list(VALID_ORDER_V3_TIMEFRAMES),
            "signals": list(VALID_ORDER_V3_SIGNALS),
            "scopes": ["watchlist"],
            "directions": list(VALID_DIRECTIONS),
        },
    },
    {
        "id": "cloud_12h_reclaim",
        "group": "signal",
        "group_label": "技术信号",
        "title": "12H 云带插针收回",
        "condition_summary": "UTC 12H 收盘确认：顺 EMA20/50 云带刺破周 1.618 后收盘收回区间内（每币每周首笔）",
        "default_enabled": False,
        "default_params": {
            "direction": "both",
            "scope": "all",
        },
        "options": {
            "directions": list(VALID_DIRECTIONS),
            "scopes": list(VALID_SCOPES),
        },
    },
    {
        "id": "tl4h_break_1h",
        "group": "signal",
        "group_label": "技术信号",
        "title": "4H 趋势线 · 1H 收盘上破",
        "condition_summary": "4H 下降主趋势线确立后，1H K线收盘价有效上破趋势线",
        "default_enabled": True,
        "default_params": {
            "scope": "all",
            "min_turnover_musd": 0.0,
        },
        "options": {
            "scopes": list(VALID_SCOPES),
            "turnover_presets": [0.0, 2.0, 5.0, 20.0],
        },
    },
    {
        "id": "tl4h_touch",
        "group": "signal",
        "group_label": "技术信号",
        "title": "4H 趋势线 · 盘中触达",
        "condition_summary": "K线高点首次触达 4H 下降主趋势线但尚未上破",
        "default_enabled": True,
        "default_params": {
            "timeframes": ["5m", "15m", "1H"],
            "scope": "all",
            "min_turnover_musd": 0.0,
        },
        "options": {
            "timeframes": list(VALID_TOUCH_TIMEFRAMES),
            "scopes": list(VALID_SCOPES),
            "turnover_presets": [0.0, 2.0, 5.0, 20.0],
        },
    },
    {
        "id": "playbook_v3_retest_15m",
        "group": "signal",
        "group_label": "技术信号",
        "title": "SPIKE 模型标注 V3.0",
        "condition_summary": "真 2/2 Swing MSB 确认后 12h 内，价格盘中首次反抽进 Supply (M1-D) 或回踩进 Demand (M1-C) 立即报警",
        "default_enabled": True,
        "default_params": {
            "timeframes": ["1H"],
            "scope": "all",
            "min_turnover_musd": 0.0,
            "direction": "both",
            "min_score": 0,
        },
        "options": {
            "timeframes": list(VALID_PLAYBOOK_V3_TIMEFRAMES),
            "scopes": list(VALID_SCOPES),
            "directions": ["both", "short", "long"],
            "turnover_presets": [0.0, 2.0, 5.0, 20.0],
            "min_scores": [0, 60, 70, 85],
        },
    },
    {
        "id": "monday_1618_score",
        "group": "level",
        "group_label": "关键位与共振",
        "title": "周一 1.618 触价高分信号 (>0.4)",
        "condition_summary": "纽约周一区间就绪后首次触及上下 1.618，触价 5m 收盘回测评分 > 0.4（90s 时效）",
        "default_enabled": True,
        "default_params": {},
        "options": {},
    },
    {
        "id": "market_spike_25",
        "group": "level",
        "group_label": "关键位与共振",
        "title": "全市场 1.618 插针共振 (5m≥25币)",
        "condition_summary": "5 分钟内 ≥ 25 个币同方向首次触及周一 1.618（同侧 30 分钟冷却，只通知不动仓位）",
        "default_enabled": True,
        "default_params": {},
        "options": {},
    },
    {
        "id": "paper_monday_live",
        "group": "paper",
        "group_label": "模拟盘通知（仅控 TG/Bark 推送）",
        "title": "周一 live- 模拟盘开仓提示",
        "condition_summary": "live-allin3 / live-wick 系列模拟账户在触价 5m 收盘开仓或满仓提示（关闭不影响记账）",
        "default_enabled": True,
        "default_params": {},
        "options": {},
    },
    {
        "id": "paper_live_breadth",
        "group": "paper",
        "group_label": "模拟盘通知（仅控 TG/Bark 推送）",
        "title": "全市场宽度模拟盘 (live-breadth)",
        "condition_summary": "单根 5m 内 31–62 币首触周下轨 1.618 + 30m 零新增 → SOL 模拟开平仓通知",
        "default_enabled": True,
        "default_params": {},
        "options": {},
    },
    {
        "id": "paper_live_tl4h",
        "group": "paper",
        "group_label": "模拟盘通知（仅控 TG/Bark 推送）",
        "title": "4H 趋势线模拟盘 (live-tl4h)",
        "condition_summary": "24h 成交额 ≥ 500万U 标的触发 L3 趋势线突破模拟开仓与止盈止损平仓通知",
        "default_enabled": True,
        "default_params": {},
        "options": {},
    },
)

BUILTIN_BY_ID: dict[str, dict[str, Any]] = {spec["id"]: spec for spec in BUILTIN_RULES}


def _now_ms() -> int:
    return int(time.time() * 1000)


def _normalize_params(rule_id: str, raw: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    spec = BUILTIN_BY_ID[rule_id]
    merged = dict(spec["default_params"])
    if not isinstance(raw, Mapping):
        return merged

    if "timeframes" in merged and "timeframes" in raw:
        if rule_id == "tl4h_touch":
            allowed = VALID_TOUCH_TIMEFRAMES
        elif rule_id == "order_signal_v3":
            allowed = VALID_ORDER_V3_TIMEFRAMES
        elif rule_id == "playbook_v3_retest_15m":
            allowed = VALID_PLAYBOOK_V3_TIMEFRAMES
        else:
            allowed = VALID_TIMEFRAMES
        tfs = raw.get("timeframes")
        if isinstance(tfs, list):
            cleaned = [tf for tf in allowed if tf in tfs]
            if not cleaned:
                raise ValueError("请至少保留一个监控周期")
            merged["timeframes"] = cleaned

    if "signals" in merged and "signals" in raw:
        sigs = raw.get("signals")
        if isinstance(sigs, list):
            cleaned_s = [s for s in VALID_ORDER_V3_SIGNALS if s in sigs]
            if not cleaned_s:
                raise ValueError("请至少保留一个信号档位")
            merged["signals"] = cleaned_s

    if "boundary" in merged and "boundary" in raw:
        val = str(raw.get("boundary") or "")
        if val not in VALID_BOUNDARIES:
            raise ValueError("不支持的边界过滤类型")
        merged["boundary"] = val

    if "scope" in merged and "scope" in raw:
        val = str(raw.get("scope") or "")
        allowed_scopes = tuple(spec["options"].get("scopes") or VALID_SCOPES)
        if val not in allowed_scopes:
            raise ValueError("不支持的监控范围")
        merged["scope"] = val

    if "direction" in merged and "direction" in raw:
        val = str(raw.get("direction") or "")
        if val not in VALID_DIRECTIONS:
            raise ValueError("不支持的信号方向")
        merged["direction"] = val

    if "min_turnover_musd" in merged and "min_turnover_musd" in raw:
        val = raw.get("min_turnover_musd")
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val) or val < 0 or val > 10_000:
            raise ValueError("24h 成交额门槛无效")
        merged["min_turnover_musd"] = round(float(val), 2)

    if "min_score" in merged and "min_score" in raw:
        val = raw.get("min_score")
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val) or val < 0 or val > 100:
            raise ValueError("最低评分门槛无效")
        merged["min_score"] = int(round(float(val)))

    return merged


# ---------------------------------------------------------------------------
# Zero-overhead read helpers used by producer modules
# ---------------------------------------------------------------------------

def _db_path(runtime: Path | str) -> Path:
    return Path(runtime) / DATABASE


def read_rule_state(runtime: Path | str, rule_id: str) -> Optional[dict[str, Any]]:
    """Read-only lookup; returns None when alert-rules.sqlite3 has not been initialized."""
    path = _db_path(runtime)
    if rule_id not in BUILTIN_BY_ID or not path.exists():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            row = db.execute(
                "SELECT enabled, params_json, activated_ms, updated_ms FROM rules WHERE id=?",
                (rule_id,),
            ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    try:
        params = json.loads(row[1] or "{}")
    except (TypeError, ValueError):
        params = {}
    return {
        "enabled": bool(row[0]),
        "params": _normalize_params(rule_id, params if isinstance(params, dict) else {}),
        "activated_ms": int(row[2] or 0),
        "updated_ms": int(row[3] or 0),
    }


def is_rule_allowed(
    runtime: Path | str,
    rule_id: str,
    *,
    event_ms: Optional[int] = None,
    default_enabled: Optional[bool] = None,
) -> tuple[bool, dict[str, Any]]:
    """Check if a built-in alert rule permits delivery for an event at `event_ms`."""
    spec = BUILTIN_BY_ID.get(rule_id)
    if spec is None:
        return False, {}
    fallback = spec["default_enabled"] if default_enabled is None else bool(default_enabled)
    state = read_rule_state(runtime, rule_id)
    if state is None:
        return fallback, dict(spec["default_params"])
    if not state["enabled"]:
        return False, state["params"]
    act = state["activated_ms"]
    if event_ms is not None and act > 0 and int(event_ms) <= act:
        return False, state["params"]
    return True, state["params"]


def read_synced_watchlist(runtime: Path | str) -> set[str]:
    return set(read_synced_watchlist_ordered(runtime))


def read_synced_watchlist_ordered(runtime: Path | str) -> list[str]:
    path = _db_path(runtime)
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            return [str(r[0]).upper() for r in db.execute("SELECT symbol FROM watchlist ORDER BY ord ASC")]
    except sqlite3.Error:
        return []


def read_enabled_custom_alerts(runtime: Path | str, kind: Optional[str] = None) -> list[dict[str, Any]]:
    path = _db_path(runtime)
    if not path.exists():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            if kind:
                rows = db.execute(
                    "SELECT * FROM custom_alerts WHERE enabled=1 AND kind=? ORDER BY id DESC",
                    (kind,),
                ).fetchall()
            else:
                rows = db.execute("SELECT * FROM custom_alerts WHERE enabled=1 ORDER BY id DESC").fetchall()
            return [_custom_row_dict(r) for r in rows]
    except sqlite3.Error:
        return []


def matching_custom_alerts(
    runtime: Path | str,
    kind: str,
    *,
    symbol: str,
    timeframe: Optional[str] = None,
    boundary: Optional[str] = None,
    side: Optional[str] = None,  # 'long' | 'short'
    turnover_musd: Optional[float] = None,
    event_ms: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Return enabled custom condition alerts matching this exact event."""
    candidates = read_enabled_custom_alerts(runtime, kind=kind)
    if not candidates:
        return []
    sym = symbol.upper()
    wl: Optional[set[str]] = None
    matched: list[dict[str, Any]] = []
    for item in candidates:
        if event_ms is not None and item["activated_ms"] > 0 and int(event_ms) <= item["activated_ms"]:
            continue
        scope = item["target_scope"]
        if scope == "symbol" and item["symbol"].upper() != sym:
            continue
        if scope == "watchlist":
            if wl is None:
                wl = read_synced_watchlist(runtime)
            if sym not in wl:
                continue
        if timeframe and item["timeframes"] and timeframe not in item["timeframes"]:
            continue
        if boundary and item["boundary"] != boundary:
            continue
        if side in ("long", "short") and item["direction"] not in ("both", side):
            continue
        min_tv = float(item.get("min_turnover_musd") or 0.0)
        if min_tv > 0 and turnover_musd is not None and turnover_musd < min_tv:
            continue
        matched.append(item)
    return matched


def record_custom_alert_hit(runtime: Path | str, alert_ids: Iterable[int], event_ms: int) -> None:
    ids = [int(i) for i in alert_ids]
    path = _db_path(runtime)
    if not ids or not path.exists():
        return
    marks = ",".join("?" * len(ids))
    try:
        with closing(sqlite3.connect(str(path), timeout=3)) as db, db:
            db.execute(
                f"UPDATE custom_alerts SET last_triggered_ms=?, trigger_count=trigger_count+1 WHERE id IN ({marks})",
                (int(event_ms), *ids),
            )
    except sqlite3.Error:
        pass


def record_alert_trigger(
    runtime: Path | str,
    *,
    dedup_key: str,
    category: str,
    rule_id: str,
    rule_title: str,
    symbol: str,
    timeframe: str = "",
    direction: str = "",
    summary: str = "",
    price: Optional[float] = None,
    level: Optional[float] = None,
    event_ms: Optional[int] = None,
) -> None:
    """Append one delivered alert event to the unified timeline if alert-rules.sqlite3 exists."""
    path = _db_path(runtime)
    if not path.exists():
        return
    stamp = int(event_ms if event_ms is not None else _now_ms())
    try:
        with closing(sqlite3.connect(str(path), timeout=3)) as db, db:
            db.execute(
                """INSERT OR IGNORE INTO trigger_log(
                       dedup_key, category, rule_id, rule_title, symbol,
                       timeframe, direction, summary, price, level, event_ms, created_ms
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(dedup_key)[:180],
                    str(category)[:32],
                    str(rule_id)[:48],
                    str(rule_title)[:80],
                    str(symbol).upper()[:40],
                    str(timeframe)[:16],
                    str(direction)[:16],
                    str(summary)[:200],
                    float(price) if isinstance(price, (int, float)) and math.isfinite(price) else None,
                    float(level) if isinstance(level, (int, float)) and math.isfinite(level) else None,
                    stamp,
                    _now_ms(),
                ),
            )
            # Bounded retention (keep latest 600 rows)
            db.execute(
                """DELETE FROM trigger_log WHERE id NOT IN (
                       SELECT id FROM trigger_log ORDER BY event_ms DESC, id DESC LIMIT 600
                   )"""
            )
    except sqlite3.Error:
        pass


def _custom_row_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        tfs = json.loads(row["timeframes_json"] or "[]")
        if not isinstance(tfs, list):
            tfs = []
    except (TypeError, ValueError):
        tfs = []
    raw_sigs_json = row["signals_json"] if "signals_json" in row.keys() else "[]"
    try:
        sigs = json.loads(raw_sigs_json or "[]")
        if not isinstance(sigs, list):
            sigs = []
    except (TypeError, ValueError):
        sigs = []
    kind = str(row["kind"])
    scope = str(row["target_scope"])
    sym = str(row["symbol"] or "")
    boundary = str(row["boundary"] or "week_1618")
    direction = str(row["direction"] or "both")
    min_tv = float(row["min_turnover_musd"] or 0.0)
    clean_sigs = [str(x) for x in sigs if str(x) in VALID_ORDER_V3_SIGNALS]
    return {
        "id": int(row["id"]),
        "kind": kind,
        "kind_label": CUSTOM_KIND_LABELS.get(kind, kind),
        "target_scope": scope,
        "symbol": sym,
        "timeframes": [str(x) for x in tfs],
        "signals": clean_sigs,
        "signals_label": " · ".join(ORDER_V3_SIGNAL_LABELS.get(s, s) for s in clean_sigs),
        "boundary": boundary,
        "boundary_label": BOUNDARY_LABELS.get(boundary, boundary),
        "direction": direction,
        "direction_label": DIRECTION_LABELS.get(direction, direction),
        "min_turnover_musd": min_tv,
        "note": str(row["note"] or ""),
        "enabled": bool(row["enabled"]),
        "activated_ms": int(row["activated_ms"] or 0),
        "created_ms": int(row["created_ms"] or 0),
        "last_triggered_ms": int(row["last_triggered_ms"]) if row["last_triggered_ms"] is not None else None,
        "trigger_count": int(row["trigger_count"] or 0),
    }


# ---------------------------------------------------------------------------
# Service & FastAPI Routes
# ---------------------------------------------------------------------------

class RuleUpdatePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[StrictBool] = None
    params: Optional[dict[str, Any]] = None


class CreateCustomConditionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    target_scope: str = "symbol"
    symbol: Optional[str] = ""
    timeframes: list[str] = Field(default_factory=lambda: ["1H", "4H"])
    signals: Optional[list[str]] = None
    boundary: str = "week_1618"
    direction: str = "both"
    min_turnover_musd: float = 0.0
    note: str = ""


class UpdateCustomConditionPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: Optional[StrictBool] = None
    timeframes: Optional[list[str]] = None
    signals: Optional[list[str]] = None
    boundary: Optional[str] = None
    direction: Optional[str] = None
    min_turnover_musd: Optional[float] = None
    note: Optional[str] = None


class SyncWatchlistPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbols: list[str]


class AlertRulesService:
    def __init__(
        self,
        runtime: Path | str,
        *,
        clock: Optional[Callable[[], int]] = None,
        monday_fib: Any = None,
        month_fib: Any = None,
        trendline_breaks: Any = None,
        on_change: Optional[Callable[[], None]] = None,
    ):
        self.runtime = Path(runtime)
        self.path = self.runtime / DATABASE
        self.clock = clock or _now_ms
        self.monday_fib = monday_fib
        self.month_fib = month_fib
        self.trendline_breaks = trendline_breaks
        self.on_change = on_change
        self.lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.runtime.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=8)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _seed_enabled_for(self, rule_id: str) -> bool:
        spec = BUILTIN_BY_ID[rule_id]
        try:
            if rule_id == "monday_1618_score" and self.monday_fib is not None:
                tg = self.monday_fib.book.subscription("telegram").get("enabled", False)
                bk = self.monday_fib.book.subscription("bark").get("enabled", False)
                if tg or bk:
                    return True
            if rule_id in ("tl4h_break_1h", "tl4h_touch") and self.trendline_breaks is not None:
                st = self.trendline_breaks.channel_status()
                return any(bool(v.get("enabled")) for v in st.values())
        except Exception:
            pass
        return bool(spec["default_enabled"])

    def _init_db(self) -> None:
        now = self.clock()
        with self.lock, closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rules (
                    id TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                    params_json TEXT NOT NULL DEFAULT '{}',
                    activated_ms INTEGER NOT NULL DEFAULT 0,
                    updated_ms INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS custom_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    target_scope TEXT NOT NULL,
                    symbol TEXT NOT NULL DEFAULT '',
                    timeframes_json TEXT NOT NULL DEFAULT '[]',
                    signals_json TEXT NOT NULL DEFAULT '[]',
                    boundary TEXT NOT NULL DEFAULT 'week_1618',
                    direction TEXT NOT NULL DEFAULT 'both',
                    min_turnover_musd REAL NOT NULL DEFAULT 0.0,
                    note TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    activated_ms INTEGER NOT NULL DEFAULT 0,
                    created_ms INTEGER NOT NULL DEFAULT 0,
                    last_triggered_ms INTEGER,
                    trigger_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS watchlist (
                    symbol TEXT PRIMARY KEY,
                    ord INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trigger_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedup_key TEXT NOT NULL UNIQUE,
                    category TEXT NOT NULL,
                    rule_id TEXT NOT NULL,
                    rule_title TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    timeframe TEXT NOT NULL DEFAULT '',
                    direction TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    price REAL,
                    level REAL,
                    event_ms INTEGER NOT NULL,
                    created_ms INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_trigger_log_event_ms
                    ON trigger_log(event_ms DESC, id DESC);
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS dismissed_triggers (
                    item_id TEXT PRIMARY KEY,
                    dismissed_ms INTEGER NOT NULL
                );
            """)
            cols = {str(r[1]) for r in db.execute("PRAGMA table_info(custom_alerts)")}
            if "signals_json" not in cols:
                db.execute("ALTER TABLE custom_alerts ADD COLUMN signals_json TEXT NOT NULL DEFAULT '[]'")
            existing = {r["id"] for r in db.execute("SELECT id FROM rules")}
            for spec in BUILTIN_RULES:
                rid = spec["id"]
                if rid not in existing:
                    en = self._seed_enabled_for(rid)
                    # Existing live streams keep activated_ms=0 on initial seed so nothing in-flight breaks;
                    # newly opt-in rules start with activated_ms=now so enabling never backfills old candles.
                    act = 0 if en else now
                    db.execute(
                        "INSERT INTO rules(id, enabled, params_json, activated_ms, updated_ms) VALUES (?,?,?,?,?)",
                        (rid, int(en), json.dumps(spec["default_params"]), act, now),
                    )

    def _sync_underlying_service(self, rule_id: str) -> None:
        """Keep legacy per-module channel flags aligned when toggled from the unified panel."""
        now = self.clock()
        try:
            if rule_id in ("monday_1618_score", "paper_monday_live") and self.monday_fib is not None:
                s1 = read_rule_state(self.runtime, "monday_1618_score")
                s2 = read_rule_state(self.runtime, "paper_monday_live")
                any_on = bool((s1 and s1["enabled"]) or (s2 and s2["enabled"]))
                from .telegram import credentials as tg_creds
                from .monday_fib_bark import configured_credentials as bk_creds
                if any_on:
                    if tg_creds():
                        self.monday_fib.book.set_enabled(True, now, "telegram")
                    if bk_creds(self.monday_fib.book):
                        self.monday_fib.book.set_enabled(True, now, "bark")
                self.monday_fib._wake_senders()
            elif rule_id in ("tl4h_break_1h", "tl4h_touch") and self.trendline_breaks is not None:
                b_st = read_rule_state(self.runtime, "tl4h_break_1h")
                t_st = read_rule_state(self.runtime, "tl4h_touch")
                custom_on = bool(read_enabled_custom_alerts(self.runtime, "tl4h_break") or
                                 read_enabled_custom_alerts(self.runtime, "tl4h_touch"))
                any_on = bool((b_st and b_st["enabled"]) or (t_st and t_st["enabled"]) or custom_on)
                for ch in ("telegram", "bark"):
                    if self.trendline_breaks._channel_configured(ch):
                        self.trendline_breaks.set_channel_enabled(ch, any_on)
        except Exception:
            pass
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass

    def update_rule(self, rule_id: str, *, enabled: Optional[bool] = None,
                    params: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
        if rule_id not in BUILTIN_BY_ID:
            raise KeyError("未知的报警规则")
        now = self.clock()
        with self.lock, closing(self._connect()) as db, db:
            row = db.execute("SELECT * FROM rules WHERE id=?", (rule_id,)).fetchone()
            cur_enabled = bool(row["enabled"])
            cur_params = json.loads(row["params_json"] or "{}")
            next_enabled = cur_enabled if enabled is None else bool(enabled)
            next_params = _normalize_params(rule_id, {**cur_params, **params} if params is not None else cur_params)
            next_act = now if (next_enabled and not cur_enabled) else int(row["activated_ms"] or 0)
            db.execute(
                "UPDATE rules SET enabled=?, params_json=?, activated_ms=?, updated_ms=? WHERE id=?",
                (int(next_enabled), json.dumps(next_params), next_act, now, rule_id),
            )
        self._sync_underlying_service(rule_id)
        return self.snapshot()

    def create_custom_alert(self, payload: CreateCustomConditionPayload) -> dict[str, Any]:
        kind = payload.kind.strip()
        if kind not in VALID_CUSTOM_KINDS:
            raise ValueError("不支持的条件报警类型")
        scope = payload.target_scope.strip()
        if scope not in VALID_CUSTOM_SCOPES:
            raise ValueError("不支持的监控范围")
        sym = (payload.symbol or "").strip().upper()
        if scope == "symbol":
            if not SYMBOL_RE.fullmatch(sym):
                raise ValueError("请选择有效的 USDT 永续合约代码")
        else:
            sym = ""

        if kind == "order_v3" and scope == "all":
            raise ValueError("做单指标 V3.0 仅支持单币或 Watchlist 自选范围")

        sigs: list[str] = []
        if kind == "tl4h_break":
            tfs = ["1H"]
        elif kind == "cloud_12h":
            tfs = ["12H"]
        elif kind == "tl4h_touch":
            tfs = [tf for tf in VALID_TOUCH_TIMEFRAMES if tf in payload.timeframes]
            if not tfs:
                raise ValueError("请至少选择一个触达周期（5m / 15m / 1H）")
        elif kind == "order_v3":
            tfs = [tf for tf in VALID_ORDER_V3_TIMEFRAMES if tf in payload.timeframes]
            if not tfs:
                raise ValueError("请至少选择一个监控周期（5m / 15m）")
            raw_sigs = payload.signals if payload.signals is not None else ["agg_perfect", "spa", "real"]
            sigs = [s for s in VALID_ORDER_V3_SIGNALS if s in raw_sigs]
            if not sigs:
                raise ValueError("请至少选择一个做单指标 V3.0 信号档位")
        elif kind == "playbook_v3":
            tfs = [tf for tf in VALID_PLAYBOOK_V3_TIMEFRAMES if tf in payload.timeframes]
            if not tfs:
                raise ValueError("请至少选择一个监控周期（15m / 30m / 1H / 2H / 4H）")
        else:
            tfs = [tf for tf in VALID_TIMEFRAMES if tf in payload.timeframes]
            if not tfs:
                raise ValueError("请至少选择一个确认周期（如 1H / 4H）")

        boundary = payload.boundary if payload.boundary in VALID_BOUNDARIES else "week_1618"
        direction = payload.direction if payload.direction in VALID_DIRECTIONS else "both"
        if not math.isfinite(payload.min_turnover_musd) or payload.min_turnover_musd < 0 or payload.min_turnover_musd > 10_000:
            raise ValueError("24h 成交额门槛无效")
        note = str(payload.note or "").strip()[:80]
        now = self.clock()

        with self.lock, closing(self._connect()) as db, db:
            cur = db.execute(
                """INSERT INTO custom_alerts(
                       kind, target_scope, symbol, timeframes_json, signals_json, boundary,
                       direction, min_turnover_musd, note, enabled, activated_ms, created_ms
                   ) VALUES (?,?,?,?,?,?,?,?,?,1,?,?)""",
                (kind, scope, sym, json.dumps(tfs), json.dumps(sigs), boundary, direction, round(float(payload.min_turnover_musd), 2), note, now, now),
            )
            created_row = db.execute("SELECT * FROM custom_alerts WHERE id=?", (cur.lastrowid,)).fetchone()

        if kind in ("tl4h_break", "tl4h_touch"):
            self._sync_underlying_service("tl4h_break_1h")
        elif callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass
        return {"created": _custom_row_dict(created_row), **self.snapshot()}

    def update_custom_alert(self, alert_id: int, payload: UpdateCustomConditionPayload) -> dict[str, Any]:
        now = self.clock()
        with self.lock, closing(self._connect()) as db, db:
            row = db.execute("SELECT * FROM custom_alerts WHERE id=?", (int(alert_id),)).fetchone()
            if row is None:
                raise KeyError("未找到该条件报警")
            cur = _custom_row_dict(row)
            kind = cur["kind"]
            next_enabled = cur["enabled"] if payload.enabled is None else bool(payload.enabled)
            next_tfs = cur["timeframes"]
            if payload.timeframes is not None:
                if kind == "tl4h_touch":
                    allowed = VALID_TOUCH_TIMEFRAMES
                elif kind == "order_v3":
                    allowed = VALID_ORDER_V3_TIMEFRAMES
                elif kind == "playbook_v3":
                    allowed = VALID_PLAYBOOK_V3_TIMEFRAMES
                else:
                    allowed = VALID_TIMEFRAMES
                cleaned = [tf for tf in allowed if tf in payload.timeframes]
                if not cleaned and kind in ("fanshen", "tl4h_touch", "order_v3", "playbook_v3"):
                    raise ValueError("请至少保留一个监控周期")
                if cleaned:
                    next_tfs = cleaned
            next_sigs = cur["signals"]
            if payload.signals is not None and kind == "order_v3":
                cleaned_s = [s for s in VALID_ORDER_V3_SIGNALS if s in payload.signals]
                if not cleaned_s:
                    raise ValueError("请至少保留一个信号档位")
                next_sigs = cleaned_s
            next_boundary = cur["boundary"] if payload.boundary is None else payload.boundary
            if next_boundary not in VALID_BOUNDARIES:
                raise ValueError("不支持的边界过滤类型")
            next_dir = cur["direction"] if payload.direction is None else payload.direction
            if next_dir not in VALID_DIRECTIONS:
                raise ValueError("不支持的信号方向")
            next_tv = cur["min_turnover_musd"] if payload.min_turnover_musd is None else float(payload.min_turnover_musd)
            if not math.isfinite(next_tv) or next_tv < 0 or next_tv > 10_000:
                raise ValueError("24h 成交额门槛无效")
            next_note = cur["note"] if payload.note is None else str(payload.note).strip()[:80]
            next_act = now if (next_enabled and not cur["enabled"]) else cur["activated_ms"]
            db.execute(
                """UPDATE custom_alerts
                   SET enabled=?, timeframes_json=?, signals_json=?, boundary=?, direction=?, min_turnover_musd=?, note=?, activated_ms=?
                   WHERE id=?""",
                (int(next_enabled), json.dumps(next_tfs), json.dumps(next_sigs), next_boundary, next_dir, round(next_tv, 2), next_note, next_act, int(alert_id)),
            )
            updated_row = db.execute("SELECT * FROM custom_alerts WHERE id=?", (int(alert_id),)).fetchone()
        if kind in ("tl4h_break", "tl4h_touch"):
            self._sync_underlying_service("tl4h_break_1h")
        elif callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass
        return {"alert": _custom_row_dict(updated_row), **self.snapshot()}

    def delete_custom_alert(self, alert_id: int) -> dict[str, Any]:
        with self.lock, closing(self._connect()) as db, db:
            cur = db.execute("DELETE FROM custom_alerts WHERE id=?", (int(alert_id),))
            if cur.rowcount == 0:
                raise KeyError("未找到该条件报警")
        if callable(self.on_change):
            try:
                self.on_change()
            except Exception:
                pass
        return {"deleted": int(alert_id), **self.snapshot()}

    def sync_watchlist(self, symbols: Iterable[str]) -> dict[str, Any]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in symbols:
            norm = str(raw or "").strip().upper()
            if SYMBOL_RE.fullmatch(norm) and norm not in seen:
                seen.add(norm)
                cleaned.append(norm)
                if len(cleaned) >= 500:
                    break
        with self.lock, closing(self._connect()) as db, db:
            db.execute("DELETE FROM watchlist")
            db.executemany(
                "INSERT INTO watchlist(symbol, ord) VALUES (?,?)",
                [(sym, idx) for idx, sym in enumerate(cleaned)],
            )
        return {"synced_count": len(cleaned), "symbols": cleaned}

    def _channel_overview(self) -> dict[str, bool]:
        from .telegram import credentials as tg_creds
        from .bark import credentials as bk_creds
        tg_ok = bool(tg_creds())
        bk_ok = bool(bk_creds(self.runtime / "monday-fib") or bk_creds(self.runtime))
        return {"telegram_configured": tg_ok, "bark_configured": bk_ok}

    @staticmethod
    def _trigger_bucket(category: str) -> str:
        if category in ("fanshen", "order_v3", "spike"):
            return category
        return "other"

    def _clear_watermarks(self, db: sqlite3.Connection) -> tuple[int, dict[str, int], set[str]]:
        all_ms = 0
        by_bucket: dict[str, int] = {}
        try:
            for k, v in db.execute("SELECT key, value FROM meta WHERE key LIKE 'triggers_cleared_%'"):
                try:
                    ts = int(v)
                except (TypeError, ValueError):
                    continue
                if k == "triggers_cleared_all_ms":
                    all_ms = max(all_ms, ts)
                elif k.startswith("triggers_cleared_cat:"):
                    bucket = k.split(":", 1)[1]
                    by_bucket[bucket] = max(by_bucket.get(bucket, 0), ts)
        except sqlite3.Error:
            pass
        dismissed: set[str] = set()
        try:
            dismissed = {str(r[0]) for r in db.execute("SELECT item_id FROM dismissed_triggers")}
        except sqlite3.Error:
            pass
        return all_ms, by_bucket, dismissed

    def clear_triggers(self, *, category: str = "all", keep_hours: Optional[int] = None) -> dict[str, Any]:
        cat = str(category or "all").strip().lower()
        if cat not in ("all", "fanshen", "order_v3", "spike", "other"):
            raise ValueError("不支持的记录分类")
        now = self.clock()
        if keep_hours is not None:
            if keep_hours < 0 or keep_hours > 24 * 365:
                raise ValueError("保留小时数无效")
            cutoff = max(0, now - int(keep_hours) * 3_600_000)
        else:
            cutoff = now

        with self.lock, closing(self._connect()) as db, db:
            if cat == "all":
                db.execute("DELETE FROM trigger_log WHERE event_ms <= ?", (cutoff,))
                row = db.execute("SELECT value FROM meta WHERE key='triggers_cleared_all_ms'").fetchone()
                prev = int(row[0]) if row else 0
                db.execute(
                    "INSERT OR REPLACE INTO meta(key, value) VALUES ('triggers_cleared_all_ms', ?)",
                    (str(max(prev, cutoff)),),
                )
            else:
                if cat == "other":
                    db.execute(
                        "DELETE FROM trigger_log WHERE event_ms <= ? AND category NOT IN ('fanshen','order_v3','spike')",
                        (cutoff,),
                    )
                else:
                    db.execute(
                        "DELETE FROM trigger_log WHERE event_ms <= ? AND category = ?",
                        (cutoff, cat),
                    )
                key = f"triggers_cleared_cat:{cat}"
                row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
                prev = int(row[0]) if row else 0
                db.execute(
                    "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                    (key, str(max(prev, cutoff))),
                )
        return {"cleared_before_ms": cutoff, "category": cat, **self.snapshot()}

    def delete_trigger(self, item_id: str) -> dict[str, Any]:
        clean_id = str(item_id or "").strip()
        if not clean_id or len(clean_id) > 120:
            raise ValueError("无效的记录标识")
        now = self.clock()
        with self.lock, closing(self._connect()) as db, db:
            if clean_id.startswith("log-"):
                try:
                    row_id = int(clean_id[4:])
                    db.execute("DELETE FROM trigger_log WHERE id=?", (row_id,))
                except ValueError:
                    pass
            db.execute(
                "INSERT OR REPLACE INTO dismissed_triggers(item_id, dismissed_ms) VALUES (?, ?)",
                (clean_id, now),
            )
            # Cap tombstone table size gently.
            db.execute(
                "DELETE FROM dismissed_triggers WHERE item_id NOT IN "
                "(SELECT item_id FROM dismissed_triggers ORDER BY dismissed_ms DESC LIMIT 500)"
            )
        return {"deleted": clean_id, **self.snapshot()}

    def recent_triggers(self, limit: int = 80) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        seen_keys: set[str] = set()

        with self.lock, closing(self._connect()) as db:
            all_cleared_ms, cat_cleared_ms, dismissed_ids = self._clear_watermarks(db)
            rows = db.execute(
                "SELECT * FROM trigger_log ORDER BY event_ms DESC, id DESC LIMIT ?",
                (max(1, min(200, int(limit))),),
            ).fetchall()
            for r in rows:
                key = str(r["dedup_key"])
                seen_keys.add(key)
                item_id = f"log-{r['id']}"
                category = str(r["category"])
                rule_id_str = str(r["rule_id"])
                if category == "month_1618" or rule_id_str == "month_1618_reclaim":
                    continue
                event_ms = int(r["event_ms"])
                bucket = self._trigger_bucket(category)
                if item_id in dismissed_ids or event_ms <= max(all_cleared_ms, cat_cleared_ms.get(bucket, 0)):
                    continue
                items.append({
                    "id": item_id,
                    "category": category,
                    "rule_id": str(r["rule_id"]),
                    "rule_title": str(r["rule_title"]),
                    "symbol": str(r["symbol"]),
                    "timeframe": str(r["timeframe"] or ""),
                    "direction": str(r["direction"] or ""),
                    "summary": str(r["summary"] or ""),
                    "price": float(r["price"]) if r["price"] is not None else None,
                    "level": float(r["level"]) if r["level"] is not None else None,
                    "event_ms": event_ms,
                })

        # Merge historical triggered price alerts if not already logged
        pa_path = self.runtime / "price-alerts.sqlite3"
        if pa_path.exists():
            try:
                other_cutoff = max(all_cleared_ms, cat_cleared_ms.get("other", 0))
                with closing(sqlite3.connect(pa_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as pdb:
                    pdb.row_factory = sqlite3.Row
                    for r in pdb.execute(
                        "SELECT * FROM price_alerts WHERE status='triggered' AND triggered_ms IS NOT NULL ORDER BY triggered_ms DESC LIMIT 40"
                    ):
                        dk = f"price:{r['id']}:{r['triggered_ms']}"
                        item_id = f"pa-{r['id']}"
                        event_ms = int(r["triggered_ms"])
                        if dk in seen_keys or item_id in dismissed_ids or event_ms <= other_cutoff:
                            continue
                        seen_keys.add(dk)
                        dir_txt = "涨破" if r["direction"] == "above" else "跌破"
                        note = str(r["note"] or "").strip()
                        summary = f"{dir_txt} {float(r['target_price']):g}" + (f" · {note}" if note else "")
                        items.append({
                            "id": item_id,
                            "category": "price",
                            "rule_id": "price_alert",
                            "rule_title": "单币价格报警",
                            "symbol": str(r["symbol"]),
                            "timeframe": "",
                            "direction": "long" if r["direction"] == "above" else "short",
                            "summary": summary,
                            "price": float(r["triggered_price"]) if r["triggered_price"] is not None else float(r["target_price"]),
                            "level": float(r["target_price"]),
                            "event_ms": event_ms,
                        })
            except sqlite3.Error:
                pass

        # Merge historical market-wide spike resonance batches if not already logged
        sa_path = self.runtime / "spike-alerts.sqlite3"
        if sa_path.exists():
            try:
                spike_cutoff = max(all_cleared_ms, cat_cleared_ms.get("spike", 0))
                with closing(sqlite3.connect(sa_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as sdb:
                    sdb.row_factory = sqlite3.Row
                    for r in sdb.execute(
                        "SELECT * FROM alerts WHERE test=0 ORDER BY last_ms DESC LIMIT 30"
                    ):
                        dk = f"spike:{r['id']}"
                        item_id = f"spike-{r['id']}"
                        event_ms = int(r["last_ms"])
                        if dk in seen_keys or item_id in dismissed_ids or event_ms <= spike_cutoff:
                            continue
                        seen_keys.add(dk)
                        try:
                            syms = json.loads(r["all_symbols"] or r["symbols"] or "[]")
                        except (TypeError, ValueError):
                            syms = []
                        first_sym = syms[0] if syms else "BTC-USDT-SWAP"
                        side_txt = "上轨插针共振" if r["side"] == "upper" else "下轨插针共振"
                        items.append({
                            "id": item_id,
                            "category": "spike",
                            "rule_id": "market_spike_25",
                            "rule_title": "全市场 1.618 插针共振",
                            "symbol": str(first_sym),
                            "timeframe": "5m",
                            "direction": "short" if r["side"] == "upper" else "long",
                            "summary": f"{side_txt} · {int(r['n'])} 个币同步触及",
                            "price": None,
                            "level": None,
                            "event_ms": event_ms,
                        })
            except sqlite3.Error:
                pass

        items.sort(key=lambda x: x["event_ms"], reverse=True)
        return items[: max(1, min(200, int(limit)))]

    def snapshot(self) -> dict[str, Any]:
        now = self.clock()
        with self.lock, closing(self._connect()) as db:
            stored = {r["id"]: r for r in db.execute("SELECT * FROM rules")}
            custom_rows = db.execute("SELECT * FROM custom_alerts ORDER BY id DESC").fetchall()
            wl_count = db.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
            all_cleared_ms, cat_cleared_ms, _ = self._clear_watermarks(db)
            stats = {
                r["rule_id"]: {"last_triggered_ms": int(r["last_ms"]), "trigger_count": int(r["cnt"])}
                for r in db.execute(
                    "SELECT rule_id, MAX(event_ms) AS last_ms, COUNT(*) AS cnt FROM trigger_log GROUP BY rule_id"
                )
            }

        rules_out: list[dict[str, Any]] = []
        enabled_count = 0
        for spec in BUILTIN_RULES:
            rid = spec["id"]
            row = stored.get(rid)
            en = bool(row["enabled"]) if row is not None else bool(spec["default_enabled"])
            if en:
                enabled_count += 1
            raw_params = json.loads(row["params_json"] or "{}") if row is not None else {}
            params = _normalize_params(rid, raw_params if isinstance(raw_params, dict) else {})
            st = stats.get(rid, {})
            rules_out.append({
                "id": rid,
                "group": spec["group"],
                "group_label": spec["group_label"],
                "title": spec["title"],
                "condition_summary": spec["condition_summary"],
                "enabled": en,
                "params": params,
                "options": spec["options"],
                "activated_ms": int(row["activated_ms"] or 0) if row is not None else 0,
                "updated_ms": int(row["updated_ms"] or 0) if row is not None else 0,
                "last_triggered_ms": st.get("last_triggered_ms"),
                "trigger_count": st.get("trigger_count", 0),
            })

        custom_out = [_custom_row_dict(r) for r in custom_rows]
        return {
            "now_ms": now,
            "channels": self._channel_overview(),
            "enabled_rule_count": enabled_count,
            "total_rule_count": len(rules_out),
            "watchlist_count": int(wl_count),
            "rules": rules_out,
            "custom_alerts": custom_out,
            "recent_triggers": self.recent_triggers(limit=80),
            "triggers_cleared_ms": max(all_cleared_ms, cat_cleared_ms.get("spike", 0)),
        }


def install(app: FastAPI, service: AlertRulesService) -> None:
    app.state.alert_rules = service

    @app.get("/api/alert-rules")
    def get_alert_rules():
        return service.snapshot()

    @app.put("/api/alert-rules/watchlist")
    def put_watchlist(payload: SyncWatchlistPayload):
        return service.sync_watchlist(payload.symbols)

    @app.put("/api/alert-rules/{rule_id}")
    def put_alert_rule(rule_id: str, payload: RuleUpdatePayload):
        try:
            return service.update_rule(rule_id, enabled=payload.enabled, params=payload.params)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.post("/api/alert-rules/custom")
    def post_custom_alert(payload: CreateCustomConditionPayload):
        try:
            return service.create_custom_alert(payload)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.patch("/api/alert-rules/custom/{alert_id}")
    def patch_custom_alert(alert_id: int, payload: UpdateCustomConditionPayload):
        try:
            return service.update_custom_alert(alert_id, payload)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.delete("/api/alert-rules/custom/{alert_id}")
    def delete_custom_alert(alert_id: int):
        try:
            return service.delete_custom_alert(alert_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from None

    @app.get("/api/alert-rules/triggers")
    def get_recent_triggers(limit: int = Query(80, ge=1, le=200)):
        return {"items": service.recent_triggers(limit=limit), "now_ms": service.clock()}

    @app.delete("/api/alert-rules/triggers")
    def clear_recent_triggers(
        category: str = Query("all", max_length=24),
        keep_hours: Optional[int] = Query(None, ge=0, le=8760),
    ):
        try:
            return service.clear_triggers(category=category, keep_hours=keep_hours)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None

    @app.delete("/api/alert-rules/triggers/{item_id}")
    def delete_recent_trigger(item_id: str):
        try:
            return service.delete_trigger(item_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
