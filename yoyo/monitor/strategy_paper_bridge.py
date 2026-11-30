"""Read-only bridge projecting forward paper-trading fills into /api/strategy-backtest.

Strictly read-only against runtime SQLite ledgers. Never mutates historical
frozen backtest ledgers, never injects historical P&L into live paper equity.
Paper trade IDs live above PAPER_ID_BASE so they never collide with frozen
backtest IDs while preserving the integer-ID schema expected by web & macOS UIs.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from pathlib import Path

from . import strategy_live_cloud as cloud
from . import strategy_live_tl4h as tl4h

PAPER_ID_BASE = 1_000_000_000
DEFAULT_RUNTIME = Path.home() / "Library/Application Support/Fable/ImpulseMonitor"
ROOT = Path(__file__).resolve().parents[2]

RECLAIM_TRACKS = (
    "60", "5", "v3", "v3add", "spike", "v3lock", "allin3", "v3add20",
    "live-allin3", "live-wick6x3", "live-wick3x3", "live-wick6x3hi",
    "live-wick3x3far", "live-wick6x3mid",
)
WICK_TRACK_KEYS = (
    "live-wick6x3", "live-wick3x3", "live-wick6x3hi", "live-wick3x3far", "live-wick6x3mid",
)
CLOUD_ACTION_LABEL = {
    "trim": "敞口减仓", "take_profit": "止盈", "take_profit_open": "止盈",
    "ema_flip": "云带反转", "ema_flip_open": "开盘云带反转",
    "stop": "止损", "stop_gap_open": "开盘止损", "manual": "手动平仓",
}
RECLAIM_REASON_LABEL = {
    "target": "止盈目标", "breakeven": "保本止损", "backstop": "兜底止损",
    "confirm_fail": "确认未收回", "reclaimed_inside_be": "收回不足保本",
    "manual": "手动平仓", "stop": "止损", "time_6d": "6天到期平仓",
}


def resolve_runtime(runtime=None) -> Path:
    if runtime is not None:
        return Path(runtime)
    return Path(os.environ.get("FABLE_IMPULSE_RUNTIME", DEFAULT_RUNTIME))


def is_paper_trade_id(trade_id) -> bool:
    return isinstance(trade_id, int) and trade_id >= PAPER_ID_BASE


def _to_ledger_symbol(symbol: str) -> str:
    s = str(symbol or "").strip().upper()
    if s.endswith("-USDT-SWAP"):
        return s[: -len("-USDT-SWAP")] + "USDT"
    if s.endswith("USDT"):
        return s
    return s + "USDT"


def _to_swap_symbol(symbol: str) -> str:
    s = str(symbol or "").strip().upper()
    if s.endswith("-USDT-SWAP"):
        return s
    if s.endswith("USDT"):
        return s[:-4] + "-USDT-SWAP"
    return s + "-USDT-SWAP"


def _ro_connect(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    return con


def _finite(val, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


def _reclaim_paper_rows(track: str, runtime: Path, now_ms: int, quotes: dict | None = None) -> list[dict]:
    from .monday_reclaim_paper import (
        ALLIN3, LIVE_ALLIN3_TRACK, POSITION_SCORES, SCORE_JOIN, SPIKE, WICK,
        members, track_id,
    )

    con = _ro_connect(runtime / "monday-reclaim-paper.sqlite3")
    if con is None:
        return []
    try:
        tid = track_id(track)
        tr = members(tid)
        marks = ",".join("?" for _ in tr)
        sql = (
            "SELECT p.*, " + POSITION_SCORES + " FROM positions p" + SCORE_JOIN
            + f"WHERE p.track IN ({marks}) AND p.taken=1 AND p.notional>0 "
            + "AND p.fill_ms>0 AND p.entry>0 AND p.stage IN ('pending_confirm','breakeven','closed') "
            + "ORDER BY p.fill_ms DESC, p.id DESC"
        )
        raw_rows = [dict(r) for r in con.execute(sql, tr)]
        ids = [r["id"] for r in raw_rows]
        exits_by_pos: dict[int, list[dict]] = {}
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            ph = ",".join("?" for _ in chunk)
            for leg in con.execute(
                f"SELECT * FROM exits WHERE position_id IN ({ph}) ORDER BY exit_ms, id", chunk
            ):
                exits_by_pos.setdefault(leg["position_id"], []).append(dict(leg))
    finally:
        con.close()

    min_score = (
        ALLIN3["min_score"]
        if track in ("allin3", "live-allin3")
        else SPIKE["min_score"]
        if track == "spike"
        else WICK["min_score"]
        if track in WICK_TRACK_KEYS
        else 0.5
        if track in ("v3", "v3add", "v3add20", "v3lock")
        else 0.226
    )

    out: list[dict] = []
    quotes = quotes or {}
    for r in raw_rows:
        pos_id = int(r["id"])
        symbol_swap = _to_swap_symbol(r["symbol"])
        symbol = _to_ledger_symbol(symbol_swap)
        side = int(r["side"]) if int(r["side"]) in (-1, 1) else 1
        entry_ms = int(r["fill_ms"])
        entry_price = _finite(r["entry"])
        notional = _finite(r["notional"])
        if entry_price <= 0 or notional <= 0 or entry_ms <= 0:
            continue

        is_closed = r.get("stage") == "closed"
        if is_closed:
            exit_ms = max(entry_ms, int(r.get("exit_ms") or entry_ms))
            exit_price = _finite(r.get("exit_price"), default=0.0) or None
            pnl = _finite(r.get("pnl") if r.get("pnl") is not None else r.get("realized_pnl"))
            return_pct = (100.0 * pnl / notional) if notional > 0 else (_finite(r.get("net_bp")) / 100.0)
        else:
            exit_ms = max(entry_ms, int(now_ms))
            exit_price = None
            realized = _finite(r.get("realized_pnl"))
            rem = _finite(r.get("remaining_notional"), default=notional)
            q_info = quotes.get(symbol_swap) or {}
            mark = _finite(q_info.get("price"), default=0.0)
            unreal = side * (mark - entry_price) / entry_price * rem if mark > 0 and rem > 0 else 0.0
            pnl = realized + unreal
            return_pct = (100.0 * pnl / notional) if notional > 0 else 0.0

        score_val = r.get("score")
        score = float(score_val) if score_val is not None and math.isfinite(float(score_val)) else None
        is_add = r.get("parent_id") is not None
        kind = "add5" if is_add else ("touch_close" if track in WICK_TRACK_KEYS else "first_touch")
        score_basis = "pre_touch" if r.get("track") == LIVE_ALLIN3_TRACK else (r.get("score_basis") or "touch_close")
        entry_rules = {
            "status": "saved" if score is not None else "unavailable",
            "kind": kind,
            "score_basis": score_basis,
            "minimum": min_score,
        }
        if score is not None:
            entry_rules["score"] = score
        if r.get("ema_order") is not None:
            entry_rules["order"] = int(r["ema_order"])
            if track == "spike":
                entry_rules["minimum_order"] = SPIKE["min_order"]
        if r.get("net_bp") is not None and math.isfinite(float(r["net_bp"])):
            entry_rules["source_net_bp"] = float(r["net_bp"])

        stop_price = _finite(r.get("be_price") or r.get("backstop"), default=0.0) or None
        target_price = _finite(r.get("target"), default=0.0) or None

        raw_legs = exits_by_pos.get(pos_id, [])
        exit_legs = []
        for leg in raw_legs:
            lp = _finite(leg.get("exit_price"), default=0.0)
            lt = int(leg.get("exit_ms") or 0)
            if lp > 0 and lt > 0:
                reason_code = str(leg.get("reason") or "")
                exit_legs.append({
                    "time_ms": lt,
                    "start_ms": lt,
                    "end_ms": lt,
                    "price": lp,
                    "action": reason_code,
                    "label": RECLAIM_REASON_LABEL.get(reason_code, reason_code or "平仓"),
                    "share": _finite(leg.get("notional")) / notional if notional > 0 else None,
                })

        reason_str = str(r.get("reason") or ("open" if not is_closed else ""))
        fills = {
            "entry_price": entry_price,
            "exit_price": exit_price,
            "stop_price": stop_price,
            "target_price": target_price,
            "entry_start_ms": entry_ms,
            "entry_end_ms": entry_ms,
            "exit_start_ms": exit_ms if is_closed else None,
            "exit_end_ms": exit_ms if is_closed else None,
            "execution_minutes": 1,
            "exit_kind": "point" if is_closed else "open",
        }
        if len(exit_legs) > 1:
            fills["exit_legs"] = exit_legs

        out.append({
            "id": PAPER_ID_BASE + pos_id,
            "paper_id": pos_id,
            "origin": "paper",
            "status": "closed" if is_closed else "open",
            "source": "OKX",
            "point_times": True,
            "symbol": symbol,
            "swap_symbol": symbol_swap,
            "side": side,
            "entry_ms": entry_ms,
            "exit_ms": exit_ms,
            "entry_start_ms": entry_ms,
            "pnl": pnl,
            "return_pct": return_pct,
            "event": f"paper:{track}:{pos_id}",
            "exit_reason": reason_str,
            "exit_reason_label": RECLAIM_REASON_LABEL.get(reason_str, "持仓中" if not is_closed else reason_str),
            "entry_rules": entry_rules,
            "fills": fills,
        })
    return out


def _cloud_paper_rows(runtime: Path, now_ms: int) -> list[dict]:
    con = _ro_connect(runtime / "live-cloud-v17-paper.sqlite3")
    raw_positions: list[dict] = []
    fills_by_pos: dict[int, list[dict]] = {}
    if con is not None:
        try:
            raw_positions = [
                dict(r)
                for r in con.execute("SELECT * FROM positions ORDER BY entry_ms DESC, position_id DESC")
            ]
            for f in con.execute("SELECT * FROM fills WHERE kind <> 'entry' ORDER BY time_ms ASC, fill_id ASC"):
                fills_by_pos.setdefault(int(f["position_id"]), []).append(dict(f))
        finally:
            con.close()
    else:
        fwd_path = ROOT / "yoyo/monitor/static/strategy-booklet/live-cloud-v17-forward.json"
        if fwd_path.is_file():
            try:
                data = json.loads(fwd_path.read_text(encoding="utf-8"))
                for idx, item in enumerate(data.get("recent_trades") or [], 1):
                    item = dict(item)
                    item.setdefault("position_id", idx)
                    item.setdefault("last_mark", item.get("mark_price"))
                    item.setdefault("last_mark_ms", item.get("mark_ms"))
                    raw_positions.append(item)
            except Exception:
                return []

    out: list[dict] = []
    for r in raw_positions:
        pos_id = int(r["position_id"])
        symbol_swap = _to_swap_symbol(r["symbol"])
        symbol = _to_ledger_symbol(symbol_swap)
        side = int(r["side"]) if int(r["side"]) in (-1, 1) else 1
        entry_ms = int(r["entry_ms"])
        entry_price = _finite(r.get("entry_price"))
        notional = _finite(r.get("initial_notional_usdt"))
        init_qty = _finite(r.get("initial_qty"))
        if entry_price <= 0 or notional <= 0 or entry_ms <= 0:
            continue

        is_closed = str(r.get("status") or "") == "closed"
        realized = _finite(r.get("realized_pnl"))
        if is_closed:
            exit_ms = max(entry_ms, int(r.get("exit_ms") or entry_ms))
            exit_price = _finite(r.get("exit_price"), default=0.0) or None
            pnl = realized
        else:
            mark = _finite(r.get("last_mark"), default=0.0)
            rem_qty = _finite(r.get("remaining_qty"), default=0.0)
            unreal = side * (mark - entry_price) * rem_qty if mark > 0 and rem_qty > 0 else 0.0
            pnl = realized + unreal
            exit_ms = max(entry_ms, int(r.get("last_mark_ms") or now_ms))
            exit_price = None

        return_pct = (100.0 * pnl / notional) if notional > 0 else 0.0
        exit_legs = []
        for f in fills_by_pos.get(pos_id, []):
            fp = _finite(f.get("price"), default=0.0)
            ft = int(f.get("time_ms") or 0)
            fq = abs(_finite(f.get("qty"), default=0.0))
            if fp > 0 and ft > 0:
                kind = str(f.get("kind") or "")
                phase = str(f.get("phase") or "open")
                exit_legs.append({
                    "time_ms": ft,
                    "start_ms": ft,
                    "end_ms": ft + (3_600_000 if phase == "intrabar" else 0),
                    "price": fp,
                    "action": kind,
                    "phase": phase,
                    "label": CLOUD_ACTION_LABEL.get(kind, kind or "平仓"),
                    "quantity": fq,
                    "share": (fq / init_qty) if init_qty > 0 else None,
                })

        reason_str = str(r.get("exit_reason") or ("open" if not is_closed else ""))
        fills = {
            "entry_price": entry_price,
            "exit_price": exit_price,
            "stop_price": _finite(r.get("stop_price"), default=0.0) or None,
            "entry_start_ms": entry_ms,
            "entry_end_ms": entry_ms,
            "exit_start_ms": exit_ms if is_closed else None,
            "exit_end_ms": exit_ms if is_closed else None,
            "execution_minutes": 60,
            "exit_kind": "point" if is_closed else "open",
        }
        if exit_legs:
            fills["exit_legs"] = exit_legs

        out.append({
            "id": PAPER_ID_BASE + pos_id,
            "paper_id": pos_id,
            "origin": "paper",
            "status": "closed" if is_closed else "open",
            "source": "OKX",
            "kind": "cloud-v17",
            "point_times": True,
            "symbol": symbol,
            "swap_symbol": symbol_swap,
            "side": side,
            "entry_ms": entry_ms,
            "exit_ms": exit_ms,
            "entry_start_ms": entry_ms,
            "pnl": pnl,
            "return_pct": return_pct,
            "event": str(r.get("event_id") or f"paper:live-cloud-v17:{pos_id}"),
            "exit_reason": reason_str,
            "exit_reason_label": CLOUD_ACTION_LABEL.get(reason_str, "持仓中" if not is_closed else reason_str),
            "entry_rules": {
                "status": "saved",
                "kind": "cloud-v17",
                "signal_close_ms": int(r.get("confirmed_ms") or entry_ms),
            },
            "fills": fills,
        })
    return out


def _breadth_paper_rows(runtime: Path, now_ms: int, quotes: dict | None = None) -> list[dict]:
    con = _ro_connect(runtime / "breadth-paper.sqlite3")
    if con is None:
        return []
    try:
        raw_rows = [
            dict(r)
            for r in con.execute(
                "SELECT p.*, s.n AS initial_n, s.new_n AS new_coins, s.decision_ms "
                "FROM positions p LEFT JOIN signals s ON s.id=p.signal_id "
                "WHERE p.funded=1 AND p.notional>0 AND p.entry_ms>0 AND p.entry>0 "
                "ORDER BY p.entry_ms DESC, p.id DESC"
            )
        ]
    finally:
        con.close()

    quotes = quotes or {}
    out: list[dict] = []
    for r in raw_rows:
        pos_id = int(r["id"])
        symbol_swap = _to_swap_symbol(r["symbol"])
        symbol = _to_ledger_symbol(symbol_swap)
        entry_ms = int(r["entry_ms"])
        entry_price = _finite(r["entry"])
        notional = _finite(r["notional"])
        is_closed = str(r.get("stage") or "") == "closed"
        if is_closed:
            exit_ms = max(entry_ms, int(r.get("exit_ms") or entry_ms))
            exit_price = _finite(r.get("exit"), default=0.0) or None
            pnl = _finite(r.get("pnl"))
            return_pct = (100.0 * pnl / notional) if notional > 0 else (_finite(r.get("net_bp")) / 100.0)
        else:
            exit_ms = max(entry_ms, int(now_ms))
            exit_price = None
            mark = _finite((quotes.get(symbol_swap) or {}).get("price"), default=0.0)
            pnl = (mark - entry_price) / entry_price * notional if mark > 0 else 0.0
            return_pct = (100.0 * pnl / notional) if notional > 0 else 0.0

        out.append({
            "id": PAPER_ID_BASE + pos_id,
            "paper_id": pos_id,
            "origin": "paper",
            "status": "closed" if is_closed else "open",
            "source": "OKX",
            "point_times": True,
            "symbol": symbol,
            "swap_symbol": symbol_swap,
            "side": 1,
            "entry_ms": entry_ms,
            "exit_ms": exit_ms,
            "entry_start_ms": entry_ms,
            "pnl": pnl,
            "return_pct": return_pct,
            "event": f"paper:live-breadth:{pos_id}",
            "exit_reason": "time_6d" if is_closed else "open",
            "exit_reason_label": "6天到期平仓" if is_closed else "持仓中",
            "entry_rules": {
                "status": "saved",
                "kind": "breadth",
                "initial": int(r["initial_n"]) if r.get("initial_n") is not None else None,
                "new_coins": int(r["new_coins"]) if r.get("new_coins") is not None else 0,
                "signal_close_ms": int(r.get("decision_ms") or entry_ms),
            },
            "fills": {
                "entry_price": entry_price,
                "exit_price": exit_price,
                "entry_start_ms": entry_ms,
                "entry_end_ms": entry_ms,
                "exit_start_ms": exit_ms if is_closed else None,
                "exit_end_ms": exit_ms if is_closed else None,
                "execution_minutes": 1,
                "exit_kind": "point" if is_closed else "open",
            },
        })
    return out


def _tl4h_paper_rows(track: str, runtime: Path, now_ms: int, quotes: dict | None = None) -> list[dict]:
    con = _ro_connect(runtime / "trendline-l3s1-paper.sqlite3")
    if con is None:
        return []
    try:
        raw_rows = [
            dict(r)
            for r in con.execute(
                "SELECT * FROM positions WHERE track=? AND taken=1 AND notional>0 "
                "AND entry_ms>0 AND entry>0 ORDER BY entry_ms DESC, id DESC",
                (track,),
            )
        ]
    finally:
        con.close()

    quotes = quotes or {}
    out: list[dict] = []
    for r in raw_rows:
        pos_id = int(r["id"])
        symbol_swap = _to_swap_symbol(r["symbol"])
        symbol = _to_ledger_symbol(symbol_swap)
        side = int(r["side"]) if int(r["side"]) in (-1, 1) else 1
        entry_ms = int(r["entry_ms"])
        entry_price = _finite(r["entry"])
        notional = _finite(r["notional"])
        is_closed = str(r.get("stage") or "") == "closed"
        if is_closed:
            exit_ms = max(entry_ms, int(r.get("exit_ms") or entry_ms))
            exit_price = _finite(r.get("exit_price"), default=0.0) or None
            pnl = _finite(r.get("pnl"))
            return_pct = (100.0 * pnl / notional) if notional > 0 else (_finite(r.get("net_bp")) / 100.0)
        else:
            exit_ms = max(entry_ms, int(now_ms))
            exit_price = None
            mark = _finite((quotes.get(symbol_swap) or {}).get("price"), default=0.0)
            pnl = side * (mark - entry_price) / entry_price * notional if mark > 0 else 0.0
            return_pct = (100.0 * pnl / notional) if notional > 0 else 0.0

        stop_price = _finite(r.get("stop"), default=0.0) or None
        target_price = _finite(r.get("target"), default=0.0) or None
        risk = _finite(r.get("risk"), default=0.0)
        stop_pct = round(100.0 * risk / entry_price, 2) if risk > 0 and entry_price > 0 else None
        tag = str(r.get("tag") or ("L3" if side == 1 else "S1"))
        reason_str = str(r.get("reason") or ("open" if not is_closed else ""))

        row = {
            "id": PAPER_ID_BASE + pos_id,
            "paper_id": pos_id,
            "origin": "paper",
            "status": "closed" if is_closed else "open",
            "source": "OKX",
            "point_times": True,
            "symbol": symbol,
            "swap_symbol": symbol_swap,
            "side": side,
            "tag": tag,
            "entry_ms": entry_ms,
            "exit_ms": exit_ms,
            "entry_start_ms": entry_ms,
            "pnl": pnl,
            "return_pct": return_pct,
            "event": f"paper:{track}:{pos_id}",
            "exit_reason": reason_str,
            "exit_reason_label": tl4h.REASON_LABEL.get(reason_str, "持仓中" if not is_closed else reason_str),
            "entry_rules": {
                "status": "saved",
                "kind": "tl4h_b3" if tag == "B3" else ("tl4h_l3" if side == 1 else "tl4h_s1"),
                "tag": tag,
                "stop_pct": stop_pct,
                "exit_label": tl4h.REASON_LABEL.get(reason_str, "持仓中" if not is_closed else reason_str),
            },
            "fills": {
                "entry_price": entry_price,
                "exit_price": exit_price,
                "stop_price": stop_price,
                "target_price": target_price,
                "entry_start_ms": entry_ms,
                "entry_end_ms": entry_ms,
                "exit_start_ms": exit_ms if is_closed else None,
                "exit_end_ms": exit_ms if is_closed else None,
                "execution_minutes": 60,
                "exit_kind": "point" if is_closed else "open",
            },
        }
        if all(r.get(k) is not None for k in ("a_ms", "a_price", "b_ms", "b_price")):
            row["trendline"] = {
                "a_ms": int(r["a_ms"]),
                "a_price": float(r["a_price"]),
                "b_ms": int(r["b_ms"]),
                "b_price": float(r["b_price"]),
                "stop_price": stop_price,
                "target_price": target_price,
                "side": side,
                "tag": tag,
            }
        out.append(row)
    return out


def paper_rows(track: str, *, runtime=None, now_ms: int | None = None, quotes: dict | None = None) -> list[dict]:
    rt = resolve_runtime(runtime)
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    if track in RECLAIM_TRACKS:
        return _reclaim_paper_rows(track, rt, now, quotes=quotes)
    if track == cloud.TRACK:
        return _cloud_paper_rows(rt, now)
    if track == "live-breadth":
        return _breadth_paper_rows(rt, now, quotes=quotes)
    if track in tl4h.TRACKS:
        return _tl4h_paper_rows(track, rt, now, quotes=quotes)
    return []


def paper_summary(rows: list[dict]) -> dict:
    open_count = sum(1 for r in rows if r.get("status") == "open")
    closed_count = len(rows) - open_count
    closed_pnl = sum(_finite(r.get("pnl")) for r in rows if r.get("status") != "open")
    return {
        "count": len(rows),
        "open_count": open_count,
        "closed_count": closed_count,
        "closed_pnl": closed_pnl,
    }


def paper_candles(
    track: str,
    trade: int,
    period: str,
    chart_history,
    *,
    runtime=None,
    quotes: dict | None = None,
) -> dict:
    if chart_history is None:
        raise ValueError("paper_chart_history_unavailable")
    now_ms = int(chart_history.candles.client.clock())
    rows = paper_rows(track, runtime=runtime, now_ms=now_ms, quotes=quotes)
    row = next((r for r in rows if r["id"] == trade), None)
    if row is None:
        raise KeyError("trade_not_found")
    swap_symbol = row.get("swap_symbol") or _to_swap_symbol(row["symbol"])
    entry_ms = int(row["entry_ms"])
    is_open = row.get("status") == "open"
    exit_ms = max(entry_ms, now_ms if is_open else int(row["exit_ms"]))
    # Non-Monday strategies (12H cloud / 4H trendline) should not fail if a newly listed coin lacks a Monday range.
    require_weekly = track in RECLAIM_TRACKS or track == "live-breadth"
    window = chart_history.trade_window(
        swap_symbol,
        period,
        entry_ms,
        exit_ms,
        require_weekly=require_weekly,
        allow_gaps=True,
    )
    payload = {
        "schema": 1,
        "origin": "paper",
        "track": track,
        "trade_id": trade,
        "symbol": row["symbol"],
        "swap_symbol": swap_symbol,
        "source": "OKX",
        "bar": window["bar"],
        "timezone": window.get("timezone", "America/New_York"),
        "candles": window["candles"],
        "weekly_ranges": window.get("weekly_ranges", []),
        "now_ms": window["now_ms"],
        "last_close_ms": window["last_close_ms"],
        "backtestTrade": row,
        "note": (
            "OKX 前向模拟实跑行情（仅模拟，不下真单）。"
            + ("当前持仓中，仅标记入场与参考线。" if is_open else "标线为前向模拟实际成交记录，独立于历史回测账本。")
        ),
    }
    if row.get("trendline"):
        tl = dict(row["trendline"])
        tl["entry_ms"] = entry_ms
        tl["exit_ms"] = exit_ms
        tl["end_ms"] = min(window["now_ms"], exit_ms + 6 * 3_600_000)
        payload["trendline"] = tl
    return payload
