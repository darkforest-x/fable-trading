"""Build the personal trading decision system framework and ledger mirror page (`/models/`)."""
from __future__ import annotations

from datetime import datetime, timedelta
import html
from pathlib import Path
from typing import Any

from yoyo.journal_blog.collector import TradeRecord

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "practice"

_DURATION_BUCKETS: tuple[tuple[str, str, float, float | None], ...] = (
    ("le_5m", "≤5m", 0.0, 5.0),
    ("m5_15", "5–15m", 5.0, 15.0),
    ("m15_60", "15–60m", 15.0, 60.0),
    ("h1_4", "1–4h", 60.0, 240.0),
    ("h4_24", "4–24h", 240.0, 1440.0),
    ("d1_3", "1–3d", 1440.0, 4320.0),
    ("gt_3d", ">3d", 4320.0, None),
)

_FREQ_BUCKETS: tuple[tuple[str, str, int, int | None], ...] = (
    ("f1_3", "1–3 笔/日", 1, 3),
    ("f4_10", "4–10 笔/日", 4, 10),
    ("f11_20", "11–20 笔/日", 11, 20),
    ("f_gt20", ">20 笔/日", 21, None),
)


def _esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def _fmt_u(val: float, decimals: int = 2) -> str:
    sign = "+" if val >= 0 else "-"
    return f"{sign}{abs(val):,.{decimals}f}U"


def _pnl_cls(val: float) -> str:
    if val > 0.005:
        return "tone-profit"
    if val < -0.005:
        return "tone-loss"
    return "tone-flat"


def _is_long(trade: TradeRecord) -> bool:
    if isinstance(trade.side, (int, float)):
        return trade.side > 0
    return str(trade.side).strip().lower() in ("long", "1", "+1")


def _side_stats(subset: list[TradeRecord]) -> dict[str, Any]:
    count = len(subset)
    wins = sum(1 for t in subset if t.pnl_u > 0)
    liqs = sum(1 for t in subset if t.is_liq)
    net = round(sum(t.pnl_u for t in subset), 2)
    win_rate = round(wins / count * 100.0, 1) if count else 0.0
    return {
        "count": count,
        "wins": wins,
        "win_rate": win_rate,
        "liqs": liqs,
        "net_pnl_u": net,
    }


def _match_duration_bucket(hold_minutes: float) -> str:
    for key, _, low, high in _DURATION_BUCKETS:
        if high is None:
            return key
        if hold_minutes <= high:
            return key
    return _DURATION_BUCKETS[-1][0]


def _match_freq_bucket(day_count: int) -> str:
    for key, _, low, high in _FREQ_BUCKETS:
        if high is None or low <= day_count <= high:
            return key
    return _FREQ_BUCKETS[-1][0]


