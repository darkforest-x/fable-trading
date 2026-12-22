'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const themes = require('../../yoyo/monitor/static/terminal/terminal-themes.js');
const ind = require('../../yoyo/monitor/static/terminal/terminal-indicators.js');

function makeBars(startSec, stepSec, count, gen) {
  const out = [];
  for (let i = 0; i < count; i++) {
    const t = startSec + i * stepSec;
    const { open, high, low, close, volume = 1000 } = gen(i, t);
    out.push({ time: t, open, high, low, close, volume, confirmed: true });
  }
  return out;
}

test('themes resolve all 6 macOS presets, accents and default V1.9 + MonthFib overlay config', () => {
  assert.equal(themes.THEME_PRESETS.length, 6);
  const classic = themes.resolvePalette('tvClassic', 'tvBlue');
  assert.equal(classic.darkChrome, true);
  assert.equal(classic.darkCanvas, false);
  assert.equal(classic.canvasBg, '#FFFFFF');
  const slate = themes.resolvePalette('midnightSlate', 'emerald');
  assert.equal(slate.darkCanvas, true);
  assert.equal(slate.accent, '#10B981');
  assert.equal(themes.DEFAULT_OVERLAY_CONFIG.showCloud, true);
  assert.equal(themes.DEFAULT_OVERLAY_CONFIG.showMonthFib, true);
  assert.equal(themes.DEFAULT_OVERLAY_CONFIG.showMondayFib, true);
  assert.equal(themes.DEFAULT_OVERLAY_CONFIG.showTrendline, true);
  assert.equal(themes.DEFAULT_OVERLAY_CONFIG.useV19CandlePalette, true);
});

test('NY Monday bounds respect DST (EDT vs EST) and NY weekend detection', () => {
  // 2026-07-06 is EDT (UTC-4) Monday: 00:00 NY = 04:00 UTC
  const summerProbe = Date.UTC(2026, 6, 8, 12, 0, 0) / 1000;
  const sb = ind.nyMondayBounds(summerProbe);
  assert.equal(sb.key, '2026-07-06');
  assert.equal(sb.start, Date.UTC(2026, 6, 6, 4, 0, 0) / 1000);
  assert.equal(sb.ready, Date.UTC(2026, 6, 7, 4, 0, 0) / 1000);
  // 2026-11-16 is EST (UTC-5) Monday: 00:00 NY = 05:00 UTC
  const winterProbe = Date.UTC(2026, 10, 18, 12, 0, 0) / 1000;
  const wb = ind.nyMondayBounds(winterProbe);
  assert.equal(wb.key, '2026-11-16');
  assert.equal(wb.start, Date.UTC(2026, 10, 16, 5, 0, 0) / 1000);
  assert.equal(wb.ready, Date.UTC(2026, 10, 17, 5, 0, 0) / 1000);
  assert.equal(ind.isNyWeekend(Date.UTC(2026, 10, 15, 12, 0, 0) / 1000), true); // Sunday
  assert.equal(ind.isNyWeekend(Date.UTC(2026, 10, 16, 12, 0, 0) / 1000), false); // Monday
});

test('EMA20/50 cloud segments split cleanly with interpolated crossover points', () => {
  const start = Date.UTC(2026, 9, 1, 0, 0, 0) / 1000;
  const bars = makeBars(start, 3600, 160, (i) => {
    const base = i < 70 ? 100 + i * 0.6 : 142 - (i - 70) * 0.9;
    return { open: base - 0.3, high: base + 0.8, low: base - 0.8, close: base };
  });
  const res = ind.computeIndicators(bars, '1H', { needMA: true, needCloud: true });
  assert.equal(res.averages.length, 6);
  assert.ok(res.cloudSegments.length >= 2, 'cloud should flip from bull to bear');
  assert.equal(res.cloudSegments[0].bullish, true);
  assert.equal(res.cloudSegments[res.cloudSegments.length - 1].bullish, false);
  // Crossover point matches both sides
  const lastOfFirst = res.cloudSegments[0].points.at(-1);
  const firstOfSecond = res.cloudSegments[1].points[0];
  assert.equal(lastOfFirst.time, firstOfSecond.time);
  assert.ok(Math.abs(lastOfFirst.ema20 - lastOfFirst.ema50) < 1e-9);
});

test('V1.9 engine computes NY weeks, causal 12H reference plans, Stoch markers, and merged Month V1.5 ranges', () => {
  // 45 days of 1H bars (~1080 bars) with uptrend + controlled wick below Monday lower 1.618
  const start = Date.UTC(2026, 9, 1, 0, 0, 0) / 1000;
  const bars = makeBars(start, 3600, 1100, (i, t) => {
    const wave = Math.sin(i / 8) * 3;
    const base = 100 + i * 0.04 + wave;
    // Inject a clean long wick dip on Wednesday after 60+ 12H warmup bars (2026-11-04 UTC)
    const isDip = (i === 828);
    return {
      open: base,
      high: base + 1.5,
      low: isDip ? base - 25 : base - 1.5,
      close: base + 0.5,
    };
  });
  const snap = ind.computeV19({
    symbol: 'BTC-USDT-SWAP',
    candles: bars,
    period: '1H',
    settings: themes.DEFAULT_INDICATOR_SETTINGS.cloudV19,
  });
  assert.ok(snap.weeks.length >= 5, 'should derive complete NY weeks');
  assert.ok(snap.plans.length >= 1, 'should detect at least one causal 12H bull reclaim plan');
  const p = snap.plans[0];
  assert.equal(p.side, 1);
  assert.ok(p.stop < p.entry && p.target > p.entry);
  assert.ok(Math.abs((p.entry - p.stop) / p.entry - 0.015) < 1e-6, 'BTC default stop is 1.5%');

  // Cutoff before plan confirmation must strictly hide future plan (causal Bar Replay guarantee)
  const cutoffSnap = ind.computeV19({
    symbol: 'BTC-USDT-SWAP',
    candles: bars.filter(b => b.time < p.confirmedTime - 3600),
    period: '1H',
    settings: themes.DEFAULT_INDICATOR_SETTINGS.cloudV19,
    cutoffTime: p.confirmedTime - 3600,
  });
  assert.equal(cutoffSnap.plans.some(x => x.confirmedTime >= p.confirmedTime), false);

  // Month first week ranges
  const months = ind.mergedMonthRanges(bars, '1H', [], themes.DEFAULT_INDICATOR_SETTINGS.monthFib);
  assert.ok(months.length >= 1, 'should derive October 2026 first-week range');
  assert.equal(months[0].month, '2026-10');
  assert.ok(months[0].upper > months[0].high && months[0].lower < months[0].low);
});
