"""Reconcile the frozen V7 receipts without executing another backtest."""
import gzip
import json

import numpy as np
import pandas as pd

from yoyo.research_workspace.spike_goal.position_study import CFG, OUT, sha


def test_all_signals_and_matched_signals_have_distinct_denominators():
    summary = json.loads((OUT / 'okx14-summary.json').read_text())
    assert summary['config'] == CFG
    table = OUT / 'okx14-pairs.csv.gz'
    assert sha(table) == summary['pairs_sha256']
    pairs = pd.read_csv(table).dropna(subset=['adjusted'])
    rates_hash = sha(OUT / 'okx14-rates.json.gz')
    rows = []
    for name, manifest in summary['raw'].items():
        assert sha(OUT / name) == manifest['sha256']
        with gzip.open(OUT / name) as stream:
            pack = json.load(stream)
        assert pack['inputs']['manifest']['inputs']['okx14-rates.json.gz'] == rates_hash
        pool, symbol = name.split('.')[0].split('-')[1:]
        for fill in pack['fills']:
            event = pack['events'][fill['event']]
            assert event['status'] == 'eligible' and event['ready'] <= event['sweep'] < event['decision']
            if fill['draw'] or event['arm'] == 'ordinary':
                continue
            assert event['entry_i'] == fill['entry_i']
            rows.append((pool, symbol, event['arm'], event['decision'], event['week'], fill['net_r']))

    keys = ['pool', 'symbol', 'arm', 'decision', 'week']
    full = pd.DataFrame(rows, columns=keys + ['return_r'])
    merged = full.merge(pairs, on=keys, how='left', validate='1:1')
    assert merged.net_r.count() == len(pairs)
    for (pool, arm), group in merged.groupby(['pool', 'arm']):
        record = summary['pools'][pool][arm]
        assert len(group) == record['all_eligible']['n']
        np.testing.assert_allclose(group.return_r.mean(), record['all_eligible']['net_r'])
        complete = group.dropna(subset=['net_r'])
        matched = record['sections']['all']
        assert len(complete) == matched['n']
        np.testing.assert_allclose(complete.return_r, complete.net_r)
        np.testing.assert_allclose((complete.return_r - complete.ordinary_net_r).mean(), matched['delta'])
        if (pool, arm) == ('okx14', 'monday'):
            assert (complete.ordinary_decision > complete.decision).sum() == 61
            unsupported = group.loc[group.net_r.isna(), 'return_r']
            assert len(unsupported) == 97 and unsupported.mean() < 0
            # Supplementary interval on every eligible signal, including unsupported weeks.
            weeks = group.groupby('week').return_r.agg(['sum', 'size'])
            n = len(weeks)
            rng = np.random.default_rng(CFG['seed'])
            counts = rng.multinomial(n, np.ones(n) / n, size=10000)
            draws = (counts @ weeks['sum']) / (counts @ weeks['size'])
            np.testing.assert_allclose(np.quantile(draws, [.025, .975]), [-.227545, .267989], atol=1e-6)
