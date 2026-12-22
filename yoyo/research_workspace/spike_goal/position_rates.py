"""Collect realized OKX swap funding for the position test, preserving archive gaps.

Reuse pinned project rates where available. Request only missing instrument-months
from the same exchange's public archive. This module never writes candles.
"""
import gzip
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

from . import early_rates, funding

ROOT = Path('experiments/active')
OUT = ROOT/'exp-spike-position-okx14-20261222-v1'
HOUR = 3600000


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def month_file(job):
    symbol, month = job
    name = f'{symbol}-fundingrates-{month}.zip'
    local = funding.BASE/symbol/name
    url = f"https://static.okx.com/cdn/okex/traderecords/swaprates/monthly/{month.replace('-', '')}/{name}"
    if local.exists():
        blob = local.read_bytes()
    else:
        call = subprocess.run(['curl', '-fLsS', '--retry', '2', '--retry-delay', '1',
                               '--retry-all-errors', '--max-time', '18', '--write-out',
                               '%{http_code}', url], capture_output=True)
        if call.returncode:
            return symbol, url, None, [], call.stdout[-3:].decode(errors='ignore')
        blob = call.stdout[:-3]
    ticks = list(early_rates.parse(blob, name, symbol))
    assert ticks
    return symbol, url, hashlib.sha256(blob).hexdigest(), ticks, None


def collect():
    cfg = json.loads((OUT/'config.json').read_text())
    rates = {s+'-USDT-SWAP': {} for s in cfg['symbols']}
    sources, missing = {}, {}
    inputs = [
        ('mac-backward-inputs-okx26', 'okx26-mac-backward-inputs', 'funding'),
        ('early-history-okx26', 'okx26-early-rates', 'funding'),
        ('chart-btc-okx26', 'okx26-chart-btc', 'btc'),
        ('m1m4-okx5-capital', 'okx5-funding', 'data'),
        ('m1m4-okx26-capital', 'okx26-funding', 'added'),
    ]
    for part, file, kind in inputs:
        path = ROOT / f'exp-spike-{part}-20261219-v1' / (file+'.json.gz')
        sources[str(path)] = sha(path)
        with gzip.open(path) as f:
            data = json.load(f)
        table = {'BTC-USDT-SWAP': data['funding']['earlier']} if kind == 'btc' else data[kind]
        for symbol in rates.keys() & table.keys():
            for t, value in table[symbol]['ticks']:
                funding.merge(rates[symbol], t, value)
    extra = [(s, m) for s, r in rates.items() if not r
             for m in ['2025-12']+[f'2026-{i:02}' for i in range(1, 8)]]
    extra += [(s+'-USDT-SWAP', f'{y}-{m:02}') for s in ('ETH', 'BTC')
              for y in range(2021, 2025) for m in range(1, 13) if (2021, 10) <= (y, m) < (2024, 6)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for symbol, url, digest, ticks, status in pool.map(month_file, extra):
            if digest is None:
                missing[url] = status
                continue
            sources[url] = digest
            for t, value in ticks:
                funding.merge(rates[symbol], t, value)
    pack = dict(sources=sources, missing=missing, ticks={k: sorted(v.items()) for k, v in rates.items()})
    with (OUT/'okx14-rates.json.gz').open('xb') as f:
        f.write(gzip.compress(json.dumps(pack, sort_keys=True, allow_nan=False).encode(), mtime=0))
    print('Missing months:', missing)
    print('Prints:', {s: len(r) for s, r in rates.items()})


if __name__ == '__main__':
    collect()


def fee_estimate(ticks, frame, fills):
    """Return signed funding/notional after entry open through exit close.

    Map actual funding instants to completed 5m close (a proxy for mark). Exclude
    entry instant. Do not treat unbracketed or >8h settlement gaps as zero.
    """
    import numpy as np

    if len(ticks) < 2:
        return np.full(len(fills), np.nan)
    times = frame.index.as_unit("ms").asi8
    at, value = np.array(ticks).T
    assert np.all(np.diff(at) > 0)
    use = (at >= times[0]) & (at <= times[-1])
    # Some archived prints are seconds after the hour. Keep actual timestamps
    # and use only the most recent completed close as the mark proxy.
    j = times.searchsorted(at[use], side='right')-1
    i, k = fills.entry_i.to_numpy(int), fills.exit_i.to_numpy(int)
    lo, hi = times[i]-300000, times[k]
    # A funding print strictly inside an exit candle has unknown ordering.
    # A gap exit at the open does not earn a settlement at the bar close.
    if 'exit_fill' in fills:
        gap = fills.exit_fill.map(lambda x: x['intrabar_phase'] == 0).to_numpy(bool)
        hi = hi - 300000*gap
    observed = at[use]
    amounts = np.r_[0., np.cumsum(value[use]*frame.close.to_numpy()[j])]
    def paid(t):
        return amounts[observed.searchsorted(t,side='right')]
    gross = (paid(hi)-paid(lo))*fills.side.to_numpy()/fills.entry.to_numpy()
    left = at.searchsorted(lo, side='right')-1
    right = at.searchsorted(hi)
    gaps = np.r_[0, np.cumsum(np.diff(at) > 8*HOUR)]
    interior = at.searchsorted(times[k])-at.searchsorted(times[k]-300000,side='right')
    valid = (left >= 0) & (right < len(at)) & (interior == 0)
    valid[valid] &= gaps[right[valid]] == gaps[left[valid]]
    return np.where(valid, gross, np.nan)
