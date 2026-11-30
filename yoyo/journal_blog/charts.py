"""Real OKX historical candlestick SVG generator for Spike Journal V3.

Strictly uses real OHLCV candles from OKX (`/api/v5/market/candles` & `/api/v5/market/history-candles`)
cached under `~/spike-journal/cache/candles/`.
Never generates synthetic/random candlesticks.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import urllib.parse
import urllib.request

from .collector import TradeRecord, ms_to_str


def fmt_px(px: float | None) -> str:
    if px is None or px == 0:
        return "-"
    apx = abs(px)
    if apx >= 1000:
        return f"{px:,.2f}"
    if apx >= 10:
        return f"{px:.2f}"
    if apx >= 1:
        return f"{px:.4f}".rstrip("0").rstrip(".")
    if apx >= 0.01:
        return f"{px:.5f}".rstrip("0").rstrip(".")
    digits = max(6, min(10, -int(math.floor(math.log10(apx))) + 4))
    return f"{px:.{digits}f}".rstrip("0").rstrip(".")


def _choose_bar(entry_ms: int, exit_ms: int) -> tuple[str, int]:
    dur_ms = max(0, exit_ms - entry_ms)
    if dur_ms <= 2 * 3600_000:
        return "5m", 300_000
    if dur_ms <= 14 * 3600_000:
        return "15m", 900_000
    if dur_ms <= 60 * 3600_000:
        return "1H", 3_600_000
    return "4H", 14_400_000


def fetch_real_candles_for_trade(
    trade: TradeRecord,
    candle_cache_dir: Path | None = None,
) -> tuple[list[dict[str, float]], str]:
    """Fetch real OKX candles covering [entry_ms - 14 bars, exit_ms + 6 bars].

    Returns (candles_asc, bar_label). Returns ([], bar_label) if unavailable.
    """
    bar, step_ms = _choose_bar(trade.entry_ms, trade.exit_ms)
    span_bars = max(1, (trade.exit_ms - trade.entry_ms) // step_ms)
    if span_bars > 60 and bar == "5m":
        bar, step_ms = "15m", 900_000
    elif span_bars > 60 and bar == "15m":
        bar, step_ms = "1H", 3_600_000

    start_ms = trade.entry_ms - 14 * step_ms
    end_ms = max(trade.exit_ms, trade.entry_ms + 4 * step_ms) + 6 * step_ms

    cache_dir = candle_cache_dir or (Path.home() / "spike-journal" / "cache" / "candles")
    cache_dir.mkdir(parents=True, exist_ok=True)
    bucket = end_ms // step_ms
    cache_file = cache_dir / f"{trade.raw_symbol}_{bar}_{bucket}.json"

    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) >= 5:
                return cached, bar
        except Exception:
            pass

    for endpoint in ("candles", "history-candles"):
        try:
            params = {
                "instId": trade.raw_symbol,
                "bar": bar,
                "after": str(end_ms),
                "limit": "100",
            }
            url = f"https://www.okx.com/api/v5/market/{endpoint}?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"User-Agent": "SpikeJournal/3.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                body = json.loads(resp.read())
            rows = body.get("data") or []
            if not rows:
                continue
            parsed: list[dict[str, float]] = []
            for r in rows:
                t = int(r[0])
                if t < start_ms or t > end_ms:
                    continue
                parsed.append(
                    {
                        "t": t,
                        "o": float(r[1]),
                        "h": float(r[2]),
                        "l": float(r[3]),
                        "c": float(r[4]),
                        "v": float(r[5] or 0.0),
                    }
                )
            parsed.sort(key=lambda x: x["t"])
            if len(parsed) >= 5:
                # Trim to at most 48 bars centered around entry..exit so candlesticks stay crisp
                if len(parsed) > 48:
                    e_idx = min(range(len(parsed)), key=lambda i: abs(parsed[i]["t"] - trade.entry_ms))
                    x_idx = min(range(len(parsed)), key=lambda i: abs(parsed[i]["t"] - trade.exit_ms))
                    lo = max(0, e_idx - 12)
                    hi = min(len(parsed), max(x_idx + 6, lo + 32))
                    parsed = parsed[lo:hi]
                cache_file.write_text(json.dumps(parsed), encoding="utf-8")
                return parsed, bar
        except Exception:
            continue

    return [], bar


def render_real_trade_svg(
    trade: TradeRecord,
    candle_cache_dir: Path | None = None,
) -> str:
    """Render an adaptive Light/Dark SVG candlestick chart from real OKX historical candles."""
    candles, bar_label = fetch_real_candles_for_trade(trade, candle_cache_dir=candle_cache_dir)
    if len(candles) < 5:
        return ""

    entry_idx = min(range(len(candles)), key=lambda i: abs(candles[i]["t"] - trade.entry_ms))
    exit_idx = min(range(len(candles)), key=lambda i: abs(candles[i]["t"] - trade.exit_ms))
    if exit_idx < entry_idx:
        exit_idx = entry_idx

    prices = [b["h"] for b in candles] + [b["l"] for b in candles] + [trade.entry_price, trade.exit_price]
    p_min, p_max = min(prices), max(prices)
    pad = max((p_max - p_min) * 0.18, p_max * 0.003, 1e-12)
    y_min, y_max = p_min - pad, p_max + pad

    def py(p: float) -> float:
        return round(226.0 - (p - y_min) / (y_max - y_min) * 184.0, 1)

    lines: list[str] = [
        '<svg class="w-full h-full" viewBox="0 0 740 296" fill="none" xmlns="http://www.w3.org/2000/svg">',
        '<rect x="0" y="0" width="740" height="296" fill="var(--bg-card, #ffffff)"/>',
    ]

    # Top-left chart watermark / metadata
    lines.append(
        f'<text x="20" y="24" fill="var(--text-muted, #71717a)" font-family="JetBrains Mono, monospace" font-size="10">'
        f'OKX 实盘 · {trade.raw_symbol} · {bar_label} 真实历史 K 线</text>'
    )

    # Horizontal price grid
    for gy in (48, 104, 160, 216):
        g_px = y_min + (226.0 - gy) / 184.0 * (y_max - y_min)
        lines.append(
            f'<line x1="18" y1="{gy}" x2="722" y2="{gy}" stroke="var(--border-subtle, rgba(128,128,128,0.1))" stroke-width="1"/>'
        )
        lines.append(
            f'<text x="718" y="{gy - 5}" fill="var(--text-muted, #a1a1aa)" font-family="JetBrains Mono, monospace" font-size="9" text-anchor="end">{fmt_px(g_px)}</text>'
        )

    n = len(candles)
    x_start, x_end = 36.0, 684.0
    step_x = (x_end - x_start) / max(1, n - 1)
    max_v = max((b["v"] for b in candles), default=1.0) or 1.0

    entry_x = round(x_start + entry_idx * step_x, 1)
    exit_x = round(x_start + exit_idx * step_x, 1)

    # Highlight holding window softly
    if exit_x >= entry_x:
        w_hold = max(6.0, exit_x - entry_x)
        lines.append(
            f'<rect x="{entry_x}" y="34" width="{w_hold}" height="202" fill="var(--color-accent, #3b82f6)" fill-opacity="0.045"/>'
        )

    # Entry & Exit horizontal dashed lines
    ey = py(trade.entry_price)
    xy = py(trade.exit_price)
    out_col = "var(--color-profit, #059669)" if trade.pnl_u >= 0 else "var(--color-loss, #e11d48)"

    lines.append(
        f'<line x1="18" y1="{ey}" x2="722" y2="{ey}" stroke="var(--color-accent, #2563eb)" stroke-width="1.1" stroke-dasharray="4 3" stroke-opacity="0.75"/>'
    )
    lines.append(
        f'<line x1="18" y1="{xy}" x2="722" y2="{xy}" stroke="{out_col}" stroke-width="1.1" stroke-dasharray="4 3" stroke-opacity="0.75"/>'
    )

    # Draw candlesticks + volume bars
    bar_w = max(3.5, min(10.0, step_x * 0.62))
    for i, b in enumerate(candles):
        cx = round(x_start + i * step_x, 1)
        yh, yl = py(b["h"]), py(b["l"])
        yo, yc = py(b["o"]), py(b["c"])
        up = b["c"] >= b["o"]
        col = "var(--color-profit, #10b981)" if up else "var(--color-loss, #f43f5e)"
        op = "1.0" if entry_idx <= i <= exit_idx else "0.6"
        top = min(yo, yc)
        bh = max(2.5, abs(yc - yo))
        lines.append(
            f'<line x1="{cx}" y1="{yh}" x2="{cx}" y2="{yl}" stroke="{col}" stroke-width="1.3" stroke-opacity="{op}"/>'
        )
        lines.append(
            f'<rect x="{round(cx - bar_w/2, 1)}" y="{top}" width="{bar_w}" height="{bh}" fill="{col}" fill-opacity="{op}" rx="1.2"/>'
        )
        vh = round((b["v"] / max_v) * 24.0, 1)
        lines.append(
            f'<rect x="{round(cx - bar_w/2, 1)}" y="{round(272.0 - vh, 1)}" width="{bar_w}" height="{max(1.5, vh)}" fill="{col}" fill-opacity="0.22" rx="1"/>'
        )

    # Time axis labels (start, entry, exit, end)
    t_first = ms_to_str(candles[0]["t"], "%m-%d %H:%M")
    t_last = ms_to_str(candles[-1]["t"], "%m-%d %H:%M")
    lines.append(
        f'<text x="{x_start}" y="288" fill="var(--text-muted, #a1a1aa)" font-family="JetBrains Mono, monospace" font-size="9">{t_first}</text>'
    )
    lines.append(
        f'<text x="{x_end}" y="288" fill="var(--text-muted, #a1a1aa)" font-family="JetBrains Mono, monospace" font-size="9" text-anchor="end">{t_last}</text>'
    )

    # Entry marker & badge
    lines.append(
        f'<circle cx="{entry_x}" cy="{ey}" r="4" fill="var(--color-accent, #2563eb)" stroke="var(--bg-card, #ffffff)" stroke-width="1.5"/>'
    )
    e_box_x = max(18.0, min(550.0, entry_x - 68.0))
    e_box_y = max(34.0, min(205.0, ey - 28.0))
    lines.append(
        f'<rect x="{e_box_x}" y="{e_box_y}" width="136" height="20" rx="4" fill="var(--color-accent, #2563eb)"/>'
    )
    lines.append(
        f'<text x="{e_box_x + 68}" y="{e_box_y + 13.5}" fill="#ffffff" font-family="JetBrains Mono, monospace" font-size="9.5" font-weight="600" text-anchor="middle">'
        f'开{trade.side_short} {int(trade.leverage)}x @ {fmt_px(trade.entry_price)}</text>'
    )

    # Exit marker & badge
    lines.append(
        f'<circle cx="{exit_x}" cy="{xy}" r="4" fill="{out_col}" stroke="var(--bg-card, #ffffff)" stroke-width="1.5"/>'
    )
    pnl_str = f"{trade.pnl_u:+.2f}U"
    x_box_x = max(18.0, min(535.0, exit_x - 76.0))
    # Avoid overlapping entry badge if close together
    x_box_y = max(34.0, min(205.0, xy + 10.0 if abs(xy - ey) < 28 else xy - 28.0))
    lines.append(
        f'<rect x="{x_box_x}" y="{x_box_y}" width="152" height="20" rx="4" fill="{out_col}"/>'
    )
    lines.append(
        f'<text x="{x_box_x + 76}" y="{x_box_y + 13.5}" fill="#ffffff" font-family="JetBrains Mono, monospace" font-size="9.5" font-weight="600" text-anchor="middle">'
        f'平仓 @ {fmt_px(trade.exit_price)} ({pnl_str})</text>'
    )

    lines.append("</svg>")
    return "\n".join(lines)
