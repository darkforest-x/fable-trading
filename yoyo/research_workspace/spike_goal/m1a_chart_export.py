"""Render caller-supplied OKX 15-minute M1-A review cases.

Bars and event prices come from the caller. The chart reports the supplied
post-signal in-window peak as retrospective TP, separately from realized net
P&L. The demand area spans sweep_low through zone_high; rows without zone_high
use the documented Monday-range fallback.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.font_manager import FontProperties, fontManager
from matplotlib.ticker import MaxNLocator

BAR_MS = 15 * 60 * 1000
NEW_YORK = ZoneInfo("America/New_York")
BG = "#080d14"
PANEL = "#0d1520"
TEXT = "#e5edf5"
MUTED = "#91a2b5"
GRID = "#223041"
UP = "#00c896"
DOWN = "#ff5264"
CYAN = "#55c7f2"
GOLD = "#f2c66d"
PURPLE = "#b693ff"
PEAK = "#9be564"


def _font() -> FontProperties:
    """Select a local CJK font when available, with Matplotlib fallback."""
    for candidate in (
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Light.ttc",
    ):
        path = Path(candidate)
        if path.exists():
            try:
                fontManager.addfont(str(path))
                return FontProperties(fname=str(path))
            except (OSError, RuntimeError):
                continue
    return FontProperties(family="sans-serif")


def _price(value: float) -> str:
    value = float(value)
    if value == 0:
        return "0"
    decimals = max(2, min(10, 6 - int(np.floor(np.log10(abs(value))))))
    return f"{value:,.{decimals}f}".rstrip("0").rstrip(".")


def _ny(ms: float, *, with_date: bool = True) -> str:
    value = datetime.fromtimestamp(float(ms) / 1000, NEW_YORK)
    return value.strftime("%Y-%m-%d %H:%M NY" if with_date else "%m-%d %H:%M")


def _event_x(ms: float, first_ms: int) -> float:
    return (float(ms) - first_ms) / BAR_MS


def _validate(row: dict, bars: np.ndarray) -> tuple[np.ndarray, dict[str, float]]:
    required = (
        "symbol",
        "week",
        "sweep_ms",
        "sweep_low",
        "msb",
        "confirm_ms",
        "retest_ms",
        "retest_low",
        "signal_ms",
        "signal_price",
        "mon_high",
        "mon_low",
        "peak_ms",
        "peak",
        "tp_pct",
        "missed",
        "net_pct",
    )
    missing = [key for key in required if key not in row]
    if missing:
        raise ValueError(f"row is missing required fields: {', '.join(missing)}")

    data = np.asarray(bars, dtype=np.float64)
    if data.ndim != 2 or data.shape[1] != 5 or data.shape[0] < 2:
        raise ValueError(
            "bars must be a float array with shape (n>=2, 5): ms, open, high, low, close"
        )
    if not np.isfinite(data).all():
        raise ValueError("bars must contain only finite values")
    times = data[:, 0]
    if np.any(np.diff(times) <= 0):
        raise ValueError("bar open times must be strictly increasing")
    opn, high, low, close = data[:, 1:].T
    if np.any(high < np.maximum.reduce((opn, close, low))) or np.any(
        low > np.minimum.reduce((opn, close, high))
    ):
        raise ValueError("bar OHLC values are inconsistent")
    if np.any(np.minimum.reduce((opn, high, low, close)) <= 0):
        raise ValueError("bar OHLC prices must be positive")

    first_ms = int(times[0])
    last_close_ms = int(times[-1]) + BAR_MS
    event_times = {
        "sweep": float(row["sweep_ms"]),
        "confirm": float(row["confirm_ms"]),
        "retest": float(row["retest_ms"]),
        "signal": float(row["signal_ms"]),
        "peak": float(row["peak_ms"]),
    }
    has_original_ms = row.get("original_ms") is not None
    has_original_price = row.get("original_price") is not None
    if has_original_ms != has_original_price:
        raise ValueError("original_ms and original_price must be supplied together")
    if has_original_ms:
        event_times["original"] = float(row["original_ms"])
    for name, timestamp in event_times.items():
        if (
            not np.isfinite(timestamp)
            or timestamp < first_ms
            or timestamp > last_close_ms
        ):
            raise ValueError(f"{name} timestamp falls outside bars")

    prices = [
        "sweep_low",
        "msb",
        "retest_low",
        "signal_price",
        "mon_high",
        "mon_low",
        "peak",
        "tp_pct",
    ]
    if has_original_price:
        prices.append("original_price")
    if row.get("zone_high") is not None:
        prices.append("zone_high")
    if any(not np.isfinite(float(row[key])) for key in prices):
        raise ValueError("event prices and tp_pct must be finite")
    if float(row["mon_high"]) < float(row["mon_low"]):
        raise ValueError("mon_high must not be below mon_low")
    if row["net_pct"] is not None and not np.isfinite(float(row["net_pct"])):
        raise ValueError("net_pct must be finite or None")

    coordinates = {
        name: _event_x(timestamp, first_ms) for name, timestamp in event_times.items()
    }
    return data, coordinates


def _draw_candles(ax, data: np.ndarray, start: int = 0, end: int | None = None) -> None:
    stop = len(data) if end is None else end
    chunk = data[start:stop]
    x = np.arange(start, stop, dtype=float)
    opn, high, low, close = chunk[:, 1:].T
    colors = np.where(close >= opn, UP, DOWN)
    wicks = np.stack((np.column_stack((x, low)), np.column_stack((x, high))), axis=1)
    bodies = []
    y_span = max(
        float(np.max(high) - np.min(low)), abs(float(np.max(high))) * 1e-5, 1e-8
    )
    min_body = y_span * 0.0018
    for xi, opening, closing in zip(x, opn, close):
        bottom, top = sorted((float(opening), float(closing)))
        if top - bottom < min_body:
            mid = (top + bottom) / 2
            bottom, top = mid - min_body / 2, mid + min_body / 2
        bodies.append(
            (
                (xi - 0.34, bottom),
                (xi - 0.34, top),
                (xi + 0.34, top),
                (xi + 0.34, bottom),
            )
        )
    ax.add_collection(LineCollection(wicks, colors=colors, linewidths=0.78, zorder=3))
    ax.add_collection(
        PolyCollection(
            bodies, facecolors=colors, edgecolors=colors, linewidths=0.55, zorder=4
        )
    )


def _apply_chart_style(ax) -> None:
    ax.set_facecolor(PANEL)
    ax.grid(True, color=GRID, linewidth=0.55, alpha=0.8)
    ax.tick_params(axis="both", colors=MUTED, labelsize=9, length=0, pad=8)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.yaxis.set_major_formatter(lambda value, _: _price(value))
    for spine in ax.spines.values():
        spine.set_visible(False)


def _add_levels(
    ax, row: dict, coords: dict[str, float], n: int, y_limits: tuple[float, float]
) -> None:
    first_x, last_x = 0, n - 1
    levels = (
        (float(row["mon_high"]), CYAN, "周一 H", (0, (3, 4)), 1.05),
        (float(row["mon_low"]), CYAN, "周一 L", (0, (3, 4)), 1.05),
        (float(row["sweep_low"]), DOWN, "扫低", (0, (2, 3)), 1.15),
        (float(row["msb"]), GOLD, "MSB", (0, (5, 4)), 1.15),
    )
    for value, color, _, linestyle, width in levels:
        ax.hlines(
            value,
            first_x,
            last_x,
            color=color,
            linestyle=linestyle,
            linewidth=width,
            alpha=0.84,
            zorder=2,
        )

    mon_range = float(row["mon_high"]) - float(row["mon_low"])
    zone_high = row.get("zone_high")
    if zone_high is None:
        zone_high = min(float(row["msb"]), float(row["mon_low"]) + 0.15 * mon_range)
    low, high = sorted((float(row["sweep_low"]), float(zone_high)))
    if high > low:
        x0 = max(first_x, coords["sweep"])
        ax.fill_between((x0, last_x), low, high, color=PURPLE, alpha=0.09, zorder=1)
        ax.hlines(
            low,
            x0,
            last_x,
            color=PURPLE,
            linewidth=0.85,
            linestyle=":",
            alpha=0.85,
            zorder=2,
        )
        ax.hlines(
            high,
            x0,
            last_x,
            color=PURPLE,
            linewidth=0.85,
            linestyle=":",
            alpha=0.85,
            zorder=2,
        )

    upper_1618 = float(row["mon_low"]) + 1.618 * mon_range
    if y_limits[0] <= upper_1618 <= y_limits[1]:
        ax.hlines(
            upper_1618,
            first_x,
            last_x,
            color=GOLD,
            linewidth=1.1,
            linestyle=(0, (6, 4)),
            alpha=0.88,
            zorder=2,
        )


def _add_event_lines(ax, coords: dict[str, float], *, detailed: bool, n: int) -> None:
    items = [
        ("sweep", DOWN, "扫低"),
        ("confirm", GOLD, "MSB"),
        ("retest", PURPLE, "回踩"),
        ("signal", TEXT, "确认"),
        ("peak", PEAK, "峰值"),
    ]
    if "original" in coords and coords["original"] != coords["signal"]:
        items.append(("original", CYAN, "首次"))
    used = []
    left, right = ax.get_xlim()
    span = right - left
    for name, color, label in sorted(items, key=lambda x: coords[x[0]]):
        x = coords[name]
        if not 0 <= x <= n:
            continue
        ax.axvline(
            x, color=color, linewidth=0.9, linestyle=(0, (2, 4)), alpha=0.62, zorder=1
        )
        if not detailed or not left <= x <= right:
            continue
        lane = next(
            i
            for i in range(len(items))
            if all(i != j or abs(x - xx) > 0.048 * span for xx, j in used)
        )
        used.append((x, lane))
        anchor = max(left + 0.02 * span, min(right - 0.02 * span, x))
        ax.text(
            anchor,
            0.98 - 0.074 * lane,
            label,
            transform=ax.get_xaxis_transform(),
            ha="center",
            va="top",
            color=color,
            fontsize=9,
            clip_on=True,
            zorder=10,
            bbox={
                "boxstyle": "round,pad=0.18",
                "facecolor": BG,
                "edgecolor": "none",
                "alpha": 0.9,
            },
        )


def _overview_ticks(ax, data: np.ndarray) -> None:
    count = len(data)
    # Use evenly spaced labels so sparse or slightly gapped local files remain legible.
    indexes = np.unique(np.linspace(0, count - 1, min(8, count), dtype=int))
    ax.set_xticks(indexes)
    ax.set_xticklabels([_ny(data[i, 0], with_date=False) for i in indexes], ha="center")


def _detail_ticks(ax, data: np.ndarray, first: int, last: int) -> None:
    width = max(1, last - first)
    ticks = np.unique(np.linspace(first, last - 1, min(8, width + 1), dtype=int))
    ax.set_xticks(ticks)
    ax.set_xticklabels([_ny(data[i, 0], with_date=False) for i in ticks], ha="center")


def render_case(row: dict, bars, path: str | Path) -> Path:
    """Write a readable dark 15m candlestick chart for one M1-A case.

    Args:
        row: M1-A sweep, MSB, retest, signal, Monday levels, peak and outcome.
        bars: ``(n, 5)`` float array of UTC open-ms, open, high, low, close.
        path: Destination PNG; missing parent directories are created.

    Returns:
        The destination path as a :class:`~pathlib.Path`.

    Matplotlib uses process-global state and is not thread-safe. Concurrent
    batch exports should run in separate worker processes; each call closes its
    figure before returning.
    """
    data, coords = _validate(row, np.asarray(bars))
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)

    plt.rcParams["axes.unicode_minus"] = False
    font = _font()
    plt.rcParams["font.family"] = font.get_name()

    count = len(data)
    int(data[0, 0])
    int(data[-1, 0])
    _opens, highs, lows, _closes = data[:, 1:].T
    mon_range = float(row["mon_high"]) - float(row["mon_low"])
    upper_1618 = float(row["mon_low"]) + 1.618 * mon_range
    data_low, data_high = float(np.min(lows)), float(np.max(highs))
    raw_span = max(data_high - data_low, data_high * 1e-5, 1e-8)
    y_low = (
        min(data_low, float(row["sweep_low"]), float(row["mon_low"])) - raw_span * 0.075
    )
    zone_high = row.get("zone_high")
    if zone_high is None:
        zone_high = min(float(row["msb"]), float(row["mon_low"]) + 0.15 * mon_range)
    y_high = (
        max(data_high, float(row["mon_high"]), float(row["msb"]), float(zone_high))
        + raw_span * 0.085
    )
    if y_low <= upper_1618 <= y_high:
        pass
    else:
        # Keep the observed market action at a readable scale and name an out-of-range target explicitly.
        y_low = min(y_low, float(row["msb"]) - raw_span * 0.02)
        y_high = max(y_high, float(row["msb"]) + raw_span * 0.02)

    fig = plt.figure(figsize=(16, 10.2), dpi=135, facecolor=BG)
    overview = fig.add_axes((0.075, 0.535, 0.84, 0.30))
    detail = fig.add_axes((0.075, 0.145, 0.84, 0.285))

    title = f"{row['symbol']} / USDT    ·    OKX 15m    ·    M1-A 周度复盘    ·    NY 周 {row['week']}"
    fig.text(
        0.075,
        0.955,
        title,
        color=TEXT,
        fontproperties=font,
        fontsize=19,
        weight="bold",
        va="top",
    )
    peak_time = _ny(row["peak_ms"])
    tp_text = f"TP  {float(row['tp_pct']):+.2f}%   ·   周内高点 {_price(row['peak'])} @ {peak_time}"
    fig.text(
        0.075, 0.909, tp_text, color=PEAK, fontproperties=font, fontsize=12.5, va="top"
    )
    net_text = (
        "回测净收益  未成交"
        if row["net_pct"] is None
        else f"回测净收益  {float(row['net_pct']):+.2f}%"
    )
    fig.text(
        0.075,
        0.872,
        net_text,
        color=CYAN if row["net_pct"] is None or float(row["net_pct"]) >= 0 else DOWN,
        fontproperties=font,
        fontsize=12.5,
        va="top",
    )
    missed_text = "1H 未识别同次 M1-A" if bool(row["missed"]) else "1H 同样识别到 M1-A"
    fig.text(
        0.915,
        0.909,
        missed_text,
        color=GOLD if bool(row["missed"]) else MUTED,
        fontproperties=font,
        fontsize=11,
        ha="right",
        va="top",
    )
    signal_caption = f"回踩确认 {_ny(row['signal_ms'])} · {_price(row['signal_price'])}"
    if row.get("original_ms") is not None and row["original_ms"] != row["signal_ms"]:
        signal_caption = (
            f"首次信号 {_ny(row['original_ms'])} · {_price(row['original_price'])}"
            f"   →   图上回踩 {_ny(row['signal_ms'])} · {_price(row['signal_price'])}"
        )
    fig.text(
        0.915,
        0.872,
        signal_caption,
        color=TEXT,
        fontproperties=font,
        fontsize=10.5,
        ha="right",
        va="top",
    )

    _apply_chart_style(overview)
    _draw_candles(overview, data)
    _add_levels(overview, row, coords, count, (y_low, y_high))
    _add_event_lines(overview, coords, detailed=False, n=count)
    overview.set_xlim(-1, count)
    overview.set_ylim(y_low, y_high)
    _overview_ticks(overview, data)
    overview.set_xlabel(
        "开盘时间 · America/New_York",
        color=MUTED,
        fontproperties=font,
        fontsize=8.5,
        labelpad=7,
    )

    # The lower panel keeps the complete setup path in view even when the week spans 672 bars.
    sweep_x = coords["sweep"]
    signal_x = coords["signal"]
    detail_start = max(0, int(np.floor(sweep_x)) - 32)
    detail_end = min(
        count, int(np.ceil(max(signal_x, coords["confirm"], coords["retest"]) + 48)) + 1
    )
    if detail_end - detail_start < 40:
        detail_start = max(0, detail_start - 12)
        detail_end = min(count, detail_end + 12)
    _apply_chart_style(detail)
    _draw_candles(detail, data, detail_start, detail_end)
    _add_levels(detail, row, coords, count, (y_low, y_high))
    detail.set_xlim(detail_start - 1, detail_end)
    _add_event_lines(detail, coords, detailed=True, n=count)

    focus = data[detail_start:detail_end]
    focus_low, focus_high = float(np.min(focus[:, 3])), float(np.max(focus[:, 2]))
    detail_low = min(
        focus_low,
        float(row["sweep_low"]),
        float(row["retest_low"]),
        float(row["mon_low"]),
    )
    detail_high = max(
        focus_high, float(row["msb"]), float(row["mon_high"]), float(zone_high)
    )
    detail_pad = max(detail_high - detail_low, abs(detail_high) * 1e-5, 1e-8) * 0.12
    detail.set_ylim(detail_low - detail_pad, detail_high + detail_pad)
    detail.set_title(
        f"扫低  {_price(row['sweep_low'])}     ·     MSB  {_price(row['msb'])}     ·     需求区回踩  {_price(row['retest_low'])}     ·     确认  {_price(row['signal_price'])}",
        loc="left",
        color=TEXT,
        fontproperties=font,
        fontsize=11,
        pad=10,
    )
    _detail_ticks(detail, data, detail_start, detail_end)
    detail.set_xlabel(
        "事件时间 · America/New_York",
        color=MUTED,
        fontproperties=font,
        fontsize=8.5,
        labelpad=7,
    )

    # Dot markers reinforce key levels without relying on text placement in the dense overview.
    for ax, lower, upper in (
        (overview, y_low, y_high),
        (detail, detail_low - detail_pad, detail_high + detail_pad),
    ):
        marker_items = (
            ("sweep", float(row["sweep_low"]), DOWN),
            ("confirm", float(row["msb"]), GOLD),
            ("retest", float(row["retest_low"]), PURPLE),
            ("signal", float(row["signal_price"]), TEXT),
            ("peak", float(row["peak"]), PEAK),
        )
        x_min, x_max = ax.get_xlim()
        for name, value, color in marker_items:
            x = coords[name]
            if x_min <= x <= x_max and lower <= value <= upper:
                ax.scatter(
                    (x,),
                    (value,),
                    s=31,
                    color=color,
                    edgecolor=BG,
                    linewidth=0.8,
                    zorder=7,
                )
        if (
            "original" in coords
            and "original_price" in row
            and coords["original"] != coords["signal"]
        ):
            x = coords["original"]
            value = float(row["original_price"])
            if x_min <= x <= x_max and lower <= value <= upper:
                ax.scatter(
                    (x,),
                    (value,),
                    s=31,
                    color=CYAN,
                    marker="D",
                    edgecolor=BG,
                    linewidth=0.8,
                    zorder=7,
                )

    # Compact legend and level readout keeps Monday H/L, the derived extension, and demand proxy explicit.
    legend_items = (
        (UP, "绿涨"),
        (DOWN, "红跌"),
        (CYAN, "周一 H/L"),
        (DOWN, "扫低"),
        (GOLD, "MSB / 上1.618"),
        (PURPLE, "需求区"),
        (PURPLE, "回踩"),
        (TEXT, "信号"),
        (CYAN, "首次信号"),
        (PEAK, "峰值"),
    )
    x = 0.075
    y = 0.075
    for color, label in legend_items:
        fig.text(x, y, "●", color=color, fontsize=8.5, va="center")
        fig.text(
            x + 0.012,
            y,
            label,
            color=MUTED,
            fontproperties=font,
            fontsize=8.5,
            va="center",
        )
        x += 0.047 if len(label) <= 2 else 0.061 if len(label) <= 4 else 0.088
    target_note = f"周一 H {_price(row['mon_high'])}   L {_price(row['mon_low'])}   ·   上1.618 {_price(upper_1618)}"
    if not y_low <= upper_1618 <= y_high:
        target_note += "（图外）"
    fig.text(
        0.915,
        0.075,
        target_note,
        color=GOLD,
        fontproperties=font,
        fontsize=9,
        ha="right",
        va="center",
    )
    fig.text(
        0.075,
        0.045,
        "TP 按历史图回踩确认价至本周最高价计算，可能发生在止损之后。回测净收益按首次可执行信号结算。",
        color=MUTED,
        fontproperties=font,
        fontsize=9,
        va="center",
    )

    fig.savefig(
        destination, facecolor=BG, dpi=135, bbox_inches="tight", pad_inches=0.18
    )
    plt.close(fig)
    return destination