def _find_highlight_days(
    trades: list[TradeRecord],
    posts_by_date: dict[str, str],
) -> list[dict[str, Any]]:
    """Pick representative reversal-trap, binge-loss, and trend-win days from real history."""
    if not trades:
        return []

    by_date: dict[str, list[TradeRecord]] = {}
    for t in trades:
        by_date.setdefault(t.date, []).append(t)

    picks: list[dict[str, Any]] = []
    used_dates: set[str] = set()

    # 1. Day where shorts won meaningfully yet same-day longs blew up or bled badly.
    reversal_candidates: list[tuple[float, str, dict[str, Any]]] = []
    for d, day_trades in by_date.items():
        short_pnl = sum(t.pnl_u for t in day_trades if not _is_long(t))
        long_pnl = sum(t.pnl_u for t in day_trades if _is_long(t))
        long_liqs = sum(1 for t in day_trades if _is_long(t) and t.is_liq)
        short_wins = sum(1 for t in day_trades if not _is_long(t) and t.pnl_u > 0)
        if short_pnl >= 150.0 and (long_liqs >= 1 or long_pnl <= -300.0):
            score = abs(long_pnl) + long_liqs * 300.0
            reversal_candidates.append(
                (
                    score,
                    d,
                    {
                        "date": d,
                        "kind": "大赚转抄底",
                        "tone": "loss",
                        "summary": f"空 {short_wins}胜 {_fmt_u(short_pnl, 0)} → 反手多 {_fmt_u(long_pnl, 0)}（{long_liqs}强平）",
                        "url": posts_by_date.get(d, ""),
                    },
                )
            )
    if reversal_candidates:
        reversal_candidates.sort(key=lambda item: (item[1], item[0]), reverse=True)
        _, d, info = reversal_candidates[0]
        picks.append(info)
        used_dates.add(d)

    # 2. High-frequency overtrading day (>10 trades and negative net PnL).
    binge_candidates: list[tuple[float, str, dict[str, Any]]] = []
    for d, day_trades in by_date.items():
        if d in used_dates or len(day_trades) <= 10:
            continue
        net = sum(t.pnl_u for t in day_trades)
        if net < -100.0:
            wins = sum(1 for t in day_trades if t.pnl_u > 0)
            binge_candidates.append(
                (
                    abs(net),
                    d,
                    {
                        "date": d,
                        "kind": "高频上头",
                        "tone": "loss",
                        "summary": f"{len(day_trades)}笔 · {wins}胜 · {_fmt_u(net, 0)}",
                        "url": posts_by_date.get(d, ""),
                    },
                )
            )
    if binge_candidates:
        binge_candidates.sort(key=lambda item: item[0], reverse=True)
        _, d, info = binge_candidates[0]
        picks.append(info)
        used_dates.add(d)

    # 3. Best patient trend/swing winning day (proves the edge is real).
    win_candidates: list[tuple[float, str, dict[str, Any]]] = []
    for d, day_trades in by_date.items():
        if d in used_dates:
            continue
        net = sum(t.pnl_u for t in day_trades)
        if net > 100.0:
            top_trade = max(day_trades, key=lambda x: x.pnl_u)
            win_candidates.append(
                (
                    net,
                    d,
                    {
                        "date": d,
                        "kind": "顺势正样本",
                        "tone": "profit",
                        "summary": f"{len(day_trades)}笔 · {_fmt_u(net, 0)}（{top_trade.coin} {top_trade.side_cn} {top_trade.duration_str}）",
                        "url": posts_by_date.get(d, ""),
                    },
                )
            )
    if win_candidates:
        win_candidates.sort(key=lambda item: item[0], reverse=True)
        _, d, info = win_candidates[0]
        picks.append(info)
        used_dates.add(d)

    return picks


