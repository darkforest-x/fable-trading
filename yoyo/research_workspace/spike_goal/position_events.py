"""V7 5m sweep/MSB candidates before ranking, isolated by reference source.

Ports PlaybookV7ModelEngine.evaluateHTFSniper with three disjoint state machines
and no cross-source precedence. Input ts is the UTC open. A decision on row i
cannot use column values after row i. Only the quote attaches the next open.
No profit accounting or simulated exits here.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from .position_boxes import boxes

STEP = 300000
HOUR = 12 * STEP
NY = 'America/New_York'
OHLC = ['open', 'high', 'low', 'close']
HOLD = 48
ARMS = ('box', 'monday', 'ordinary')


def dates(cfg, pool):
    return [int(pd.Timestamp(d, tz='UTC').timestamp()) * 1000 for d in cfg['windows_utc'][pool]]


def load(symbol, pool):
    """Continuous registered 5m OHLC. No candle substitution or interpolation."""
    path = (Path('data/kline_fetched')/f'okx_{symbol}_USDT_SWAP_5m_57699.csv' if pool == 'okx14'
            else Path('experiments/active/exp-range-v231-fiveyear-20261021-v1')/symbol/'candles.csv.gz')
    frame = pd.read_csv(path, usecols=['ts', *OHLC], float_precision='round_trip')
    frame = frame[['ts', *OHLC]]
    assert frame.ts.dtype == np.int64 and frame.ts.iat[0] % STEP == 0
    assert (frame.ts.diff().iloc[1:] == STEP).all() and np.isfinite(frame.values).all()
    assert (frame.low > 0).all() and (frame.low <= frame[['open','close']].min(axis=1)).all()
    assert (frame.high >= frame[['open','close']].max(axis=1)).all()
    return frame, path


def hourly(frame):
    """Aggregate complete UTC hours using 12 consecutive open-stamped rows."""
    i = (-int(frame.ts.iat[0]) % HOUR) // STEP
    n = (len(frame) - i) // 12
    a = frame[OHLC].to_numpy()[i:i+n*12].reshape(n, 12, 4)
    return pd.DataFrame(dict(ts=frame.ts.to_numpy()[i::12][:n], open=a[:, 0, 0],
                             high=a[:, :, 1].max(1), low=a[:, :, 2].min(1), close=a[:, -1, 3]))


def mondays(h):
    """Full 24 NY Monday hours; local calendar endpoints handle Sunday DST shifts."""
    local = pd.to_datetime(h.ts, unit='ms', utc=True).dt.tz_convert(NY)
    monday = h.loc[local.dt.weekday == 0]
    spans = []
    for day, sample in monday.groupby(local.dt.normalize()):
        if len(sample) == 24:
            bounds = [int((day + pd.DateOffset(days=k)).timestamp())*1000 for k in (1, 7)]
            assert sample.ts.iat[-1] + HOUR == bounds[0]
            spans.append((*bounds, float(sample.low.min()), float(sample.high.max())))
    return spans


def anchors(ts, intervals):
    """Publish low/high only on [ready, invalidated) and retain ready time for attribution."""
    level = np.full((3, len(ts)), np.nan)
    for left, right, low, high in intervals:
        i = ts.searchsorted(left)
        j = len(ts) if right is None else ts.searchsorted(right)
        assert j >= i and (i == j or np.isnan(level[0, i]))
        level[:, i:j] = [[low], [high], [left]]
    return level


def pivots(x, side):
    """V3 precomputeCausalSwings22, latest top (+1) or bottom (-1) through each close."""
    a, b, c, d, e = np.lib.stride_tricks.sliding_window_view(x*side, 5).T
    found = (c >= a) & (c >= b) & (c > d) & (c > e) & ((c > a) | (c > b))
    result = np.full(len(x), np.nan)
    result[4:] = np.where(found, x[2:-2], np.nan)
    return pd.Series(result).ffill().to_numpy()


def features(frame, hour):
    """Latest H1 EMA20/50 through 5m open and trailing volatility through 5m close."""
    ts = frame.ts.to_numpy()
    h = np.searchsorted(hour.ts.to_numpy()+HOUR, ts, side='right') - 1
    fast, slow = [hour.close.ewm(span=n, adjust=False).mean().to_numpy() for n in (20, 50)]
    trend = np.where(h >= 50, np.sign(fast[h] - slow[h]), 0).astype(int)
    prev = frame.close.shift(1, fill_value=frame.open.iat[0])
    tr = np.maximum(frame.high, prev) - np.minimum(frame.low, prev)
    atr = tr.rolling(14, min_periods=1).mean().to_numpy()
    rv = np.log(frame.close).diff().pow(2).rolling(288).sum().pow(.5).to_numpy()
    bucket = np.where(np.isfinite(rv), np.searchsorted([.02,.04,.08,.16],rv,side='right'), -1)
    return trend, atr, bucket


def detect(frame, trend, atr, limits):
    """Run identical V7 pending-wave logic with only the tested anchor changed.

    An ordinary pivot is visible at the open; the opposite MSB pivot can be
    confirmed by the sweep close. A pending sweep freezes its own level. Deeper
    replacement, expiry, cloud reset and even cooldown on risk rejection mirror V7.
    """
    ts = frame.ts.to_numpy()
    op, hi, lo, close = frame[OHLC].to_numpy().T
    tops, bottoms = pivots(hi, 1), pivots(lo, -1)
    levels = [*limits, (np.r_[np.nan, bottoms[:-1]], np.r_[np.nan, tops[:-1]], ts)]
    events, counts = [], Counter()
    for side in (1, -1):
        ext, back, msb = (lo, hi, tops) if side == 1 else (hi, lo, bottoms)
        candidates = []
        for low, high, _ in levels:
            price = low if side == 1 else high
            swept = ((trend == side) & (side*(price-ext) > 0) &
                     (side*(close-price) > -1.5*atr) & (side*(back-price) >= 0))
            candidates.append(swept)
        contact = candidates[0].astype(int) + 2*candidates[1].astype(int)
        for arm, (low, high, ready), swept in zip(ARMS, levels, candidates):
            price = low if side == 1 else high
            cooldown, active = -1, False
            for i in range(12, len(ts)):
                if trend[i] != side:
                    active = False
                    continue
                if i < cooldown:
                    continue
                if swept[i] and (not active or side*(ext[i]-ext[start]) < 0):
                    active, start, level = True, i, price[i]
                    pivot = msb[i] if np.isfinite(msb[i]) else level+side*1.5*atr[i]
                    counts[arm+'/sweeps'] += 1
                if not active:
                    continue
                if i-start > 18 or side*(close[i]-ext[start]) < 0:
                    active = False
                    continue
                if i == start or side*(close[i]-level) <= 0 or side*(close[i]-pivot) <= 0:
                    continue
                cooldown, active = i+24, False
                stop = ext[start] - side*.20*atr[i]
                risk = side*(close[i]-stop)/close[i]
                exposures = int(np.bitwise_or.reduce(contact[start:i+1]))
                status = ('outside_risk' if not .003 <= risk <= .025 else
                          'also_htf' if arm == 'ordinary' and exposures else 'eligible')
                counts[arm+'/'+status] += 1
                mid = (low[start]+high[start])/2 if arm != 'ordinary' else np.nan
                events.append(dict(arm=arm, side=side, sweep=int(ts[start]), level=level,
                                   ready=int(ready[start]), mid=mid, extreme=ext[start],
                                   msb=pivot, decision=int(ts[i]+STEP), entry_i=i+1,
                                   close=close[i], stop=stop, signal_risk=risk,
                                   touches=exposures, status=status))
    return pd.DataFrame(events).sort_values(['entry_i','arm']).reset_index(drop=True), dict(counts)


def prepare(frame, boundaries):
    """Keep complete decision and follow-up windows, with no cross-split outcomes."""
    hour = hourly(frame)
    trend, atr, rv = features(frame, hour)
    ts = frame.ts.to_numpy()
    intervals = [boxes(hour), mondays(hour)]
    events, counts = detect(frame, trend, atr, [anchors(ts, x) for x in intervals])
    begin, split, end = boundaries
    assert ts[0] < begin < split < end <= ts[-1]+STEP
    events['half'] = np.where(events.decision < split, 'early', 'late')
    complete = ((events.sweep >= np.where(events.half == 'early', begin, split)) &
                (events.decision + HOLD*STEP <= np.where(events.half == 'early', split, end)))
    events.loc[~complete, 'status'] = 'boundary'
    eligible = events.status == 'eligible'
    ids = events.loc[eligible, 'entry_i'].to_numpy()
    assert np.array_equal(ts[ids], events.decision[eligible])
    events.loc[eligible, 'quote'] = frame.open.to_numpy()[ids]
    events['risk'] = events.side*(events.quote-events.stop)/events.quote
    events.loc[eligible & (events.risk <= 0), 'status'] = 'gap_through_stop'
    counts.update(hours=len(hour), boxes=len(intervals[0]), mondays=len(intervals[1]))
    return events, counts, trend, rv, intervals
