"""Rebuild the 16d hourly and 50d four-hour prefix in playbook_forward.Prefix.

Use complete hours in the archived OKX file, then the validated 15m stream.
Only read exact remaining gaps from OKX. Candles remain in memory throughout.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import m1a_replay as replay
from .observe import QUARTER, ROOT

HOUR = 4 * QUARTER
DAY = replay.DAY


def aggregate(data, width):
    if len(data) % width:
        raise ValueError("partial aggregate")
    return np.column_stack(
        (
            data[::width, 0],
            data[::width, 1],
            data[:, 2].reshape(-1, width).max(1),
            data[:, 3].reshape(-1, width).min(1),
            data[width - 1 :: width, 4],
        )
    )


def contexts(cache, client):
    def build(symbol):
        keys = [k for k in cache if k[0] == symbol]
        first = min(k[1] for k in keys) - 45 * DAY
        first = (first + 4 * HOUR - 1) // (4 * HOUR) * (4 * HOUR)
        last = max(k[2] for k in keys)
        grid = np.arange(first, last, HOUR)
        data = np.full((len(grid), 5), np.nan)

        def overlay(bars):
            bars = bars[(bars[:, 0] >= first) & (bars[:, 0] < last)]
            if not len(bars):
                return
            ix = np.searchsorted(grid, bars[:, 0])
            if not np.array_equal(grid[ix], bars[:, 0]):
                raise ValueError("off-hour")
            data[ix] = bars

        paths = list(
            (ROOT / "data/kline_fetched").glob(
                f"okx_{symbol.split('-')[0]}_USDT_SWAP_1H_*.csv"
            )
        )
        if len(paths) == 1:
            overlay(np.loadtxt(paths[0], delimiter=",", skiprows=1, usecols=range(5)))
        q = replay.local_bars(symbol)
        l = np.searchsorted(q[:, 0], np.ceil(q[0, 0] / HOUR) * HOUR)
        clip = q[l : l + (len(q) - l) // 4 * 4]
        if len(clip) and replay.valid(
            clip, int(clip[0, 0]), int(clip[-1, 0]) + QUARTER
        ):
            overlay(aggregate(clip, 4))
        for key in keys:
            overlay(aggregate(cache[key][1], 4))
        missing = np.flatnonzero(np.isnan(data[:, 0]))
        if len(missing):
            for block in np.split(missing, np.flatnonzero(np.diff(missing) > 1) + 1):
                start, end = int(grid[block[0]]), int(grid[block[-1]]) + HOUR
                bars = replay.audit.okx_intraday(client, symbol, start, end, 15)
                if not replay.valid(bars, start, end):
                    raise ValueError((symbol, start, end))
                overlay(aggregate(bars, 4))
        if not np.isfinite(data).all() or not np.array_equal(data[:, 0], grid):
            raise ValueError(("Invalid hourly prefix", symbol))
        return symbol, data

    with ThreadPoolExecutor(5) as pool:
        return dict(pool.map(build, sorted({k[0] for k in cache})))


def native_context(data, start, end):
    step = 4 * HOUR
    lo4 = (start - 50 * DAY + step - 1) // step * step
    hi4 = end // step * step
    i, j, a, b = data[:, 0].searchsorted([start - 16 * DAY, end, lo4, hi4])
    if (j - i) * HOUR != end - start + 16 * DAY or (b - a) * HOUR != hi4 - lo4:
        raise ValueError("Incomplete H1/H4 coverage")
    return {"hourly": data[i:j].tolist(), "fourHour": aggregate(data[a:b], 4).tolist()}
