"""Read-only strategy booklets and historical trade-chart projections for the top 3 Playbook M1 setups.

Sources (strictly causal, NautilusTrader 1.231.0, OKX Lv1 maker 2bp / taker 5bp):
  - experiments/active/exp-playbook-m1-retest-refinement-20261206-v2/results_v2_632_5m.parquet
  - experiments/active/exp-playbook-m1-retest-refinement-20261206-v2/independent_summary_v2.csv
  - experiments/active/exp-playbook-m1-retest-refinement-20261206-v2/portfolio_mtm_audit_v2.csv
  - experiments/active/exp-trendline4h-fullmarket-20261124-shared/data_1h/<SYM>.npz

Tracks (research booklets only; NOT live forward paper accounts, NO real trading):
  1. m1-tl4h-btcred  : M1-D + 4H resistance trendline confluence + BTC red cloud (R15m_reject_12h + T1_mid)
  2. m1-prefvg-b514  : M1 Pre-Sweep FVG + same-week 5-14 coin moderate resonance (L1_edge_12h + T3_opp)
  3. m1-top20-maker  : M1 Top20 liquid majors (R15m_reject_12h + T3_opp, maker limit discipline)
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
import gzip
import json
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
EXP_V2 = ROOT / "experiments/active/exp-playbook-m1-retest-refinement-20261206-v2"
EXP_SHARED = ROOT / "experiments/active/exp-trendline4h-fullmarket-20261124-shared"
FROZEN_M1_LEDGERS = EXP_V2 / "booklet_m1_ledgers.json.gz"
BOOK = Path(__file__).with_name("static") / "strategy-booklet"

TL4H_BTCRED_TRACK = "m1-tl4h-btcred"
PREFVG_B514_TRACK = "m1-prefvg-b514"
TOP20_MAKER_TRACK = "m1-top20-maker"
TRACKS = (TL4H_BTCRED_TRACK, PREFVG_B514_TRACK, TOP20_MAKER_TRACK)

H1_MS = 3_600_000
H4_MS = 4 * H1_MS

REASON_LABEL = {
    0: "周末到期平仓",
    1: "止损",
    2: "平盘",
    3: "Mid止盈",
    4: "目标止盈",
    5: "分批止盈后止损",
    6: "分批止盈后到期",
}

TRACK_SPECS = {
    TL4H_BTCRED_TRACK: {
        "title": "M1-D · 4H阻力趋势线 + BTC红云",
        "status": "Playbook M1 研究小册 · 最高胜率 · 全压力回撤 PASS",
        "entry_arm": "R15m_reject_12h",
        "exit_arm": "T1_mid",
        "stratum": "M1D_TL4H_BTC_RED",
        "audit_portfolios": ("R15m_T2_M1D_TL4H_BtcRed", "L6h_T2_M1D_TL4H_BtcRed"),
        "rule": (
            "Playbook M1-D 高胜率共振空头研究小册（1H 扫高 + 2/2 Swing MSB + 4H 阻力趋势线假突破共振 + BTC 4H 红云环境）。"
            "入场：1H 严格因果确认 MSB（收盘未破 Mid）后 12 小时内，价格反抽至外侧供应区并由 15m 实体收阴拒收确认入场（R15m_reject_12h）；"
            "止损设在扫破高点上方 +0.15%（风险过滤 0.4%–12.0%），全仓在纽约周一区间中轴（Mid）限价止盈（T1_mid），否则周尾到期市价平仓。"
            "资金管理：1,000U 起步，等风险 1.2%/笔，最多并发 6 槽，单槽名义上限 0.75x 权益，3x 杠杆，同币不重开；按 OKX Lv1 真实费率（maker 2bp / taker 5bp）扣费。"
        ),
        "limitation": (
            "本小册为 6 年 632 币 NautilusTrader 1.231.0 只读历史研究账本，尚未开设实盘或独立模拟盘，严禁直接实盘。"
            "在所有 M1 变体中，本组合胜率最高（全期 59.6% / 处女 OOS 66.7%，PF 1.50 / OOS 2.31）且唯一在 0bp 与 10bp+真实资金费两档压测下全部守住 35% 盘中 MTM 回撤红线（11.2%–12.4%）。"
            "核心局限：样本量稀少（6 年仅 89 笔，年均约 15 笔），全期复利收益温和（1,000U → 约 1,100U 级别），更适合作为高确定性狙击过滤器，而非高频主力印钞策略。"
        ),
    },
    PREFVG_B514_TRACK: {
        "title": "M1 · 扫前FVG + 同周5–14币共振",
        "status": "Playbook M1 研究小册 · 高赔率组合（OOS +0.34R）",
        "entry_arm": "L1_edge_12h",
        "exit_arm": "T3_opp",
        "stratum": "PRE_FVG_AND_BREADTH_5_14",
        "audit_portfolios": ("L6h_T2_PreFVG_B514", "R15m_T2_PreFVG_B514"),
        "rule": (
            "Playbook M1 高赔率双向共振研究小册（1H 扫破 MonH/MonL + 2/2 Swing MSB + 扫前 6 根内存在失衡 FVG 磁铁 + 同周因果共振 5–14 币温和共振）。"
            "入场：1H 确认 MSB 后 12 小时内，在外侧供需区近沿挂限价单（L1_edge_12h，maker 2bp），未成交前若提前触及 Mid 自动撤单；"
            "止损设在扫破极值外 ±0.15%，止盈看向对侧周一边界（T3_opp，追求 3R+ 大赔率），否则周尾到期市价平仓。"
            "资金管理：1,000U 起步，等风险 1.2%/笔，最多 6 槽，单槽上限 0.75x 权益，3x 杠杆；按 OKX Lv1 真实费率扣费。"
        ),
        "limitation": (
            "本小册为 6 年 632 币只读历史研究账本，尚未开设实盘或独立模拟盘。"
            "该组合属于典型低胜率高赔率特征（处女 OOS 224 笔胜率 33.0%、盈亏比 3.03、PF 1.49、笔均净期望 +0.34R、周聚类 p=0.037），连亏期体感较煎熬。"
            "压测提醒：全期 6 年组合 MTM 回撤约 38%–43%（略超 35% 红线），且对滑点与资金费敏感，仅建议用于研究共振赔率特征或低仓位辅助过滤。"
        ),
    },
    TOP20_MAKER_TRACK: {
        "title": "M1 · Top20主流币（限价挂单纪律）",
        "status": "Playbook M1 研究小册 · Top20 主流币（仅限 Maker）",
        "entry_arm": "R15m_reject_12h",
        "exit_arm": "T3_opp",
        "stratum": "TOP20_MAJORS",
        "audit_portfolios": ("R15m_T3_TOP20", "L6h_T3_TOP20"),
        "rule": (
            "Playbook M1 Top20 高流动主流永续合约研究小册（仅限 BTC/ETH/SOL/BNB/XRP/DOGE/ADA/AVAX/LINK/DOT/TRX/LTC/SUI/NEAR/ATOM/UNI/AAVE/ARB/OP/BCH）。"
            "入场：1H 扫破周一边界并确认 2/2 Swing MSB 后 12 小时内，价格回踩外侧供需区并由 15m 实体拒收确认（R15m_reject_12h）；"
            "止损设在扫破针尖外 ±0.15%，止盈看向对侧周一边界（T3_opp）。"
            "资金管理：1,000U 起步，等风险 1.2%/笔，最多 6 槽，单槽上限 0.75x 权益，3x 杠杆；按 OKX Lv1 真实费率扣费。"
        ),
        "limitation": (
            "本小册为 6 年 Top20 只读历史研究账本，尚未开设实盘或独立模拟盘。"
            "关键风险警示（请务必看清滑点压测）：在 0bp 滑点（纯限价 maker 挂单、无额外滑点）下，6 年 1,347 笔从 1,000U 滚至 1,853U（+85.3%，MTM 回撤 32.1% 守住 35% 红线）；"
            "但一旦施加 10bp 单边市价滑点 + 真实资金费，终值立刻跌至 939U（-6.1%，回撤 45.2% FAIL）！说明本策略的微薄优势吃不住市价追单滑点，且单币如 ETH 独立表现偏弱，实盘研究必须严守挂限价单纪律并叠加高分因子。"
        ),
    },
}


def _git_head() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def _filter_df(df, track: str):
    spec = TRACK_SPECS[track]
    m = (df["entry_arm"] == spec["entry_arm"]) & (df["exit_arm"] == spec["exit_arm"])
    if track == TL4H_BTCRED_TRACK:
        m = m & (df["model"] == "M1-D") & (df["has_4h_tl_confluence"] == True) & (df["btc_4h_green"] == False)
    elif track == PREFVG_B514_TRACK:
        m = m & (df["has_fvg_pre_sweep"] == True) & (df["causal_week_breadth"] >= 5) & (df["causal_week_breadth"] <= 14)
    elif track == TOP20_MAKER_TRACK:
        m = m & (df["is_top20_major"] == True)
    else:
        raise ValueError(f"unknown_m1_track:{track}")
    return df[m].copy()


def _simulate_portfolio(sub_df, track: str) -> tuple[list[dict], list[dict], int]:
    """Deterministic 6-slot, 1.2% equal-risk, 0.75x cap, 3x leverage compounding ledger from saved Nautilus fills."""
    import numpy as np

    n_candidates = len(sub_df)
    if n_candidates == 0:
        return [], [], 0

    sub = sub_df.sort_values(["entry_ms", "vol24h_musd", "symbol"], ascending=[True, False, True]).reset_index(drop=True)
    init_eq = 1000.0
    slots = 6
    risk_pct = 0.012
    max_slot_x = 0.75
    leverage = 3.0
    cash_eq = init_eq
    open_pos: list[dict] = []
    settled: list[dict] = []

    def settle_until(ts_ms: int):
        nonlocal cash_eq, open_pos
        due = [p for p in open_pos if p["exit_ms"] <= ts_ms]
        due.sort(key=lambda p: (p["exit_ms"], p["entry_ms"], p["symbol"]))
        still = [p for p in open_pos if p["exit_ms"] > ts_ms]
        for p in due:
            cash_eq = max(1.0, cash_eq + p["pnl"])
            p["equity_after"] = cash_eq
            settled.append(p)
        open_pos = still

    for _, row in sub.iterrows():
        entry_ms = int(row["entry_ms"])
        exit_ms = int(row["exit_ms"])
        if exit_ms < entry_ms:
            continue
        settle_until(entry_ms)

        sym_raw = str(row["symbol"]).upper()
        if len(open_pos) >= slots or any(p["raw_sym"] == sym_raw for p in open_pos):
            continue

        entry_px = float(row["entry"])
        stop_px = float(row["stop"])
        exit_px = float(row["exit_price"])
        risk_frac = abs(entry_px - stop_px) / max(entry_px, 1e-12)
        if not math.isfinite(risk_frac) or risk_frac <= 1e-6:
            continue

        used_margin = sum(p["margin"] for p in open_pos)
        free_margin = max(0.0, cash_eq - used_margin)
        if free_margin <= 5.0:
            continue

        target_risk_u = cash_eq * risk_pct
        notional = min(target_risk_u / risk_frac, cash_eq * max_slot_x, free_margin * leverage)
        if notional < 5.0:
            continue
        margin = notional / leverage
        risk_u = notional * risk_frac
        net_r = float(row["net_r"])
        pnl = max(-margin, risk_u * net_r)
        ret_pct = (pnl / notional) * 100.0
        net_bp = float(row["net_notional_bp"]) if math.isfinite(float(row["net_notional_bp"])) else ret_pct * 100.0
        reason_code = int(row["reason"]) if math.isfinite(float(row["reason"])) else 0
        reason_lbl = REASON_LABEL.get(reason_code, f"exit_{reason_code}")

        open_pos.append({
            "raw_sym": sym_raw,
            "symbol": sym_raw,
            "side": int(row["side"]),
            "model": str(row["model"]),
            "split": str(row["split"]),
            "week_key": str(row["week_key"]),
            "trade_id": str(row["trade_id"]),
            "confirm_close_ms": int(row["confirm_close_ms"]),
            "entry_ms": entry_ms,
            "exit_ms": exit_ms,
            "hold_h": float(row["hold_h"]),
            "entry_price": entry_px,
            "stop_price": stop_px,
            "exit_price": exit_px,
            "stop_pct": round(risk_frac * 100.0, 2),
            "notional": notional,
            "margin": margin,
            "pnl": pnl,
            "net_r": net_r,
            "net_bp": net_bp,
            "return_pct": ret_pct,
            "reason": reason_lbl,
            "has_fvg": bool(row["has_fvg_pre_sweep"]),
            "has_tl4h": bool(row["has_4h_tl_confluence"]),
            "breadth": int(row["causal_week_breadth"]) if math.isfinite(float(row["causal_week_breadth"])) else 0,
            "btc_green": bool(row["btc_4h_green"]),
        })

    settle_until(10**16)
    if not settled:
        return [], [], n_candidates

    start_ms = int(settled[0]["entry_ms"]) - H1_MS
    capital_rows = [{
        "time_ms": start_ms,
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
    }]
    trade_rows: list[dict] = []
    for idx, p in enumerate(settled, 1):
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
            "tag": p["model"],
            "entry_ms": p["entry_ms"],
            "exit_ms": p["exit_ms"],
            "entry_start_ms": p["confirm_close_ms"],
            "hold_h": round(p["hold_h"], 2),
            "pnl": p["pnl"],
            "return_pct": p["return_pct"],
            "exit_reason": p["reason"],
            "entry_rules": {
                "status": "saved",
                "kind": track,
                "tag": p["model"],
                "split": p["split"],
                "week": p["week_key"],
                "stop_pct": p["stop_pct"],
                "net_r": round(p["net_r"], 2),
                "exit_label": p["reason"],
                "breadth": p["breadth"],
                "has_tl4h": p["has_tl4h"],
                "has_fvg": p["has_fvg"],
                "source_net_bp": round(p["net_bp"], 1),
            },
            "fills": {
                "entry_price": p["entry_price"],
                "exit_price": p["exit_price"],
                "stop_price": p["stop_price"],
                "target_price": None,
                "entry_start_ms": p["confirm_close_ms"],
                "entry_end_ms": p["entry_ms"],
                "exit_start_ms": p["exit_ms"],
                "exit_end_ms": p["exit_ms"],
                "execution_minutes": 15,
                "exit_kind": "point",
            },
        })
    return trade_rows, capital_rows, n_candidates


def _controls_table(ind_df, track: str) -> dict:
    spec = TRACK_SPECS[track]
    rows = []
    for sp, lbl in (("IS", "IS (2020.03–2025.06)"), ("OOS", "处女 OOS (2025.07–2026.10)"), ("FULL", "全期 6 年 (2020.03–2026.10)")):
        sub = ind_df[
            (ind_df["stratum"] == spec["stratum"])
            & (ind_df["entry_arm"] == spec["entry_arm"])
            & (ind_df["exit_arm"] == spec["exit_arm"])
            & (ind_df["split"] == sp)
        ]
        if sub.empty:
            continue
        r = sub.iloc[0]
        rows.append([
            lbl,
            f"{int(r['n_filled'])} 笔",
            f"{float(r['win_pct']):.1f}%",
            f"{float(r['payoff_r']):.2f} / PF {float(r['pf']):.2f}",
            f"{float(r['mean_net_r']):+.3f}R ({float(r['sum_net_r']):+.1f}R)",
            f"{float(r['excess_r']):+.3f}R (wk p={float(r['wk_p']):.3f})",
        ])
    return {
        "note": "独立单笔 1:2 匹配随机对照（NautilusTrader 1.231.0，OKX Lv1 实测费率 maker 2bp / taker 5bp，±30 天同币匹配对照 + 周聚类 Bootstrap）。",
        "headers": ["样本分段", "成交笔数", "胜率", "盈亏比 / PF", "笔均净R (累计R)", "超额 vs 随机对照"],
        "rows": rows,
    }


def _stress_section(audit_df, track: str) -> dict:
    spec = TRACK_SPECS[track]
    rows = []
    sub = audit_df[audit_df["portfolio"].isin(spec["audit_portfolios"])].copy()
    for _, r in sub.iterrows():
        stress_lbl = "0bp 仅手续费" if "S0_" in str(r["stress"]) else "10bp 滑点 + 真实资金费"
        pass_mark = "✅" if bool(r["pass_dd35"]) else "⚠️ 超35%"
        rows.append([
            f"{r['portfolio']} · {r['split']} · {stress_lbl}",
            f"{float(r['final_u']):,.1f} U ({int(r['taken'])}笔)",
            f"{float(r['win_pct']):.1f}%",
            f"{float(r['realized_dd_pct']):.1f}% / {float(r['mtm_worst_dd_pct']):.1f}% {pass_mark}",
            f"{float(r['cagr_pct']):+.1f}%",
        ])
    return {
        "title": "0bp 手续费 vs 10bp 滑点 + 真实资金费 组合压测（1H 盘中 MTM 回撤红线 ≤35%）",
        "note": "同口径 6 槽 / 1.2% 等风险 / 0.75x 上限 / 3x 杠杆组合审计，完整披露滑点与真实资金费侵蚀，绝不粉饰。",
        "headers": ["组合 / 分段 / 压测档位", "1,000U 终值", "胜率", "平仓 / 盘中 MTM 回撤", "年化 CAGR"],
        "rows": rows,
    }


def publish_booklets() -> dict:
    """Build frozen ledgers, *-history.json files, and register all 3 M1 booklets in research.json."""
    import pandas as pd
    from yoyo.evaluation.strategy_booklet_metrics import project

    commit = _git_head()
    res_df = pd.read_parquet(EXP_V2 / "results_v2_632_5m.parquet")
    ind_df = pd.read_csv(EXP_V2 / "independent_summary_v2.csv")
    audit_df = pd.read_csv(EXP_V2 / "portfolio_mtm_audit_v2.csv")

    research_path = BOOK / "research.json"
    research = json.loads(research_path.read_text(encoding="utf-8"))

    bundle: dict[str, dict] = {}
    summaries: dict[str, dict] = {}

    for track in TRACKS:
        spec = TRACK_SPECS[track]
        sub_df = _filter_df(res_df, track)
        trade_rows, capital_rows, n_cands = _simulate_portfolio(sub_df, track)
        ranks: dict[str, dict] = {}
        for row in trade_rows:
            rk = ranks.setdefault(row["symbol"], {"symbol": row["symbol"], "pnl": 0.0, "trades": 0})
            rk["pnl"] += row["pnl"]
            rk["trades"] += 1

        start_date = datetime.fromtimestamp(trade_rows[0]["entry_ms"] / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
        end_iso = datetime.fromtimestamp(trade_rows[-1]["exit_ms"] / 1000.0, tz=timezone.utc).isoformat()

        meta = {
            "track": track,
            "start": start_date,
            "end": end_iso,
            "note": spec["rule"],
            "limitation": spec["limitation"],
            "source": "OKX",
            "trades": len(trade_rows),
            "pnl": sum(r["pnl"] for r in trade_rows),
            "source_commit": commit,
            "sources": [
                str(EXP_V2.relative_to(ROOT)),
                str(EXP_SHARED.relative_to(ROOT)),
            ],
            "basis": "NautilusTrader 1.231.0 等风险 1.2%/笔（6槽，上限0.75x，3x杠杆）只读研究账本；已扣 OKX Lv1 真实费率（maker 2bp / taker 5bp），压测另报 10bp 滑点与真实资金费。",
        }
        bundle[track] = {
            "meta": meta,
            "rows": trade_rows,
            "ranking": sorted(ranks.values(), key=lambda x: (-x["pnl"], x["symbol"])),
        }

        frame = pd.DataFrame(capital_rows)
        hist_meta = dict(
            track=track,
            start=start_date,
            end=end_iso,
            note=spec["rule"] + spec["limitation"],
            sources=meta["sources"],
            candidates=n_cands,
            funded=len(trade_rows),
        )
        history = project(frame, hist_meta)
        history["source_commit"] = commit
        (BOOK / f"{track}-history.json").write_text(
            json.dumps(history, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
            encoding="utf-8",
        )
        summaries[track] = history["summary"]

        research["accounts"][track] = {
            "status": spec["status"],
            "note": spec["rule"],
            "detail": spec["limitation"],
            "headers": ["年份", "年度收益 %"],
            "rows": history["yearly"],
            "chart": {
                "title": "年度收益率（复利净值 · 0bp 基准）",
                "unit": "%",
                "labels": [r[0] for r in history["yearly"]],
                "values": [r[1] for r in history["yearly"]],
            },
            "controls": _controls_table(ind_df, track),
            "sections": [_stress_section(audit_df, track)],
            "sources": [
                {
                    "path": "experiments/active/exp-playbook-m1-retest-refinement-20261206-v2/independent_summary_v2.csv",
                    "commit": commit,
                    "selection": f"{spec['stratum']} | {spec['entry_arm']} | {spec['exit_arm']} ({len(trade_rows)} funded trades)",
                },
                {
                    "path": "experiments/active/exp-playbook-m1-retest-refinement-20261206-v2/portfolio_mtm_audit_v2.csv",
                    "commit": commit,
                    "selection": ", ".join(spec["audit_portfolios"]),
                },
            ],
        }

    with gzip.open(FROZEN_M1_LEDGERS, "wt", encoding="utf-8") as fh:
        json.dump(bundle, fh, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    research["reviewed_on"] = "2026-12-07"
    research_path.write_text(json.dumps(research, ensure_ascii=False, indent=2), encoding="utf-8")
    return summaries


def _ensure_frozen():
    if not FROZEN_M1_LEDGERS.is_file():
        publish_booklets()


@lru_cache(maxsize=2)
def _load_frozen(mtime_ns: int, size: int) -> dict:
    with gzip.open(FROZEN_M1_LEDGERS, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def ledger(track: str) -> dict:
    if track not in TRACKS:
        raise ValueError("unknown_strategy")
    _ensure_frozen()
    st = FROZEN_M1_LEDGERS.stat()
    return _load_frozen(st.st_mtime_ns, st.st_size)[track]


@lru_cache(maxsize=12)
def _load_symbol_1h(raw_sym: str) -> list[dict]:
    import numpy as np
    import pandas as pd

    npz_sym = raw_sym if raw_sym.endswith("USDT") else f"{raw_sym}USDT"
    npz_path = EXP_SHARED / "data_1h" / f"{npz_sym}.npz"
    if not npz_path.is_file():
        raise ValueError("missing_saved_candles")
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


def _aggregate_bars(bars_1h: list[dict], step_ms: int) -> list[dict]:
    if step_ms == H1_MS:
        return bars_1h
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


def _weekly_ranges_for_window(bars_1h: list[dict], symbol: str, start_ms: int, end_ms: int) -> list[dict]:
    from .monday_fib import week_window

    seen_weeks: set[str] = set()
    weeks: list[dict] = []
    for b in bars_1h:
        t = b["time"]
        if t < start_ms - 7 * 24 * H1_MS or t > end_ms:
            continue
        ww = week_window(t)
        wk = ww["week"]
        if wk in seen_weeks:
            continue
        seen_weeks.add(wk)
        mon_bars = [x for x in bars_1h if ww["start"] <= x["time"] < ww["end"]]
        if len(mon_bars) < 20:
            continue
        hi = max(x["high"] for x in mon_bars)
        lo = min(x["low"] for x in mon_bars)
        span = hi - lo
        if span <= 0:
            continue
        hi_bar = max(mon_bars, key=lambda x: x["high"])
        lo_bar = min(mon_bars, key=lambda x: x["low"])
        weeks.append({
            "symbol": symbol,
            "week": wk,
            "state": "ready",
            "start_ms": ww["start"],
            "end_ms": ww["end"],
            "expires_ms": ww["expires"],
            "high": hi,
            "low": lo,
            "upper": hi + 0.618 * span,
            "lower": lo - 0.618 * span,
            "high_ms": hi_bar["time"],
            "low_ms": lo_bar["time"],
        })
    return weeks


def candles(track: str, trade: int, period: str = "1H") -> dict:
    period_map = {"1H": H1_MS, "4H": H4_MS, "12H": 12 * H1_MS, "1D": 24 * H1_MS}
    use_period = period if period in period_map else "1H"
    step = period_map[use_period]

    rows = ledger(track)["rows"]
    row = next((r for r in rows if r["id"] == trade), None)
    if row is None:
        raise KeyError("trade_not_found")

    full_1h = _load_symbol_1h(row["raw_sym"])
    start = row["entry_ms"] - (120 * H1_MS if use_period == "1H" else 60 * step)
    end = row["exit_ms"] + (60 * H1_MS if use_period == "1H" else 24 * step)
    bars_all = _aggregate_bars(full_1h, step)
    display = [b for b in bars_all if start <= b["time"] <= end]
    if not display:
        raise ValueError("empty_saved_window")

    edge = display[-1]["time"] + step
    w_ranges = _weekly_ranges_for_window(full_1h, row["symbol"], display[0]["time"], display[-1]["time"])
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
        "weekly_ranges": w_ranges,
        "now_ms": edge,
        "last_close_ms": edge,
        "backtestTrade": row,
        "note": (
            f"Playbook M1 历史回测复盘（{use_period}）；水平线为纽约周一高低点与 ±1.618 射线，"
            "按 OKX Lv1 实测手续费扣除，压测滑点与资金费详见策略小册。"
        ),
    }


if __name__ == "__main__":
    print(json.dumps(publish_booklets(), ensure_ascii=False, indent=2))
