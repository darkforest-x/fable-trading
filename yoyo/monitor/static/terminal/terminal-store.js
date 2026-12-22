/* Unified Web Terminal Store (1:1 port of SpikeDesktop WorkspaceStore + ChartTabState + FeedsAndLists + Alerts).
 * Works cleanly in both browser and Node.js test environments. */
(() => {
  'use strict';

  const themesMod = (typeof module !== 'undefined' && module.exports)
    ? require('./terminal-themes.js')
    : (typeof window !== 'undefined' ? window.SpikeTerminalThemes : null);
  const indMod = (typeof module !== 'undefined' && module.exports)
    ? require('./terminal-indicators.js')
    : (typeof window !== 'undefined' ? window.SpikeTerminalIndicators : null);

  const PERIODS = ['1m', '3m', '5m', '15m', '30m', '1H', '4H', '12H', '1D'];
  const PERIOD_LABELS = {
    '1m': '1分钟', '3m': '3分钟', '5m': '5分钟', '15m': '15分钟', '30m': '30分钟',
    '1H': '1小时', '4H': '4小时', '12H': '12小时', '1D': '1天',
  };

  const FLAG_COLORS = [
    { id: 'red', title: '红色列表', short: '红', hex: '#F23645' },
    { id: 'orange', title: '橙色列表', short: '橙', hex: '#FF9800' },
    { id: 'green', title: '绿色列表', short: '绿', hex: '#089981' },
    { id: 'blue', title: '蓝色列表', short: '蓝', hex: '#2962FF' },
    { id: 'purple', title: '紫色列表', short: '紫', hex: '#A855F7' },
  ];

  const SIGNAL_SOURCES = [
    { id: 'watchlist', title: 'Watchlist', glyph: 'W', defaultPeriod: '1H' },
    { id: 'flagged', title: '标签列表', glyph: '标', defaultPeriod: '1H' },
    { id: 'week', title: '周一触价', glyph: '周', defaultPeriod: '15m' },
    { id: 'cloud', title: '12H 云带', glyph: '云', defaultPeriod: '12H' },
    { id: 'trendline', title: '趋势线', glyph: '趋', defaultPeriod: '1H' },
    { id: 'alarm', title: '全市场报警', glyph: '警', defaultPeriod: '15m' },
  ];

  const WATCHLIST_SORTS = [
    { id: 'custom', label: '默认排序（成交额）' },
    { id: 'turnoverDesc', label: '24h 成交额优先' },
    { id: 'trendlineNearest', label: '按趋势线位置优先' },
    { id: 'changeDesc', label: '24h 涨幅优先' },
    { id: 'changeAsc', label: '24h 跌幅优先' },
    { id: 'priceDesc', label: '最新价从高到低' },
    { id: 'priceAsc', label: '最新价从低到高' },
    { id: 'symbolAsc', label: '商品 A → Z' },
    { id: 'symbolDesc', label: '商品 Z → A' },
  ];

  const SIGNAL_SORTS = [
    { id: 'timeDesc', label: '最新优先' },
    { id: 'timeAsc', label: '最早优先' },
    { id: 'scoreDesc', label: '评分从高到低' },
    { id: 'changeDesc', label: '涨跌% 从高到低' },
    { id: 'changeAsc', label: '涨跌% 从低到高' },
    { id: 'priceDesc', label: '最新价从高到低' },
    { id: 'priceAsc', label: '最新价从低到高' },
    { id: 'symbolAsc', label: '商品 A → Z' },
    { id: 'symbolDesc', label: '商品 Z → A' },
  ];

  const TIME_WINDOWS = [
    { id: '24h', label: '近 24 小时', short: '24H', ms: 24 * 3600_000 },
    { id: '3d', label: '近 3 天', short: '3D', ms: 3 * 86400_000 },
    { id: '5d', label: '近 5 天', short: '5D', ms: 5 * 86400_000 },
    { id: '7d', label: '近 7 天', short: '7D', ms: 7 * 86400_000 },
    { id: 'all', label: '全部记录', short: '全部', ms: null },
  ];

  const DEFAULT_TIME_WINDOWS = { week: '5d', month: '7d', cloud: '5d', trendline: '3d' };

  const STRATEGY_TRACKS = [
    { key: 'live-tl4h-b3', label: 'live-tl4h-b3 · 三步共振', historyApi: true },
    { key: 'live-tl4h-combo', label: 'live-tl4h-combo · 4H趋势线', historyApi: true },
    { key: 'live-tl4h-l3', label: 'live-tl4h-l3 · 纯L3对照', historyApi: true },
    { key: 'live-allin3', label: 'live-allin3 · 触价前评分', historyApi: true },
    { key: 'live-wick6x3', label: 'live-wick6x3 · 6份3倍', historyApi: true },
    { key: 'live-wick6x3mid', label: 'live-wick6x3mid · 浅穿中点', historyApi: true },
    { key: 'live-wick3x3', label: 'live-wick3x3 · 3份3倍', historyApi: true },
    { key: 'live-wick6x3hi', label: 'live-wick6x3hi · 高分加仓', historyApi: true },
    { key: 'live-wick3x3far', label: 'live-wick3x3far · 远穿过滤', historyApi: true },
    { key: 'live-breadth', label: 'live-breadth · 下轨宽度', historyApi: true },
    { key: 'live-cloud-v17', label: 'live-cloud-v17 · 12H逆向', historyApi: false },
    { key: 'breadth-ema20', label: 'breadth-ema20 · 下轨反弹', historyApi: false },
    { key: 'spike', label: 'spike · 回测主账户', historyApi: true },
    { key: 'v3add20', label: 'v3add20', historyApi: true },
    { key: 'allin3', label: 'allin3', historyApi: true },
    { key: 'v3lock', label: 'v3lock', historyApi: true },
    { key: 'v3add', label: 'v3add', historyApi: true },
    { key: 'v3', label: 'v3', historyApi: true },
    { key: '60', label: '60m', historyApi: true },
    { key: '5', label: '5m', historyApi: true },
  ];

  const MAJOR_ORDER = [
    'BTC', 'ETH', 'SOL', 'XRP', 'BNB', 'DOGE', 'SUI', 'HYPE', 'PEPE', 'ADA',
    'LINK', 'AVAX', 'LTC', 'AAVE', 'UNI', 'TRUMP', 'WIF', 'TON', 'ARB', 'OP',
    'DOT', 'NEAR', 'APT', 'BCH', 'ENA', 'FIL', 'XAU',
  ];
  const MAJOR_INDEX = new Map(MAJOR_ORDER.map((s, i) => [s, i]));

  const DEFAULT_WATCHLIST_FILTER = Object.freeze({
    marketScope: 'all', // all | hideStocks | cryptoOnly
    cloudTimeframe: '12H', // 12H | 4H | 1H
    cloudDirection: 'any', // any | bull | bear
    trendlinePosition: 'any', // any | above | below
    sinkNoTrendline: false,
    mondayReclaim: 'any', // any | reclaimed | upperReclaimed | lowerReclaimed
    mondayReclaimDays: 3,
    mondayReclaimTf: '1H', // 1H | 4H | 12H
  });

  const DEFAULT_NOTIFY_PROFILE = Object.freeze({
    displayName: '',
    customBarkEnabled: false,
    barkURL: '',
    customTelegramEnabled: false,
    telegramBotToken: '',
    telegramChatId: '',
  });

  const STORE_KEYS = {
    sidebarWidth: 'spike.web.terminal.sidebarWidth.v1',
    watchlistFilter: 'spike.web.terminal.watchlistFilter.v1',
    watchlistSort: 'spike.web.terminal.watchlistSort.v1',
    customLists: 'spike.web.terminal.customLists.v1',
    pinnedSymbols: 'spike.web.terminal.pinnedSymbols.v1',
    removedSymbols: 'spike.web.terminal.removedSymbols.v1',
    symbolFlags: 'spike.web.terminal.symbolFlags.v1',
    flaggedOrder: 'spike.web.terminal.flaggedOrder.v1',
    timeWindows: 'spike.web.terminal.timeWindows.v1',
    dedupe: 'spike.web.terminal.dedupe.v1',
    hideStocksSignals: 'spike.web.terminal.hideStocksSignals.v1',
    hiddenSignals: 'spike.web.terminal.hiddenSignals.v1',
    drawingsPrefix: 'spike.web.terminal.drawings.',
    notifyProfile: 'spike.web.terminal.notifyProfile.v1',
    favTools: 'spike.web.terminal.favTools.v1',
    alarmSound: 'spike.web.terminal.alarmSound.v1',
  };

  function shortSym(symbol) {
    return String(symbol || '').toUpperCase().replace(/-(USDT|USD)-SWAP$/, '').replace(/USDT\.P$/, '').replace(/^(.+)USDT$/, '$1');
  }

  function normalizeCandle(c) {
    if (!c) return null;
    const rawT = Number(c.time ?? c.ts ?? c[0]);
    const time = rawT > 1e11 ? rawT / 1000 : rawT;
    const open = Number(c.open ?? c[1]);
    const high = Number(c.high ?? c[2]);
    const low = Number(c.low ?? c[3]);
    const close = Number(c.close ?? c[4]);
    const volume = Number(c.volume ?? c.vol ?? c[5] ?? 0);
    if (![time, open, high, low, close].every(Number.isFinite) || time <= 0 || Math.min(open, high, low, close) <= 0) return null;
    return { time, open, high, low, close, volume: Number.isFinite(volume) && volume >= 0 ? volume : 0, confirmed: c.confirmed !== false };
  }

  function mergeCandles(existing, incoming) {
    const map = new Map();
    for (const c of (existing || [])) if (c) map.set(c.time, c);
    for (const raw of (incoming || [])) {
      const c = normalizeCandle(raw);
      if (c) map.set(c.time, c);
    }
    return Array.from(map.values()).sort((a, b) => a.time - b.time);
  }

  // ---- Pure Filtering & Ranking Functions (exported for unit testing) ----

  function trendlineLevelAt(tl, nowMs) {
    if (!tl || !Number.isFinite(tl.a_ms) || !Number.isFinite(tl.b_ms) || !Number.isFinite(tl.a_price) || !Number.isFinite(tl.b_price)) return null;
    const span = tl.b_ms - tl.a_ms;
    if (Math.abs(span) < 1) return null;
    const v = tl.b_price + (tl.b_price - tl.a_price) * (nowMs - tl.b_ms) / span;
    return Number.isFinite(v) && v > 0 ? v : null;
  }

  function trendlineDistancePct(symbol, screenerItems, quotesBySymbol, nowMs = Date.now()) {
    const norm = String(symbol || '').toUpperCase();
    const entry = screenerItems?.[norm];
    if (!entry?.tl) return null;
    const lv = trendlineLevelAt(entry.tl, nowMs);
    const px = Number(quotesBySymbol?.[norm]?.last);
    if (!lv || !Number.isFinite(px) || px <= 0) return null;
    return ((px / lv) - 1) * 100;
  }

  function countActiveWatchlistFilters(f) {
    if (!f) return 0;
    let c = 0;
    if (f.marketScope && f.marketScope !== 'all') c++;
    if (f.cloudDirection && f.cloudDirection !== 'any') c++;
    if (f.trendlinePosition && f.trendlinePosition !== 'any') c++;
    if (f.sinkNoTrendline) c++;
    if (f.mondayReclaim && f.mondayReclaim !== 'any') c++;
    return c;
  }

  function matchesWatchlistFilter(symbol, filter, screenerItems, quotesBySymbol, nowMs = Date.now()) {
    const norm = String(symbol || '').toUpperCase();
    const entry = screenerItems?.[norm];
    const cat = String(entry?.cat || '1');
    if (filter.marketScope === 'hideStocks' && cat === '3') return false;
    if (filter.marketScope === 'cryptoOnly' && cat !== '1') return false;

    if (filter.cloudDirection && filter.cloudDirection !== 'any') {
      const tfKey = filter.cloudTimeframe === '4H' ? 'c4' : filter.cloudTimeframe === '1H' ? 'c1' : 'c12';
      const dir = Number(entry?.[tfKey] ?? 0);
      if (filter.cloudDirection === 'bull' && dir <= 0) return false;
      if (filter.cloudDirection === 'bear' && dir >= 0) return false;
    }

    if (filter.trendlinePosition && filter.trendlinePosition !== 'any') {
      const dist = trendlineDistancePct(norm, screenerItems, quotesBySymbol, nowMs);
      if (dist === null) return false;
      if (filter.trendlinePosition === 'above' && dist <= 0) return false;
      if (filter.trendlinePosition === 'below' && dist > 0) return false;
    }

    if (filter.mondayReclaim && filter.mondayReclaim !== 'any') {
      const touches = entry?.mr;
      if (!Array.isArray(touches) || !touches.length) return false;
      const days = Math.max(1, Math.min(3, Number(filter.mondayReclaimDays || 3)));
      const cutoff = nowMs - days * 86400_000;
      const tfKey = filter.mondayReclaimTf === '4H' ? 'r4' : filter.mondayReclaimTf === '12H' ? 'r12' : 'r1';
      const ok = touches.some(t => {
        const tm = Number(t.t ?? t.time_ms ?? 0);
        if (tm < cutoff) return false;
        const code = Number(t[tfKey] ?? 0);
        if (code !== 1) return false;
        const isUpper = t.s === 'u' || t.side === 'upper';
        if (filter.mondayReclaim === 'upperReclaimed') return isUpper;
        if (filter.mondayReclaim === 'lowerReclaimed') return !isUpper;
        return true;
      });
      if (!ok) return false;
    }
    return true;
  }

  function rankWatchlistSymbols(symbols, { sortMode = 'custom', filter = DEFAULT_WATCHLIST_FILTER, screenerItems = {}, quotesBySymbol = {}, nowMs = Date.now(), respectTrendlineSink = true } = {}) {
    const sinkNoTL = respectTrendlineSink && (Boolean(filter.sinkNoTrendline) || sortMode === 'trendlineNearest');
    const useDistPrimary = sortMode === 'trendlineNearest' || (respectTrendlineSink && sortMode === 'custom' && filter.trendlinePosition && filter.trendlinePosition !== 'any');

    const innerSort = (arr) => {
      const copy = arr.slice();
      if (useDistPrimary) {
        const idxMap = new Map(copy.map((s, i) => [s, i]));
        return copy.sort((a, b) => {
          const da = trendlineDistancePct(a, screenerItems, quotesBySymbol, nowMs);
          const db = trendlineDistancePct(b, screenerItems, quotesBySymbol, nowMs);
          if (da !== null && db !== null) {
            const diff = Math.abs(da) - Math.abs(db);
            if (Math.abs(diff) > 1e-6) return diff;
            return idxMap.get(a) - idxMap.get(b);
          }
          if (da !== null) return -1;
          if (db !== null) return 1;
          return idxMap.get(a) - idxMap.get(b);
        });
      }
      if (sortMode === 'custom') return copy;
      const val = (sym, k) => {
        const v = Number(quotesBySymbol?.[sym]?.[k]);
        return Number.isFinite(v) ? v : null;
      };
      if (sortMode === 'turnoverDesc') return copy.sort((a, b) => (val(b, 'volume_usdt_24h') ?? -1) - (val(a, 'volume_usdt_24h') ?? -1) || a.localeCompare(b));
      if (sortMode === 'changeDesc') return copy.sort((a, b) => (val(b, 'change_24h_percent') ?? -99999) - (val(a, 'change_24h_percent') ?? -99999));
      if (sortMode === 'changeAsc') return copy.sort((a, b) => (val(a, 'change_24h_percent') ?? 99999) - (val(b, 'change_24h_percent') ?? 99999));
      if (sortMode === 'priceDesc') return copy.sort((a, b) => (val(b, 'last') ?? -1) - (val(a, 'last') ?? -1));
      if (sortMode === 'priceAsc') return copy.sort((a, b) => (val(a, 'last') ?? Infinity) - (val(b, 'last') ?? Infinity));
      if (sortMode === 'symbolAsc') return copy.sort((a, b) => shortSym(a).localeCompare(shortSym(b)));
      if (sortMode === 'symbolDesc') return copy.sort((a, b) => shortSym(b).localeCompare(shortSym(a)));
      return copy;
    };

    if (sinkNoTL) {
      const withTL = [], withoutTL = [];
      for (const s of symbols) {
        if (screenerItems?.[s]?.tl && trendlineLevelAt(screenerItems[s].tl, nowMs) !== null) withTL.push(s);
        else withoutTL.push(s);
      }
      return [...innerSort(withTL), ...innerSort(withoutTL)];
    }
    return innerSort(symbols);
  }

  function rankSymbolSearch(allSymbols, quotesBySymbol, query = '', limit = 80) {
    const q = String(query || '').trim().toUpperCase();
    const list = q
      ? allSymbols.filter(s => shortSym(s).includes(q) || s.includes(q))
      : allSymbols.slice();
    return list.sort((a, b) => {
      const sa = shortSym(a), sb = shortSym(b);
      if (q) {
        const ea = sa === q ? 1 : 0, eb = sb === q ? 1 : 0;
        if (ea !== eb) return eb - ea;
        const pa = sa.startsWith(q) ? 1 : 0, pb = sb.startsWith(q) ? 1 : 0;
        if (pa !== pb) return pb - pa;
      }
      const va = Number(quotesBySymbol?.[a]?.volume_usdt_24h);
      const vb = Number(quotesBySymbol?.[b]?.volume_usdt_24h);
      const hasA = Number.isFinite(va) && va > 0, hasB = Number.isFinite(vb) && vb > 0;
      if (hasA && hasB && Math.abs(va - vb) > 1) return vb - va;
      if (hasA !== hasB) return hasA ? -1 : 1;
      const ma = MAJOR_INDEX.has(sa) ? MAJOR_INDEX.get(sa) : 999;
      const mb = MAJOR_INDEX.has(sb) ? MAJOR_INDEX.get(sb) : 999;
      if (ma !== mb) return ma - mb;
      return sa.localeCompare(sb);
    }).slice(0, limit);
  }

  function filterSignalItems(items, { source, query = '', timeWindowId = 'all', dedupe = false, hideStocks = false, sideFilter = 'all', trendKindFilter = 'all', sortMode = 'timeDesc', hiddenKeys = new Set(), screenerItems = {}, quotesBySymbol = {}, nowMs = Date.now() } = {}) {
    const q = String(query || '').trim().toUpperCase();
    const winObj = TIME_WINDOWS.find(w => w.id === timeWindowId);
    const cutoff = winObj?.ms ? (nowMs - winObj.ms) : null;

    let out = [];
    for (const item of (items || [])) {
      if (!item || !item.symbol) continue;
      const key = `${source}|${item.id || item.event_id}`;
      if (hiddenKeys.has(key)) continue;
      if (q && !shortSym(item.symbol).includes(q) && !item.symbol.toUpperCase().includes(q)) continue;
      if (hideStocks && String(screenerItems?.[item.symbol.toUpperCase()]?.cat || '1') === '3') continue;
      const tMs = Number(item.timeMs ?? item.confirmed_ms ?? item.candle_ms ?? item.occurred_ms ?? item.observed_ms ?? 0);
      if (cutoff && tMs > 0 && tMs < cutoff) continue;
      if ((source === 'week' || source === 'month' || source === 'cloud') && sideFilter !== 'all') {
        const isUp = source === 'cloud' ? Number(item.side) === -1 : item.side === 'upper';
        if (sideFilter === 'upper' && !isUp) continue;
        if (sideFilter === 'lower' && isUp) continue;
      }
      if (source === 'trendline' && trendKindFilter !== 'all') {
        const kind = item.kind === 'touch' ? 'touch' : 'break';
        if (trendKindFilter === 'breakOnly' && kind !== 'break') continue;
        if (trendKindFilter === 'touchOnly' && kind !== 'touch') continue;
      }
      out.push(item);
    }

    if (dedupe) {
      const bySym = new Map();
      const cntBySym = new Map();
      for (const item of out) {
        const sym = item.symbol.toUpperCase();
        cntBySym.set(sym, (cntBySym.get(sym) || 0) + 1);
        const tMs = Number(item.timeMs ?? item.confirmed_ms ?? item.candle_ms ?? item.occurred_ms ?? item.observed_ms ?? 0);
        const cur = bySym.get(sym);
        if (!cur || tMs > Number(cur.timeMs ?? cur.confirmed_ms ?? cur.candle_ms ?? cur.occurred_ms ?? cur.observed_ms ?? 0)) {
          bySym.set(sym, item);
        }
      }
      out = Array.from(bySym.entries()).map(([sym, item]) => {
        const cnt = cntBySym.get(sym) || 1;
        return cnt > 1 ? { ...item, _collapsedCount: cnt } : item;
      });
    }

    const qVal = (sym, k) => {
      const v = Number(quotesBySymbol?.[sym]?.[k]);
      return Number.isFinite(v) ? v : null;
    };
    const tOf = (r) => Number(r.timeMs ?? r.confirmed_ms ?? r.candle_ms ?? r.occurred_ms ?? r.observed_ms ?? 0);
    const chgOf = (r) => Number.isFinite(Number(r.change_pct)) ? Number(r.change_pct) : qVal(r.symbol, 'change_24h_percent');
    const scoreOf = (r) => {
      if (source === 'cloud') {
        const rr = Number(r.planned_rr ?? r.plannedRr);
        return Number.isFinite(rr) ? rr : -Infinity;
      }
      const s = Number(r.score);
      return Number.isFinite(s) ? s : -Infinity;
    };

    return out.sort((a, b) => {
      if (sortMode === 'timeAsc') return tOf(a) - tOf(b);
      if (sortMode === 'scoreDesc') return (scoreOf(b) - scoreOf(a)) || (tOf(b) - tOf(a));
      if (sortMode === 'changeDesc') return ((chgOf(b) ?? -99999) - (chgOf(a) ?? -99999)) || (tOf(b) - tOf(a));
      if (sortMode === 'changeAsc') return ((chgOf(a) ?? 99999) - (chgOf(b) ?? 99999)) || (tOf(b) - tOf(a));
      if (sortMode === 'priceDesc') return (qVal(b.symbol, 'last') ?? -1) - (qVal(a.symbol, 'last') ?? -1);
      if (sortMode === 'priceAsc') return (qVal(a.symbol, 'last') ?? Infinity) - (qVal(b.symbol, 'last') ?? Infinity);
      if (sortMode === 'symbolAsc') return shortSym(a.symbol).localeCompare(shortSym(b.symbol));
      if (sortMode === 'symbolDesc') return shortSym(b.symbol).localeCompare(shortSym(a.symbol));
      return tOf(b) - tOf(a);
    });
  }

  // ---- Main Store Class ----

  class SpikeTerminalStore {
    constructor(storage = null) {
      this.storage = storage || (typeof window !== 'undefined' ? window.localStorage : null);
      this.listeners = new Set();

      // Appearance & settings
      this.themeMode = this._getStr(themesMod.STORAGE_KEYS.theme, 'tvClassic');
      this.accentPreset = this._getStr(themesMod.STORAGE_KEYS.accent, 'tvBlue');
      this.glassMode = this._getStr(themesMod.STORAGE_KEYS.glass, 'solid');
      this.solidCanvasGuard = this._getStr(themesMod.STORAGE_KEYS.solidGuard, '1') !== '0';
      this.overlayConfig = themesMod.readJSON(this.storage, themesMod.STORAGE_KEYS.overlay, themesMod.DEFAULT_OVERLAY_CONFIG);
      this.indicatorSettings = themesMod.readJSON(this.storage, themesMod.STORAGE_KEYS.indicatorSettings, themesMod.DEFAULT_INDICATOR_SETTINGS);
      this.candleStyle = themesMod.readJSON(this.storage, themesMod.STORAGE_KEYS.candleStyle, themesMod.DEFAULT_CANDLE_STYLE);
      this.fibSettings = themesMod.readJSON(this.storage, themesMod.STORAGE_KEYS.fibSettings, themesMod.DEFAULT_FIB_SETTINGS);
      this.notifyProfile = themesMod.readJSON(this.storage, STORE_KEYS.notifyProfile, DEFAULT_NOTIFY_PROFILE);

      // Layout & Dock
      this.rightSidebarVisible = true;
      this.rightSidebarWidth = Math.max(248, Math.min(460, Number(this._getStr(STORE_KEYS.sidebarWidth, '296')) || 296));
      this.activeDockTab = 'signals'; // signals | alarms | paper | booklet
      this.mobileTab = 'chart'; // chart | signals | alarms | paper | more
      this.selectedSource = 'watchlist'; // watchlist | flagged | month | week | cloud | trendline | alarm
      this.activeCustomListId = null;

      // Drawing tools
      this.activeDrawingTool = 'select';
      this.magnetMode = 'weak';
      this.stayInDrawingMode = false;
      this.drawingsLocked = false;
      this.showFavoritesToolbar = false;
      this.favoriteDrawingTools = themesMod.readJSON(this.storage, STORE_KEYS.favTools, ['trend', 'hline', 'rect', 'fib', 'long', 'short']);

      // Watchlist, Flags, Custom Lists, Signal Filters
      this.watchlistFilter = themesMod.readJSON(this.storage, STORE_KEYS.watchlistFilter, DEFAULT_WATCHLIST_FILTER);
      this.watchlistSortMode = this._getStr(STORE_KEYS.watchlistSort, 'custom');
      this.customWatchlists = themesMod.readJSON(this.storage, STORE_KEYS.customLists, []);
      this.pinnedWatchlistSymbols = themesMod.readJSON(this.storage, STORE_KEYS.pinnedSymbols, []);
      this.removedWatchlistSymbols = new Set(themesMod.readJSON(this.storage, STORE_KEYS.removedSymbols, []));
      this.symbolFlags = themesMod.readJSON(this.storage, STORE_KEYS.symbolFlags, {});
      this.flaggedOrder = themesMod.readJSON(this.storage, STORE_KEYS.flaggedOrder, []);
      this.selectedFlagColorFilter = null;
      this.signalTimeWindows = themesMod.readJSON(this.storage, STORE_KEYS.timeWindows, DEFAULT_TIME_WINDOWS);
      this.dedupeSignalBySymbol = themesMod.readJSON(this.storage, STORE_KEYS.dedupe, { trendline: true, cloud: true, week: false, month: false });
      this.hideStocksInSignals = this._getStr(STORE_KEYS.hideStocksSignals, '0') === '1';
      this.hiddenSignalKeys = new Set(themesMod.readJSON(this.storage, STORE_KEYS.hiddenSignals, []));
      this.sideFilter = 'all';
      this.trendKindFilter = 'all';
      this.signalSortMode = 'timeDesc';
      this.signalSearch = '';
      this.selectedEventId = null;

      // Alarm sub-state
      this.alarmSubTab = 0; // 0=策略, 1=单币, 2=记录
      this.alarmTriggerFilter = 'all';
      this.onlyShowEnabledRules = false;
      this.expandedRuleId = null;
      this.alarmSoundEnabled = this._getStr(STORE_KEYS.alarmSound, '1') !== '0';
      this.sseState = 'connecting';
      this.activeGlobalAlerts = [];
      this.globalAlarmOverlayOpen = false;
      this.globalAlarmDismissedIds = new Set();

      // Market & API snapshots
      this.catalogSymbols = []; // [{ symbol, base, last, change_24h_percent, volume_usdt_24h, ... }]
      this.quotesBySymbol = {};
      this.priceTickDiff = {}; // symbol -> { prevLast, dir, at }
      this.screenerItems = {};
      this.screenerCoverage = null;
      this.weekTouches = [];
      this.monthTouches = [];
      this.cloudSignals = [];
      this.trendlineBreaks = [];
      this.spikeAlerts = [];
      this.alertRules = [];
      this.alertChannels = { telegram_configured: false, bark_configured: false };
      this.alertWatchlistCount = 0;
      this.customConditionAlerts = [];
      this.alertTriggerLogs = [];
      this.priceAlerts = [];

      // Paper & Booklet
      this.selectedPaperTrack = 'spike';
      this.paperSnapshot = null;
      this.paperTracks = {};
      this.paperExtraClosed = {}; // track -> { rows, total, hasMore, loading }
      this.showUnfundedPaper = false;
      this.selectedPaperPositionId = null;
      this.bookletResearch = null;
      this.bookletHistory = {}; // track -> { summary, points, yearly, monthly, meta }
      this.backtestPages = {}; // track -> { rows, total, loading }

      // Multi-tab chart state (default: BTC-USDT-SWAP, 1H)
      const initialTab = this._createTab('BTC-USDT-SWAP', '1H');
      this.tabs = [initialTab];
      this.activeTabId = initialTab.id;

      // Connection, Live WebSocket & Toast
      this.connectionLatencyMs = null;
      this.connectionHealthy = true;
      this.wsState = 'connecting'; // connecting | live | fallback
      this._ws = null;
      this._wsReconnectTimer = null;
      this._wsPingTimer = null;
      this._wsSubscribedCandle = null; // { sym, channel }
      this._wsSubscribedTickers = new Set();
      this._wsTickerFlushTimer = null;
      this._wsPendingTickerSyms = new Set();
      this._tickDecayTimer = null;
      this.toastMessage = null;
      this._toastTimer = null;

      // Active lifecycle timers
      this._running = false;
      this._timers = [];
      this._sse = null;
      this._replayTimer = null;
    }

    _getStr(key, fallback) {
      try { const v = this.storage?.getItem?.(key); return v != null ? v : fallback; } catch { return fallback; }
    }
    _setStr(key, val) {
      try { this.storage?.setItem?.(key, String(val)); } catch {}
    }

    subscribe(fn) {
      this.listeners.add(fn);
      return () => this.listeners.delete(fn);
    }

    emit(scope = 'all') {
      for (const fn of this.listeners) {
        try { fn(scope, this); } catch {}
      }
    }

    showToast(msg) {
      this.toastMessage = msg;
      clearTimeout(this._toastTimer);
      this.emit('toast');
      this._toastTimer = setTimeout(() => {
        this.toastMessage = null;
        this.emit('toast');
      }, 2200);
    }

    get palette() {
      return themesMod.resolvePalette(this.themeMode, this.accentPreset);
    }

    get activeTab() {
      return this.tabs.find(t => t.id === this.activeTabId) || this.tabs[0];
    }

    _createTab(symbol, period = '1H') {
      return {
        id: `tab-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        symbol: String(symbol || 'BTC-USDT-SWAP').toUpperCase(),
        period: PERIODS.includes(period) ? period : '1H',
        candles: [],
        h4Candles: [],
        h1Candles: [],
        m15Candles: [],
        mondayLevels: null,
        historicalMondays: [],
        monthRanges: [],
        mergedMonthRanges: [],
        backendTrendline: null,
        eventTrendline: null,
        isTrendlineFocusMode: false,
        eventMarkers: [],
        orderSignalV3: null,
        indicators: { averages: [], cloudSegments: [] },
        cloudV19: { weeks: [], plans: [], markers: [], keyCandleWindows: [], trendlines: [] },
        drawings: this._loadDrawings(symbol),
        replayPayload: null,
        // Bar Replay
        barReplayActive: false,
        barReplayPicking: false,
        barReplayCursorTime: null,
        barReplayPlaying: false,
        barReplaySpeed: 3,
        loading: false,
        loadingMore: false,
        reachedOldest: false,
        pendingFocusTime: null,
        _fetchEpoch: 0,
      };
    }

    _loadDrawings(symbol) {
      const sym = String(symbol || '').toUpperCase();
      return themesMod.readJSON(this.storage, STORE_KEYS.drawingsPrefix + sym, []);
    }

    _saveDrawings(tab) {
      themesMod.writeJSON(this.storage, STORE_KEYS.drawingsPrefix + tab.symbol, tab.drawings || []);
    }

    // ---- Appearance & Indicator Config Mutations ----

    setTheme(mode) {
      this.themeMode = mode;
      this._setStr(themesMod.STORAGE_KEYS.theme, mode);
      if (mode === 'graphiteAmber' && this.accentPreset === 'tvBlue') this.setAccent('amber', true);
      else if (mode !== 'graphiteAmber' && this.accentPreset === 'amber') this.setAccent('tvBlue', true);
      this.emit('theme');
    }

    setAccent(preset, silent = false) {
      this.accentPreset = preset;
      this._setStr(themesMod.STORAGE_KEYS.accent, preset);
      if (!silent) this.emit('theme');
    }

    setGlassMode(mode) {
      this.glassMode = mode;
      this._setStr(themesMod.STORAGE_KEYS.glass, mode);
      this.emit('theme');
    }

    setSolidCanvasGuard(on) {
      this.solidCanvasGuard = Boolean(on);
      this._setStr(themesMod.STORAGE_KEYS.solidGuard, this.solidCanvasGuard ? '1' : '0');
      this.emit('theme');
    }

    updateOverlayConfig(patch) {
      const prevV3 = this.overlayConfig.showOrderSignalV3;
      this.overlayConfig = { ...this.overlayConfig, ...patch };
      themesMod.writeJSON(this.storage, themesMod.STORAGE_KEYS.overlay, this.overlayConfig);
      for (const tab of this.tabs) this.recomputeTabIndicators(tab);
      if (this.overlayConfig.showOrderSignalV3 && !prevV3) {
        this.loadOrderSignalV3(this.activeTab);
      }
      this.emit('chart');
    }

    updateIndicatorSettings(section, patch) {
      const prevTf = this.indicatorSettings.cloudV19.planTimeframe;
      this.indicatorSettings = {
        ...this.indicatorSettings,
        [section]: { ...this.indicatorSettings[section], ...patch },
      };
      themesMod.writeJSON(this.storage, themesMod.STORAGE_KEYS.indicatorSettings, this.indicatorSettings);
      for (const tab of this.tabs) {
        this.recomputeTabIndicators(tab);
        if (section === 'cloudV19' && this.indicatorSettings.cloudV19.planTimeframe !== prevTf) {
          this.loadAuxCloudTimeframe(tab);
        }
        if (section === 'orderSignalV3' && this.overlayConfig.showOrderSignalV3) {
          this.loadOrderSignalV3(tab);
        }
      }
      this.emit('chart');
    }

    updateCandleStyle(patch) {
      this.candleStyle = { ...this.candleStyle, ...patch };
      themesMod.writeJSON(this.storage, themesMod.STORAGE_KEYS.candleStyle, this.candleStyle);
      this.emit('chart');
    }

    updateFibSettings(patch) {
      this.fibSettings = { ...this.fibSettings, ...patch };
      themesMod.writeJSON(this.storage, themesMod.STORAGE_KEYS.fibSettings, this.fibSettings);
      this.emit('chart');
    }

    // ---- Tab & Navigation Mutations ----

    openNewTab(symbol = null, period = null) {
      const cur = this.activeTab;
      const tab = this._createTab(symbol || cur.symbol, period || cur.period);
      this.tabs.push(tab);
      this.activeTabId = tab.id;
      this.loadTabData(tab);
      this.emit('tabs');
      return tab;
    }

    selectTab(tabId) {
      if (this.activeTabId === tabId) return;
      if (!this.tabs.some(t => t.id === tabId)) return;
      this.activeTabId = tabId;
      this.emit('tabs');
      this.emit('chart');
    }

    closeTab(tabId) {
      if (this.tabs.length <= 1) return;
      const idx = this.tabs.findIndex(t => t.id === tabId);
      if (idx < 0) return;
      this.tabs.splice(idx, 1);
      if (this.activeTabId === tabId) {
        this.activeTabId = this.tabs[Math.max(0, idx - 1)].id;
      }
      this.emit('tabs');
      this.emit('chart');
    }

    setSymbol(symbol, { period = null, clearReplay = true, eventMarkers = [], eventTrendline = null, trendFocus = false, focusTime = null } = {}) {
      const tab = this.activeTab;
      const norm = String(symbol || '').toUpperCase();
      if (!norm) return;
      const changedSym = tab.symbol !== norm;
      const nextPer = period && PERIODS.includes(period) ? period : tab.period;
      const changedPer = tab.period !== nextPer;
      if (clearReplay) {
        tab.replayPayload = null;
        this.exitBarReplay(tab, true);
      }
      tab.symbol = norm;
      tab.period = nextPer;
      tab.eventMarkers = eventMarkers;
      tab.eventTrendline = eventTrendline;
      tab.isTrendlineFocusMode = trendFocus;
      tab.pendingFocusTime = Number.isFinite(Number(focusTime)) ? Number(focusTime) : null;
      if (changedSym) {
        tab.drawings = this._loadDrawings(norm);
        tab.candles = [];
        tab.h4Candles = [];
        tab.h1Candles = [];
        tab.m15Candles = [];
        tab.mondayLevels = null;
        tab.historicalMondays = [];
        tab.monthRanges = [];
        tab.backendTrendline = null;
        tab.orderSignalV3 = null;
        tab.reachedOldest = false;
      } else if (changedPer) {
        tab.candles = [];
        tab.orderSignalV3 = null;
        tab.reachedOldest = false;
      }
      this._syncCandleWsSubscription();
      this.emit('tabs');
      this.emit('chart');
      if (changedSym || changedPer || !tab.candles.length) {
        this.loadTabData(tab);
      } else if (tab.pendingFocusTime != null) {
        this.emit('focus');
      }
    }

    setPeriod(period) {
      if (!PERIODS.includes(period)) return;
      const tab = this.activeTab;
      if (tab.replayPayload) {
        if (tab.replayPayload.bar === period) return;
        this.openBacktestTradeReplay(tab.replayPayload.track, tab.replayPayload.tradeRow || { id: tab.replayPayload.tradeId }, period);
        return;
      }
      if (tab.period === period) return;
      tab.period = period;
      tab.candles = [];
      tab.orderSignalV3 = null;
      tab.reachedOldest = false;
      this._syncCandleWsSubscription();
      this.emit('tabs');
      this.emit('chart');
      this.loadTabData(tab);
    }

    // ---- 1:1 macOS Signal & Paper Click Selection Helpers ----

    selectMonthOrWeekTouch(item, isMonth) {
      if (!item || !item.symbol) return;
      this.selectedEventId = item.event_id || item.id || null;
      const tMs = Number(item.candle_ms ?? item.observed_ms ?? item.occurred_ms ?? 0);
      const tSec = tMs > 0 ? tMs / 1000 : null;
      const isUpper = item.side === 'upper';
      const price = Number(item.level ?? item.price);
      const markers = (tSec && Number.isFinite(price) && price > 0) ? [{
        id: String(this.selectedEventId || tMs),
        time: tSec,
        price,
        title: isMonth ? `月首周${isUpper ? '上' : '下'} 1.618` : (Number.isFinite(Number(item.score)) ? `${Number(item.score).toFixed(2)}分` : (isUpper ? '上1.618' : '下1.618')),
        bullish: !isUpper,
        highlight: true,
      }] : [];
      this.setSymbol(item.symbol, { eventMarkers: markers, eventTrendline: null, trendFocus: false, focusTime: tSec });
      this.emit('sidebar');
    }

    selectCloudSignal(item) {
      if (!item || !item.symbol) return;
      this.selectedEventId = item.id || item.event_id || null;
      const tMs = Number(item.confirmed_ms ?? item.signal_open_ms ?? 0);
      const tSec = tMs > 0 ? tMs / 1000 : null;
      const entry = Number(item.entry ?? item.confirmation_close);
      const side = Number(item.side ?? 1);
      if (!this.overlayConfig.showCloud) this.updateOverlayConfig({ showCloud: true });
      const markers = (tSec && Number.isFinite(entry) && entry > 0) ? [{
        id: String(this.selectedEventId || tMs),
        time: tSec,
        price: entry,
        title: side >= 0 ? '云带多' : '云带空',
        bullish: side >= 0,
        highlight: true,
      }] : [];
      this.setSymbol(item.symbol, { period: '12H', eventMarkers: markers, eventTrendline: null, trendFocus: false, focusTime: tSec });
      this.emit('sidebar');
    }

    selectTrendlineBreak(item) {
      if (!item || !item.symbol) return;
      this.selectedEventId = item.event_id || item.id || null;
      const candleMs = Number(item.candle_ms ?? item.confirmed_ms ?? 0);
      const tSec = candleMs > 0 ? candleMs / 1000 : null;
      const targetPeriod = (item.kind === 'touch' && item.timeframe === '5m') ? '5m' : '1H';
      if (!this.overlayConfig.showTrendline) this.updateOverlayConfig({ showTrendline: true });
      const aMs = Number(item.a_ms ?? item.line?.a_ms);
      const aPrice = Number(item.a_price ?? item.line?.a_price);
      const bMs = Number(item.b_ms ?? item.line?.b_ms);
      const bPrice = Number(item.b_price ?? item.line?.b_price);
      const eventTrendline = (Number.isFinite(aMs) && Number.isFinite(aPrice) && Number.isFinite(bMs) && Number.isFinite(bPrice) && bMs > aMs)
        ? { a_ms: aMs, a_price: aPrice, b_ms: bMs, b_price: bPrice, event_candle_ms: candleMs || null, event_kind: item.kind || 'break' }
        : null;
      const lvl = Number(item.level ?? item.close ?? item.high);
      const markers = (tSec && Number.isFinite(lvl) && lvl > 0) ? [{
        id: String(this.selectedEventId || candleMs),
        time: tSec,
        price: lvl,
        title: item.kind === 'touch' ? '趋势线触达' : '趋势线突破',
        bullish: true,
        highlight: true,
      }] : [];
      this.setSymbol(item.symbol, {
        period: targetPeriod,
        eventMarkers: markers,
        eventTrendline,
        trendFocus: true,
        focusTime: tSec,
      });
      this.emit('sidebar');
    }

    selectPaperPosition(pos) {
      if (!pos || !pos.symbol) return;
      this.selectedPaperPositionId = pos.id ?? null;
      const fillMs = Number(pos.fill_ms ?? pos.entry_ms ?? 0);
      const tSec = fillMs > 0 ? fillMs / 1000 : null;
      const entry = Number(pos.entry ?? pos.entry_price);
      const side = Number(pos.side ?? 1);
      if (!this.overlayConfig.showPaperTrades) this.updateOverlayConfig({ showPaperTrades: true });
      const markers = (tSec && Number.isFinite(entry) && entry > 0) ? [{
        id: `paper-${pos.id || fillMs}`,
        time: tSec,
        price: entry,
        title: side >= 0 ? '模拟做多' : '模拟做空',
        bullish: side >= 0,
        highlight: true,
      }] : [];
      this.setSymbol(pos.symbol, { eventMarkers: markers, focusTime: tSec });
      this.emit('paper');
    }

    async jumpBarReplayToDate(targetSec) {
      const tab = this.activeTab;
      if (!Number.isFinite(targetSec)) return;
      const step = indMod.PERIOD_SECONDS[tab.period] || 3600;
      let tries = 0;
      while (tab.candles.length && tab.candles[0].time > targetSec && !tab.reachedOldest && tries < 6) {
        await this.loadOlderHistory(tab);
        tries += 1;
      }
      const src = tab.replayPayload?.candles || tab.candles;
      if (!src.length) return;
      let idx = src.findIndex(c => c.time >= targetSec);
      if (idx < 0) idx = src.length - 1;
      idx = Math.max(5, Math.min(src.length - 1, idx));
      tab.barReplayActive = true;
      tab.barReplayPicking = false;
      tab.barReplayPlaying = false;
      tab.barReplayCursorTime = src[idx].time + step;
      tab.pendingFocusTime = src[idx].time;
      this.recomputeTabIndicators(tab);
      this.emit('chart');
      this.emit('focus');
    }

    // ---- Drawings CRUD ----

    addDrawing(item) {
      const tab = this.activeTab;
      tab.drawings = [...(tab.drawings || []), item];
      this._saveDrawings(tab);
      if (!this.stayInDrawingMode) this.activeDrawingTool = 'select';
      this.emit('chart');
    }

    updateDrawing(item, persist = true) {
      const tab = this.activeTab;
      tab.drawings = (tab.drawings || []).map(d => d.id === item.id ? item : d);
      if (persist) this._saveDrawings(tab);
      this.emit('chart');
    }

    deleteDrawing(id) {
      const tab = this.activeTab;
      tab.drawings = (tab.drawings || []).filter(d => d.id !== id);
      this._saveDrawings(tab);
      this.emit('chart');
    }

    clearDrawings() {
      const tab = this.activeTab;
      tab.drawings = [];
      this._saveDrawings(tab);
      this.emit('chart');
    }

    toggleFavoriteTool(toolId) {
      if (this.favoriteDrawingTools.includes(toolId)) {
        this.favoriteDrawingTools = this.favoriteDrawingTools.filter(t => t !== toolId);
      } else {
        this.favoriteDrawingTools = [...this.favoriteDrawingTools, toolId];
      }
      themesMod.writeJSON(this.storage, STORE_KEYS.favTools, this.favoriteDrawingTools);
      this.emit('toolbar');
    }

    // ---- Bar Replay Engine ----

    startBarReplayPicking() {
      const tab = this.activeTab;
      tab.barReplayActive = true;
      tab.barReplayPicking = true;
      tab.barReplayPlaying = false;
      clearInterval(this._replayTimer);
      this.emit('chart');
    }

    commitBarReplayCut(index) {
      const tab = this.activeTab;
      const src = tab.replayPayload?.candles || tab.candles;
      if (!src.length) return;
      const clamped = Math.max(5, Math.min(src.length - 1, index));
      const step = indMod.PERIOD_SECONDS[tab.period] || 3600;
      tab.barReplayActive = true;
      tab.barReplayPicking = false;
      tab.barReplayCursorTime = src[clamped].time + step;
      this.recomputeTabIndicators(tab);
      this.emit('chart');
    }

    stepBarReplay(delta = 1) {
      const tab = this.activeTab;
      const src = tab.replayPayload?.candles || tab.candles;
      if (!tab.barReplayActive || !src.length) return;
      const step = indMod.PERIOD_SECONDS[tab.period] || 3600;
      let curIdx = src.length - 1;
      if (tab.barReplayCursorTime != null) {
        for (let i = src.length - 1; i >= 0; i--) {
          if (src[i].time + step <= tab.barReplayCursorTime + 1) { curIdx = i; break; }
        }
      }
      const nextIdx = Math.max(5, Math.min(src.length - 1, curIdx + delta));
      tab.barReplayCursorTime = src[nextIdx].time + step;
      if (nextIdx >= src.length - 1) this.stopBarReplayPlay();
      this.recomputeTabIndicators(tab);
      this.emit('chart');
    }

    toggleBarReplayPlay() {
      const tab = this.activeTab;
      if (tab.barReplayPlaying) { this.stopBarReplayPlay(); return; }
      tab.barReplayPlaying = true;
      clearInterval(this._replayTimer);
      const ms = Math.max(80, Math.round(1000 / Math.max(0.5, tab.barReplaySpeed)));
      this._replayTimer = setInterval(() => this.stepBarReplay(1), ms);
      this.emit('chart');
    }

    stopBarReplayPlay() {
      const tab = this.activeTab;
      tab.barReplayPlaying = false;
      clearInterval(this._replayTimer);
      this._replayTimer = null;
      this.emit('chart');
    }

    setBarReplaySpeed(speed) {
      const tab = this.activeTab;
      tab.barReplaySpeed = speed;
      if (tab.barReplayPlaying) {
        this.stopBarReplayPlay();
        this.toggleBarReplayPlay();
      } else {
        this.emit('chart');
      }
    }

    exitBarReplay(tab = this.activeTab, silent = false) {
      tab.barReplayActive = false;
      tab.barReplayPicking = false;
      tab.barReplayCursorTime = null;
      tab.barReplayPlaying = false;
      clearInterval(this._replayTimer);
      this._replayTimer = null;
      this.recomputeTabIndicators(tab);
      if (!silent) this.emit('chart');
    }

    visibleCandlesFor(tab = this.activeTab) {
      const src = tab.replayPayload?.candles || tab.candles || [];
      if (!tab.barReplayActive || tab.barReplayPicking || tab.barReplayCursorTime == null) return src;
      const step = indMod.PERIOD_SECONDS[tab.period] || 3600;
      const cut = tab.barReplayCursorTime;
      return src.filter(c => c.time + step <= cut + 1);
    }

    replayCutoffFor(tab = this.activeTab) {
      if (!tab.barReplayActive || tab.barReplayPicking) return null;
      const vis = this.visibleCandlesFor(tab);
      if (!vis.length) return null;
      const step = indMod.PERIOD_SECONDS[tab.period] || 3600;
      return vis[vis.length - 1].time + step;
    }

    recomputeTabIndicators(tab = this.activeTab) {
      const bars = this.visibleCandlesFor(tab);
      const cutoff = this.replayCutoffFor(tab);
      if (!bars.length) {
        tab.indicators = { averages: [], cloudSegments: [] };
        tab.cloudV19 = { weeks: [], plans: [], markers: [], keyCandleWindows: [], trendlines: [] };
        tab.mergedMonthRanges = [];
        return;
      }
      const per = tab.replayPayload?.bar || tab.period;
      tab.indicators = indMod.computeIndicators(bars, per, {
        needMA: Boolean(this.overlayConfig.showAverages),
        needCloud: Boolean(this.overlayConfig.showCloud),
        maSettings: this.indicatorSettings.dualMA,
      });
      const backendWeeks = [
        ...(tab.historicalMondays || []),
        ...(tab.mondayLevels ? [tab.mondayLevels] : []),
        ...(tab.replayPayload?.weekly_ranges || []),
      ];
      tab.cloudV19 = indMod.computeV19({
        symbol: tab.symbol,
        candles: bars,
        period: per,
        backendWeeks,
        backendCloudSignals: this.cloudSignals,
        h4Candles: tab.h4Candles,
        h1Candles: tab.h1Candles,
        m15Candles: tab.m15Candles,
        settings: this.indicatorSettings.cloudV19,
        cutoffTime: cutoff,
      });
      tab.mergedMonthRanges = [];
    }

    // ---- Watchlist, Custom Lists, Flags & Signal List Getters/Mutations ----

    get allUniverseSymbols() {
      const seen = new Set();
      const out = [];
      for (const s of this.pinnedWatchlistSymbols) {
        const n = String(s).toUpperCase();
        if (n.endsWith('-USDT-SWAP') && !this.removedWatchlistSymbols.has(n) && !seen.has(n)) {
          seen.add(n); out.push(n);
        }
      }
      // catalogSymbols are already sorted by 24h turnover descending
      const rest = [];
      for (const r of this.catalogSymbols) {
        const n = r.symbol;
        if (!this.removedWatchlistSymbols.has(n) && !seen.has(n)) {
          seen.add(n); rest.push(n);
        }
      }
      for (const sym of Object.keys(this.screenerItems)) {
        if (sym.endsWith('-USDT-SWAP') && !this.removedWatchlistSymbols.has(sym) && !seen.has(sym)) {
          seen.add(sym); rest.push(sym);
        }
      }
      rest.sort((a, b) => {
        const va = Number(this.quotesBySymbol[a]?.volume_usdt_24h);
        const vb = Number(this.quotesBySymbol[b]?.volume_usdt_24h);
        const ha = Number.isFinite(va) && va > 0, hb = Number.isFinite(vb) && vb > 0;
        if (ha && hb && Math.abs(va - vb) > 1) return vb - va;
        if (ha !== hb) return ha ? -1 : 1;
        const ma = MAJOR_INDEX.has(shortSym(a)) ? MAJOR_INDEX.get(shortSym(a)) : 999;
        const mb = MAJOR_INDEX.has(shortSym(b)) ? MAJOR_INDEX.get(shortSym(b)) : 999;
        if (ma !== mb) return ma - mb;
        return shortSym(a).localeCompare(shortSym(b));
      });
      return [...out, ...rest];
    }

    get activeCustomWatchlist() {
      return this.activeCustomListId ? (this.customWatchlists.find(l => l.id === this.activeCustomListId) || null) : null;
    }

    get filteredWatchlist() {
      const nowMs = Date.now();
      const q = this.signalSearch.trim().toUpperCase();
      const base = this.activeCustomWatchlist ? this.activeCustomWatchlist.symbols : this.allUniverseSymbols;
      const searched = q ? base.filter(s => shortSym(s).includes(q) || s.includes(q)) : base;
      const activeCnt = countActiveWatchlistFilters(this.watchlistFilter);
      const filtered = activeCnt > 0
        ? searched.filter(s => matchesWatchlistFilter(s, this.watchlistFilter, this.screenerItems, this.quotesBySymbol, nowMs))
        : searched;
      return rankWatchlistSymbols(filtered, {
        sortMode: this.watchlistSortMode,
        filter: this.watchlistFilter,
        screenerItems: this.screenerItems,
        quotesBySymbol: this.quotesBySymbol,
        nowMs,
        respectTrendlineSink: true,
      });
    }

    get filteredFlaggedSymbols() {
      const q = this.signalSearch.trim().toUpperCase();
      const base = this.flaggedOrder.filter(sym => {
        const c = this.symbolFlags[sym];
        if (!c) return false;
        if (this.selectedFlagColorFilter && c !== this.selectedFlagColorFilter) return false;
        if (q && !shortSym(sym).includes(q) && !sym.includes(q)) return false;
        return true;
      });
      return rankWatchlistSymbols(base, {
        sortMode: this.watchlistSortMode,
        filter: DEFAULT_WATCHLIST_FILTER,
        screenerItems: this.screenerItems,
        quotesBySymbol: this.quotesBySymbol,
        respectTrendlineSink: false,
      });
    }

    filteredSignalsFor(source = this.selectedSource) {
      const raw = source === 'week' ? this.weekTouches
        : source === 'cloud' ? this.cloudSignals
            : source === 'trendline' ? this.trendlineBreaks
              : [];
      return filterSignalItems(raw, {
        source,
        query: this.signalSearch,
        timeWindowId: this.signalTimeWindows[source] || DEFAULT_TIME_WINDOWS[source] || 'all',
        dedupe: Boolean(this.dedupeSignalBySymbol[source]),
        hideStocks: this.hideStocksInSignals,
        sideFilter: this.sideFilter,
        trendKindFilter: this.trendKindFilter,
        sortMode: this.signalSortMode,
        hiddenKeys: this.hiddenSignalKeys,
        screenerItems: this.screenerItems,
        quotesBySymbol: this.quotesBySymbol,
      });
    }

    setWatchlistFilter(patch) {
      this.watchlistFilter = { ...this.watchlistFilter, ...patch };
      themesMod.writeJSON(this.storage, STORE_KEYS.watchlistFilter, this.watchlistFilter);
      this.emit('sidebar');
    }

    resetWatchlistFilter() {
      this.watchlistFilter = { ...DEFAULT_WATCHLIST_FILTER };
      themesMod.writeJSON(this.storage, STORE_KEYS.watchlistFilter, this.watchlistFilter);
      this.emit('sidebar');
    }

    setWatchlistSort(mode) {
      this.watchlistSortMode = mode;
      this._setStr(STORE_KEYS.watchlistSort, mode);
      this.emit('sidebar');
    }

    cycleWatchlistSort(column) {
      const cur = this.watchlistSortMode;
      let next = 'custom';
      if (column === 'symbol') next = cur === 'symbolAsc' ? 'symbolDesc' : cur === 'symbolDesc' ? 'custom' : 'symbolAsc';
      else if (column === 'price') next = cur === 'priceDesc' ? 'priceAsc' : cur === 'priceAsc' ? 'custom' : 'priceDesc';
      else if (column === 'change') next = cur === 'changeDesc' ? 'changeAsc' : cur === 'changeAsc' ? 'custom' : 'changeDesc';
      this.setWatchlistSort(next);
    }

    cycleSignalSort(column) {
      const cur = this.signalSortMode;
      let next = 'timeDesc';
      if (column === 'symbol') next = cur === 'symbolAsc' ? 'symbolDesc' : cur === 'symbolDesc' ? 'timeDesc' : 'symbolAsc';
      else if (column === 'price') next = cur === 'priceDesc' ? 'priceAsc' : cur === 'priceAsc' ? 'timeDesc' : 'priceDesc';
      else if (column === 'change') next = cur === 'changeDesc' ? 'changeAsc' : cur === 'changeAsc' ? 'timeDesc' : 'changeDesc';
      else if (column === 'score') next = cur === 'scoreDesc' ? 'timeDesc' : 'scoreDesc';
      this.signalSortMode = next;
      this.emit('sidebar');
    }

    clearFlags(colorId = null) {
      if (!colorId) {
        this.symbolFlags = {};
        this.flaggedOrder = [];
      } else {
        for (const [k, v] of Object.entries(this.symbolFlags)) {
          if (v === colorId) delete this.symbolFlags[k];
        }
        this.flaggedOrder = this.flaggedOrder.filter(s => Boolean(this.symbolFlags[s]));
      }
      themesMod.writeJSON(this.storage, STORE_KEYS.symbolFlags, this.symbolFlags);
      themesMod.writeJSON(this.storage, STORE_KEYS.flaggedOrder, this.flaggedOrder);
      this.emit('sidebar');
    }

    toggleStarCustomWatchlist(id) {
      this.customWatchlists = this.customWatchlists.map(l => l.id === id ? { ...l, starred: !l.starred } : l);
      themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
      this.emit('sidebar');
    }

    addSymbolToCustomList(symbol, listId) {
      const norm = String(symbol || '').toUpperCase();
      this.customWatchlists = this.customWatchlists.map(l => {
        if (l.id !== listId) return l;
        const exists = l.symbols.includes(norm);
        return { ...l, symbols: exists ? l.symbols.filter(s => s !== norm) : [norm, ...l.symbols] };
      });
      themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
      this.emit('sidebar');
    }

    pinWatchlistSymbol(symbol) {
      const norm = String(symbol || '').toUpperCase();
      this.removedWatchlistSymbols.delete(norm);
      this.pinnedWatchlistSymbols = [norm, ...this.pinnedWatchlistSymbols.filter(s => s !== norm)];
      themesMod.writeJSON(this.storage, STORE_KEYS.removedSymbols, Array.from(this.removedWatchlistSymbols));
      themesMod.writeJSON(this.storage, STORE_KEYS.pinnedSymbols, this.pinnedWatchlistSymbols);
      this.showToast(`已置顶 ${shortSym(norm)}`);
      this.emit('sidebar');
    }

    setFlag(symbol, colorId) {
      const norm = String(symbol || '').toUpperCase();
      if (!colorId) {
        delete this.symbolFlags[norm];
        this.flaggedOrder = this.flaggedOrder.filter(s => s !== norm);
      } else {
        this.symbolFlags[norm] = colorId;
        if (!this.flaggedOrder.includes(norm)) this.flaggedOrder = [norm, ...this.flaggedOrder];
      }
      themesMod.writeJSON(this.storage, STORE_KEYS.symbolFlags, this.symbolFlags);
      themesMod.writeJSON(this.storage, STORE_KEYS.flaggedOrder, this.flaggedOrder);
      this.emit('sidebar');
    }

    toggleFlag(symbol) {
      const norm = String(symbol || '').toUpperCase();
      this.setFlag(norm, this.symbolFlags[norm] ? null : 'red');
    }

    createCustomList(name) {
      const trimmed = String(name || '').trim();
      if (!trimmed) return;
      const list = { id: `cl-${Date.now()}`, name: trimmed, symbols: [], starred: true };
      this.customWatchlists = [...this.customWatchlists, list];
      themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
      this.selectedSource = 'watchlist';
      this.activeCustomListId = list.id;
      this.showToast(`已创建列表「${trimmed}」`);
      this.emit('sidebar');
    }

    renameCustomList(id, name) {
      const trimmed = String(name || '').trim();
      if (!trimmed) return;
      this.customWatchlists = this.customWatchlists.map(l => l.id === id ? { ...l, name: trimmed } : l);
      themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
      this.emit('sidebar');
    }

    deleteCustomList(id) {
      this.customWatchlists = this.customWatchlists.filter(l => l.id !== id);
      if (this.activeCustomListId === id) this.activeCustomListId = null;
      themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
      this.emit('sidebar');
    }

    addSymbolToWatchlist(symbol) {
      const norm = String(symbol || '').toUpperCase();
      if (this.activeCustomWatchlist) {
        const cid = this.activeCustomListId;
        this.customWatchlists = this.customWatchlists.map(l =>
          l.id === cid && !l.symbols.includes(norm) ? { ...l, symbols: [norm, ...l.symbols] } : l
        );
        themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
        this.showToast(`已添加 ${shortSym(norm)} 到「${this.activeCustomWatchlist.name}」`);
      } else {
        this.removedWatchlistSymbols.delete(norm);
        this.pinnedWatchlistSymbols = [norm, ...this.pinnedWatchlistSymbols.filter(s => s !== norm)];
        themesMod.writeJSON(this.storage, STORE_KEYS.removedSymbols, Array.from(this.removedWatchlistSymbols));
        themesMod.writeJSON(this.storage, STORE_KEYS.pinnedSymbols, this.pinnedWatchlistSymbols);
        this.showToast(`已置顶 ${shortSym(norm)}`);
      }
      this.emit('sidebar');
    }

    removeWatchlistSymbol(symbol) {
      const norm = String(symbol || '').toUpperCase();
      if (this.selectedSource === 'flagged') { this.setFlag(norm, null); return; }
      if (this.activeCustomWatchlist) {
        const cid = this.activeCustomListId;
        this.customWatchlists = this.customWatchlists.map(l =>
          l.id === cid ? { ...l, symbols: l.symbols.filter(s => s !== norm) } : l
        );
        themesMod.writeJSON(this.storage, STORE_KEYS.customLists, this.customWatchlists);
      } else {
        this.removedWatchlistSymbols.add(norm);
        this.pinnedWatchlistSymbols = this.pinnedWatchlistSymbols.filter(s => s !== norm);
        themesMod.writeJSON(this.storage, STORE_KEYS.removedSymbols, Array.from(this.removedWatchlistSymbols));
        themesMod.writeJSON(this.storage, STORE_KEYS.pinnedSymbols, this.pinnedWatchlistSymbols);
      }
      this.emit('sidebar');
    }

    restoreAllWatchlist() {
      this.removedWatchlistSymbols.clear();
      this.pinnedWatchlistSymbols = [];
      this.watchlistSortMode = 'custom';
      themesMod.writeJSON(this.storage, STORE_KEYS.removedSymbols, []);
      themesMod.writeJSON(this.storage, STORE_KEYS.pinnedSymbols, []);
      this._setStr(STORE_KEYS.watchlistSort, 'custom');
      this.showToast('已恢复全部 OKX 永续列表');
      this.emit('sidebar');
    }

    setTimeWindow(source, winId) {
      this.signalTimeWindows = { ...this.signalTimeWindows, [source]: winId };
      themesMod.writeJSON(this.storage, STORE_KEYS.timeWindows, this.signalTimeWindows);
      this.emit('sidebar');
    }

    toggleDedupe(source) {
      this.dedupeSignalBySymbol = { ...this.dedupeSignalBySymbol, [source]: !this.dedupeSignalBySymbol[source] };
      themesMod.writeJSON(this.storage, STORE_KEYS.dedupe, this.dedupeSignalBySymbol);
      this.emit('sidebar');
    }

    toggleHideStocksInSignals() {
      this.hideStocksInSignals = !this.hideStocksInSignals;
      this._setStr(STORE_KEYS.hideStocksSignals, this.hideStocksInSignals ? '1' : '0');
      this.emit('sidebar');
    }

    dismissSignalItem(source, id) {
      this.hiddenSignalKeys.add(`${source}|${id}`);
      themesMod.writeJSON(this.storage, STORE_KEYS.hiddenSignals, Array.from(this.hiddenSignalKeys));
      this.emit('sidebar');
    }

    dismissAllVisibleSignals(source) {
      for (const item of this.filteredSignalsFor(source)) {
        this.hiddenSignalKeys.add(`${source}|${item.id || item.event_id}`);
      }
      themesMod.writeJSON(this.storage, STORE_KEYS.hiddenSignals, Array.from(this.hiddenSignalKeys));
      this.emit('sidebar');
    }

    restoreHiddenSignals(source) {
      const prefix = `${source}|`;
      for (const k of Array.from(this.hiddenSignalKeys)) {
        if (k.startsWith(prefix)) this.hiddenSignalKeys.delete(k);
      }
      themesMod.writeJSON(this.storage, STORE_KEYS.hiddenSignals, Array.from(this.hiddenSignalKeys));
      this.emit('sidebar');
    }

    stepActiveList(delta = 1) {
      if (this.selectedSource === 'watchlist' || this.selectedSource === 'flagged') {
        const list = this.selectedSource === 'watchlist' ? this.filteredWatchlist : this.filteredFlaggedSymbols;
        if (!list.length) return;
        const idx = list.indexOf(this.activeTab.symbol);
        const nextIdx = idx < 0 ? 0 : (idx + delta + list.length) % list.length;
        this.setSymbol(list[nextIdx]);
        return;
      }
      const rows = this.filteredSignalsFor(this.selectedSource);
      if (!rows.length) return;
      const curIdx = rows.findIndex(r => (r.event_id || r.id) === this.selectedEventId);
      const nextIdx = curIdx < 0 ? (delta > 0 ? 0 : rows.length - 1) : (curIdx + delta + rows.length) % rows.length;
      const item = rows[nextIdx];
      if (this.selectedSource === 'week') this.selectMonthOrWeekTouch(item, false);
      else if (this.selectedSource === 'cloud') this.selectCloudSignal(item);
      else if (this.selectedSource === 'trendline') this.selectTrendlineBreak(item);
    }

    // ---- Networking Layer (Zero 422 / Auto-Retry / Same-Origin) ----

    async _api(path, opts = {}) {
      const t0 = performance.now();
      const res = await fetch(path, { credentials: 'same-origin', cache: 'no-store', ...opts });
      const elapsed = Math.max(1, Math.round(performance.now() - t0));
      let data = null;
      try { data = await res.json(); } catch {}
      if (!res.ok) {
        const msg = typeof data?.detail === 'string' ? data.detail : `HTTP ${res.status}`;
        throw new Error(msg);
      }
      this.connectionLatencyMs = elapsed;
      this.connectionHealthy = true;
      return data;
    }

    async loadTabData(tab = this.activeTab) {
      const epoch = ++tab._fetchEpoch;
      tab.loading = true;
      this.emit('chart');
      const sym = tab.symbol, per = tab.period;

      try {
        const candleRes = await this._api(`/api/monday-fib/candles?symbol=${encodeURIComponent(sym)}&period=${encodeURIComponent(per)}&wait_ms=8000`);
        if (epoch !== tab._fetchEpoch) return;
        tab.candles = mergeCandles([], candleRes?.candles || []);
        tab.loading = false;
        this.recomputeTabIndicators(tab);
        this.emit('chart');
        if (tab.pendingFocusTime != null) this.emit('focus');

        // Immediately sync forming live candle right after snapshot so price matches Watchlist at t=0
        this.pollLiveCandle();

        // Parallel context fetch: NY Monday levels, weekly history, 4H trendlines, native 4H candles
        const nowMs = Date.now();
        const fromMs = nowMs - 240 * 86400_000;
        const [monLvl, wkLvls, tlLine, h4Res] = await Promise.allSettled([
          this._api(`/api/monday-fib/levels?symbol=${encodeURIComponent(sym)}`),
          this._api(`/api/monday-fib/weekly-levels?symbol=${encodeURIComponent(sym)}&from_ms=${fromMs}&to_ms=${nowMs}`),
          this._api(`/api/trendline-line?symbol=${encodeURIComponent(sym)}`),
          per === '4H' ? Promise.resolve({ candles: tab.candles }) : this._api(`/api/monday-fib/candles?symbol=${encodeURIComponent(sym)}&period=4H&wait_ms=6000`),
        ]);
        if (epoch !== tab._fetchEpoch) return;
        if (monLvl.status === 'fulfilled' && monLvl.value) tab.mondayLevels = monLvl.value;
        if (wkLvls.status === 'fulfilled' && Array.isArray(wkLvls.value?.weeks)) tab.historicalMondays = wkLvls.value.weeks;
        tab.monthRanges = [];
        if (tlLine.status === 'fulfilled' && tlLine.value?.line) tab.backendTrendline = tlLine.value.line;
        if (h4Res.status === 'fulfilled' && Array.isArray(h4Res.value?.candles)) {
          tab.h4Candles = mergeCandles([], h4Res.value.candles);
        }
        this.recomputeTabIndicators(tab);
        this.emit('chart');

        // Background 4H history warmup so V1.9 12H EMA50 (needs >=50 12H = 150 4H bars + history) & 4H trendlines are complete
        if (tab.h4Candles.length > 0 && tab.h4Candles.length < 480) {
          this._warmupH4History(tab, epoch);
        }

        if (this.overlayConfig.showOrderSignalV3) this.loadOrderSignalV3(tab);
        if (this.indicatorSettings.cloudV19.planTimeframe !== '12H' && this.indicatorSettings.cloudV19.planTimeframe !== '4H') {
          this.loadAuxCloudTimeframe(tab);
        }
      } catch (err) {
        if (epoch === tab._fetchEpoch) {
          tab.loading = false;
          this.emit('chart');
        }
      }
    }

    async _warmupH4History(tab, epoch) {
      const sym = tab.symbol;
      try {
        for (let pass = 0; pass < 2; pass++) {
          if (epoch !== tab._fetchEpoch || tab.symbol !== sym || !tab.h4Candles.length) return;
          const oldestMs = Math.round(tab.h4Candles[0].time * 1000);
          let older = [];
          try {
            const fh = await this._api(`/api/full-history/candles?symbol=${encodeURIComponent(sym)}&period=4H&before_ms=${oldestMs}&limit=400`);
            if (Array.isArray(fh?.candles) && fh.candles.length) older = fh.candles;
          } catch {}
          if (!older.length) {
            const hist = await this._api(`/api/monday-fib/history?symbol=${encodeURIComponent(sym)}&period=4H&before_ms=${oldestMs}&limit=300`);
            if (Array.isArray(hist?.candles)) older = hist.candles;
          }
          if (!older.length || epoch !== tab._fetchEpoch || tab.symbol !== sym) break;
          const prevLen = tab.h4Candles.length;
          tab.h4Candles = mergeCandles(tab.h4Candles, older);
          if (tab.h4Candles.length === prevLen) break;
          this.recomputeTabIndicators(tab);
          this.emit('chart');
          if (tab.h4Candles.length >= 600) break;
        }
      } catch {}
    }

    async loadAuxCloudTimeframe(tab = this.activeTab) {
      const tf = this.indicatorSettings.cloudV19.planTimeframe;
      if (tf !== '1H' && tf !== '15m') return;
      try {
        const res = await this._api(`/api/monday-fib/candles?symbol=${encodeURIComponent(tab.symbol)}&period=${encodeURIComponent(tf)}&wait_ms=6000`);
        if (tf === '1H') tab.h1Candles = mergeCandles([], res?.candles || []);
        if (tf === '15m') tab.m15Candles = mergeCandles([], res?.candles || []);
        this.recomputeTabIndicators(tab);
        this.emit('chart');
      } catch {}
    }

    async loadOrderSignalV3(tab = this.activeTab) {
      try {
        const s = this.indicatorSettings.orderSignalV3;
        const q = new URLSearchParams({
          symbol: tab.symbol,
          period: tab.period,
          ultra_short_filter_hours: String(s.ultraShortFilterHours || 24),
          vwap_mult: String(s.vwapMult || 1.28),
        });
        const res = await this._api('/api/order-signal-v3/overlay?' + q);
        if (res?.symbol === tab.symbol) {
          tab.orderSignalV3 = res;
          this.emit('chart');
        }
      } catch {}
    }

    async loadOlderHistory(tab = this.activeTab) {
      if (tab.loadingMore || tab.reachedOldest || !tab.candles.length || tab.replayPayload) return;
      tab.loadingMore = true;
      const sym = tab.symbol, per = tab.period;
      const oldestMs = Math.round(tab.candles[0].time * 1000);
      try {
        let older = [];
        try {
          const fh = await this._api(`/api/full-history/candles?symbol=${encodeURIComponent(sym)}&period=${encodeURIComponent(per)}&before_ms=${oldestMs}&limit=400`);
          if (Array.isArray(fh?.candles) && fh.candles.length) older = fh.candles;
        } catch {}
        if (!older.length) {
          const hist = await this._api(`/api/monday-fib/history?symbol=${encodeURIComponent(sym)}&period=${encodeURIComponent(per)}&before_ms=${oldestMs}&limit=300`);
          if (Array.isArray(hist?.candles)) older = hist.candles;
          if (hist?.state === 'exhausted') tab.reachedOldest = true;
        }
        if (tab.symbol === sym && tab.period === per) {
          const prevLen = tab.candles.length;
          tab.candles = mergeCandles(tab.candles, older);
          if (tab.candles.length === prevLen) tab.reachedOldest = true;
          this.recomputeTabIndicators(tab);
          this.emit('chart');
        }
      } catch {}
      tab.loadingMore = false;
    }

    _recordQuoteTick(symbol, nextPrice, changePct = null) {
      const sym = String(symbol || '').toUpperCase();
      const np = Number(nextPrice);
      if (!sym || !Number.isFinite(np) || np <= 0) return;
      const prev = this.quotesBySymbol[sym] || { symbol: sym };
      const prevLast = Number(prev.last);
      const now = Date.now();
      if (Number.isFinite(prevLast) && prevLast > 0 && Math.abs(np - prevLast) > prevLast * 1e-8) {
        this.priceTickDiff[sym] = { prevLast, dir: np > prevLast ? 1 : -1, at: now };
        this._scheduleTickDecay();
      }
      this.quotesBySymbol[sym] = {
        ...prev,
        last: String(np),
        ...(Number.isFinite(changePct) ? { change_24h_percent: changePct } : {}),
      };
    }

    _scheduleTickDecay() {
      if (this._tickDecayTimer) return;
      this._tickDecayTimer = setTimeout(() => {
        this._tickDecayTimer = null;
        const now = Date.now();
        let anyActive = false;
        let prunedAny = false;
        for (const [k, v] of Object.entries(this.priceTickDiff)) {
          if (!v || (now - v.at) >= 1400) {
            delete this.priceTickDiff[k];
            prunedAny = true;
          } else {
            anyActive = true;
          }
        }
        if (prunedAny) this.emit('ticker');
        if (anyActive) this._scheduleTickDecay();
      }, 450);
    }

    async pollLiveCandle() {
      const tab = this.activeTab;
      if (!tab || !tab.candles.length || tab.replayPayload || tab.barReplayActive) return;
      const sym = tab.symbol, per = tab.period;
      try {
        const res = await this._api(`/api/monday-fib/live-candles?symbol=${encodeURIComponent(sym)}&period=${encodeURIComponent(per)}&limit=4`);
        if (tab.symbol !== sym || tab.period !== per) return;
        const incoming = [];
        if (Array.isArray(res?.closed_candles)) incoming.push(...res.closed_candles);
        if (res?.forming_candle && typeof res.forming_candle === 'object') incoming.push(res.forming_candle);
        if (!incoming.length && Array.isArray(res?.candles)) incoming.push(...res.candles);
        if (incoming.length) {
          tab.candles = mergeCandles(tab.candles, incoming);
          const last = tab.candles[tab.candles.length - 1];
          if (last) this._recordQuoteTick(sym, last.close);
          this.recomputeTabIndicators(tab);
          this.emit('chart');
          this.emit('ticker');
        }
      } catch {}
    }

    // ---- Real-Time OKX Public WebSocket (Business Candles + Public Tickers, auto-fallback to local polling) ----

    connectOkxWebSockets() {
      if (typeof WebSocket === 'undefined') {
        this.wsState = 'fallback';
        return;
      }
      this._connectCandleWs(0);
      this._connectTickerWs(0);
    }

    _connectCandleWs(hostIdx = 0) {
      if (!this._running || typeof WebSocket === 'undefined') return;
      const hosts = ['wss://ws.okx.com:8443/ws/v5/business', 'wss://wsaws.okx.com:8443/ws/v5/business'];
      const url = hosts[hostIdx % hosts.length];
      try { if (this._ws) { this._ws.onclose = null; this._ws.close(); } } catch {}
      try {
        const ws = new WebSocket(url);
        this._ws = ws;
        ws.onopen = () => {
          this.wsState = 'live';
          this._wsSubscribedCandle = null;
          this._syncCandleWsSubscription();
          clearInterval(this._wsPingTimer);
          this._wsPingTimer = setInterval(() => {
            if (ws.readyState === 1) { try { ws.send('ping'); } catch {} }
          }, 22000);
          this.emit('status');
        };
        ws.onmessage = (ev) => {
          if (ev.data === 'pong') return;
          try {
            const msg = JSON.parse(ev.data);
            if (!msg?.arg?.channel || !Array.isArray(msg.data) || !msg.data.length) return;
            const tab = this.activeTab;
            if (!tab || tab.replayPayload || tab.barReplayActive) return;
            const ch = msg.arg.channel;
            const inst = String(msg.arg.instId || '').toUpperCase();
            if (inst !== tab.symbol || ch !== `candle${tab.period}`) return;
            const parsed = [];
            for (const row of msg.data) {
              if (!Array.isArray(row) || row.length < 6) continue;
              const t = Number(row[0]);
              const o = Number(row[1]), h = Number(row[2]), l = Number(row[3]), c = Number(row[4]), v = Number(row[5]);
              if (!Number.isFinite(t) || !Number.isFinite(c) || c <= 0) continue;
              parsed.push({ time: t > 1e12 ? Math.floor(t / 1000) : Math.floor(t), open: o, high: h, low: l, close: c, volume: Number.isFinite(v) ? v : 0, confirmed: String(row[8] || '0') === '1' });
            }
            if (!parsed.length) return;
            tab.candles = mergeCandles(tab.candles, parsed);
            const last = tab.candles[tab.candles.length - 1];
            if (last) this._recordQuoteTick(inst, last.close);
            this.recomputeTabIndicators(tab);
            this.emit('chart');
            this.emit('ticker');
          } catch {}
        };
        ws.onerror = () => {
          this.wsState = 'fallback';
          this.emit('status');
        };
        ws.onclose = () => {
          clearInterval(this._wsPingTimer);
          this._wsPingTimer = null;
          this._wsSubscribedCandle = null;
          if (!this._running) return;
          this.wsState = 'fallback';
          this.emit('status');
          clearTimeout(this._wsReconnectTimer);
          this._wsReconnectTimer = setTimeout(() => this._connectCandleWs(hostIdx + 1), 6000);
        };
      } catch {
        this.wsState = 'fallback';
      }
    }

    _syncCandleWsSubscription() {
      const ws = this._ws;
      if (!ws || ws.readyState !== 1) return;
      const tab = this.activeTab;
      if (!tab || tab.replayPayload) return;
      const next = { channel: `candle${tab.period}`, instId: tab.symbol };
      const prev = this._wsSubscribedCandle;
      if (prev && prev.channel === next.channel && prev.instId === next.instId) return;
      try {
        if (prev) ws.send(JSON.stringify({ op: 'unsubscribe', args: [prev] }));
        ws.send(JSON.stringify({ op: 'subscribe', args: [next] }));
        this._wsSubscribedCandle = next;
      } catch {}
    }

    _connectTickerWs(hostIdx = 0) {
      if (!this._running || typeof WebSocket === 'undefined') return;
      const hosts = ['wss://ws.okx.com:8443/ws/v5/public', 'wss://wsaws.okx.com:8443/ws/v5/public'];
      const url = hosts[hostIdx % hosts.length];
      try { if (this._tickerWs) { this._tickerWs.onclose = null; this._tickerWs.close(); } } catch {}
      try {
        const ws = new WebSocket(url);
        this._tickerWs = ws;
        ws.onopen = () => {
          this._wsSubscribedTickers.clear();
          this._syncTickerWsSubscriptions();
          clearInterval(this._tickerWsPing);
          this._tickerWsPing = setInterval(() => {
            if (ws.readyState === 1) { try { ws.send('ping'); } catch {} }
          }, 22000);
        };
        ws.onmessage = (ev) => {
          if (ev.data === 'pong') return;
          try {
            const msg = JSON.parse(ev.data);
            if (msg?.arg?.channel !== 'tickers' || !Array.isArray(msg.data)) return;
            for (const row of msg.data) {
              const sym = String(row.instId || '').toUpperCase();
              const last = Number(row.last);
              const open24 = Number(row.open24h);
              if (!sym || !Number.isFinite(last) || last <= 0) continue;
              const chg = (Number.isFinite(open24) && open24 > 0) ? ((last / open24) - 1) * 100 : null;
              this._recordQuoteTick(sym, last, chg);
              this._wsPendingTickerSyms.add(sym);
            }
            if (!this._wsTickerFlushTimer && this._wsPendingTickerSyms.size) {
              this._wsTickerFlushTimer = setTimeout(() => {
                this._wsTickerFlushTimer = null;
                this._wsPendingTickerSyms.clear();
                this.emit('ticker');
              }, 160);
            }
          } catch {}
        };
        ws.onclose = () => {
          clearInterval(this._tickerWsPing);
          this._tickerWsPing = null;
          if (!this._running) return;
          clearTimeout(this._tickerWsReconnect);
          this._tickerWsReconnect = setTimeout(() => this._connectTickerWs(hostIdx + 1), 8000);
        };
      } catch {}
    }

    _syncTickerWsSubscriptions() {
      const ws = this._tickerWs;
      if (!ws || ws.readyState !== 1) return;
      const desired = new Set();
      if (this.activeTab?.symbol) desired.add(this.activeTab.symbol);
      for (const s of this.flaggedOrder.slice(0, 15)) desired.add(s);
      for (const s of this.allUniverseSymbols.slice(0, 45)) desired.add(s);
      const toSub = [];
      for (const s of desired) {
        if (!this._wsSubscribedTickers.has(s)) {
          toSub.push({ channel: 'tickers', instId: s });
          this._wsSubscribedTickers.add(s);
        }
      }
      if (toSub.length) {
        try { ws.send(JSON.stringify({ op: 'subscribe', args: toSub })); } catch {}
      }
    }

    async refreshCatalogAndScreener() {
      const [symRes, scrRes] = await Promise.allSettled([
        this._api('/api/research/paper-desk/symbols'),
        this._api('/api/watchlist-screener?days=3'),
      ]);
      const hadCatalog = this.catalogSymbols.length > 0;
      if (symRes.status === 'fulfilled' && Array.isArray(symRes.value?.symbols)) {
        this.catalogSymbols = symRes.value.symbols;
        for (const r of this.catalogSymbols) {
          const prev = this.quotesBySymbol[r.symbol] || {};
          const nextLast = Number(r.last);
          if (hadCatalog && this.wsState !== 'live' && Number.isFinite(nextLast) && nextLast > 0) {
            this._recordQuoteTick(r.symbol, nextLast);
          }
          this.quotesBySymbol[r.symbol] = {
            ...prev,
            ...r,
            volume_usdt_24h: r.volume_usdt_24h ?? prev.volume_usdt_24h,
            last: (this.wsState === 'live' && prev.last) ? prev.last : (r.last ?? prev.last),
            change_24h_percent: (this.wsState === 'live' && prev.change_24h_percent != null) ? prev.change_24h_percent : (r.change_24h_percent ?? prev.change_24h_percent),
          };
        }
        this._syncTickerWsSubscriptions();
      }
      if (scrRes.status === 'fulfilled' && scrRes.value?.items) {
        this.screenerItems = scrRes.value.items;
        this.screenerCoverage = scrRes.value.coverage || null;
      }
      // First load or screener change rebuilds sidebar; subsequent quiet catalog refreshes use lightweight ticker update when watchlist is active
      this.emit(hadCatalog && this.selectedSource === 'watchlist' && !this.watchlistFilter.activeCount ? 'ticker' : 'sidebar');
    }

    async refreshSignalFeeds() {
      const [wk, cl, tl, sa] = await Promise.allSettled([
        this._api('/api/touch-reclaims?kind=monday&days=5&limit=1000'),
        this._api('/api/cloud-signals?limit=300'),
        this._api('/api/trendline-breaks?limit=400'),
        this._api('/api/spike-alerts'),
      ]);
      if (wk.status === 'fulfilled' && Array.isArray(wk.value?.items)) this.weekTouches = wk.value.items;
      this.monthTouches = [];
      if (cl.status === 'fulfilled' && Array.isArray(cl.value?.items)) {
        const prevLen = this.cloudSignals.length;
        const prevFirst = this.cloudSignals[0]?.id;
        this.cloudSignals = cl.value.items;
        if (this.cloudSignals.length !== prevLen || this.cloudSignals[0]?.id !== prevFirst) {
          for (const tab of this.tabs) this.recomputeTabIndicators(tab);
          this.emit('chart');
        }
      }
      if (tl.status === 'fulfilled' && Array.isArray(tl.value?.items)) this.trendlineBreaks = tl.value.items;
      if (sa.status === 'fulfilled' && Array.isArray(sa.value?.alerts)) this.spikeAlerts = sa.value.alerts;
      this.emit('sidebar');
    }

    _applyAlertRulesSnapshot(d) {
      if (!d || typeof d !== 'object') return;
      if (Array.isArray(d.rules)) this.alertRules = d.rules;
      if (d.channels) this.alertChannels = d.channels;
      if (Number.isFinite(Number(d.watchlist_count))) this.alertWatchlistCount = Number(d.watchlist_count);
      if (Array.isArray(d.custom_alerts)) this.customConditionAlerts = d.custom_alerts;
      if (Array.isArray(d.recent_triggers)) this.alertTriggerLogs = d.recent_triggers;
      else if (Array.isArray(d.triggers)) this.alertTriggerLogs = d.triggers;
    }

    _applyPriceAlertsSnapshot(d) {
      if (!d || typeof d !== 'object') return;
      if (Array.isArray(d.items)) this.priceAlerts = d.items;
      else if (Array.isArray(d.alerts)) this.priceAlerts = d.alerts;
    }

    async refreshAlertsAndRules() {
      const [rulesRes, priceRes] = await Promise.allSettled([
        this._api('/api/alert-rules'),
        this._api('/api/price-alerts'),
      ]);
      if (rulesRes.status === 'fulfilled' && rulesRes.value) this._applyAlertRulesSnapshot(rulesRes.value);
      if (priceRes.status === 'fulfilled' && priceRes.value) this._applyPriceAlertsSnapshot(priceRes.value);
      this.emit('alarms');
      this.emit('chart');
    }

    async updateAlertRule(ruleId, { enabled = null, params = null } = {}) {
      const body = {};
      if (enabled !== null && enabled !== undefined) body.enabled = Boolean(enabled);
      if (params !== null && params !== undefined) body.params = params;
      const res = await this._api(`/api/alert-rules/${encodeURIComponent(ruleId)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      this._applyAlertRulesSnapshot(res);
      this.emit('alarms');
      return res;
    }

    async syncWatchlistToServer() {
      const syms = (this.activeCustomWatchlist?.symbols?.length
        ? this.activeCustomWatchlist.symbols
        : (this.flaggedOrder.length ? [...new Set([...this.flaggedOrder, ...this.allUniverseSymbols.slice(0, 50)])] : this.allUniverseSymbols)
      ).slice(0, 50);
      const res = await this._api('/api/alert-rules/watchlist', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbols: syms }),
      });
      this._applyAlertRulesSnapshot(res);
      this.showToast(`已同步 ${syms.length} 个自选合约到后端监控`);
      this.emit('alarms');
      return res;
    }

    async createPriceAlert({ symbol, target_price, reference_price = null, direction, note = '' }) {
      const payload = { symbol, target_price: Number(target_price), direction, note: String(note || '') };
      if (Number.isFinite(Number(reference_price)) && Number(reference_price) > 0) {
        payload.reference_price = Number(reference_price);
      }
      const res = await this._api('/api/price-alerts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      this._applyPriceAlertsSnapshot(res);
      this.showToast(`已添加 ${shortSym(symbol)} 价格提醒`);
      this.emit('alarms');
      this.emit('chart');
    }

    async updatePriceAlert(id, targetPrice) {
      const existing = this.priceAlerts.find(a => a.id === id);
      const res = await this._api(`/api/price-alerts/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_price: Number(targetPrice), note: existing?.note || '' }),
      });
      this._applyPriceAlertsSnapshot(res);
      this.showToast(`已更新提醒价至 ${Number(targetPrice).toPrecision(6)}`);
      this.emit('alarms');
      this.emit('chart');
    }

    async deletePriceAlert(id) {
      const res = await this._api(`/api/price-alerts/${encodeURIComponent(id)}`, { method: 'DELETE' });
      this._applyPriceAlertsSnapshot(res);
      this.emit('alarms');
      this.emit('chart');
    }

    async createCustomConditionAlert(payload) {
      const body = {
        kind: payload.kind || 'fanshen',
        target_scope: payload.target_scope || 'symbol',
        symbol: payload.target_scope === 'symbol' ? String(payload.symbol || '') : '',
        timeframes: Array.isArray(payload.timeframes) && payload.timeframes.length ? payload.timeframes : ['1H'],
        boundary: payload.boundary || 'week_1618',
        direction: payload.direction || 'both',
        min_turnover_musd: Number(payload.min_turnover_musd || 0),
        note: String(payload.note || ''),
      };
      if (Array.isArray(payload.signals) && payload.signals.length) body.signals = payload.signals;
      const res = await this._api('/api/alert-rules/custom', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      this._applyAlertRulesSnapshot(res);
      this.showToast('已创建条件报警');
      this.emit('alarms');
    }

    async toggleCustomConditionAlert(id, enabled) {
      const res = await this._api(`/api/alert-rules/custom/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: Boolean(enabled) }),
      });
      this._applyAlertRulesSnapshot(res);
      this.emit('alarms');
    }

    async deleteCustomConditionAlert(id) {
      const res = await this._api(`/api/alert-rules/custom/${encodeURIComponent(id)}`, { method: 'DELETE' });
      this._applyAlertRulesSnapshot(res);
      this.emit('alarms');
    }

    async clearAlertTriggerHistory(category = 'all', keepHours = null) {
      const q = new URLSearchParams({ category });
      if (keepHours != null) q.set('keep_hours', String(keepHours));
      const res = await this._api('/api/alert-rules/triggers?' + q, { method: 'DELETE' });
      this._applyAlertRulesSnapshot(res);
      this.showToast('已清空报警历史记录');
      this.emit('alarms');
    }

    async deleteAlertTriggerItem(itemId) {
      const res = await this._api(`/api/alert-rules/triggers/${encodeURIComponent(itemId)}`, { method: 'DELETE' });
      this._applyAlertRulesSnapshot(res);
      this.emit('alarms');
    }

    // ---- Paper & Booklet Data ----

    selectPaperTrack(track) {
      if (!track || this.selectedPaperTrack === track) return;
      this.selectedPaperTrack = track;
      this.emit('paper');
      this.refreshPaper(track);
      if (this.activeDockTab === 'booklet') this.loadBookletAndBacktest(track);
    }

    async refreshPaper(track = this.selectedPaperTrack) {
      try {
        const trackMeta = STRATEGY_TRACKS.find(t => t.key === track);
        const queryTrack = trackMeta?.historyApi ? track : 'spike';
        const snap = await this._api(`/api/monday-reclaim-paper?compact=true&track=${encodeURIComponent(queryTrack)}`);
        this.paperSnapshot = snap;
        // Merge tracks preserving previously fetched detailed closed arrays for non-active tracks
        const nextTracks = { ...this.paperTracks };
        for (const [k, v] of Object.entries(snap?.tracks || {})) {
          const prev = nextTracks[k] || {};
          nextTracks[k] = {
            ...prev,
            ...v,
            closed: (Array.isArray(v.closed) && v.closed.length) ? v.closed : (k === queryTrack ? (v.closed || []) : (prev.closed || [])),
            funded_closed: (Array.isArray(v.funded_closed) && v.funded_closed.length) ? v.funded_closed : (k === queryTrack ? (v.funded_closed || []) : (prev.funded_closed || [])),
          };
        }
        this.paperTracks = nextTracks;
        // Also fetch static forward snapshots for cloud-v17 / breadth-ema20
        const [c17, b20] = await Promise.allSettled([
          this._api('/static/strategy-booklet/live-cloud-v17-forward.json'),
          this._api('/static/strategy-booklet/breadth-ema20-forward.json'),
        ]);
        if (c17.status === 'fulfilled' && c17.value?.account) {
          const acct = c17.value.account;
          this.paperTracks['live-cloud-v17'] = {
            rule: 'live-cloud-v17', equity: acct.equity, start_equity: acct.start_equity,
            open: (c17.value.positions || []).filter(p => p.status !== 'closed').map(p => ({ ...p, taken: 1, notional: p.initial_notional_usdt || 100, entry: p.entry_price, fill_ms: p.entry_ms })),
            closed: (c17.value.recent_trades || []).filter(p => p.status === 'closed').map(p => ({ ...p, taken: 1, notional: p.initial_notional_usdt || 100, entry: p.entry_price, exit_price: p.exit_price, fill_ms: p.entry_ms, pnl: p.realized_pnl })),
          };
        }
        if (b20.status === 'fulfilled' && b20.value?.account) {
          const acct = b20.value.account;
          const pos = acct.recent_positions || [];
          this.paperTracks['breadth-ema20'] = {
            rule: 'breadth-ema20', equity: acct.equity, start_equity: acct.start_equity || 1000,
            open: pos.filter(p => p.exit_ms == null).map(p => ({ ...p, symbol: `${String(p.symbol || 'BTC').replace(/USDT$/, '')}-USDT-SWAP`, taken: 1, notional: 100, side: 1, fill_ms: p.entry_ms })),
            closed: pos.filter(p => p.exit_ms != null).map(p => ({ ...p, symbol: `${String(p.symbol || 'BTC').replace(/USDT$/, '')}-USDT-SWAP`, taken: 1, notional: 100, side: 1, fill_ms: p.entry_ms, exit_price: p.exit })),
          };
        }
        this.emit('paper');
        this.emit('chart');
      } catch {}
    }

    async loadMorePaperClosed(track = this.selectedPaperTrack) {
      const meta = STRATEGY_TRACKS.find(t => t.key === track);
      if (!meta || !meta.historyApi) return;
      const cur = this.paperExtraClosed[track] || { rows: [], total: 0, hasMore: true, loading: false };
      if (cur.loading) return;
      cur.loading = true;
      this.paperExtraClosed[track] = cur;
      this.emit('paper');
      try {
        const scope = this.showUnfundedPaper ? 'all' : 'funded';
        const q = new URLSearchParams({ track, tab: 'closed', scope, sort: 'time_desc', offset: String(cur.rows.length), limit: '50' });
        const page = await this._api('/api/monday-reclaim-paper/history?' + q);
        const merged = Array.from(new Map([...cur.rows, ...(page.rows || [])].map(r => [r.id, r])).values());
        this.paperExtraClosed[track] = { rows: merged, total: page.total || merged.length, hasMore: Boolean(page.has_more), loading: false };
      } catch {
        cur.loading = false;
      }
      this.emit('paper');
    }

    paperOverlaysFor(symbol) {
      const tr = this.paperTracks[this.selectedPaperTrack];
      if (!tr) return [];
      const norm = String(symbol || '').toUpperCase();
      const rows = [...(tr.open || []), ...(tr.funded_closed || []), ...(tr.closed || []), ...(this.paperExtraClosed[this.selectedPaperTrack]?.rows || [])];
      const byId = new Map();
      for (const p of rows) {
        if (p && String(p.symbol || '').toUpperCase() === norm && Number(p.entry) > 0 && Number(p.fill_ms) > 0) {
          byId.set(p.id ?? `${p.symbol}-${p.fill_ms}`, p);
        }
      }
      return Array.from(byId.values()).map(p => ({
        id: p.id, symbol: p.symbol, side: Number(p.side || 1),
        entry: Number(p.entry), entryTime: Number(p.fill_ms) / 1000,
        exitPrice: Number(p.exit_price) > 0 ? Number(p.exit_price) : null,
        exitTime: Number(p.exit_ms) > 0 ? Number(p.exit_ms) / 1000 : null,
        pnl: Number.isFinite(Number(p.pnl)) ? Number(p.pnl) : null,
        isSelected: this.selectedPaperPositionId === p.id,
      }));
    }

    async loadBookletAndBacktest(track = this.selectedPaperTrack) {
      this.selectedPaperTrack = track;
      const tasks = [];
      if (!this.bookletResearch) {
        tasks.push(this._api('/static/strategy-booklet/research.json').then(r => { this.bookletResearch = r; }).catch(() => {}));
      }
      if (!this.bookletHistory[track]) {
        tasks.push(this._api(`/static/strategy-booklet/${encodeURIComponent(track)}-history.json`).then(h => { this.bookletHistory[track] = h; }).catch(() => {}));
      }
      const cur = this.backtestPages[track];
      if (!cur || !cur.rows?.length) {
        this.backtestPages[track] = { rows: [], total: 0, loading: true };
        this.emit('paper');
        tasks.push(
          this._api(`/api/strategy-backtest?track=${encodeURIComponent(track)}&limit=100&offset=0`)
            .then(res => {
              this.backtestPages[track] = { rows: res?.rows || res?.trades || [], total: res?.total || 0, meta: res?.meta || null, loading: false };
            })
            .catch(() => {
              this.backtestPages[track] = { rows: [], total: 0, loading: false };
            })
        );
      }
      await Promise.allSettled(tasks);
      this.emit('paper');
    }

    async openBacktestTradeReplay(track, tradeRow, bar = null) {
      const tab = this.activeTab;
      const tradeId = tradeRow?.id ?? tradeRow?.trade_id;
      if (tradeId == null) {
        this.showToast('缺少历史单编号');
        return;
      }
      tab.loading = true;
      this.emit('chart');
      try {
        const q = new URLSearchParams({ track: String(track), trade: String(tradeId) });
        if (bar) q.set('bar', String(bar));
        const res = await this._api('/api/strategy-backtest/candles?' + q);
        const candles = mergeCandles([], res?.candles || []);
        const bt = res?.backtestTrade || tradeRow || {};
        const fills = bt.fills || {};
        tab.symbol = res?.symbol || bt.symbol || tab.symbol;
        tab.period = res?.bar || bar || '15m';
        const entryMs = Number(fills.entry_start_ms ?? bt.entry_ms ?? 0);
        const exitMs = Number(fills.exit_end_ms ?? bt.exit_ms ?? 0);
        const entryPrice = Number(fills.entry_price ?? bt.entry ?? NaN);
        const exitPrice = Number(fills.exit_price ?? bt.exit ?? NaN);
        tab.replayPayload = {
          track, tradeId, tradeRow: bt, bar: tab.period, candles,
          side: Number(bt.side ?? 1),
          entry: Number.isFinite(entryPrice) ? entryPrice : null,
          stop: Number.isFinite(Number(bt.stop)) ? Number(bt.stop) : null,
          target: Number.isFinite(Number(bt.target)) ? Number(bt.target) : null,
          exit: Number.isFinite(exitPrice) ? exitPrice : null,
          entry_ms: entryMs || null,
          exit_ms: exitMs || null,
          pnl: Number.isFinite(Number(bt.pnl)) ? Number(bt.pnl) : null,
          return_pct: Number.isFinite(Number(bt.return_pct)) ? Number(bt.return_pct) : null,
          weekly_ranges: res?.weekly_ranges || [],
          source: res?.source || 'Binance',
          title: `${track} #${tradeId} · ${shortSym(tab.symbol)}`,
        };
        tab.pendingFocusTime = entryMs > 0 ? entryMs / 1000 : null;
        tab.loading = false;
        this.recomputeTabIndicators(tab);
        this.emit('tabs');
        this.emit('chart');
        if (tab.pendingFocusTime != null) this.emit('focus');
      } catch (err) {
        tab.loading = false;
        this.showToast(`回放加载失败：${err.message}`);
        this.emit('chart');
      }
    }

    exitStrategyReplay() {
      const tab = this.activeTab;
      tab.replayPayload = null;
      this.exitBarReplay(tab, true);
      this._syncCandleWsSubscription();
      this.loadTabData(tab);
      this.emit('tabs');
      this.emit('chart');
    }

    // ---- Global Spike Alarm SSE + Notification Profile ----

    connectSpikeAlertStream() {
      if (typeof EventSource === 'undefined') return;
      if (this._sse) { try { this._sse.close(); } catch {} }
      this.sseState = 'connecting';
      this.emit('alarms');
      const es = new EventSource('/api/spike-alerts/stream');
      this._sse = es;
      es.onopen = () => { this.sseState = 'live'; this.emit('alarms'); };
      es.onerror = () => { this.sseState = 'reconnecting'; this.emit('alarms'); };
      es.onmessage = (ev) => {
        try {
          const payload = JSON.parse(ev.data);
          const active = Array.isArray(payload?.active) ? payload.active : (payload?.alert ? [payload.alert] : []);
          this.activeGlobalAlerts = active;
          const unacked = active.filter(a => !a.ack_ms && !this.globalAlarmDismissedIds.has(a.id));
          if (unacked.length) {
            this.globalAlarmOverlayOpen = true;
            if (this.alarmSoundEnabled) this._playBeep();
          }
          this.emit('alarms');
        } catch {}
      };
    }

    async ackGlobalAlert(id) {
      this.globalAlarmDismissedIds.add(id);
      this.globalAlarmOverlayOpen = false;
      this.emit('alarms');
      try {
        await this._api(`/api/spike-alerts/${encodeURIComponent(id)}/ack`, {
          method: 'POST',
          headers: { 'x-spike-action': 'ack-spike-alert' },
        });
      } catch {}
    }

    async triggerTestGlobalAlert() {
      try {
        const res = await this._api('/api/spike-alerts/test', {
          method: 'POST',
          headers: { 'x-spike-action': 'test-spike-alert' },
        });
        if (res?.alert) {
          this.activeGlobalAlerts = [res.alert];
          this.globalAlarmOverlayOpen = true;
          if (this.alarmSoundEnabled) this._playBeep();
          this.emit('alarms');
        }
      } catch (err) {
        // Fallback local preview so user always sees the full-screen alarm design
        this.activeGlobalAlerts = [{
          id: -Date.now(), side: 'lower', trigger_n: 38, n: 44,
          first_ms: Date.now() - 180_000, last_ms: Date.now(), test: true,
          symbols: ['BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP', 'DOGE-USDT-SWAP', 'SUI-USDT-SWAP'],
        }];
        this.globalAlarmOverlayOpen = true;
        if (this.alarmSoundEnabled) this._playBeep();
        this.emit('alarms');
      }
    }

    _playBeep() {
      try {
        const AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        const ac = new AC();
        const osc = ac.createOscillator();
        const gain = ac.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(880, ac.currentTime);
        gain.gain.setValueAtTime(0.08, ac.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, ac.currentTime + 0.35);
        osc.connect(gain); gain.connect(ac.destination);
        osc.start(); osc.stop(ac.currentTime + 0.36);
      } catch {}
    }

    saveNotifyProfile(next) {
      this.notifyProfile = { ...DEFAULT_NOTIFY_PROFILE, ...next };
      themesMod.writeJSON(this.storage, STORE_KEYS.notifyProfile, this.notifyProfile);
      this.showToast('已保存个人通知配置');
      this.emit('alarms');
    }

    async sendTestCustomNotification(profile) {
      const notes = [];
      const prefix = (profile.displayName || '').trim();
      const title = prefix ? `[${prefix}] SPIKE 测试通知` : 'SPIKE 测试通知';
      const body = `网页终端通知通道测试 (${new Date().toLocaleTimeString('zh-CN', { hour12: false })})`;
      if (profile.customBarkEnabled && profile.barkURL?.trim()) {
        try {
          const base = profile.barkURL.trim().endsWith('/') ? profile.barkURL.trim() : profile.barkURL.trim() + '/';
          await fetch(`${base}${encodeURIComponent(title)}/${encodeURIComponent(body)}`, { mode: 'no-cors' });
          notes.push('Bark 已发出测试请求');
        } catch { notes.push('Bark 请求失败'); }
      }
      if (profile.customTelegramEnabled && profile.telegramBotToken?.trim() && profile.telegramChatId?.trim()) {
        try {
          const r = await fetch(`https://api.telegram.org/bot${encodeURIComponent(profile.telegramBotToken.trim())}/sendMessage`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ chat_id: profile.telegramChatId.trim(), text: `${title}\n${body}` }),
          });
          notes.push(r.ok ? 'Telegram 发送成功' : `Telegram 失败 (${r.status})`);
        } catch { notes.push('Telegram 请求失败（可能受网络/代理限制）'); }
      }
      return notes.length ? notes.join(' · ') : '请先开启并填写至少一个自定义通知通道';
    }

    // ---- Lifecycle Start / Stop ----

    start() {
      if (this._running) return;
      this._running = true;
      this.refreshCatalogAndScreener();
      this.loadTabData(this.activeTab);
      this.refreshSignalFeeds();
      this.refreshAlertsAndRules();
      this.refreshPaper();
      this.connectSpikeAlertStream();
      this.connectOkxWebSockets();

      this._timers = [
        setInterval(() => {
          if (!document.hidden && this.wsState !== 'live') this.pollLiveCandle();
        }, 3500),
        setInterval(() => {
          if (!document.hidden && this.wsState === 'live') this.pollLiveCandle();
        }, 15000),
        setInterval(() => { if (!document.hidden) this.refreshCatalogAndScreener(); }, 15000),
        setInterval(() => { if (!document.hidden) this.refreshSignalFeeds(); }, 30000),
        setInterval(() => { if (!document.hidden) this.refreshAlertsAndRules(); }, 25000),
        setInterval(() => { if (!document.hidden) this.refreshPaper(); }, 20000),
      ];
    }

    stop() {
      this._running = false;
      for (const t of this._timers) clearInterval(t);
      this._timers = [];
      clearInterval(this._replayTimer);
      clearInterval(this._wsPingTimer);
      clearInterval(this._tickerWsPing);
      clearTimeout(this._wsReconnectTimer);
      clearTimeout(this._tickerWsReconnect);
      clearTimeout(this._wsTickerFlushTimer);
      clearTimeout(this._tickDecayTimer);
      if (this._sse) { try { this._sse.close(); } catch {} this._sse = null; }
      if (this._ws) { try { this._ws.onclose = null; this._ws.close(); } catch {} this._ws = null; }
      if (this._tickerWs) { try { this._tickerWs.onclose = null; this._tickerWs.close(); } catch {} this._tickerWs = null; }
    }
  }

  const api = {
    PERIODS, PERIOD_LABELS, FLAG_COLORS, SIGNAL_SOURCES, WATCHLIST_SORTS, SIGNAL_SORTS,
    TIME_WINDOWS, DEFAULT_TIME_WINDOWS, STRATEGY_TRACKS, DEFAULT_WATCHLIST_FILTER,
    DEFAULT_NOTIFY_PROFILE, shortSym, trendlineLevelAt, trendlineDistancePct,
    countActiveWatchlistFilters, matchesWatchlistFilter, rankWatchlistSymbols,
    rankSymbolSearch, filterSignalItems, SpikeTerminalStore,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else window.SpikeTerminalStore = api;
})();
