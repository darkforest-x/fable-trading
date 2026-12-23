"""Recover the historical V3 TP label separately from the immutable activation.

No market series are written. The original FullHistoryStore files were missing at run time.
Check local OKX files first and read missing 15m history from OKX in memory.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import FunctionType

import numpy as np

from ...evaluation import m1d_break_tpo_audit as audit
from .. import playbook_build
from .observe import QUARTER, ROOT, sha

DAY = 96 * QUARTER
BRIDGE = Path(__file__).with_name("radar") / "m1a" / "main.swift"
V3 = "fa2188538b75d526d6978058cb754fdb6bfd668c93d9ce671ace48987ae9e6d7"


def compile_chart(directory):
    """Lift only the three-wave display cap to retain all previously recorded waves."""
    assert sha(playbook_build.CORE / "PlaybookModelV3Engine.swift") == V3
    core = Path(directory) / "core"
    core.mkdir()
    for name in (
        "MonitorModels",
        "PlaybookModelEngine",
        "IndicatorSettings",
        "SpikeCloudV19Engine",
        "PlaybookModelV3Engine",
    ):
        file = playbook_build.CORE / (name + ".swift")
        body = file.read_text()
        if name == "PlaybookModelV3Engine":
            assert body.count("m1.longConfirmed.suffix(3)") == 1
            body = body.replace("m1.longConfirmed.suffix(3)", "m1.longConfirmed")
        (core / file.name).write_text(body)
    # Keep the pinned production builder and its module globals untouched.
    build = FunctionType(
        playbook_build.build.__code__,
        dict(vars(playbook_build), CORE=core, BRIDGE=BRIDGE),
    )
    return build(Path(directory))


def local_bars(symbol):
    """Read existing archived OKX USDT swap file in the workspace."""
    base = symbol.split("-")[0]
    files = list((ROOT / "data/kline_fetched").glob(f"okx_{base}_USDT_SWAP_15m_*.csv"))
    if len(files) != 1:
        raise ValueError((symbol, files))
    return np.loadtxt(files[0], delimiter=",", skiprows=1, usecols=range(5))


def valid(bars, start, end):
    return (
        bars is not None
        and len(bars) == (end - start) // QUARTER
        and np.array_equal(bars[:, 0], np.arange(start, end, QUARTER))
        and np.isfinite(bars).all()
        and np.all(bars[:, 3] > 0)
        and np.all(bars[:, 3] <= np.minimum(bars[:, 1], bars[:, 4]))
        and np.all(bars[:, 2] >= np.maximum(bars[:, 1], bars[:, 4]))
    )


def packet(events, bars):
    r = events[0]
    start, end = r["week_start"], r["week_end"]
    left = start - 5 * DAY
    if not valid(bars, left, end):
        raise ValueError("incomplete 15m coverage")
    mon = bars[5 * 96 : 6 * 96]
    high, low = float(mon[:, 2].max()), float(mon[:, 3].min())
    for item in events:
        if (
            high != item["target"]
            or (low + high) / 2 != item["mid"]
            or bars[(item["origin"] - left) // QUARTER, 3] * 0.9985 != item["stop"]
            or bars[(item["plan_time"] - left) // QUARTER, 4] != item["reference"]
        ):
            raise ValueError("archived Monday/sweep/plan mismatch")
    return {
        "symbol": r["symbol"],
        "week": r["week"],
        "start": start // 1000,
        "end": end // 1000,
        "high": high,
        "low": low,
        "observations": [[x["origin"], x["t"]] for x in events],
        "bars": bars.tolist(),
    }


def labels(exe, events, bars):
    """Verify the earlier cutoff independently before using any hindsight labels."""
    msg = packet(events, bars)
    output = subprocess.check_output([exe], input=(json.dumps(msg) + "\n").encode())
    pairs = json.loads(output)
    if len(pairs) != len(events):
        raise ValueError("incomplete native result")
    for r, pair in zip(events, pairs):
        if len(pair) != 2:
            raise ValueError("missing native label: " + r["event"])
        first, last = pair
        if (
            first["confirm_ms"] != r["msb"]
            or first["signal_ms"] != r["plan_time"] + QUARTER
            or first["signal_price"] != r["reference"]
            or first["score"] != r["score"]
        ):
            raise ValueError("first signal mismatch: " + r["event"])
        assert first["sweep_ms"] == last["sweep_ms"] == r["origin"]
        assert first["msb"] == last["msb"] and first["confirm_ms"] == last["confirm_ms"]
        assert first["signal_ms"] <= last["signal_ms"]
        idx = (last["signal_ms"] - QUARTER - int(bars[0, 0])) // QUARTER
        peak = bars[idx + int(np.argmax(bars[idx:, 2]))]
        if "peak" in last:
            assert last["peak"] == peak[2] and last["peak_ms"] == peak[0]
        else:
            assert peak[2] < last["signal_price"] * 1.005
        last.update(
            peak=float(peak[2]),
            peak_ms=int(peak[0]),
            mon_high=msg["high"],
            mon_low=msg["low"],
            tp_pct=100 * (peak[2] / last["signal_price"] - 1),
        )
    return [p[1] for p in pairs]


def recover(exe, client, local, events):
    """Retry mismatches with the same venue, ultimately using native 5m aggregation."""
    r = events[0]
    start, end = r["week_start"] - 5 * DAY, r["week_end"]
    i, j = np.searchsorted(local[:, 0], [start, end])
    attempts = []
    for source in ("local15", "okx15", "okx5"):
        try:
            if source == "local15":
                bars = local[i:j]
            else:
                step = 15 if source == "okx15" else 5
                bars = audit.okx_intraday(client, r["symbol"], start, end, step)
                if bars is None:
                    raise ValueError("history unavailable")
                if step == 5:
                    if not np.array_equal(
                        bars[:, 0], np.arange(start, end, QUARTER // 3)
                    ):
                        raise ValueError("incomplete 5m coverage")
                    bars = np.column_stack(
                        (
                            bars[::3, 0],
                            bars[::3, 1],
                            bars[:, 2].reshape(-1, 3).max(1),
                            bars[:, 3].reshape(-1, 3).min(1),
                            bars[2::3, 4],
                        )
                    )
            found = labels(exe, events, bars)
            return found, bars[5 * 96 :], source, attempts
        except ValueError as err:
            attempts.append(source + ": " + str(err))
    raise RuntimeError((r["event"], attempts))