def _compute_reentry_and_cases(
    ordered: list[TradeRecord],
    posts_by_date: dict[str, str],
) -> dict[str, Any]:
    """Compute <30m same-side revenge re-entries, fee-flipped trades, and representative trade links."""
    last_by_acct_sym: dict[tuple[str, str], TradeRecord] = {}
    reentry_trades: list[TradeRecord] = []
    for t in sorted(ordered, key=lambda x: (x.entry_ms, x.exit_ms, x.trade_id)):
        key = (t.account, t.symbol)
        prev = last_by_acct_sym.get(key)
        if prev is not None and prev.pnl_u < 0 and _is_long(prev) == _is_long(t):
            gap_min = (t.entry_ms - prev.exit_ms) / 60_000.0
            if 0.0 <= gap_min <= 30.0:
                reentry_trades.append(t)
        if prev is None or t.exit_ms >= prev.exit_ms:
            last_by_acct_sym[key] = t

    fee_flips = [t for t in ordered if t.gross_pnl_u > 0 and t.pnl_u <= 0]
    total_gross_u = round(sum(t.gross_pnl_u for t in ordered), 2)
    total_fee_u = round(sum(t.fee_u for t in ordered), 2)

    def _trade_url(t: TradeRecord) -> str:
        base = posts_by_date.get(t.date, "")
        if not base:
            return ""
        return f"{base}?trade={t.trade_id}#tvWorkbenchSection"

    top_wins = sorted([t for t in ordered if t.pnl_u > 0], key=lambda x: x.pnl_u, reverse=True)[:4]
    top_losses = sorted([t for t in ordered if t.pnl_u < 0], key=lambda x: x.pnl_u)[:4]

    case_pills: list[dict[str, Any]] = []
    for t in top_wins[:2]:
        case_pills.append(
            {
                "badge": "正样本 · 波段大盈",
                "tone": "profit",
                "label": f"{t.date} {t.coin} {t.side_cn}",
                "detail": f"持仓 {t.duration_str} · 净 {_fmt_u(t.pnl_u, 0)}",
                "url": _trade_url(t),
            }
        )
    for t in top_losses[:2]:
        hold_min = max(0.0, (t.exit_ms - t.entry_ms) / 60_000.0)
        reason = "强平失血" if t.is_liq else ("碎单重挫" if hold_min <= 15 else "逆势大亏")
        case_pills.append(
            {
                "badge": f"反例 · {reason}",
                "tone": "loss",
                "label": f"{t.date} {t.coin} {t.side_cn}",
                "detail": f"持仓 {t.duration_str} · 净 {_fmt_u(t.pnl_u, 0)}",
                "url": _trade_url(t),
            }
        )

    return {
        "reentry_30m_count": len(reentry_trades),
        "reentry_30m_net_u": round(sum(t.pnl_u for t in reentry_trades), 2),
        "fee_flip_count": len(fee_flips),
        "total_gross_u": total_gross_u,
        "total_fee_u": total_fee_u,
        "case_pills": case_pills,
    }


