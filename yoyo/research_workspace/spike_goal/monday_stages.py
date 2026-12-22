"""Observable checkpoints of a single V7 Monday attempt, including failed waves.

Only closed 5m rows may emit a stage. The prior H1 cloud is visible at their open.
A stage never moves if a later deeper sweep changes the pending V7 confirmation.
Later fields (end, replacements and outcome) are attribution only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import position_events as ev

STAGES = ('touch', 'sweep', 'reclaim', 'msb')


def attempts(frame, trend, atr, levels):
    """First crossing while available, then the unchanged V7 pending lifecycle."""
    ts = frame.ts.to_numpy()
    hi, lo, close = frame[['high', 'low', 'close']].to_numpy().T
    tops, bottoms = ev.pivots(hi, 1), ev.pivots(lo, -1)
    low, high, ready = levels
    records, firsts = [], []
    for side in (1, -1):
        level, ext, pivot = (low, lo, tops) if side == 1 else (high, hi, bottoms)
        contact = (lo <= level) & (hi >= level)
        sweep = contact & (side*(level-ext) > 0) & (side*(close-level) > -1.5*atr)
        seen = set()
        wave, start, cooldown = None, None, -1
        for i in range(12, len(frame)):
            first = contact[i] and ready[i] not in seen
            if first:
                seen.add(ready[i])
                firsts.append(dict(side=side, ready=int(ready[i]), i=i, aligned=bool(trend[i]==side),
                                   cooling=i < cooldown))
            if wave is not None and (trend[i] != side or
                                     (start is None and ready[i] != wave['ready'])):
                wave['end'] = 'trend' if trend[i] != side else 'expired_level'
                wave, start = None, None
            if trend[i] != side or i < cooldown:
                continue
            if wave is None:
                if not contact[i]:
                    continue
                wave = dict(side=side, level=float(level[i]), ready=int(ready[i]),
                            weekly_first=bool(first), replacements=[], end='data_end',
                            clocks={'touch': (i, i)})
                records.append(wave)
            if sweep[i] and (start is None or side*(ext[i]-ext[start]) < 0):
                assert wave['ready'] == ready[i]
                if start is None:
                    wave['clocks']['sweep'] = (i, i)
                else:
                    wave['replacements'].append(i)
                start = i
                msb = pivot[i] if np.isfinite(pivot[i]) else level[i]+side*1.5*atr[i]
            if start is None:
                continue
            if i-start > 18 or side*(close[i]-ext[start]) < 0:
                wave['end'] = 'timeout' if i-start > 18 else 'invalid'
                wave, start = None, None
                continue
            if side*(close[i]-wave['level']) <= 0:
                continue
            wave['clocks'].setdefault('reclaim', (i, start))
            if i == start or side*(close[i]-msb) <= 0:
                continue
            wave['clocks']['msb'] = (i, start)
            wave['end'] = 'confirmed'
            cooldown, wave, start = i+24, None, None
    records.sort(key=lambda w: w['clocks']['touch'][0])
    return records, firsts


def stage_rows(frame, atr, waves, bounds, calendar):
    """Use the known sweep extreme or contact extreme and current closed ATR14.

    A repeated sweep changes protection only for as-yet-unobserved stages. The
    signal-close gate is unchanged. The next quote never determines the signal.
    """
    ts = frame.ts.to_numpy()
    op, hi, lo, close = frame[ev.OHLC].to_numpy().T
    begin, split, end = bounds
    rows = []
    for wave_id, wave in enumerate(waves):
        side = wave['side']
        ext = lo if side == 1 else hi
        for stage, (i, k) in wave['clocks'].items():
            assert k <= i and wave['ready'] <= ts[k]
            stop = ext[k] - side*.20*atr[i]
            risk = side*(close[i]-stop)/close[i]
            decision = int(ts[i]+ev.STEP)
            early = decision < split
            valid = ts[k] >= (begin if early else split) and decision+ev.HOLD*ev.STEP <= (split if early else end)
            quote = op[i+1] if i+1 < len(frame) else np.nan
            status = ('boundary' if not valid else 'outside_risk' if not .003 <= risk <= .025
                      else 'gap_through_stop' if side*(quote-stop) <= 0 else 'eligible')
            week = calendar.week.iat[i+1] if i+1 < len(frame) else None
            rows.append(dict(wave=wave_id, arm='monday', stage=stage, side=side, week=week,
                             half='early' if early else 'late', entry_i=i+1, decision=decision,
                             ready=wave['ready'], level=wave['level'], reference_i=k, quote=quote,
                             close=close[i], stop=stop, signal_risk=risk, risk=side*(quote-stop)/quote,
                             status=status, weekly_first=wave['weekly_first']))
    return pd.DataFrame(rows)


def verify_parent(frame, events, archived, waves, traced):
    """All original Monday confirmations, including risk rejections, must reconcile."""
    parent = [r for r in archived if r['arm']=='monday']
    actual = events.loc[events.stage=='msb'].sort_values('entry_i')
    assert len(parent) == len(actual) == len(traced)
    old = {r['entry_i']: r for r in parent}
    back = {r.confirm_i+1: r for r in traced.itertuples()}
    assert len(old) == len(back) == len(parent)
    for r in actual.itertuples():
        x, y, w = old[r.entry_i], back[r.entry_i], waves[r.wave]
        assert r.decision == x['decision'] and r.status == x['status']
        assert r.side == x['side'] == y.side
        assert r.reference_i == y.sweep_i and frame.ts.iat[r.reference_i] == x['sweep']
        assert w['clocks']['sweep'][0] == y.first_sweep_i
        assert w['replacements'] == list(y.replacements)
        assert w['clocks']['reclaim'][0] <= y.reclaim_i <= y.later_reclaim_i <= y.confirm_i
        np.testing.assert_allclose([r.level, r.stop, y.stop, y.msb],
                                   [x['level'], x['stop'], x['stop'], x['msb']], rtol=1e-12, atol=1e-12)
        w['final_reclaim_i'] = int(y.reclaim_i)
        w['later_reclaim_i'] = int(y.later_reclaim_i)
