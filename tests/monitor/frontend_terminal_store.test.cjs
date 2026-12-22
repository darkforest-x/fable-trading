const test = require('node:test');
const assert = require('node:assert/strict');

const storeMod = require('../../yoyo/monitor/static/terminal/terminal-store.js');
const {
  SpikeTerminalStore,
  rankWatchlistSymbols,
  matchesWatchlistFilter,
  rankSymbolSearch,
  filterSignalItems,
  countActiveWatchlistFilters,
  DEFAULT_WATCHLIST_FILTER,
  trendlineDistancePct,
} = storeMod;

function makeMemoryStorage() {
  const m = new Map();
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
  };
}

test('rankSymbolSearch ranks by 24h turnover descending even before alphabetical fallback', () => {
  const syms = ['AAVE-USDT-SWAP', 'BTC-USDT-SWAP', 'ZEC-USDT-SWAP', '0G-USDT-SWAP', 'ETH-USDT-SWAP'];
  const quotes = {
    'BTC-USDT-SWAP': { last: '90000', volume_usdt_24h: 8_500_000_000 },
    'ETH-USDT-SWAP': { last: '3200', volume_usdt_24h: 6_100_000_000 },
    'ZEC-USDT-SWAP': { last: '65', volume_usdt_24h: 1_500_000_000 },
    'AAVE-USDT-SWAP': { last: '210', volume_usdt_24h: 120_000_000 },
    '0G-USDT-SWAP': { last: '1.2', volume_usdt_24h: 3_000_000 },
  };
  const top = rankSymbolSearch(syms, quotes, '');
  assert.deepEqual(top, [
    'BTC-USDT-SWAP',
    'ETH-USDT-SWAP',
    'ZEC-USDT-SWAP',
    'AAVE-USDT-SWAP',
    '0G-USDT-SWAP',
  ]);
  // Exact match always wins on search
  const exact = rankSymbolSearch(syms, quotes, 'zec');
  assert.equal(exact[0], 'ZEC-USDT-SWAP');
});