def summarize_introspection(
    trades: list[TradeRecord],
    posts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute personal trading mirror stats from real OKX trades (read-only)."""
    ordered = sorted(trades, key=lambda t: (t.exit_ms, t.trade_id))
    posts_by_date: dict[str, str] = {}
    for p in posts or []:
        d = str(p.get("date") or "")
        url = str(p.get("url") or "")
        if not d or not url:
            continue
        if p.get("tag_key") == "review" or d not in posts_by_date:
            posts_by_date[d] = url

    if not ordered:
        empty_durations = [
            {
                "key": key,
                "label": label,
                "count": 0,
                "wins": 0,
                "win_rate": 0.0,
                "net_pnl_u": 0.0,
                "long_net_u": 0.0,
                "short_net_u": 0.0,
                "is_best": False,
                "is_worst": False,
            }
            for key, label, _, _ in _DURATION_BUCKETS
        ]
        empty_freqs = [
            {
                "key": key,
                "label": label,
                "days": 0,
                "win_days": 0,
                "win_day_rate": 0.0,
                "net_pnl_u": 0.0,
            }
            for key, label, _, _ in _FREQ_BUCKETS
        ]
        return {
            "has_data": False,
            "since_date": "-",
            "latest_date": "-",
            "total_trades": 0,
            "total_net_u": 0.0,
            "total_win_rate": 0.0,
            "total_liq_count": 0,
            "total_liq_pnl_u": 0.0,
            "recent14_range": "-",
            "recent14_total_u": 0.0,
            "recent14_short": _side_stats([]),
            "recent14_long": _side_stats([]),
            "recent60_range": "-",
            "recent60_trades": 0,
            "recent60_net_u": 0.0,
            "durations": empty_durations,
            "best_duration_label": "-",
            "worst_duration_label": "-",
            "freqs": empty_freqs,
            "short_scalp_u": 0.0,
            "swing_u": 0.0,
            "highlight_days": [],
            "reentry_30m_count": 0,
            "reentry_30m_net_u": 0.0,
            "fee_flip_count": 0,
            "total_gross_u": 0.0,
            "total_fee_u": 0.0,
            "case_pills": [],
        }

    since_date = ordered[0].date
    latest_date = ordered[-1].date
    latest_day = datetime.strptime(latest_date, "%Y-%m-%d").date()
    cut_14 = (latest_day - timedelta(days=13)).strftime("%Y-%m-%d")
    cut_60 = (latest_day - timedelta(days=59)).strftime("%Y-%m-%d")

    recent14_trades = [t for t in ordered if t.date >= cut_14]
    recent14_short = _side_stats([t for t in recent14_trades if not _is_long(t)])
    recent14_long = _side_stats([t for t in recent14_trades if _is_long(t)])
    recent14_total_u = round(sum(t.pnl_u for t in recent14_trades), 2)

    dur_groups: dict[str, list[TradeRecord]] = {k: [] for k, _, _, _ in _DURATION_BUCKETS}
    for t in ordered:
        hold_min = max(0.0, (t.exit_ms - t.entry_ms) / 60_000.0)
        dur_groups[_match_duration_bucket(hold_min)].append(t)

    durations: list[dict[str, Any]] = []
    for key, label, _, _ in _DURATION_BUCKETS:
        bucket = dur_groups[key]
        wins = sum(1 for t in bucket if t.pnl_u > 0)
        count = len(bucket)
        durations.append(
            {
                "key": key,
                "label": label,
                "count": count,
                "wins": wins,
                "win_rate": round(wins / count * 100.0, 1) if count else 0.0,
                "net_pnl_u": round(sum(t.pnl_u for t in bucket), 2),
                "long_net_u": round(sum(t.pnl_u for t in bucket if _is_long(t)), 2),
                "short_net_u": round(sum(t.pnl_u for t in bucket if not _is_long(t)), 2),
                "is_best": False,
                "is_worst": False,
            }
        )

    populated_durs = [row for row in durations if row["count"] > 0]
    best_row = max(populated_durs, key=lambda r: r["net_pnl_u"]) if populated_durs else None
    worst_row = min(populated_durs, key=lambda r: r["net_pnl_u"]) if populated_durs else None
    if best_row and best_row["net_pnl_u"] > 0:
        best_row["is_best"] = True
    if worst_row and worst_row["net_pnl_u"] < 0:
        worst_row["is_worst"] = True

    short_scalp_u = round(sum(r["net_pnl_u"] for r in durations if r["key"] in ("le_5m", "m5_15")), 2)
    swing_u = round(sum(r["net_pnl_u"] for r in durations if r["key"] in ("h1_4", "h4_24", "d1_3", "gt_3d")), 2)

    recent60_trades = [t for t in ordered if t.date >= cut_60]
    by_day_60: dict[str, list[TradeRecord]] = {}
    for t in recent60_trades:
        by_day_60.setdefault(t.date, []).append(t)

    freq_days: dict[str, list[list[TradeRecord]]] = {k: [] for k, _, _, _ in _FREQ_BUCKETS}
    for day_list in by_day_60.values():
        freq_days[_match_freq_bucket(len(day_list))].append(day_list)

    freqs: list[dict[str, Any]] = []
    for key, label, _, _ in _FREQ_BUCKETS:
        day_groups = freq_days[key]
        days = len(day_groups)
        day_nets = [sum(t.pnl_u for t in dl) for dl in day_groups]
        win_days = sum(1 for v in day_nets if v > 0)
        freqs.append(
            {
                "key": key,
                "label": label,
                "days": days,
                "win_days": win_days,
                "win_day_rate": round(win_days / days * 100.0, 1) if days else 0.0,
                "net_pnl_u": round(sum(day_nets), 2),
            }
        )

    total_wins = sum(1 for t in ordered if t.pnl_u > 0)
    liqs = [t for t in ordered if t.is_liq]
    extra_anatomy = _compute_reentry_and_cases(ordered, posts_by_date)

    return {
        "has_data": True,
        "since_date": since_date,
        "latest_date": latest_date,
        "total_trades": len(ordered),
        "total_net_u": round(sum(t.pnl_u for t in ordered), 2),
        "total_win_rate": round(total_wins / len(ordered) * 100.0, 1),
        "total_liq_count": len(liqs),
        "total_liq_pnl_u": round(sum(t.pnl_u for t in liqs), 2),
        "recent14_range": f"{cut_14[5:]} ~ {latest_date[5:]}",
        "recent14_total_u": recent14_total_u,
        "recent14_short": recent14_short,
        "recent14_long": recent14_long,
        "recent60_range": f"{cut_60} ~ {latest_date}",
        "recent60_trades": len(recent60_trades),
        "recent60_net_u": round(sum(t.pnl_u for t in recent60_trades), 2),
        "durations": durations,
        "best_duration_label": best_row["label"] if best_row else "-",
        "worst_duration_label": worst_row["label"] if worst_row else "-",
        "freqs": freqs,
        "short_scalp_u": short_scalp_u,
        "swing_u": swing_u,
        "highlight_days": _find_highlight_days(ordered, posts_by_date),
        **extra_anatomy,
    }


def _render_mirror_kpis(stats: dict[str, Any]) -> str:
    if not stats["has_data"]:
        return (
            '<div class="mirror-empty glass">'
            "暂无本地 OKX 交割单缓存，以下展示系统架构、场景应对与候选模型插槽。"
            "</div>"
        )

    r14_s = stats["recent14_short"]
    r14_l = stats["recent14_long"]
    high_freq = [f for f in stats["freqs"] if f["key"] in ("f11_20", "f_gt20")]
    hf_days = sum(f["days"] for f in high_freq)
    hf_win_days = sum(f["win_days"] for f in high_freq)
    hf_net = round(sum(f["net_pnl_u"] for f in high_freq), 2)
    low_freq = stats["freqs"][0]

    cards = [
        (
            "近14天镜像",
            f"做空 {_fmt_u(r14_s['net_pnl_u'], 0)}",
            f"空 {r14_s['count']}笔 · 胜 {r14_s['win_rate']:.0f}% | 多 {r14_l['count']}笔 {_fmt_u(r14_l['net_pnl_u'], 0)} · {r14_l['liqs']}强平",
            _pnl_cls(r14_s["net_pnl_u"]),
        ),
        (
            "持仓时长分化",
            f"≥1h {_fmt_u(stats['swing_u'], 0)}",
            f"≤15m 碎单 {_fmt_u(stats['short_scalp_u'], 0)} | 最佳档 {stats['best_duration_label']}",
            _pnl_cls(stats["swing_u"]),
        ),
        (
            "近60日频次陷阱",
            f">10笔日 {_fmt_u(hf_net, 0)}",
            f"超10笔 {hf_days}天仅{hf_win_days}胜 | 1–3笔 {low_freq['days']}天 {low_freq['win_days']}胜",
            _pnl_cls(hf_net),
        ),
        (
            "强平与急迫重开",
            f"强平 {stats['total_liq_count']} 笔",
            f"全账 {stats['total_trades']:,}笔 {_fmt_u(stats['total_net_u'], 0)} | 强平 {_fmt_u(stats['total_liq_pnl_u'], 0)} | 亏后≤30m {stats['reentry_30m_count']}笔 {_fmt_u(stats['reentry_30m_net_u'], 0)}",
            "tone-loss" if stats["total_liq_count"] > 0 else "tone-profit",
        ),
    ]
    out = ['<div class="kpi-grid">']
    for label, value, sub, tone in cards:
        out.append(
            f'<article class="kpi-card glass">'
            f'<span class="kpi-label">{label}</span>'
            f'<strong class="kpi-value mono {tone}">{_esc(value)}</strong>'
            f'<p class="kpi-sub">{_esc(sub)}</p>'
            f"</article>"
        )
    out.append("</div>")
    return "\n".join(out)


def _render_duration_rows(stats: dict[str, Any]) -> str:
    rows = []
    for row in stats["durations"]:
        badge = ""
        if row["is_best"]:
            badge = '<span class="chip chip-profit">甜蜜区</span>'
        elif row["is_worst"]:
            badge = '<span class="chip chip-loss">失血区</span>'
        rows.append(
            f"<tr>"
            f'<td><span class="row-label">{_esc(row["label"])}</span>{badge}</td>'
            f'<td class="mono num">{row["count"]}</td>'
            f'<td class="mono num">{row["win_rate"]:.1f}%</td>'
            f'<td class="mono num {_pnl_cls(row["long_net_u"])}">{_fmt_u(row["long_net_u"], 0)}</td>'
            f'<td class="mono num {_pnl_cls(row["short_net_u"])}">{_fmt_u(row["short_net_u"], 0)}</td>'
            f'<td class="mono num strong {_pnl_cls(row["net_pnl_u"])}">{_fmt_u(row["net_pnl_u"], 0)}</td>'
            f"</tr>"
        )
    return "\n".join(rows)


def _render_freq_rows(stats: dict[str, Any]) -> str:
    rows = []
    for row in stats["freqs"]:
        warn = (
            '<span class="chip chip-loss">停手线</span>'
            if row["key"] in ("f11_20", "f_gt20") and row["days"] > 0
            else ""
        )
        rows.append(
            f"<tr>"
            f'<td><span class="row-label">{_esc(row["label"])}</span>{warn}</td>'
            f'<td class="mono num">{row["days"]}</td>'
            f'<td class="mono num">{row["win_days"]} ({row["win_day_rate"]:.0f}%)</td>'
            f'<td class="mono num strong {_pnl_cls(row["net_pnl_u"])}">{_fmt_u(row["net_pnl_u"], 0)}</td>'
            f"</tr>"
        )
    return "\n".join(rows)


def _render_win_loss_anatomy(stats: dict[str, Any]) -> str:
    if not stats["has_data"]:
        swing_txt = "持仓 ≥ 1h 的顺势波段与关键位收回"
        scalp_txt = "≤ 15m 碎单高频摩擦、逆势摸顶抄底、亏后 30m 情绪重开"
    else:
        swing_txt = (
            f"持仓 ≥1h 波段单合计 {_fmt_u(stats['swing_u'], 0)}（最佳档 {stats['best_duration_label']}）；"
            f"全样本毛价差 {_fmt_u(stats['total_gross_u'], 0)} 证明大方向与波段判断本身具备正期望。"
        )
        scalp_txt = (
            f"① 手续费吞噬 {_fmt_u(stats['total_fee_u'], 0)}（{stats['fee_flip_count']} 笔毛赚变净亏）；"
            f"② {stats['total_liq_count']} 笔强平净亏 {_fmt_u(stats['total_liq_pnl_u'], 0)}；"
            f"③ 上一笔亏后 ≤30m 同向重开 {stats['reentry_30m_count']} 笔净亏 {_fmt_u(stats['reentry_30m_net_u'], 0)}；"
            f"④ ≤15m 碎单净亏 {_fmt_u(stats['short_scalp_u'], 0)}。"
        )
    return (
        '<div class="anatomy-grid">'
        '<article class="anatomy-card is-profit glass">'
        '<div class="anatomy-head"><span class="chip chip-profit">什么单子真正在赚钱</span></div>'
        f'<p class="anatomy-lead">{_esc(swing_txt)}</p>'
        '<ul class="anatomy-list">'
        "<li><b>顺大周期 + 等收盘确认</b>：4H / 12H 结构方向明确后，等关键位收回或回踩企稳再进。</li>"
        "<li><b>持仓跨度 ≥ 1h（尤其 4–24h 与 &gt;3d）</b>：给足波段空间，单笔幅度远大于 2bp/5bp 费率成本。</li>"
        "<li><b>低频克制日（1–3 笔/日）</b>：只在预设场景触发时出手，不把震荡噪音当机会。</li>"
        "</ul>"
        "</article>"
        '<article class="anatomy-card is-loss glass">'
        '<div class="anatomy-head"><span class="chip chip-loss">什么单子在无休止吞噬本金</span></div>'
        f'<p class="anatomy-lead">{_esc(scalp_txt)}</p>'
        '<ul class="anatomy-list">'
        "<li><b>左侧摸顶抄底接飞刀</b>：大阳/大阴未收盘先猜顶底，或大赚平仓后立刻反手逆势开单。</li>"
        "<li><b>止损后 30 分钟内报复重开</b>：未出现新结构就原地重开，胜率骤降至 27% 且连环失血。</li>"
        "<li><b>高倍全仓硬扛 + 小周期高频刷单</b>：≤15m 碎单被手续费反噬，高杠杆无硬止损直接触发强平。</li>"
        "</ul>"
        "</article>"
        "</div>"
    )


def _render_highlights(stats: dict[str, Any]) -> str:
    days = stats["highlight_days"]
    cases = stats.get("case_pills") or []
    if not days and not cases:
        return ""
    items = []
    for item in days:
        tone_cls = "chip-profit" if item["tone"] == "profit" else "chip-loss"
        badge = f'<span class="chip {tone_cls}">{_esc(item["kind"])}</span>'
        head = f'<strong class="mono">{_esc(item["date"])}</strong>'
        desc = _esc(item["summary"])
        if item["url"]:
            items.append(
                f'<a class="mirror-link-pill" href="{_esc(item["url"])}">'
                f"{badge}{head}<span>{desc}</span><i aria-hidden='true'>复盘 →</i></a>"
            )
        else:
            items.append(
                f'<div class="mirror-link-pill is-static">{badge}{head}<span>{desc}</span></div>'
            )
    for c in cases:
        tone_cls = "chip-profit" if c["tone"] == "profit" else "chip-loss"
        badge = f'<span class="chip {tone_cls}">{_esc(c["badge"])}</span>'
        head = f'<strong class="mono">{_esc(c["label"])}</strong>'
        desc = _esc(c["detail"])
        if c["url"]:
            items.append(
                f'<a class="mirror-link-pill" href="{_esc(c["url"])}">'
                f"{badge}{head}<span>{desc}</span><i aria-hidden='true'>K线 →</i></a>"
            )
        else:
            items.append(
                f'<div class="mirror-link-pill is-static">{badge}{head}<span>{desc}</span></div>'
            )
    return (
        '<div class="mirror-highlights glass">'
        '<div class="highlights-head">典型现场与历史盈亏单直达（点击打开当日 K 线复盘台）</div>'
        '<div class="highlights-list">' + "".join(items) + "</div>"
        "</div>"
    )


def render_models_page(
    trades: list[TradeRecord] | None = None,
    posts: list[dict[str, Any]] | None = None,
) -> str:
    """Render the complete `/models/` static HTML page."""
    stats = summarize_introspection(trades or [], posts=posts)
    template = (ROOT / "models_playbook.html").read_text(encoding="utf-8")
    styles = "\n".join(
        (ASSETS / name).read_text(encoding="utf-8")
        for name in ("glass.css", "practice.css", "models.css")
    )
    script = (ASSETS / "models.js").read_text(encoding="utf-8")
    replacements = {
        "<!--STYLE-->": f"<style>\n{styles}\n</style>",
        "<!--SCRIPT-->": f"<script>\n{script}\n</script>",
        "<!--MIRROR_KPIS-->": _render_mirror_kpis(stats),
        "<!--DURATION_ROWS-->": _render_duration_rows(stats),
        "<!--FREQ_ROWS-->": _render_freq_rows(stats),
        "<!--WIN_LOSS_ANATOMY-->": _render_win_loss_anatomy(stats),
        "<!--HIGHLIGHTS-->": _render_highlights(stats),
        "<!--SINCE_DATE-->": _esc(stats["since_date"]),
        "<!--LATEST_DATE-->": _esc(stats["latest_date"]),
    }
    html_out = template
    for marker, val in replacements.items():
        html_out = html_out.replace(marker, val, 1)
    return html_out


def build_models_page(
    dist_dir: Path,
    trades: list[TradeRecord] | None = None,
    posts: list[dict[str, Any]] | None = None,
) -> None:
    """Write `/models/index.html` into the built static site directory."""
    folder = dist_dir / "models"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(
        render_models_page(trades=trades, posts=posts),
        encoding="utf-8",
    )
