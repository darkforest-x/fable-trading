"""Booklet and historical trade-chart projections for live-tl4h-combo and live-tl4h-l3.

Sources:
  - NautilusTrader 1.231.0 full-history fills: experiments/active/exp-trendline4h-reclaim-matrix-20261123-v1
  - Single-variable structural ablation & friction/MTM stress tests: experiments/active/exp-trendline4h-opt-ablation-20261123-v1
  - Design reference: Stitch 8978791379095391159 / screen b68a20f625754c90bcb269e72f43844c (Apple Glass)

Both accounts start from 1,000 USDT on enablement with no historical P&L injected.
Historical ledgers are strictly read-only projections of saved NautilusTrader fills.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
EXP_MATRIX = ROOT / "experiments/active/exp-trendline4h-reclaim-matrix-20261123-v1"
EXP_OPT = ROOT / "experiments/active/exp-trendline4h-opt-ablation-20261123-v1"
EXP_B3 = ROOT / "experiments/active/exp-breadth-alarm-then-1h-break-long-20261126-v1"
EXP_SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
FROZEN_LEDGERS = EXP_OPT / "booklet_ledgers.json.gz"
FROZEN_B3_LEDGER = EXP_B3 / "booklet_b3_ledger.json.gz"
BOOK = Path(__file__).with_name("static") / "strategy-booklet"

COMBO_TRACK = "live-tl4h-combo"
L3_TRACK = "live-tl4h-l3"
B3_TRACK = "live-tl4h-b3"
TRACKS = (COMBO_TRACK, L3_TRACK, B3_TRACK)

H1_MS = 3_600_000
H4_MS = 4 * H1_MS
CUTOFF_MS = 1794225600000  # 2026-11-09 12:00 UTC
START_MS = 1640995200000   # 2022-01-01 00:00 UTC
B3_START_MS = 1583020800000  # 2020-03-01 00:00 UTC

REASON_MAP = {
    (1, 0): "time_240h",
    (1, 1): "sl",
    (1, 3): "h1_cloud",
    (-1, 0): "time_336h",
    (-1, 1): "sl",
    (-1, 4): "tp_5r",
}

REASON_LABEL = {
    "time_240h": "240h到期平仓",
    "time_336h": "336h到期平仓",
    "sl": "止损",
    "h1_cloud": "1H云带翻红平仓",
    "tp_5r": "5R限价止盈",
}

RULES = {
    COMBO_TRACK: (
        "4H V1.9 主下降压力线多空合一策略（L3 做多 + S1 做空）。"
        "L3 做多：4H 压力线有效期内，1H 收盘首次上破压力线且本币 1H EMA20>EMA50、BTC 4H EMA20>EMA50，收盘市价入场；"
        "止损取突破前 11 根 1H 低点（夹在 0.4%–6.5%），1H 云带翻红或满 240h（10 天）市价退出。"
        "S1 做空：连续 2 根 4H 收盘上破压力线（+0.15 ATR）后，30 根 4H 内冲高未超 +6.5% 且 4H 收盘重新跌回线下方开空；"
        "止损取突破以来高点与收盘+0.5 ATR 较大值（夹在 0.4%–6.5%），5R 限价止盈或满 336h（14 天）平仓。"
        "资金管理：1,000U 起步，等风险 1.5%/笔，最多 6 槽，单槽名义上限 0.75x 权益，3x 杠杆，同币不重开。"
        "OKX Lv1 真实费率（maker 2bp / taker 5bp），不含滑点与资金费。"
    ),
    L3_TRACK: (
        "4H V1.9 主下降压力线纯净做多底座（仅 L3，不做空 S1）。"
        "与 live-tl4h-combo 共享同一套 L3 信号与仓位公式：4H 压力线有效期内，1H 收盘首次上破压力线、"
        "本币 1H EMA20>EMA50 且 BTC 4H EMA20>EMA50 时收盘市价入场；止损取突破前 11 根 1H 低点（夹在 0.4%–6.5%），"
        "1H 云带翻红或满 240h（10 天）市价退出。"
        "资金管理：1,000U 起步，等风险 1.5%/笔，最多 6 槽，单槽名义上限 0.75x 权益，3x 杠杆。"
        "OKX Lv1 真实费率（taker 5bp/边），不含滑点与资金费。"
    ),
    B3_TRACK: (
        "4H V1.9 主下降压力线三步共振做多策略（B3：全局急跌洗盘报警 + BTC 4H 绿云 + 高流动龙头 1H 突破）。"
        "三步入场条件：① 真实全市场下轨 1.618 急跌报警（OKX 5m ≥ 25 币 / 历史币安 ≥ 40 币）确认后 72 小时内；"
        "② BTC 4H EMA20 > EMA50 绿云确认右侧二次探底企稳；③ 个币 1H 收盘首次上破 V1.9 4H 下降压力线（24h 同币去重，"
        "原始止损前低距离在 1.0%–25.0% 内，同小时按成交额优先录取），1H 云带翻红或满 240h（10 天）市价退出。"
        "资金管理：1,000U 独立起步，等风险 1.2%/笔，滚动 24h 限开 2 笔，最多 6 槽，单槽名义上限 0.75x 权益，3x 杠杆，排除稳定币与 BTC。"
        "OKX Lv1 真实费率（taker 5bp/边），历史基础账本不含滑点与资金费（压测另报 10bp/15bp 滑点与真实资金费）。"
    ),
}

LIMITATIONS = {
    COMBO_TRACK: (
        "live- 标识可在收盘后执行的无前视规则，当前只跑模拟，不下真单。历史回测覆盖本机 52 个老牌永续山寨币（2022–2026），存在一定幸存者偏差；"
        "单边仅 L3 做多严格通过 1:2 随机对照显著性检验（p=0.0002），S1 做空在 2026 年单边回撤且未过 p<0.05，多空合一属于事后组合发现，须与 live-tl4h-l3 并排前向观察。"
        "历史基础曲线未扣滑点与资金费；压测显示市价单边 10bp 滑点下终值由 36,764U 降至 21,469U（盘中 MTM 最大回撤 43.5%），15bp+资金费下为 13,537U（盘中 DD 47.8%）。"
        "前向模拟额外启用 OKX 24h 成交额 ≥ 500 万 U 流动性过滤，从启用时刻 1,000U 独立起步。"
    ),
    L3_TRACK: (
        "live- 标识可在收盘后执行的无前视规则，当前只跑模拟，不下真单。历史回测覆盖本机 52 个老牌永续山寨币（2022–2026），5 年每年全正且严格跑赢 1:2 随机对照（超额 +0.580R，p=0.0002）。"
        "历史基础曲线已扣 OKX Lv1 手续费但未扣滑点与资金费；压测显示单边 10bp 滑点下终值由 9,430U 降至 6,090U，15bp+资金费下为 4,427U。"
        "实盘与 live-tl4h-combo 共享 L3 信号用于剥离验证 S1 空头的真实前向贡献；前向模拟额外启用 24h 成交额 ≥ 500 万 U 过滤，从启用时刻 1,000U 独立起步。"
    ),
    B3_TRACK: (
        "live- 标识可在收盘后执行的无前视规则，当前只跑模拟，不下真单。历史回测覆盖 632 个永续合约 6 年（2020.03–2026.10，处女封印 OOS 为 2025.07–2026.10）："
        "1.2% 等风险 + 24h 限开 2 笔在 0 滑点下全期 209 笔 1,000U → 2,031U（5m MTM DD 31.78%），单边 10bp 滑点下全期 1,806U（IS 1,317U DD 16.23% / OOS 1,371U DD 25.12% / FULL DD 33.92%），全部守住 35% 盘中回撤红线。"
        "证据局限：处女 OOS 单段仅 67 个信号日，全样本周聚类 Bootstrap p=0.252（全 6 年 p=0.042），且实盘采用 OKX spike-alerts 25 币下轨报警近似映射历史币安 40 币阈值，故列为前向模拟对照观察，不得直接真金实盘。"
        "前向模拟保留股票与商品永续、仅排除稳定币与 BTC，启用 OKX 24h 成交额 ≥ 500 万 U 过滤，从启用时刻 1,000U 独立起步。"
    ),
}


def _git_head() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def _build_portfolio_records(track: str) -> tuple[list[dict], list[dict]]:
    """Build deterministic equal-risk 1.5% (6 slots, 0.75x cap, 3x lev) records from frozen NautilusTrader fills."""
    import numpy as np
    import pandas as pd

    res = pd.read_csv(EXP_MATRIX / "results.csv", low_memory=False)
    tr = pd.read_csv(EXP_MATRIX / "trades.csv", low_memory=False)
    tr_meta = tr[["trade_id", "a_ms", "a_price", "b_ms", "b_price", "tick", "dec"]]

    if track == COMBO_TRACK:
        mask = (
            (res["kind"] == "signal")
            & (res["tier"] == "ALTS_core52")
            & (
                ((res["scenario"] == "L3_1h_break_btc_bull_long") & (res["exit_arm"] == "h1_cloud_exit"))
                | ((res["scenario"] == "S1_4h_break_reclaim_short") & (res["exit_arm"] == "tp_5r"))
            )
        )
    elif track == L3_TRACK:
        mask = (
            (res["kind"] == "signal")
            & (res["tier"] == "ALTS_core52")
            & (res["scenario"] == "L3_1h_break_btc_bull_long")
            & (res["exit_arm"] == "h1_cloud_exit")
        )
    else:
        raise ValueError(f"unknown_tl4h_track:{track}")

    sig = res[mask].merge(tr_meta, on="trade_id", how="left").copy()
    sig["entry_ms"] = sig["confirm_close_ms"].astype(np.int64)
    sig["exit_ms"] = sig["entry_ms"] + np.maximum(1, sig["hold_h"].astype(np.int64)) * H1_MS
    sig["risk_frac"] = sig["risk"].to_numpy(float) / sig["entry"].to_numpy(float)
    sig = sig.sort_values(["entry_ms", "symbol", "scenario"]).reset_index(drop=True)

    init_eq = 1000.0
    slots = 6
    risk_pct = 0.015
    max_slot_x = 0.75
    leverage = 3.0
    cash_eq = init_eq
    open_pos: list[dict] = []
    settled: list[dict] = []

    def settle_until(ts_ms: int):
        nonlocal cash_eq, open_pos
        closing = [p for p in open_pos if p["exit_ms"] <= ts_ms]
        closing.sort(key=lambda x: (x["exit_ms"], x["open_seq"]))
        for p in closing:
            cash_eq = max(0.0, cash_eq + p["pnl"])
            p["equity_after"] = cash_eq
            settled.append(p)
        open_pos = [p for p in open_pos if p["exit_ms"] > ts_ms]

    open_seq = 0
    for r in sig.itertuples(index=False):
        em = int(r.entry_ms)
        settle_until(em)
        if cash_eq <= 1.0:
            break
        if len(open_pos) >= slots or any(p["symbol_swap"] == r.symbol for p in open_pos):
            continue
        open_seq += 1
        target_notional = (cash_eq * risk_pct) / max(float(r.risk_frac), 1e-4)
        notional = min(target_notional, cash_eq * max_slot_x)
        margin = notional / leverage
        pnl = notional * (float(r.net_notional_bp) / 10000.0)
        if pnl < -margin:
            pnl = -margin
        side = int(r.side)
        reason_code = int(r.reason)
        reason_key = REASON_MAP.get((side, reason_code), f"code_{reason_code}")
        is_l3 = side == 1
        open_pos.append({
            "open_seq": open_seq,
            "trade_id": str(r.trade_id),
            "raw_sym": str(r.raw_sym),
            "symbol_swap": str(r.symbol),
            "symbol": f"{r.raw_sym}USDT",
            "side": side,
            "tag": "L3" if is_l3 else "S1",
            "scenario": str(r.scenario),
            "entry_ms": em,
            "exit_ms": int(r.exit_ms),
            "hold_h": int(r.hold_h),
            "entry_price": float(r.entry),
            "stop_price": float(r.stop),
            "target_price": float(r.target_price) if pd.notna(r.target_price) else None,
            "exit_price": float(r.exit_price),
            "risk": float(r.risk),
            "stop_pct": round(float(r.risk_frac) * 100.0, 2),
            "net_r": float(r.net_r),
            "net_bp": float(r.net_notional_bp),
            "notional": float(notional),
            "margin": float(margin),
            "pnl": float(pnl),
            "return_pct": float(100.0 * pnl / notional),
            "reason": reason_key,
            "reason_code": reason_code,
            "a_ms": int(r.a_ms),
            "a_price": float(r.a_price),
            "b_ms": int(r.b_ms),
            "b_price": float(r.b_price),
            "dec": int(r.dec),
        })

    settle_until(10**18)

    # Number settled rows 1..N in monotonic settlement order so strategy_booklet_metrics.project reconciles exactly
    capital_rows = [
        {
            "time_ms": START_MS,
            "equity": init_eq,
            "pnl": 0.0,
            "cashflow": 0.0,
            "stake_budget": init_eq,
            "notional": 0.0,
            "trade_id": "",
            "symbol": "",
            "side": 0,
            "net_bp": float("nan"),
            "entry_ms": float("nan"),
            "reason": "",
        }
    ]
    trade_rows: list[dict] = []
    for idx, p in enumerate(settled, 1):
        p["id"] = idx
        capital_rows.append({
            "time_ms": p["exit_ms"],
            "equity": p["equity_after"],
            "pnl": p["pnl"],
            "cashflow": 0.0,
            "stake_budget": 0.0,
            "notional": p["notional"],
            "trade_id": p["trade_id"],
            "symbol": p["symbol"],
            "side": p["side"],
            "net_bp": p["net_bp"],
            "entry_ms": p["entry_ms"],
            "reason": p["reason"],
        })
        trade_rows.append({
            "id": idx,
            "symbol": p["symbol"],
            "raw_sym": p["raw_sym"],
            "event": p["trade_id"],
            "side": p["side"],
            "tag": p["tag"],
            "entry_ms": p["entry_ms"],
            "exit_ms": p["exit_ms"],
            "entry_start_ms": p["entry_ms"] - (H1_MS if p["side"] == 1 else H4_MS),
            "hold_h": p["hold_h"],
            "pnl": p["pnl"],
            "return_pct": p["return_pct"],
            "exit_reason": p["reason"],
            "entry_rules": {
                "status": "saved",
                "kind": "tl4h_l3" if p["side"] == 1 else "tl4h_s1",
                "tag": p["tag"],
                "stop_pct": p["stop_pct"],
                "net_r": round(p["net_r"], 2),
                "exit_label": REASON_LABEL.get(p["reason"], p["reason"]),
                "source_net_bp": p["net_bp"],
            },
            "fills": {
                "entry_price": p["entry_price"],
                "exit_price": p["exit_price"],
                "stop_price": p["stop_price"],
                "target_price": p["target_price"],
                "entry_start_ms": p["entry_ms"] - H1_MS if p["side"] == 1 else p["entry_ms"],
                "entry_end_ms": p["entry_ms"],
                "exit_start_ms": p["exit_ms"] - H1_MS if p["reason"] in ("sl", "tp_5r") else p["exit_ms"],
                "exit_end_ms": p["exit_ms"],
                "execution_minutes": 60,
                "exit_kind": "interval" if p["reason"] in ("sl", "tp_5r") else "point",
            },
            "trendline": {
                "a_ms": p["a_ms"],
                "a_price": p["a_price"],
                "b_ms": p["b_ms"],
                "b_price": p["b_price"],
                "stop_price": p["stop_price"],
                "target_price": p["target_price"],
                "side": p["side"],
                "tag": p["tag"],
            },
        })
    return trade_rows, capital_rows


def _build_b3_portfolio_records() -> tuple[list[dict], list[dict], int]:
    """Build deterministic B3 (1.2% equal-risk, 6 slots, 0.75x cap, 3x lev, 24h burst<=2) records from frozen parquet."""
    import numpy as np
    import pandas as pd

    p1 = pd.read_parquet(EXP_B3 / "all_signal_trades_with_funding.parquet")
    p2 = pd.read_parquet(EXP_SHARED / "v19_events_1h_main632.parquet")
    brk = p2[p2["kind"] == "break"][["symbol", "confirmed_ms", "a_ms", "a_price", "b_ms", "b_price"]].drop_duplicates(
        ["symbol", "confirmed_ms"]
    )
    sig = p1[(p1["hrs_since_abs40"] <= 72.0) & (p1["btc_4h_bull"] == 1)].merge(
        brk, left_on=["symbol", "entry_ms"], right_on=["symbol", "confirmed_ms"], how="left"
    ).copy()
    sig["turn_sort"] = sig["turnover_30d_usd"].fillna(0.0)
    sig = sig.sort_values(["entry_ms", "turn_sort", "symbol"], ascending=[True, False, True]).reset_index(drop=True)
    n_candidates = int(len(sig))

    init_eq = 1000.0
    slots = 6
    risk_pct = 0.012
    max_slot_x = 0.75
    leverage = 3.0
    max_burst = 2
    cash_eq = init_eq
    open_pos: list[dict] = []
    settled: list[dict] = []
    recent_entry_ms: list[int] = []

    def settle_until(ts_ms: int):
        nonlocal cash_eq, open_pos
        closing = [p for p in open_pos if p["exit_ms"] <= ts_ms]
        closing.sort(key=lambda x: (x["exit_ms"], x["open_seq"]))
        for p in closing:
            cash_eq = max(0.0, cash_eq + p["pnl"])
            p["equity_after"] = cash_eq
            settled.append(p)
        open_pos = [p for p in open_pos if p["exit_ms"] > ts_ms]

    open_seq = 0
    for r in sig.itertuples(index=False):
        em = int(r.entry_ms)
        xm = int(r.exit_ms)
        sym = str(r.symbol)
        settle_until(em)
        if cash_eq <= 10.0 or len(open_pos) >= slots or any(p["symbol"] == sym for p in open_pos):
            continue
        recent_entry_ms = [t for t in recent_entry_ms if em - t < 24 * H1_MS]
        if len(recent_entry_ms) >= max_burst:
            continue
        used_margin = sum(p["margin"] for p in open_pos)
        free_eq = cash_eq - used_margin
        if free_eq <= 10.0:
            continue

        ep = float(r.entry)
        rk = float(r.risk)
        rk_frac = rk / ep
        notional = min(cash_eq * risk_pct / max(rk_frac, 1e-6), cash_eq * max_slot_x)
        margin = notional / leverage
        if margin > free_eq:
            margin = free_eq
            notional = margin * leverage
        if notional < 10.0:
            continue

        open_seq += 1
        r_val = float(r.net_r_0slip)
        pnl = notional * rk_frac * r_val
        if pnl < -margin:
            pnl = -margin
        net_bp = float(10000.0 * pnl / notional)
        reason_code = int(r.reason)
        reason_key = REASON_MAP.get((1, reason_code), f"code_{reason_code}")
        raw_sym = sym[:-4] if sym.endswith("USDT") else sym
        open_pos.append({
            "open_seq": open_seq,
            "trade_id": str(r.trade_id),
            "raw_sym": raw_sym,
            "symbol_swap": f"{raw_sym}-USDT-SWAP",
            "symbol": sym,
            "side": 1,
            "tag": "B3",
            "scenario": "B3_abs40_72h_btc4h_bull",
            "entry_ms": em,
            "exit_ms": xm,
            "hold_h": int(r.hold_h),
            "entry_price": ep,
            "stop_price": float(r.stop),
            "target_price": None,
            "exit_price": float(r.exit_price),
            "risk": rk,
            "stop_pct": round(rk_frac * 100.0, 2),
            "net_r": r_val,
            "net_bp": net_bp,
            "notional": float(notional),
            "margin": float(margin),
            "pnl": float(pnl),
            "return_pct": float(100.0 * pnl / notional),
            "reason": reason_key,
            "reason_code": reason_code,
            "a_ms": int(r.a_ms),
            "a_price": float(r.a_price),
            "b_ms": int(r.b_ms),
            "b_price": float(r.b_price),
        })
        recent_entry_ms.append(em)

    settle_until(10**18)

    capital_rows = [
        {
            "time_ms": B3_START_MS,
            "equity": init_eq,
            "pnl": 0.0,
            "cashflow": 0.0,
            "stake_budget": init_eq,
            "notional": 0.0,
            "trade_id": "",
            "symbol": "",
            "side": 0,
            "net_bp": float("nan"),
            "entry_ms": float("nan"),
            "reason": "",
        }
    ]
    trade_rows: list[dict] = []
    for idx, p in enumerate(settled, 1):
        p["id"] = idx
        capital_rows.append({
            "time_ms": p["exit_ms"],
            "equity": p["equity_after"],
            "pnl": p["pnl"],
            "cashflow": 0.0,
            "stake_budget": 0.0,
            "notional": p["notional"],
            "trade_id": p["trade_id"],
            "symbol": p["symbol"],
            "side": p["side"],
            "net_bp": p["net_bp"],
            "entry_ms": p["entry_ms"],
            "reason": p["reason"],
        })
        trade_rows.append({
            "id": idx,
            "symbol": p["symbol"],
            "raw_sym": p["raw_sym"],
            "event": p["trade_id"],
            "side": 1,
            "tag": "B3",
            "entry_ms": p["entry_ms"],
            "exit_ms": p["exit_ms"],
            "entry_start_ms": p["entry_ms"] - H1_MS,
            "hold_h": p["hold_h"],
            "pnl": p["pnl"],
            "return_pct": p["return_pct"],
            "exit_reason": p["reason"],
            "entry_rules": {
                "status": "saved",
                "kind": "tl4h_b3",
                "tag": "B3",
                "stop_pct": p["stop_pct"],
                "net_r": round(p["net_r"], 2),
                "exit_label": REASON_LABEL.get(p["reason"], p["reason"]),
                "source_net_bp": p["net_bp"],
            },
            "fills": {
                "entry_price": p["entry_price"],
                "exit_price": p["exit_price"],
                "stop_price": p["stop_price"],
                "target_price": None,
                "entry_start_ms": p["entry_ms"] - H1_MS,
                "entry_end_ms": p["entry_ms"],
                "exit_start_ms": p["exit_ms"] - H1_MS if p["reason"] == "sl" else p["exit_ms"],
                "exit_end_ms": p["exit_ms"],
                "execution_minutes": 60,
                "exit_kind": "interval" if p["reason"] == "sl" else "point",
            },
            "trendline": {
                "a_ms": p["a_ms"],
                "a_price": p["a_price"],
                "b_ms": p["b_ms"],
                "b_price": p["b_price"],
                "stop_price": p["stop_price"],
                "target_price": None,
                "side": 1,
                "tag": "B3",
            },
        })
    return trade_rows, capital_rows, n_candidates


def _ensure_frozen():
    if not FROZEN_LEDGERS.is_file():
        publish_booklet()


def _ensure_frozen_b3():
    if not FROZEN_B3_LEDGER.is_file():
        publish_b3_booklet()


@lru_cache(maxsize=2)
def _load_frozen(mtime_ns: int, size: int) -> dict:
    with gzip.open(FROZEN_LEDGERS, "rt", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=2)
def _load_frozen_b3(mtime_ns: int, size: int) -> dict:
    with gzip.open(FROZEN_B3_LEDGER, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def ledger(track: str) -> dict:
    if track not in TRACKS:
        raise ValueError("unknown_strategy")
    if track == B3_TRACK:
        _ensure_frozen_b3()
        st = FROZEN_B3_LEDGER.stat()
        return _load_frozen_b3(st.st_mtime_ns, st.st_size)
    _ensure_frozen()
    st = FROZEN_LEDGERS.stat()
    bundle = _load_frozen(st.st_mtime_ns, st.st_size)
    return bundle[track]


@lru_cache(maxsize=12)
def _load_symbol_1h(raw_sym: str) -> list[dict]:
    """Load full multi-year 1H OHLC + causal EMA20/50 (prefers 632-coin shared 1H archive when present)."""
    import numpy as np
    import pandas as pd

    npz_sym = raw_sym if raw_sym.endswith("USDT") else f"{raw_sym}USDT"
    npz_path = EXP_SHARED / "data_1h" / f"{npz_sym}.npz"
    if npz_path.is_file():
        z = np.load(npz_path)
        ts_arr = z["ts"].astype(np.int64)
        o_arr = z["open"].astype(float)
        h_arr = z["high"].astype(float)
        l_arr = z["low"].astype(float)
        c_arr = z["close"].astype(float)
        v_arr = z["volume"].astype(float) if "volume" in z else np.zeros(len(ts_arr), dtype=float)
        e20 = pd.Series(c_arr).ewm(span=20, adjust=False).mean().to_numpy(float)
        e50 = pd.Series(c_arr).ewm(span=50, adjust=False).mean().to_numpy(float)
        return [
            {
                "time": int(ts_arr[i]),
                "open": float(o_arr[i]),
                "high": float(h_arr[i]),
                "low": float(l_arr[i]),
                "close": float(c_arr[i]),
                "volume": float(v_arr[i]) if math.isfinite(float(v_arr[i])) and float(v_arr[i]) >= 0 else 0.0,
                "ema20": float(e20[i]),
                "ema50": float(e50[i]),
                "ema_ready": i >= 50,
            }
            for i in range(len(ts_arr))
        ]

    kd_files = sorted((ROOT / "data/crypto/market/kline_deep").glob(f"okx_{raw_sym}_USDT_SWAP_15m_*.csv"))
    if not kd_files:
        raise FileNotFoundError(f"missing_kline_deep:{raw_sym}")
    df15 = pd.read_csv(kd_files[0], usecols=["ts", "open", "high", "low", "close", "volume"])
    df15["ts"] = df15["ts"].astype(np.int64)
    for col in ("open", "high", "low", "close", "volume"):
        df15[col] = df15[col].astype(float)
    df15 = df15.sort_values("ts").drop_duplicates("ts")
    df15["ts1"] = (df15["ts"] // H1_MS) * H1_MS
    g1 = df15.groupby("ts1", as_index=False).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"),
        close=("close", "last"), volume=("volume", "sum"), cnt=("ts", "count"),
    )
    g1 = g1[g1["cnt"] == 4].rename(columns={"ts1": "ts"})[["ts", "open", "high", "low", "close", "volume"]]

    h1_frames = [g1]
    for d in (
        ROOT / "data/crypto/market/okx_swap_1h_windows_20261109",
        ROOT / "experiments/active/exp-trendline4h-v19-touch-short-20261117-v1/cache_1h",
    ):
        p = d / f"okx_{raw_sym}_USDT_SWAP_1H.csv"
        if p.exists():
            sub = pd.read_csv(p)
            if "volume" not in sub.columns:
                sub["volume"] = 0.0
            h1_frames.insert(0, sub[["ts", "open", "high", "low", "close", "volume"]])
    g1 = pd.concat(h1_frames, ignore_index=True)
    g1["ts"] = g1["ts"].astype(np.int64)
    g1 = g1[g1["ts"] + H1_MS <= CUTOFF_MS].drop_duplicates("ts", keep="first").sort_values("ts").reset_index(drop=True)

    min_px = float(g1["low"].min())
    dec = 6 if min_px < 0.01 else (5 if min_px < 0.1 else (4 if min_px < 10 else (3 if min_px < 100 else 2)))
    tick = float(Decimal(10) ** -dec)
    for col in ("open", "high", "low", "close"):
        g1[col] = np.round(g1[col].astype(float) / tick) * tick

    e20 = g1["close"].ewm(span=20, adjust=False).mean().to_numpy(float)
    e50 = g1["close"].ewm(span=50, adjust=False).mean().to_numpy(float)
    out = []
    for idx, r in enumerate(g1.itertuples(index=False)):
        out.append({
            "time": int(r.ts),
            "open": float(r.open),
            "high": float(r.high),
            "low": float(r.low),
            "close": float(r.close),
            "volume": float(r.volume) if math.isfinite(float(r.volume)) and float(r.volume) >= 0 else 0.0,
            "ema20": float(e20[idx]),
            "ema50": float(e50[idx]),
            "ema_ready": idx >= 50,
        })
    return out


def _aggregate_bars(bars_1h: list[dict], step_ms: int) -> list[dict]:
    if step_ms == H1_MS:
        return bars_1h
    if step_ms % H1_MS != 0:
        raise ValueError("tl4h_min_period_is_1h")
    need = step_ms // H1_MS
    buckets: dict[int, list[dict]] = {}
    for b in bars_1h:
        k = (b["time"] // step_ms) * step_ms
        buckets.setdefault(k, []).append(b)
    out = []
    for k in sorted(buckets):
        grp = buckets[k]
        if len(grp) != need:
            continue
        out.append({
            "time": k,
            "open": grp[0]["open"],
            "high": max(x["high"] for x in grp),
            "low": min(x["low"] for x in grp),
            "close": grp[-1]["close"],
            "volume": sum(x["volume"] for x in grp),
            "ema20": grp[-1]["ema20"],
            "ema50": grp[-1]["ema50"],
            "ema_ready": grp[-1]["ema_ready"],
        })
    return out


def candles(track: str, trade: int, period: str = "1H") -> dict:
    """Return frozen 1H/4H/12H/1D historical candles + 4H trendline + 1H EMA20/50 for one funded trade."""
    period_map = {"1H": H1_MS, "4H": H4_MS, "12H": 12 * H1_MS, "1D": 24 * H1_MS}
    use_period = period if period in period_map else "1H"
    step = period_map[use_period]

    rows = ledger(track)["rows"]
    row = next((r for r in rows if r["id"] == trade), None)
    if row is None:
        raise KeyError("trade_not_found")

    raw_sym = row["raw_sym"]
    full_1h = _load_symbol_1h(raw_sym)
    tl = row["trendline"]

    # Window covers from before anchor B (or anchor A on 4H) through post-exit context
    if use_period == "1H":
        start = min(row["entry_ms"] - 72 * H1_MS, max(tl["b_ms"] - 24 * H1_MS, row["entry_ms"] - 360 * H1_MS))
        end = row["exit_ms"] + 48 * H1_MS
    else:
        start = min(tl["a_ms"] - 10 * step, row["entry_ms"] - 120 * step)
        end = row["exit_ms"] + 28 * step

    bars_all = _aggregate_bars(full_1h, step)
    display = [b for b in bars_all if start <= b["time"] <= end]
    if not display:
        raise ValueError("empty_saved_window")

    edge = display[-1]["time"] + step
    return {
        "schema": 1,
        "track": track,
        "trade_id": trade,
        "symbol": row["symbol"],
        "source": "OKX",
        "bar": use_period,
        "timezone": "Asia/Shanghai",
        "candles": display,
        "levels": [],
        "weekly_ranges": [],
        "trendline": {
            **tl,
            "entry_ms": row["entry_ms"],
            "exit_ms": row["exit_ms"],
            "end_ms": min(edge, row["exit_ms"] + 6 * step),
        },
        "now_ms": edge,
        "last_close_ms": edge,
        "backtestTrade": row,
        "note": (
            f"OKX 52核心山寨币历史行情（{use_period}）；深色斜线为 V1.9 4H 下降压力线，"
            f"蓝/橙线为 1H EMA20/50 云带边界，红虚线为止损价。手续费按 OKX Lv1 实测扣除，不含滑点与资金费。"
        ),
    }


def _controls_table() -> dict:
    sum_df_path = EXP_MATRIX / "summary_table.csv"
    import pandas as pd
    df = pd.read_csv(sum_df_path)
    picks = [
        ("L3_1h_break_btc_bull_long", "h1_cloud_exit", "L3 做多 · 1H云带 (240h)"),
        ("L3_1h_break_btc_bull_long", "tp_3r", "L3 做多 · 3R 止盈 (对照)"),
        ("S1_4h_break_reclaim_short", "tp_5r", "S1 做空 · 5R 止盈 (336h)"),
    ]
    rows = []
    for scen, arm, title in picks:
        sub = df[(df["tier"] == "ALTS_core52") & (df["scenario"] == scen) & (df["exit_arm"] == arm)]
        if sub.empty:
            continue
        r = sub.iloc[0]
        rows.append([
            title,
            f"{int(r['n_sig'])} 笔",
            f"{float(r['win_pct']):.1f}%",
            f"{float(r['mean_net_r']):+.3f}R",
            f"{float(r['ctrl_mean_r']):+.3f}R",
            f"{float(r['excess_r']):+.3f}R",
        ])
    return {
        "note": "每笔信号在同币种 ±30 天无重叠区间内随机抽取 2 笔同方向、同止损百分比、同出场规则的对照交易（1:2 匹配随机对照，NautilusTrader 1.231.0 真实费率撮合）。L3 做多严格显著（p=0.0002），S1 做空未过 p<0.05。",
        "headers": ["子策略", "样本", "胜率", "信号均R", "随机对照", "超额净R"],
        "rows": rows,
    }


def _stress_section(track: str) -> dict:
    opt = json.loads((EXP_OPT / "summary.json").read_text(encoding="utf-8"))
    target = "V0_基线_等风险1.5%" if track == COMBO_TRACK else "V3_纯做多L3_去上限(1.5%)"
    rows = []
    for item in opt.get("stress", []):
        if item["strategy"] != target:
            continue
        rows.append([
            item["stress"].split("_", 1)[-1],
            f"{item['final_u']:,.1f} U ({item['mult']:.2f}x)",
            f"{item['realized_dd_pct']:.1f}%",
            f"{item['mtm_worst_dd_pct']:.1f}%",
            f"{item['win_pct']:.1f}%",
        ])
    if track == L3_TRACK:
        # Also note the exact 240h baseline vs uncapped 2400h single-variable comparison
        note = "压测在真实 OKX Lv1 费率外逐档叠加市价单边滑点（10bp / 15bp）与永续资金费率（多头 1bp/8h），并按 52 币逐小时 K 线核算并发盘中 MTM 最大回撤。"
    else:
        note = "压测在真实 OKX Lv1 费率外逐档叠加市价单边滑点（10bp / 15bp，限价 5R 止盈不扣出场滑点）与双向永续资金费率，并按 52 币逐小时 K 线核算并发盘中 MTM 最大回撤。"
    return {
        "title": "滑点、资金费与盘中并发回撤压测",
        "note": note,
        "headers": ["成本压测档位", "1,000U 终值", "平仓最大回撤", "盘中 MTM 回撤", "胜率"],
        "rows": rows,
    }


def _ablation_section() -> dict:
    opt = json.loads((EXP_OPT / "summary.json").read_text(encoding="utf-8"))
    keep = {
        "V0_基线_等风险1.5%": "V0 基线 · 等风险 1.5% (采用)",
        "V1_A_去L3十天上限(等风险1.5%)": "变量A · 取消 L3 240h 上限 (证伪)",
        "V2_B1_4H同向限1槽_自然序(等风险1.5%)": "变量B · 4H 同向限 1 槽",
        "V3_C1_主多辅空_L1.5%_S0.75%_空限2槽": "变量C · 主多辅空降权",
        "V3_C2_纯做多L3_240h(等风险1.5%)": "纯做多对照 · live-tl4h-l3",
    }
    rows = []
    for item in opt.get("ablation", []):
        if item["arm"] in keep:
            rows.append([
                keep[item["arm"]],
                f"{item['final_u']:,.1f} U",
                f"{item['realized_dd_pct']:.1f}% / {item['mtm_worst_dd_pct']:.1f}%",
                f"{item['calmar']:.2f}",
                f"{item['taken']} 笔",
            ])
    return {
        "title": "单变量结构消融核对（NautilusTrader 1.231.0）",
        "note": "每次仅改一个结构变量：取消 L3 240h 上限反而令 7/8 笔主升浪在等 1H 云带死叉时回吐利润，因此定稿保留 240h 上限；V0 等风险 1.5% 取得全场最高 Calmar（3.31）。",
        "headers": ["对照方案", "1,000U 终值", "平仓 / 盘中回撤", "Calmar", "成交"],
        "rows": rows,
    }


def publish_booklet() -> dict:
    """Export frozen ledgers, generate booklet *-history.json files, and register research.json entries."""
    import pandas as pd
    from yoyo.evaluation.strategy_booklet_metrics import project

    commit = _git_head()
    frozen_bundle: dict[str, dict] = {}
    research_path = BOOK / "research.json"
    research = json.loads(research_path.read_text(encoding="utf-8"))
    controls = _controls_table()
    ablation = _ablation_section()
    summaries: dict[str, dict] = {}

    for track in (COMBO_TRACK, L3_TRACK):
        trade_rows, capital_rows = _build_portfolio_records(track)
        ranks: dict[str, dict] = {}
        for row in trade_rows:
            r = ranks.setdefault(row["symbol"], {"symbol": row["symbol"], "pnl": 0.0, "trades": 0})
            r["pnl"] += row["pnl"]
            r["trades"] += 1
        end_iso = datetime.fromtimestamp(trade_rows[-1]["exit_ms"] / 1000.0, tz=timezone.utc).isoformat()
        meta = {
            "track": track,
            "start": "2022-01-01",
            "end": end_iso,
            "note": RULES[track],
            "limitation": LIMITATIONS[track],
            "source": "OKX",
            "trades": len(trade_rows),
            "pnl": sum(r["pnl"] for r in trade_rows),
            "source_commit": commit,
            "sources": [
                str(EXP_MATRIX.relative_to(ROOT)),
                str(EXP_OPT.relative_to(ROOT)),
            ],
            "basis": "NautilusTrader 1.231.0 等风险 1.5%/笔（6槽，上限0.75x，3x杠杆）复利账本；百分比为净盈亏除以开仓名义金额，已扣 OKX Lv1 真实手续费。",
        }
        frozen_bundle[track] = {
            "meta": meta,
            "rows": trade_rows,
            "ranking": sorted(ranks.values(), key=lambda x: (-x["pnl"], x["symbol"])),
        }

        frame = pd.DataFrame(capital_rows)
        hist_meta = dict(
            track=track,
            start="2022-01-01",
            end=end_iso,
            note=RULES[track] + LIMITATIONS[track],
            sources=meta["sources"],
            candidates=918 if track == COMBO_TRACK else 537,
            funded=len(trade_rows),
        )
        history = project(frame, hist_meta)
        history["source_commit"] = commit
        (BOOK / f"{track}-history.json").write_text(
            json.dumps(history, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
            encoding="utf-8",
        )
        summaries[track] = history["summary"]

        status_label = "4H趋势线 · 多空等风险1.5% · 模拟运行" if track == COMBO_TRACK else "4H趋势线 · 纯多等风险1.5% · 模拟对照"
        research["accounts"][track] = {
            "status": status_label,
            "note": RULES[track],
            "detail": LIMITATIONS[track],
            "headers": ["年份", "年度收益 %"],
            "rows": history["yearly"],
            "chart": {
                "title": "年度收益率（复利净值）",
                "unit": "%",
                "labels": [r[0] for r in history["yearly"]],
                "values": [r[1] for r in history["yearly"]],
            },
            "controls": controls,
            "sections": [_stress_section(track), ablation],
            "sources": [
                {
                    "path": "experiments/active/exp-trendline4h-reclaim-matrix-20261123-v1/results.csv",
                    "commit": commit,
                    "selection": f"ALTS_core52, {'L3_h1_cloud + S1_tp5r' if track == COMBO_TRACK else 'L3_h1_cloud'}, {len(trade_rows)} funded trades",
                },
                {
                    "path": "experiments/active/exp-trendline4h-opt-ablation-20261123-v1/summary.json",
                    "commit": commit,
                    "selection": "single-variable ablation, slippage/funding stress & hourly MTM DD",
                },
            ],
        }

    with gzip.open(FROZEN_LEDGERS, "wt", encoding="utf-8") as fh:
        json.dump(frozen_bundle, fh, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    research["reviewed_on"] = "2026-11-23"
    research_path.write_text(json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
    return summaries


def _b3_controls_table() -> dict:
    s = json.loads((EXP_B3 / "summary.json").read_text(encoding="utf-8"))
    ind = {(r["rule_id"], r["split"]): r for r in s.get("independent_summary", [])}
    rows = []
    for sp, label in (("IS", "IS (2020.03–2025.06)"), ("OOS", "处女 OOS (2025.07–2026.10)"), ("FULL", "全期 6 年 (2020.03–2026.10)")):
        r = ind.get(("B3_abs40_72h_btc4h_bull", sp))
        if not r:
            continue
        rows.append([
            label,
            f"{int(r['n_sig'])} 笔",
            f"{float(r['win_pct']):.1f}%",
            f"{float(r['mean_r_0slip']):+.3f}R ({float(r['mean_r_10slip']):+.3f}R @10bp)",
            f"{float(r['vs_nonbrk_beta_ex']):+.3f}R",
            f"{float(r['vs_rand_ex']):+.3f}R (wk p={float(r['vs_rand_wk_p']):.3f})",
        ])
    return {
        "note": "三重基准对照（NautilusTrader 1.231.0）：对比无报警突破、同一报警时刻未突破的活跃币（剥离暴跌反弹 Beta）及同币 ±30d 随机多单，采用配对周聚类 Bootstrap。",
        "headers": ["样本分段", "独立信号", "胜率", "笔均净R (0bp / 10bp)", "超额 vs 同刻Beta", "超额 vs 同币随机"],
        "rows": rows,
    }


def _b3_stress_section() -> dict:
    s = json.loads((EXP_B3 / "summary.json").read_text(encoding="utf-8"))
    rows = []
    for item in s.get("portfolio_mtm_audit", []):
        if item.get("rule_id") != "B3_abs40_72h_btc4h_bull":
            continue
        if item.get("cfg") not in ("1.2%_burst2", "1.5%_burst2"):
            continue
        rows.append([
            f"{item['split']} · {item['cfg']} · 滑点{int(item['slip_bp'])}bp",
            f"{item['final_u']:,.1f} U ({item['taken']}笔)",
            f"{item['realized_dd_pct']:.2f}%",
            f"{item['mtm_5m_worst_dd_pct']:.2f}% {'✅' if item.get('pass_dd_35') else '⚠️'}",
            f"{item['cagr_pct']:+.1f}%",
        ])
    return {
        "title": "处女封印 OOS 组合复利与 5m 精确盘中 MTM 回撤审计",
        "note": "按 30 日成交额龙头优先录取、滚动 24h 限开 2 笔，逐 5 分钟并发重算全仓盘中极端净值回撤（红线 ≤35%）。1.2%_burst2 在 IS / 处女 OOS / FULL 及 10bp 单边滑点下全线守住 35% 红线。",
        "headers": ["分段与成本档位", "1,000U 终值", "已实现回撤", "5m 盘中 MTM 回撤", "年化 CAGR"],
        "rows": rows,
    }


def publish_b3_booklet() -> dict:
    """Export frozen B3 ledger, generate live-tl4h-b3-history.json, and register research.json entry."""
    import pandas as pd
    from yoyo.evaluation.strategy_booklet_metrics import project

    commit = _git_head()
    trade_rows, capital_rows, n_candidates = _build_b3_portfolio_records()
    ranks: dict[str, dict] = {}
    for row in trade_rows:
        r = ranks.setdefault(row["symbol"], {"symbol": row["symbol"], "pnl": 0.0, "trades": 0})
        r["pnl"] += row["pnl"]
        r["trades"] += 1
    end_iso = datetime.fromtimestamp(trade_rows[-1]["exit_ms"] / 1000.0, tz=timezone.utc).isoformat()
    meta = {
        "track": B3_TRACK,
        "start": "2020-03-01",
        "end": end_iso,
        "note": RULES[B3_TRACK],
        "limitation": LIMITATIONS[B3_TRACK],
        "source": "OKX",
        "trades": len(trade_rows),
        "pnl": sum(r["pnl"] for r in trade_rows),
        "source_commit": commit,
        "sources": [
            str(EXP_B3.relative_to(ROOT)),
            str(EXP_SHARED.relative_to(ROOT)),
        ],
        "basis": "NautilusTrader 1.231.0 等风险 1.2%/笔（24h限开2笔，6槽，上限0.75x，3x杠杆）复利账本；已扣 OKX Lv1 真实手续费（taker 5bp/边）。",
    }
    b3_bundle = {
        "meta": meta,
        "rows": trade_rows,
        "ranking": sorted(ranks.values(), key=lambda x: (-x["pnl"], x["symbol"])),
    }
    with gzip.open(FROZEN_B3_LEDGER, "wt", encoding="utf-8") as fh:
        json.dump(b3_bundle, fh, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    frame = pd.DataFrame(capital_rows)
    hist_meta = dict(
        track=B3_TRACK,
        start="2020-03-01",
        end=end_iso,
        note=RULES[B3_TRACK] + LIMITATIONS[B3_TRACK],
        sources=meta["sources"],
        candidates=n_candidates,
        funded=len(trade_rows),
    )
    history = project(frame, hist_meta)
    history["source_commit"] = commit
    (BOOK / f"{B3_TRACK}-history.json").write_text(
        json.dumps(history, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )

    research_path = BOOK / "research.json"
    research = json.loads(research_path.read_text(encoding="utf-8"))
    research["accounts"][B3_TRACK] = {
        "status": "4H趋势线 · 三步共振1.2% · 前向观察",
        "note": RULES[B3_TRACK],
        "detail": LIMITATIONS[B3_TRACK],
        "headers": ["年份", "年度收益 %"],
        "rows": history["yearly"],
        "chart": {
            "title": "年度收益率（复利净值）",
            "unit": "%",
            "labels": [r[0] for r in history["yearly"]],
            "values": [r[1] for r in history["yearly"]],
        },
        "controls": _b3_controls_table(),
        "sections": [_b3_stress_section()],
        "sources": [
            {
                "path": "experiments/active/exp-breadth-alarm-then-1h-break-long-20261126-v1/summary.json",
                "commit": commit,
                "selection": f"B3_abs40_72h_btc4h_bull, 1.2%_burst2, {len(trade_rows)} funded trades",
            },
        ],
    }
    research["reviewed_on"] = "2026-11-30"
    research_path.write_text(json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
    return history["summary"]


if __name__ == "__main__":
    print(json.dumps({"b3": publish_b3_booklet()}, ensure_ascii=False, indent=2))