test('matchesWatchlistFilter enforces marketScope, cloudDirection, trendlinePosition and mondayReclaim', () => {
  const nowMs = Date.UTC(2026, 10, 10, 12, 0, 0);
  const quotes = {
    'BTC-USDT-SWAP': { last: '105' },
    'NVDA-USDT-SWAP': { last: '140' },
    'ETH-USDT-SWAP': { last: '95' },
    'SOL-USDT-SWAP': { last: '200' },
  };
  const screener = {
    'BTC-USDT-SWAP': {
      cat: '1', c12: 1, c4: 1, c1: -1,
      tl: { a_ms: nowMs - 10 * 3600_000, b_ms: nowMs, a_price: 100, b_price: 100 }, // dist = +5% (above)
      mr: [{ t: nowMs - 3600_000, s: 'l', r1: 1, r4: 0, r12: 0 }],
    },
    'NVDA-USDT-SWAP': {
      cat: '3', c12: 1, c4: 1, c1: 1,
      tl: { a_ms: nowMs - 10 * 3600_000, b_ms: nowMs, a_price: 130, b_price: 130 },
      mr: [],
    },
    'ETH-USDT-SWAP': {
      cat: '1', c12: -1, c4: -1, c1: 1,
      tl: { a_ms: nowMs - 10 * 3600_000, b_ms: nowMs, a_price: 100, b_price: 100 }, // dist = -5% (below)
      mr: [{ t: nowMs - 2 * 86400_000, s: 'u', r1: 0, r4: 1, r12: 0 }],
    },
    'SOL-USDT-SWAP': {
      cat: '1', c12: 1, c4: 0, c1: 0,
      tl: null,
      mr: [],
    },
  };

  assert.equal(matchesWatchlistFilter('NVDA-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, marketScope: 'hideStocks' }, screener, quotes, nowMs), false);
  assert.equal(matchesWatchlistFilter('BTC-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, marketScope: 'hideStocks' }, screener, quotes, nowMs), true);

  // Cloud direction 12H bull vs bear
  assert.equal(matchesWatchlistFilter('BTC-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, cloudTimeframe: '12H', cloudDirection: 'bull' }, screener, quotes, nowMs), true);
  assert.equal(matchesWatchlistFilter('ETH-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, cloudTimeframe: '12H', cloudDirection: 'bull' }, screener, quotes, nowMs), false);
  assert.equal(matchesWatchlistFilter('ETH-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, cloudTimeframe: '1H', cloudDirection: 'bull' }, screener, quotes, nowMs), true);

  // Trendline above / below
  assert.ok(trendlineDistancePct('BTC-USDT-SWAP', screener, quotes, nowMs) > 4.9);
  assert.equal(matchesWatchlistFilter('BTC-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, trendlinePosition: 'above' }, screener, quotes, nowMs), true);
  assert.equal(matchesWatchlistFilter('ETH-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, trendlinePosition: 'below' }, screener, quotes, nowMs), true);
  assert.equal(matchesWatchlistFilter('SOL-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, trendlinePosition: 'above' }, screener, quotes, nowMs), false);

  // Monday 1.618 reclaim filter
  assert.equal(matchesWatchlistFilter('BTC-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, mondayReclaim: 'lowerReclaimed', mondayReclaimDays: 1, mondayReclaimTf: '1H' }, screener, quotes, nowMs), true);
  assert.equal(matchesWatchlistFilter('ETH-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, mondayReclaim: 'upperReclaimed', mondayReclaimDays: 3, mondayReclaimTf: '4H' }, screener, quotes, nowMs), true);
  assert.equal(matchesWatchlistFilter('ETH-USDT-SWAP', { ...DEFAULT_WATCHLIST_FILTER, mondayReclaim: 'upperReclaimed', mondayReclaimDays: 1, mondayReclaimTf: '4H' }, screener, quotes, nowMs), false);

  assert.equal(countActiveWatchlistFilters({ ...DEFAULT_WATCHLIST_FILTER, marketScope: 'hideStocks', cloudDirection: 'bull', sinkNoTrendline: true }), 3);
});

test('rankWatchlistSymbols sorts by nearest trendline and sinks symbols without trendline', () => {
  const nowMs = Date.UTC(2026, 10, 10, 12, 0, 0);
  const quotes = {
    'FAR-USDT-SWAP': { last: '110' },
    'NONE-USDT-SWAP': { last: '50' },
    'NEAR-USDT-SWAP': { last: '101' },
  };
  const screener = {
    'FAR-USDT-SWAP': { tl: { a_ms: nowMs - 3600_000, b_ms: nowMs, a_price: 100, b_price: 100 } }, // +10%
    'NONE-USDT-SWAP': { tl: null },
    'NEAR-USDT-SWAP': { tl: { a_ms: nowMs - 3600_000, b_ms: nowMs, a_price: 100, b_price: 100 } }, // +1%
  };
  const ranked = rankWatchlistSymbols(['FAR-USDT-SWAP', 'NONE-USDT-SWAP', 'NEAR-USDT-SWAP'], {
    sortMode: 'trendlineNearest',
    filter: DEFAULT_WATCHLIST_FILTER,
    screenerItems: screener,
    quotesBySymbol: quotes,
    nowMs,
  });
  assert.deepEqual(ranked, ['NEAR-USDT-SWAP', 'FAR-USDT-SWAP', 'NONE-USDT-SWAP']);
});

test('filterSignalItems handles time window, dedupe, hideStocks, trendKind, hiddenKeys and sort', () => {
  const nowMs = Date.UTC(2026, 10, 10, 12, 0, 0);
  const items = [
    { id: '1', symbol: 'BTC-USDT-SWAP', kind: 'break', confirmed_ms: nowMs - 1000, score: 0.7 },
    { id: '2', symbol: 'BTC-USDT-SWAP', kind: 'touch', confirmed_ms: nowMs - 3600_000, score: 0.9 },
    { id: '3', symbol: 'AAPL-USDT-SWAP', kind: 'break', confirmed_ms: nowMs - 2000, score: 0.8 },
    { id: '4', symbol: 'OLD-USDT-SWAP', kind: 'break', confirmed_ms: nowMs - 10 * 86400_000, score: 0.95 },
  ];
  const screener = { 'AAPL-USDT-SWAP': { cat: '3' } };

  const deduped = filterSignalItems(items, {
    source: 'trendline',
    timeWindowId: '24h',
    dedupe: true,
    hideStocks: true,
    trendKindFilter: 'all',
    screenerItems: screener,
    nowMs,
  });
  assert.equal(deduped.length, 1);
  assert.equal(deduped[0].id, '1');

  const touchesOnly = filterSignalItems(items, {
    source: 'trendline',
    timeWindowId: 'all',
    dedupe: false,
    trendKindFilter: 'touchOnly',
    nowMs,
  });
  assert.deepEqual(touchesOnly.map(x => x.id), ['2']);
});

test('SpikeTerminalStore defaults to Watchlist + unified overlays and never sends invalid paper history params', async () => {
  const store = new SpikeTerminalStore(makeMemoryStorage());
  assert.equal(store.selectedSource, 'watchlist');
  assert.equal(store.themeMode, 'tvClassic');
  assert.equal(store.activeTab.symbol, 'BTC-USDT-SWAP');
  assert.equal(store.activeTab.period, '1H');
  assert.equal(store.overlayConfig.showCloud, true);
  assert.equal(store.overlayConfig.showV19Plans, true);
  assert.equal(store.overlayConfig.showV19Markers, true);
  assert.equal(store.overlayConfig.showMonthFib, true);
  assert.equal(store.overlayConfig.showMondayFib, true);
  assert.equal(store.overlayConfig.showTrendline, true);

  let requestedUrl = '';
  store._api = async (url) => {
    requestedUrl = url;
    return { rows: [{ id: 1, symbol: 'BTC-USDT-SWAP', side: 1, entry: 90000, fill_ms: 1700000000000 }], total: 1, has_more: false };
  };
  await store.loadMorePaperClosed('spike');
  assert.ok(requestedUrl.includes('tab=closed'));
  assert.ok(requestedUrl.includes('sort=time_desc'));
  assert.equal(store.paperExtraClosed.spike.rows.length, 1);

  // Column sort cycling & flag clearing
  store.cycleWatchlistSort('change');
  assert.equal(store.watchlistSortMode, 'changeDesc');
  store.cycleWatchlistSort('change');
  assert.equal(store.watchlistSortMode, 'changeAsc');
  store.cycleWatchlistSort('change');
  assert.equal(store.watchlistSortMode, 'custom');

  store.setFlag('BTC-USDT-SWAP', 'red');
  store.setFlag('ETH-USDT-SWAP', 'blue');
  store.clearFlags('red');
  assert.equal(store.symbolFlags['BTC-USDT-SWAP'], undefined);
  assert.equal(store.symbolFlags['ETH-USDT-SWAP'], 'blue');
});

test('SpikeTerminalStore binds exact backend contracts (live-candles, price-alerts items, alert-rules params, backtest trade, flat trendlines)', async () => {
  const store = new SpikeTerminalStore(makeMemoryStorage());
  store.activeTab.candles = [{ time: 1796173200, open: 59800, high: 59900, low: 59600, close: 59834, volume: 100 }];
  store.quotesBySymbol['BTC-USDT-SWAP'] = { symbol: 'BTC-USDT-SWAP', last: '59834' };

  const calls = [];
  store._api = async (url, opts = {}) => {
    calls.push({ url, opts });
    if (url.startsWith('/api/monday-fib/live-candles')) {
      return {
        symbol: 'BTC-USDT-SWAP', bar: '1H',
        closed_candles: [{ time: 1796173200000, open: 59800, high: 59900, low: 59600, close: 59681.8, volume: 120 }],
        forming_candle: { time: 1796176800000, open: 59681.8, high: 60095, low: 59563.9, close: 59768.0, volume: 420 },
      };
    }
    if (url === '/api/alert-rules') {
      return {
        rules: [{ id: 'fanshen_markers', group: 'signal', title: '1.618', enabled: false, params: { timeframes: ['1H'] }, options: { timeframes: ['1H', '4H'] } }],
        channels: { telegram_configured: true, bark_configured: true },
        watchlist_count: 42,
        custom_alerts: [{ id: 1, kind: 'tl4h_touch', target_scope: 'watchlist', timeframes: ['15m'], enabled: true }],
        recent_triggers: [{ id: 't1', symbol: 'BTC-USDT-SWAP', category: 'fanshen', event_ms: 1796176800000, summary: 'hit' }],
      };
    }
    if (url === '/api/price-alerts') {
      return {
        now_ms: 1796183586331,
        active_count: 1,
        items: [{ id: 19, symbol: 'BTC-USDT-SWAP', target_price: 59253, direction: 'below', status: 'active' }],
      };
    }
    if (url.startsWith('/api/alert-rules/fanshen_markers')) {
      return { rules: [{ id: 'fanshen_markers', enabled: true, params: { timeframes: ['1H', '4H'] } }] };
    }
    if (url.startsWith('/api/strategy-backtest/candles')) {
      return {
        symbol: 'SIRENUSDT', bar: '15m',
        candles: [{ time: 1789665900000, open: 0.026, high: 0.027, low: 0.025, close: 0.0265, volume: 500 }],
        backtestTrade: { id: 166, symbol: 'SIRENUSDT', side: -1, entry_ms: 1789666200000, exit_ms: 1789666200000, pnl: 62.84, fills: { entry_price: 0.0267, exit_price: 0.0260 } },
        weekly_ranges: [],
      };
    }
    return {};
  };

  // 1. Live candles must parse closed_candles + forming_candle
  await store.pollLiveCandle();
  assert.equal(store.activeTab.candles.length, 2);
  assert.equal(store.activeTab.candles[1].close, 59768.0);
  assert.equal(store.quotesBySymbol['BTC-USDT-SWAP'].last, '59768');

  // 2. Price alerts must parse `items`, alert-rules must parse `recent_triggers` & `watchlist_count`
  await store.refreshAlertsAndRules();
  assert.equal(store.priceAlerts.length, 1);
  assert.equal(store.priceAlerts[0].target_price, 59253);
  assert.equal(store.alertTriggerLogs.length, 1);
  assert.equal(store.alertWatchlistCount, 42);

  // 3. Rule update must send strict { enabled, params } without `config`
  await store.updateAlertRule('fanshen_markers', { enabled: true, params: { timeframes: ['1H', '4H'] } });
  const putCall = calls.find(c => c.url.includes('/api/alert-rules/fanshen_markers'));
  const sentBody = JSON.parse(putCall.opts.body);
  assert.equal(sentBody.config, undefined);
  assert.deepEqual(sentBody.params, { timeframes: ['1H', '4H'] });

  // 4. Backtest replay must pass `trade=<id>`, never `index=`
  await store.openBacktestTradeReplay('spike', { id: 166, symbol: 'SIRENUSDT' });
  const btCall = calls.find(c => c.url.startsWith('/api/strategy-backtest/candles'));
  assert.ok(btCall.url.includes('trade=166'));
  assert.ok(!btCall.url.includes('index='));
  assert.equal(store.activeTab.replayPayload.entry, 0.0267);
  assert.equal(store.activeTab.replayPayload.exit, 0.0260);

  // 5. Flat trendline click reconstructs eventTrendline + eventMarkers with price + pendingFocusTime
  store.loadTabData = async () => {};
  store.selectTrendlineBreak({
    event_id: 'e1', symbol: 'CP-USDT-SWAP', kind: 'break', timeframe: '1H',
    candle_ms: 1796176800000, level: 0.0055, a_ms: 1792814400000, a_price: 0.0112, b_ms: 1795996800000, b_price: 0.0058,
  });
  assert.equal(store.activeTab.symbol, 'CP-USDT-SWAP');
  assert.equal(store.activeTab.period, '1H');
  assert.equal(store.activeTab.eventTrendline.a_price, 0.0112);
  assert.equal(store.activeTab.eventMarkers[0].price, 0.0055);
  assert.equal(store.activeTab.pendingFocusTime, 1796176800);

  // 6. Dedupe preserves _collapsedCount and cloud sorts by planned_rr
  const deduped = filterSignalItems([
    { id: 'c1', symbol: 'ETH-USDT-SWAP', confirmed_ms: 2000, planned_rr: 2.1, side: 1 },
    { id: 'c2', symbol: 'ETH-USDT-SWAP', confirmed_ms: 1000, planned_rr: 4.5, side: 1 },
    { id: 'c3', symbol: 'BTC-USDT-SWAP', confirmed_ms: 1500, planned_rr: 3.4, side: -1 },
  ], { source: 'cloud', dedupe: true, sortMode: 'scoreDesc' });
  assert.equal(deduped[0].symbol, 'BTC-USDT-SWAP');
  assert.equal(deduped[1]._collapsedCount, 2);

  store.stop();
});
