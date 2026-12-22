/* Sidebar & Mobile Panels Renderer for SPIKE Unified Web Terminal (1:1 macOS SpikeDesktop refinement).
 * Zero guessed API fields: strictly bound to real /api/alert-rules, /api/price-alerts, /api/touch-reclaims,
 * /api/cloud-signals, /api/trendline-breaks, /api/monday-reclaim-paper, /api/strategy-backtest,
 * /static/strategy-booklet/research.json & {track}-history.json. */
(() => {
  'use strict';

  const storeMod = window.SpikeTerminalStore;
  const canvasMod = window.SpikeTerminalCanvas;
  const {
    FLAG_COLORS, SIGNAL_SOURCES, TIME_WINDOWS, DEFAULT_TIME_WINDOWS,
    STRATEGY_TRACKS, shortSym, countActiveWatchlistFilters, trendlineDistancePct,
  } = storeMod;
  const { formatPrice } = canvasMod;

  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));

  const bjShort = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });

  const bjClock = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  });

  function fmtTime(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n <= 0) return '—';
    return bjShort.format(n > 1e11 ? n : n * 1000);
  }

  function fmtClock(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n <= 0) return '';
    return bjClock.format(n > 1e11 ? n : n * 1000);
  }

  function coinAvatarHTML(symbol, cls = '') {
    const base = shortSym(symbol);
    const label = base.slice(0, 3);
    let imgUrl = '';
    try {
      if (window.SpikeCoinIcons?.url) imgUrl = window.SpikeCoinIcons.url(symbol) || '';
    } catch {}
    if (imgUrl) {
      return `<span class="st-coin-avatar ${cls}">${esc(label)}<img src="${esc(imgUrl)}" alt="" loading="lazy" onerror="this.remove()"></span>`;
    }
    return `<span class="st-coin-avatar ${cls}">${esc(label)}</span>`;
  }

  // 1:1 TradingView 11x12 swallowtail flag ribbon SVG (matches FlagRibbonNativeView)
  function flagRibbonSVG(color, w = 11, h = 12) {
    return `<svg class="st-svg-fill" width="${w}" height="${h}" viewBox="0 0 11 12" style="color:${color || 'currentColor'}"><path d="M0 0h11L7.5 6 11 12H0V0z"/></svg>`;
  }

  // Transient (~1.4s) macOS-grade tick diff: highlights changed trailing digits cleanly without leaving stale rainbow colors
  function priceWithDiffHTML(priceNum, tickInfo) {
    if (!Number.isFinite(priceNum) || priceNum <= 0) return '—';
    const curStr = formatPrice(priceNum);
    if (!tickInfo || !tickInfo.dir || (Date.now() - tickInfo.at) > 1400) return esc(curStr);
    const prevStr = formatPrice(tickInfo.prevLast);
    if (!prevStr || prevStr === curStr) return esc(curStr);
    const cls = tickInfo.dir > 0 ? 'st-up' : 'st-dn';
    if (prevStr.length !== curStr.length) {
      return `<span class="${cls}">${esc(curStr)}</span>`;
    }
    let i = 0;
    while (i < curStr.length && prevStr[i] === curStr[i]) i++;
    const dotIdx = curStr.indexOf('.');
    // Avoid visually slicing in the middle of an integer (e.g. 7[30.11]); if integer changed, tint whole number softly
    if (dotIdx >= 0 && i < dotIdx) {
      return `<span class="${cls}">${esc(curStr)}</span>`;
    }
    const prefix = curStr.slice(0, i);
    const changed = curStr.slice(i);
    if (!changed) return esc(curStr);
    return `${esc(prefix)}<span class="${cls}">${esc(changed)}</span>`;
  }

  const ICONS = {
    chevronDown: '<svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3 4.5 6 7.5 9 4.5"/></svg>',
    chevronUp: '<svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M3 7.5 6 4.5 9 7.5"/></svg>',
    chevronRight: '<svg width="9" height="9" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4.5 3 7.5 6l-3 3"/></svg>',
    search: '<svg width="13.5" height="13.5" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="7" cy="7" r="4.5"/><path d="m10.5 10.5 3 3"/></svg>',
    filterLines: '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M2.5 4h11M4.5 8h7M6.5 12h3"/></svg>',
    hollowDots: '<svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.25"><circle cx="4.5" cy="9" r="1.4"/><circle cx="9" cy="9" r="1.4"/><circle cx="13.5" cy="9" r="1.4"/></svg>',
    plus: '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>',
    trash: '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M3 4.5h10M6 4.5V3h4v1.5M5 4.5l.6 8.5h4.8l.6-8.5"/></svg>',
    alarm: '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"><circle cx="8" cy="8.8" r="5.2"/><path d="M8 5.8v3l2 1.2M3.2 3.2 5 1.8M12.8 3.2 11 1.8"/></svg>',
    soundOn: '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M2.5 6.2H5l3.2-2.7v9L5 9.8H2.5zM10.8 5.5a3.5 3.5 0 0 1 0 5M12.8 3.8a6 6 0 0 1 0 8.4"/></svg>',
    soundOff: '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M2.5 6.2H5l3.2-2.7v9L5 9.8H2.5zM10.5 6l3.5 4M14 6l-3.5 4"/></svg>',
    book: '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M2.5 3.2C4.5 2.4 6.5 2.6 8 3.8c1.5-1.2 3.5-1.4 5.5-.6v9.6c-2-.8-4-.6-5.5.5-1.5-1.1-3.5-1.3-5.5-.5V3.2ZM8 3.8v9.5"/></svg>',
    settings: '<svg width="13" height="13" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><circle cx="8" cy="8" r="2.2"/><path d="M8 2v1.5M8 12.5V14M2 8h1.5M12.5 8H14M3.8 3.8l1.1 1.1M11.1 11.1l1.1 1.1M12.2 3.8l-1.1 1.1M4.9 11.1l-1.1 1.1"/></svg>',
    sync: '<svg width="12.5" height="12.5" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"><path d="M13 8a5 5 0 0 1-8.5 3.5M3 8a5 5 0 0 1 8.5-3.5"/><path d="M11 2.2v2.6h2.6M5 13.8v-2.6H2.4"/></svg>',
    arrowUp: '<svg width="8" height="8" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M5 8.5V1.8M2 4.5 5 1.5l3 3"/></svg>',
    arrowDown: '<svg width="8" height="8" viewBox="0 0 10 10" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><path d="M5 1.5v6.7M2 5.5 5 8.5l3-3"/></svg>',
  };

  function headerTitleFor(store) {
    if (store.selectedSource === 'watchlist' && store.activeCustomWatchlist) {
      return store.activeCustomWatchlist.name;
    }
    if (store.selectedSource === 'flagged') {
      const c = FLAG_COLORS.find(f => f.id === store.selectedFlagColorFilter);
      return c ? c.title : '标签列表';
    }
    return SIGNAL_SOURCES.find(s => s.id === store.selectedSource)?.title || 'Watchlist';
  }

  function hasActiveListFilter(store) {
    const src = store.selectedSource;
    if (src === 'watchlist') return store.watchlistSortMode !== 'custom' || countActiveWatchlistFilters(store.watchlistFilter) > 0;
    if (src === 'flagged') return store.watchlistSortMode !== 'custom' || Boolean(store.selectedFlagColorFilter);
    if (['week', 'cloud'].includes(src)) {
      const defW = DEFAULT_TIME_WINDOWS[src] || 'all';
      return (store.signalTimeWindows[src] || defW) !== defW || store.sideFilter !== 'all' || store.signalSortMode !== 'timeDesc' || store.hideStocksInSignals;
    }
    if (src === 'trendline') {
      const defW = DEFAULT_TIME_WINDOWS.trendline || '3d';
      return (store.signalTimeWindows.trendline || defW) !== defW || store.trendKindFilter !== 'all' || store.signalSortMode !== 'timeDesc' || store.hideStocksInSignals;
    }
    return false;
  }

  // 1:1 macOS Reclaim Dot (reclaims["1H"|"4H"|"12H"].status -> reclaimed | pending | not_reclaimed)
  function reclaimDotHTML(reclaims, tf) {
    const st = reclaims?.[tf]?.status || 'unavailable';
    const cls = st === 'reclaimed' ? 'is-bull' : st === 'pending' ? 'is-warn' : st === 'not_reclaimed' ? 'is-bear' : 'is-muted';
    const tip = st === 'reclaimed' ? `${tf} 已收回` : st === 'pending' ? `${tf} 待收盘` : st === 'not_reclaimed' ? `${tf} 未收回` : `${tf} 暂无`;
    return `<span class="st-reclaim-dot ${cls}" title="${tip}"></span>`;
  }

  function renderWatchlistAndSignals(store, uiState) {
    const src = store.selectedSource;
    const isWL = src === 'watchlist';
    const isFlag = src === 'flagged';
    const isMon = ['week', 'cloud', 'trendline'].includes(src);
    const activeFilterCount = countActiveWatchlistFilters(store.watchlistFilter);
    const title = headerTitleFor(store);
    const flagTint = FLAG_COLORS.find(f => f.id === (store.selectedFlagColorFilter || 'red'))?.hex || '#F23645';

    // 1:1 macOS Panel Header
    let rightBtns = '';
    if (isMon) {
      const winId = store.signalTimeWindows[src] || DEFAULT_TIME_WINDOWS[src] || 'all';
      const winShort = TIME_WINDOWS.find(w => w.id === winId)?.short || '全部';
      const isNarrow = winId === '24h';
      rightBtns += `<button type="button" class="st-btn sm" data-act="open-time-window" title="切换显示时间范围" style="height:22px;padding:0 7px;border-radius:99px;font-size:10.5px;${isNarrow ? 'background:var(--st-solid-active-bg);color:var(--st-solid-active-fg);border-color:transparent;' : ''}"><span>${esc(winShort)}</span>${ICONS.chevronDown}</button>`;
    } else {
      rightBtns += `<button type="button" class="st-sp-icon-btn" data-act="open-add-symbol" title="添加合约到列表">${ICONS.plus}</button>`;
    }
    rightBtns += `<button type="button" class="st-sp-icon-btn ${uiState.showSearch ? 'is-active' : ''}" data-act="toggle-search" title="过滤列表">${ICONS.search}</button>`;
    if (isWL) {
      rightBtns += `<button type="button" class="st-sp-icon-btn ${activeFilterCount > 0 ? 'is-active' : ''}" data-act="open-wl-filter" title="筛选 Watchlist（美股 / 云带 / 趋势线 / 周一收回）">${ICONS.filterLines}${activeFilterCount ? `<span class="st-sp-badge">${activeFilterCount}</span>` : ''}</button>`;
    }
    rightBtns += `<button type="button" class="st-sp-icon-btn" data-act="open-list-more" title="排序与筛选">${ICONS.hollowDots}${hasActiveListFilter(store) ? '<span class="st-dot-indicator"></span>' : ''}</button>`;

    const headerHTML = `
      <div class="st-sp-header">
        <button type="button" class="st-sp-title-btn" data-act="open-source-menu" title="切换列表或信号源">
          ${isFlag ? flagRibbonSVG(flagTint, 11, 12) : ''}
          <span>${esc(title)}</span>
          ${ICONS.chevronDown}
        </button>
        <div class="st-tb-spacer"></div>
        ${rightBtns}
      </div>
    `;

    // 1:1 macOS 28x28 Circular Quick-Source Strip: [W][🚩][月][周][云][趋] + starred custom watchlists
    const quickCircles = [
      { id: 'watchlist', label: 'W', title: 'Watchlist (全部 OKX 永续)' },
      { id: 'flagged', label: null, title: `标签列表 (${Object.keys(store.symbolFlags).length})` },
      { id: 'week', label: '周', title: '周一 1.618 触价' },
      { id: 'cloud', label: '云', title: '12H 云带信号' },
      { id: 'trendline', label: '趋', title: '4H 趋势线突破/触达' },
    ];
    const circlesHTML = `
      <div class="st-circle-strip">
        ${quickCircles.map(c => {
          const active = src === c.id && !(c.id === 'watchlist' && store.activeCustomListId);
          if (c.id === 'flagged') {
            return `<button type="button" class="st-circle-btn ${active ? 'is-active' : ''}" data-act="select-source" data-source="flagged" title="${esc(c.title)}">${flagRibbonSVG(flagTint, 12, 13)}</button>`;
          }
          return `<button type="button" class="st-circle-btn ${active ? 'is-active' : ''}" data-act="select-source" data-source="${c.id}" title="${esc(c.title)}">${c.label}</button>`;
        }).join('')}
        ${store.customWatchlists.filter(cl => cl.starred !== false).map(cl => {
          const active = src === 'watchlist' && store.activeCustomListId === cl.id;
          const glyph = (cl.name || '★').trim().slice(0, 1).toUpperCase();
          return `<button type="button" class="st-circle-btn ${active ? 'is-active' : ''}" data-act="select-custom-list" data-list-id="${esc(cl.id)}" title="${esc(cl.name)} (${cl.symbols.length})">${esc(glyph)}</button>`;
        }).join('')}
      </div>
    `;

    // Conditional Sub-strips
    let subStripHTML = '';
    if (isWL && activeFilterCount > 0) {
      const f = store.watchlistFilter;
      const matchedCount = store.filteredWatchlist.length;
      const chips = [];
      if (f.marketScope !== 'all') chips.push({ field: 'marketScope', val: 'all', cls: '', text: f.marketScope === 'hideStocks' ? '隐藏美股' : '纯加密' });
      if (f.cloudDirection !== 'any') chips.push({ field: 'cloudDirection', val: 'any', cls: f.cloudDirection === 'bull' ? 'bull' : 'bear', text: `${f.cloudTimeframe}${f.cloudDirection === 'bull' ? '多云' : '空云'}` });
      if (f.trendlinePosition !== 'any') chips.push({ field: 'trendlinePosition', val: 'any', cls: f.trendlinePosition === 'above' ? 'bull' : 'warn', text: f.trendlinePosition === 'above' ? '站上趋势线' : '趋势线下方' });
      else if (f.sinkNoTrendline) chips.push({ field: 'sinkNoTrendline', val: 'false', cls: 'neutral', text: '有线优先' });
      if (f.mondayReclaim !== 'any') {
        const sideLbl = f.mondayReclaim === 'upperReclaimed' ? '上轨' : f.mondayReclaim === 'lowerReclaimed' ? '下轨' : '';
        chips.push({ field: 'mondayReclaim', val: 'any', cls: '', text: `${f.mondayReclaimDays}D·${f.mondayReclaimTf}${sideLbl}收回` });
      }
      subStripHTML = `
        <div class="st-substrip">
          <span class="st-filter-chip st-num">${matchedCount}币</span>
          ${chips.map(ch => `<button type="button" class="st-filter-chip ${ch.cls}" data-act="clear-wl-filter-field" data-field="${ch.field}" data-val="${ch.val}" title="点击取消「${esc(ch.text)}」"><span>${esc(ch.text)}</span><span style="opacity:0.75;">×</span></button>`).join('')}
          <button type="button" class="st-muted" data-act="reset-wl-filter" style="margin-left:auto;font-size:10.5px;">重置</button>
        </div>
      `;
    } else if (isFlag) {
      const totalFlags = Object.keys(store.symbolFlags).length;
      subStripHTML = `
        <div class="st-substrip">
          <button type="button" class="st-seg-pill ${!store.selectedFlagColorFilter ? 'is-active' : ''}" data-act="filter-flag-color" data-color="">全部 ${totalFlags}</button>
          ${FLAG_COLORS.map(fc => {
            const cnt = Object.values(store.symbolFlags).filter(v => v === fc.id).length;
            if (!cnt && store.selectedFlagColorFilter !== fc.id) return '';
            return `<button type="button" class="st-seg-pill ${store.selectedFlagColorFilter === fc.id ? 'is-active' : ''}" data-act="filter-flag-color" data-color="${fc.id}" style="display:inline-flex;align-items:center;gap:4px;">${flagRibbonSVG(fc.hex, 8, 9)}<span class="st-num">${cnt}</span></button>`;
          }).join('')}
        </div>
      `;
    } else if (src === 'trendline') {
      subStripHTML = `
        <div style="padding:0 10px 7px;">
          <div class="st-seg-track">
            ${[['all', '全部'], ['breakOnly', '仅突破'], ['touchOnly', '仅触达']].map(([id, label]) => `
              <button type="button" class="st-seg-track-btn ${store.trendKindFilter === id ? 'is-active' : ''}" data-act="set-trend-kind" data-kind="${id}">${label}</button>
            `).join('')}
          </div>
        </div>
      `;
    } else if (isMon && (store.sideFilter !== 'all' || store.hideStocksInSignals)) {
      subStripHTML = `
        <div class="st-substrip">
          ${store.sideFilter !== 'all' ? `<span class="st-filter-chip">${store.sideFilter === 'upper' ? '仅上轨/空' : '仅下轨/多'}</span>` : ''}
          ${store.hideStocksInSignals ? '<span class="st-filter-chip">隐藏美股</span>' : ''}
          <button type="button" class="st-muted" data-act="reset-signal-filters" style="margin-left:auto;font-size:10.5px;">清除</button>
        </div>
      `;
    }

    const searchHTML = uiState.showSearch ? `
      <div class="st-search-row">
        <input class="st-search-input" type="search" placeholder="过滤合约，如 BTC / ETH…" value="${esc(store.signalSearch)}" data-act="signal-search-input"/>
        ${store.signalSearch ? '<button type="button" class="st-sp-icon-btn" data-act="clear-signal-search">×</button>' : ''}
      </div>
    ` : '';

    // 1:1 macOS 3-Column Sortable Header (涨跌% / 评分 / 盈亏比)
    const isSymList = isWL || isFlag;
    const curSort = isSymList ? store.watchlistSortMode : store.signalSortMode;
    const symArrow = curSort === 'symbolAsc' ? ICONS.arrowUp : curSort === 'symbolDesc' ? ICONS.arrowDown : '';
    const pxArrow = curSort === 'priceDesc' ? ICONS.arrowDown : curSort === 'priceAsc' ? ICONS.arrowUp : '';
    const chgArrow = curSort === 'changeDesc' ? ICONS.arrowDown : curSort === 'changeAsc' ? ICONS.arrowUp : '';
    const scoreArrow = curSort === 'scoreDesc' ? ICONS.arrowDown : curSort === 'timeAsc' ? ICONS.arrowUp : '';

    let rightColHTML = '';
    if (src === 'week') {
      rightColHTML = `<button type="button" class="st-col-sort st-col-chg ${scoreArrow ? 'is-sorted' : ''}" data-act="sort-col" data-col="score">${scoreArrow}<span>评分</span></button>`;
    } else if (src === 'cloud') {
      rightColHTML = `<button type="button" class="st-col-sort st-col-chg ${scoreArrow ? 'is-sorted' : ''}" data-act="sort-col" data-col="score">${scoreArrow}<span>盈亏比</span></button>`;
    } else {
      rightColHTML = `<button type="button" class="st-col-sort st-col-chg ${chgArrow ? 'is-sorted' : ''}" data-act="sort-col" data-col="change">${chgArrow}<span>涨跌%</span></button>`;
    }

    const colHead = src === 'alarm'
      ? `<div class="st-col-head" style="padding:5px 12px;"><span>全市场 1.618 共振批次</span><div class="st-tb-spacer"></div><span>${store.spikeAlerts.length} 条</span></div>`
      : `
        <div class="st-col-head">
          <button type="button" class="st-col-flag" data-act="toggle-flag-source" title="${isFlag ? '返回全部 OKX 永续' : '查看标签列表'}">
            ${flagRibbonSVG(isFlag ? flagTint : 'currentColor', 10, 11)}
          </button>
          <button type="button" class="st-col-sort ${symArrow ? 'is-sorted' : ''}" data-act="sort-col" data-col="symbol">
            <span>商品</span>${symArrow}
          </button>
          <div class="st-tb-spacer"></div>
          <button type="button" class="st-col-sort st-col-price ${pxArrow ? 'is-sorted' : ''}" data-act="sort-col" data-col="price">
            ${pxArrow}<span>最新价</span>
          </button>
          ${rightColHTML}
        </div>
      `;

    // Rows
    let bodyHTML = '';
    let subMetaHTML = '';

    if (isWL || isFlag) {
      const syms = isFlag ? store.filteredFlaggedSymbols : store.filteredWatchlist;
      const totalUniverse = store.activeCustomWatchlist ? store.activeCustomWatchlist.symbols.length : store.allUniverseSymbols.length;
      const curSym = store.activeTab.replayPayload ? null : store.activeTab.symbol;
      const canDrag = isWL && !store.activeCustomWatchlist && store.watchlistSortMode === 'custom' && activeFilterCount === 0 && !store.signalSearch;
      const showDistTag = store.watchlistSortMode === 'trendlineNearest' || store.watchlistFilter.trendlinePosition !== 'any';
      const nowMs = Date.now();

      if (!syms.length) {
        bodyHTML = `<div class="st-empty">
          ${isFlag ? '暂无带旗标合约，悬停任意行点击左侧小旗即可加入' : activeFilterCount > 0 ? '当前筛选条件下暂无匹配合约' : '暂无合约数据'}
          ${activeFilterCount > 0 ? '<div style="margin-top:10px;display:flex;gap:6px;justify-content:center;"><button type="button" class="st-btn sm primary" data-act="reset-wl-filter">清除全部筛选</button><button type="button" class="st-btn sm" data-act="open-wl-filter">调整条件</button></div>' : ''}
        </div>`;
      } else {
        const limit = store.signalSearch || activeFilterCount > 0 ? syms.length : Math.min(syms.length, uiState.wlRenderLimit || 200);
        const rows = syms.slice(0, limit).map(sym => {
          const q = store.quotesBySymbol[sym] || {};
          const px = Number(q.last);
          const chg = Number(q.change_24h_percent);
          const pxStr = Number.isFinite(px) && px > 0 ? formatPrice(px) : '—';
          const flagId = store.symbolFlags[sym];
          const flagHex = FLAG_COLORS.find(f => f.id === flagId)?.hex || null;
          const dist = showDistTag ? trendlineDistancePct(sym, store.screenerItems, store.quotesBySymbol, nowMs) : null;
          const selected = curSym === sym;
          const chgText = Number.isFinite(chg) ? `${chg >= 0 ? '' : '−'}${Math.abs(chg).toFixed(2)}%` : '—';

          return `
            <div class="st-wl-row-tv ${selected ? 'is-selected' : ''}"
                 data-act="pick-wl-symbol" data-symbol="${esc(sym)}" data-live-row="${esc(sym)}"
                 ${canDrag ? `draggable="true" data-drag-sym="${esc(sym)}"` : ''}>
              <button type="button" class="st-flag-btn ${flagHex ? 'has-flag' : ''}" data-act="toggle-flag" data-symbol="${esc(sym)}" title="点击标记/取消旗标（右键选色）">
                ${flagRibbonSVG(flagHex || 'rgba(134,137,147,0.72)', 10, 11)}
              </button>
              ${coinAvatarHTML(sym)}
              <div class="st-tv-sym">
                <span class="st-tv-sym-txt">${esc(shortSym(sym))}USDT</span>
                ${dist !== null ? `<span class="st-tag ${dist > 0 ? 'bull' : 'neutral'} st-num" style="font-size:9px;padding:0 4px;">${dist >= 0 ? '+' : ''}${dist.toFixed(1)}%</span>` : ''}
              </div>
              <span class="st-tv-price st-num ${pxStr.length > 9 ? 'compact' : ''}" data-live-px="${esc(sym)}">${priceWithDiffHTML(px, store.priceTickDiff[sym])}</span>
              <span class="st-tv-chg st-num ${Number.isFinite(chg) ? (chg >= 0 ? 'st-up' : 'st-dn') : 'st-muted'}" data-live-chg="${esc(sym)}">${chgText}</span>
              <div class="st-row-trash-wrap">
                <button type="button" class="st-row-trash" data-act="remove-wl-symbol" data-symbol="${esc(sym)}" title="${isFlag ? '移出标签列表' : '从当前列表移除'}">${ICONS.trash}</button>
              </div>
            </div>
          `;
        });
        if (syms.length > limit) {
          rows.push(`<div style="padding:10px;text-align:center;"><button type="button" class="st-btn sm" data-act="load-more-wl">展开剩余 ${syms.length - limit} 个合约</button></div>`);
        }
        bodyHTML = rows.join('');
      }
      if (store.removedWatchlistSymbols.size > 0) {
        subMetaHTML = `<div class="st-sp-subfoot"><span>${syms.length} / ${totalUniverse}</span><button type="button" class="st-muted" data-act="restore-all-wl" style="text-decoration:underline;">恢复隐藏(${store.removedWatchlistSymbols.size})</button></div>`;
      }
    } else if (src === 'alarm') {
      const items = store.spikeAlerts || [];
      if (!items.length) {
        bodyHTML = '<div class="st-empty">近期暂无全市场共振报警</div>';
      } else {
        bodyHTML = items.map(a => {
          const isUp = a.side === 'upper';
          const syms = Array.isArray(a.symbols) ? a.symbols : [];
          return `
            <div class="st-rule-card">
              <div class="st-rule-head">
                <span class="st-tag ${isUp ? 'bear' : 'bull'}">${isUp ? '上轨共振' : '下轨共振'} · ${a.n ?? a.trigger_n ?? syms.length} 币</span>
                <span class="st-muted st-num" style="font-size:10.5px;">${fmtTime(a.last_ms || a.first_ms)}</span>
              </div>
              <div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px;">
                ${syms.slice(0, 10).map(s => `<button type="button" class="st-btn sm" style="height:21px;font-size:10.5px;" data-act="pick-wl-symbol" data-symbol="${esc(s)}">${esc(shortSym(s))}</button>`).join('')}
              </div>
            </div>
          `;
        }).join('');
      }
    } else {
      // 1:1 macOS Unified Signal Rows (月 / 周 / 云 / 趋): left flag + 20px icon + 2-line left + live price + right col + hover trash
      const list = store.filteredSignalsFor(src);
      if (!list.length) {
        const hiddenCount = Array.from(store.hiddenSignalKeys).filter(k => k.startsWith(`${src}|`)).length;
        bodyHTML = `<div class="st-empty">当前时间窗口或筛选下暂无信号${hiddenCount ? `<div style="margin-top:10px;"><button type="button" class="st-btn sm" data-act="restore-hidden-signals">恢复已隐藏 (${hiddenCount})</button></div>` : ''}</div>`;
      } else {
        bodyHTML = list.slice(0, 200).map((item, idx) => {
          const sym = item.symbol;
          const id = String(item.event_id || item.id || `${sym}-${idx}`);
          const selected = store.selectedEventId === id;
          const q = store.quotesBySymbol[sym] || {};
          const flagId = store.symbolFlags[sym];
          const flagHex = FLAG_COLORS.find(f => f.id === flagId)?.hex || null;
          const collapsed = Number(item._collapsedCount || 1);
          const collapsedBadge = collapsed > 1 ? `<span class="st-collapse-cnt st-num">×${collapsed}</span>` : '';

          const fallbackPx = src === 'cloud'
            ? Number(item.entry ?? item.confirmation_close)
            : src === 'trendline'
              ? Number(item.current_price ?? item.close ?? item.level)
              : Number(item.level ?? item.price);
          const livePx = Number(q.last);
          const px = (Number.isFinite(livePx) && livePx > 0) ? livePx : fallbackPx;
          const pxStr = Number.isFinite(px) && px > 0 ? formatPrice(px) : '—';
          const chg = Number.isFinite(Number(q.change_24h_percent))
            ? Number(q.change_24h_percent)
            : (Number.isFinite(Number(item.change_pct)) ? Number(item.change_pct) : NaN);
          const chgSigned = Number.isFinite(chg) ? `${chg >= 0 ? '+' : '−'}${Math.abs(chg).toFixed(1)}%` : '';
          const chgPlain = Number.isFinite(chg) ? `${chg >= 0 ? '' : '−'}${Math.abs(chg).toFixed(2)}%` : '—';

          let tagHTML = '';
          let subExtraHTML = '';
          let rightHTML = '';
          let tMs = 0;

          if (src === 'week') {
            const isUp = item.side === 'upper';
            tMs = item.candle_ms ?? item.observed_ms ?? item.occurred_ms ?? 0;
            tagHTML = `<span class="st-sig-dir ${isUp ? 'st-dn' : 'st-up'}">${isUp ? '上' : '下'}</span>`;
            subExtraHTML = `<span class="st-reclaim-dots" title="1H / 4H / 12H 收回状态 (绿=收回 黄=待收 红=未收)">${reclaimDotHTML(item.reclaims, '1H')}${reclaimDotHTML(item.reclaims, '4H')}${reclaimDotHTML(item.reclaims, '12H')}</span>${collapsedBadge}`;
            const sc = Number(item.score);
            const hi = Number.isFinite(sc) && sc >= 0.5;
            rightHTML = `
              <div class="st-sig-rcol">
                <span class="st-sig-rtop st-num ${hi ? 'st-warn' : 'st-muted'}">${Number.isFinite(sc) ? sc.toFixed(2) : '—'}</span>
                ${chgSigned ? `<span class="st-sig-rsub st-num ${chg >= 0 ? 'st-up' : 'st-dn'}">${chgSigned}</span>` : ''}
              </div>
            `;
          } else if (src === 'cloud') {
            const isLong = Number(item.side) >= 0;
            const rr = Number(item.planned_rr ?? item.plannedRr);
            tMs = item.confirmed_ms ?? item.signal_open_ms ?? 0;
            tagHTML = `<span class="st-sig-dir ${isLong ? 'st-up' : 'st-dn'}">${isLong ? '多' : '空'}</span>`;
            subExtraHTML = collapsedBadge;
            rightHTML = `
              <div class="st-sig-rcol">
                <span class="st-sig-rtop st-num st-up">${Number.isFinite(rr) ? `${rr.toFixed(2)}R` : '—'}</span>
                ${chgSigned ? `<span class="st-sig-rsub st-num ${chg >= 0 ? 'st-up' : 'st-dn'}">${chgSigned}</span>` : ''}
              </div>
            `;
          } else if (src === 'trendline') {
            const isTouch = item.kind === 'touch';
            const kindTag = isTouch ? (item.timeframe === '5m' ? '5m触' : '1H触') : '1H破';
            tMs = item.confirmed_ms ?? item.candle_ms ?? 0;
            tagHTML = `<span class="st-tag ${isTouch ? 'warn' : 'bull'}" style="font-size:9.5px;padding:0 4px;">${kindTag}</span>`;
            subExtraHTML = collapsedBadge;
            rightHTML = `<span class="st-tv-chg st-num ${Number.isFinite(chg) ? (chg >= 0 ? 'st-up' : 'st-dn') : 'st-muted'}" data-live-chg="${esc(sym)}">${chgPlain}</span>`;
          }

          return `
            <div class="st-sig-row-tv ${selected ? 'is-selected' : ''}"
                 data-act="pick-signal-item" data-source="${src}" data-id="${esc(id)}" data-symbol="${esc(sym)}">
              <button type="button" class="st-flag-btn ${flagHex ? 'has-flag' : ''}" data-act="toggle-flag" data-symbol="${esc(sym)}" title="点击标记/取消旗标">
                ${flagRibbonSVG(flagHex || 'rgba(134,137,147,0.72)', 10, 11)}
              </button>
              ${coinAvatarHTML(sym)}
              <div class="st-sig-mid">
                <div class="st-sig-top">
                  <span class="st-tv-sym-txt">${esc(shortSym(sym))}</span>
                  ${tagHTML}
                </div>
                <div class="st-sig-bot">
                  <span class="st-num">${fmtTime(tMs)}</span>
                  ${subExtraHTML}
                </div>
              </div>
              <span class="st-tv-price st-num ${pxStr.length > 9 ? 'compact' : ''}" data-live-px="${esc(sym)}">${priceWithDiffHTML(px, store.priceTickDiff[sym])}</span>
              <div class="st-sig-right">${rightHTML}</div>
              <div class="st-row-trash-wrap">
                <button type="button" class="st-row-trash" data-act="dismiss-signal" data-source="${src}" data-id="${esc(id)}" title="从此列表移除">${ICONS.trash}</button>
              </div>
            </div>
          `;
        }).join('');
      }
      const hiddenCount = Array.from(store.hiddenSignalKeys).filter(k => k.startsWith(`${src}|`)).length;
      if (hiddenCount > 0) {
        subMetaHTML = `<div class="st-sp-subfoot"><span>${list.length} 条</span><button type="button" class="st-muted" data-act="restore-hidden-signals" style="text-decoration:underline;">恢复已隐藏(${hiddenCount})</button></div>`;
      }
    }

    // 1:1 macOS 40px Bottom Active-Symbol Quick Bar (icon + symbol + big flag + quick alarm)
    const activeSym = store.activeTab.symbol;
    const activeFlagId = store.symbolFlags[activeSym];
    const activeFlagHex = FLAG_COLORS.find(f => f.id === activeFlagId)?.hex || null;
    const activeFooterHTML = `
      <div class="st-active-footer">
        ${coinAvatarHTML(activeSym, 'md')}
        <span class="st-af-sym">${esc(shortSym(activeSym))}USDT</span>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-sp-icon-btn" data-act="toggle-flag" data-symbol="${esc(activeSym)}" title="${activeFlagHex ? '取消当前合约旗标（右键换色）' : '标记当前合约到标签列表'}">
          ${flagRibbonSVG(activeFlagHex || 'rgba(134,137,147,0.65)', 12, 13)}
        </button>
        <button type="button" class="st-sp-icon-btn" data-act="open-create-alert" title="为当前合约添加价格/条件报警 (⌥A)">
          ${ICONS.alarm}
        </button>
      </div>
    `;

    return `
      ${headerHTML}
      ${circlesHTML}
      ${subStripHTML}
      ${searchHTML}
      ${colHead}
      <div class="st-list-scroll">${bodyHTML}</div>
      ${subMetaHTML}
      ${activeFooterHTML}
    `;
  }

  // ---- 1:1 macOS Alarm Center Panel (real /api/alert-rules params & options) ----

  const RULE_CLEAN_TITLES = {
    fanshen_markers: '1.618 勾叉信号',
    order_signal_v3: '做单指标 V3.0',
    cloud_12h_reclaim: '12H 云带收回',
    tl4h_break_1h: '4H 趋势线上破',
    tl4h_touch: '4H 趋势线触达',
    monday_1618_score: '周一 1.618 高分 (>0.4)',
    market_spike_25: '全市场插针共振 (≥25币)',
    paper_monday_live: '周一 live- 模拟盘',
    paper_live_breadth: '全市场宽度模拟盘',
    paper_live_tl4h: '4H 趋势线模拟盘',
  };

  const SIG_LABELS = { agg_perfect: '⭐聚RR≥3', agg: '🔥聚全', spa: 'SPA', real: 'Real' };
  const BOUNDARY_LABELS = { week_1618: '周1.618', monday_hl: '周一高低' };

  function ruleCompactSummary(r) {
    const p = r.params || {};
    const o = r.options || {};
    const parts = [];
    if (Array.isArray(p.timeframes) && p.timeframes.length) parts.push(p.timeframes.join('·'));
    if (Array.isArray(p.signals) && p.signals.length) parts.push(p.signals.map(s => SIG_LABELS[s] || s).join('·'));
    if (p.boundary && o.boundaries) parts.push(BOUNDARY_LABELS[p.boundary] || p.boundary);
    if (p.scope && o.scopes) {
      if (p.scope === 'watchlist') parts.push('自选');
      else parts.push(Number(p.min_turnover_musd) > 0 ? `全市场≥${Math.round(p.min_turnover_musd)}M` : '全市场');
    }
    if (p.direction && o.directions) {
      parts.push(p.direction === 'long' ? '仅多' : p.direction === 'short' ? '仅空' : '双向');
    }
    return parts.length ? parts.join(' | ') : (r.condition_summary || '');
  }

  function renderAlarmsPanel(store) {
    const enabledCount = store.alertRules.filter(r => r.enabled).length;
    const totalCount = store.alertRules.length;
    const configuredPrice = store.priceAlerts.filter(a => a.status !== 'triggered');
    const triggeredPrice = store.priceAlerts.filter(a => a.status === 'triggered');
    const customTotal = store.customConditionAlerts.length + configuredPrice.length;
    const triggerTotal = store.alertTriggerLogs.length;

    const tabsHTML = `
      <div class="st-alarm-tabs">
        <button type="button" class="st-alarm-tab ${store.alarmSubTab === 0 ? 'is-active' : ''}" data-act="alarm-subtab" data-tab="0">策略 <small class="st-num">${enabledCount}/${totalCount}</small></button>
        <button type="button" class="st-alarm-tab ${store.alarmSubTab === 1 ? 'is-active' : ''}" data-act="alarm-subtab" data-tab="1">单币 <small class="st-num">${customTotal}</small></button>
        <button type="button" class="st-alarm-tab ${store.alarmSubTab === 2 ? 'is-active' : ''}" data-act="alarm-subtab" data-tab="2">记录 <small class="st-num">${triggerTotal}</small></button>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-sp-icon-btn" data-act="open-notify-profile" title="个人通知通道 (Bark / Telegram)">${ICONS.settings}</button>
        ${store.alarmSubTab === 2 && triggerTotal > 0 ? `<button type="button" class="st-sp-icon-btn" data-act="clear-alarm-logs" title="清空报警记录">${ICONS.trash}</button>` : ''}
        <button type="button" class="st-sp-icon-btn" data-act="open-create-alert" title="添加价格/条件报警 (⌥A)">${ICONS.plus}</button>
      </div>
    `;

    let bodyHTML = '';
    if (store.alarmSubTab === 0) {
      const rules = store.onlyShowEnabledRules ? store.alertRules.filter(r => r.enabled) : store.alertRules;
      const groups = [['signal', '技术信号'], ['level', '关键位与共振'], ['paper', '模拟盘推送']];
      const topBar = `
        <div class="st-substrip" style="padding:6px 10px;border-bottom:1px solid var(--st-hairline);justify-content:space-between;gap:6px;">
          <span class="st-muted" style="font-size:11px;">
            ${store.alertChannels.telegram_configured ? '<span class="st-up">TG✓</span>' : 'TG—'} · ${store.alertChannels.bark_configured ? '<span class="st-up">Bark✓</span>' : 'Bark—'}
          </span>
          <button type="button" class="st-btn sm" style="height:21px;padding:0 6px;font-size:10px;" data-act="sync-alert-watchlist" title="把当前自选 Top50 同步给后端监控引擎">${ICONS.sync} 自选(${store.alertWatchlistCount || 0})</button>
          <div style="display:inline-flex;align-items:center;gap:5px;font-size:10.5px;color:var(--st-text-2);">
            <span>已开</span>
            <button type="button" class="st-switch ${store.onlyShowEnabledRules ? 'is-on' : ''}" data-act="toggle-enabled-rules-only-btn" aria-label="仅看已开"></button>
          </div>
        </div>
      `;
      const cardsHTML = groups.map(([gid, gtitle]) => {
        const list = rules.filter(r => (r.group || 'signal') === gid);
        if (!list.length) return '';
        return `
          <div class="st-rule-group-hdr"><span>${gtitle}</span><span class="st-num">${list.filter(x => x.enabled).length}/${list.length}</span></div>
          ${list.map(r => {
            const expanded = store.expandedRuleId === r.id;
            const p = r.params || {};
            const o = r.options || {};
            const hasParams = Boolean((o.timeframes && o.timeframes.length) || (o.signals && o.signals.length) || o.boundaries || o.scopes || o.directions);
            const title = RULE_CLEAN_TITLES[r.id] || r.title || r.id;
            const rightMeta = !r.enabled ? '已暂停' : (r.last_triggered_ms ? `${fmtClock(r.last_triggered_ms)}${r.trigger_count ? ` · ${r.trigger_count}次` : ''}` : '');
            return `
              <div class="st-rule-acc ${expanded ? 'is-expanded' : ''}">
                <div class="st-rule-acc-head">
                  <button type="button" class="st-rule-acc-btn" data-act="expand-rule" data-rule-id="${esc(r.id)}">
                    <div class="st-rule-acc-top">
                      <span class="st-rule-dot ${r.enabled ? 'is-on' : ''}"></span>
                      <span class="st-rule-title ${r.enabled || expanded ? '' : 'is-dim'}">${esc(title)}</span>
                      <span class="st-rule-chev">${expanded ? ICONS.chevronUp : (hasParams ? ICONS.chevronRight : '')}</span>
                    </div>
                    ${!expanded ? `
                      <div class="st-rule-acc-sub">
                        <span class="st-rule-desc">${esc(ruleCompactSummary(r))}</span>
                        ${rightMeta ? `<span class="st-rule-meta st-num">${esc(rightMeta)}</span>` : ''}
                      </div>
                    ` : ''}
                  </button>
                  <button type="button" class="st-switch ${r.enabled ? 'is-on' : ''}" data-act="toggle-rule" data-rule-id="${esc(r.id)}" aria-label="开关规则"></button>
                </div>
                ${expanded ? `
                  <div class="st-rule-drawer">
                    ${Array.isArray(o.timeframes) && o.timeframes.length ? `
                      <div class="st-rule-frow">
                        <span class="st-rule-flbl">周期</span>
                        <div class="st-rule-chips">
                          ${o.timeframes.map(tf => {
                            const on = Array.isArray(p.timeframes) && p.timeframes.includes(tf);
                            return `<button type="button" class="st-rule-chip st-num ${on ? 'is-active' : ''}" data-act="rule-param-toggle" data-rule-id="${esc(r.id)}" data-key="timeframes" data-val="${esc(tf)}">${esc(tf)}</button>`;
                          }).join('')}
                        </div>
                      </div>
                    ` : ''}
                    ${Array.isArray(o.signals) && o.signals.length ? `
                      <div class="st-rule-frow">
                        <span class="st-rule-flbl">档位</span>
                        <div class="st-rule-chips">
                          ${o.signals.map(sg => {
                            const on = Array.isArray(p.signals) && p.signals.includes(sg);
                            return `<button type="button" class="st-rule-chip ${on ? 'is-active' : ''}" data-act="rule-param-toggle" data-rule-id="${esc(r.id)}" data-key="signals" data-val="${esc(sg)}">${esc(SIG_LABELS[sg] || sg)}</button>`;
                          }).join('')}
                        </div>
                      </div>
                    ` : ''}
                    ${Array.isArray(o.boundaries) && o.boundaries.length ? `
                      <div class="st-rule-frow">
                        <span class="st-rule-flbl">边界</span>
                        <div class="st-seg-track" style="flex:1;">
                          ${o.boundaries.map(b => `
                            <button type="button" class="st-seg-track-btn ${p.boundary === b ? 'is-active' : ''}" data-act="rule-param-set" data-rule-id="${esc(r.id)}" data-key="boundary" data-val="${esc(b)}">${esc(BOUNDARY_LABELS[b] || b)}</button>
                          `).join('')}
                        </div>
                      </div>
                    ` : ''}
                    ${Array.isArray(o.directions) && o.directions.length ? `
                      <div class="st-rule-frow">
                        <span class="st-rule-flbl">方向</span>
                        <div class="st-seg-track" style="flex:1;">
                          ${[['both', '双向'], ['long', '仅多'], ['short', '仅空']].filter(([k]) => o.directions.includes(k)).map(([k, lbl]) => `
                            <button type="button" class="st-seg-track-btn ${p.direction === k ? 'is-active' : ''}" data-act="rule-param-set" data-rule-id="${esc(r.id)}" data-key="direction" data-val="${k}">${lbl}</button>
                          `).join('')}
                        </div>
                      </div>
                    ` : ''}
                    ${Array.isArray(o.scopes) && o.scopes.length ? `
                      <div class="st-rule-frow">
                        <span class="st-rule-flbl">范围</span>
                        ${o.scopes.length === 1 && o.scopes[0] === 'watchlist' ? `
                          <div class="st-rule-static-pill">★ 自选列表 Top50 (${store.alertWatchlistCount || 0} 币)</div>
                        ` : `
                          <div class="st-seg-track" style="flex:1;">
                            ${[['all', '全市场'], ['watchlist', '自选列表']].filter(([k]) => o.scopes.includes(k)).map(([k, lbl]) => `
                              <button type="button" class="st-seg-track-btn ${p.scope === k ? 'is-active' : ''}" data-act="rule-param-set" data-rule-id="${esc(r.id)}" data-key="scope" data-val="${k}">${lbl}</button>
                            `).join('')}
                          </div>
                        `}
                      </div>
                      ${p.scope === 'all' && Array.isArray(o.turnover_presets) && o.turnover_presets.length ? `
                        <div class="st-rule-frow">
                          <span class="st-rule-flbl">门槛</span>
                          <div class="st-seg-track" style="flex:1;">
                            ${o.turnover_presets.map(val => {
                              const on = Math.abs(Number(p.min_turnover_musd || 0) - Number(val)) < 0.01;
                              return `<button type="button" class="st-seg-track-btn st-num ${on ? 'is-active' : ''}" data-act="rule-param-set" data-rule-id="${esc(r.id)}" data-key="min_turnover_musd" data-val="${val}">${Number(val) <= 0 ? '不限' : `≥${Math.round(val)}M`}</button>`;
                            }).join('')}
                          </div>
                        </div>
                      ` : ''}
                    ` : ''}
                    <div class="st-rule-info">
                      <div>${esc(r.condition_summary || '后端 24h 自动检测并推送')}</div>
                      ${r.last_triggered_ms ? `<div class="st-muted st-num" style="margin-top:3px;">最近触发 ${fmtTime(r.last_triggered_ms)}${r.trigger_count ? ` · 累计 ${r.trigger_count} 次` : ''}</div>` : ''}
                    </div>
                  </div>
                ` : ''}
              </div>
            `;
          }).join('')}
        `;
      }).join('');
      bodyHTML = `${topBar}<div class="st-list-scroll">${cardsHTML || '<div class="st-empty">暂无报警规则</div>'}</div>`;
    } else if (store.alarmSubTab === 1) {
      const condCards = store.customConditionAlerts.map(ca => {
        const isSym = ca.target_scope === 'symbol' && ca.symbol;
        const scopeText = isSym ? shortSym(ca.symbol) : (ca.target_scope === 'watchlist' ? '自选列表' : '全市场');
        const tfs = Array.isArray(ca.timeframes) ? ca.timeframes.join('/') : '1H';
        const details = [
          ca.kind_label || ca.kind,
          ca.kind === 'fanshen' ? (ca.boundary_label || BOUNDARY_LABELS[ca.boundary] || '') : '',
          ca.kind === 'order_v3' ? (ca.signals_label || '') : '',
          ca.direction && ca.direction !== 'both' ? (ca.direction_label || ca.direction) : '',
          ca.note || '',
        ].filter(Boolean).join(' · ');
        return `
          <div class="st-cond-row">
            <button type="button" class="st-cond-main" data-act="pick-custom-alert" data-symbol="${esc(ca.symbol || '')}" data-tf="${esc((ca.timeframes || [])[0] || '')}" data-kind="${esc(ca.kind || '')}">
              ${isSym ? coinAvatarHTML(ca.symbol, 'sm') : `<span class="st-cond-scope-ico">${ca.target_scope === 'watchlist' ? '★' : '🌐'}</span>`}
              <div style="min-width:0;flex:1;">
                <div style="display:flex;align-items:center;gap:5px;">
                  <strong style="font-size:12px;color:${ca.enabled ? 'var(--st-text)' : 'var(--st-text-muted)'};">${esc(scopeText)}</strong>
                  <span class="st-tag accent st-num">${esc(tfs)}</span>
                </div>
                <div class="st-rule-desc">${esc(details)}</div>
              </div>
            </button>
            <button type="button" class="st-switch ${ca.enabled ? 'is-on' : ''}" data-act="toggle-custom-alert" data-id="${esc(ca.id)}" data-enabled="${ca.enabled ? '1' : '0'}" aria-label="开关条件报警"></button>
            <button type="button" class="st-sp-icon-btn" data-act="delete-custom-alert" data-id="${esc(ca.id)}" title="删除">${ICONS.trash}</button>
          </div>
        `;
      }).join('');

      const renderPriceRow = (a) => `
        <div class="st-cond-row">
          <button type="button" class="st-cond-main" data-act="pick-wl-symbol" data-symbol="${esc(a.symbol)}">
            ${coinAvatarHTML(a.symbol, 'sm')}
            <div style="min-width:0;flex:1;">
              <div style="display:flex;align-items:center;gap:5px;">
                <strong style="font-size:12px;">${esc(shortSym(a.symbol))}</strong>
                <span class="st-tag ${a.direction === 'above' ? 'bull' : 'bear'}">${a.direction === 'above' ? '涨破 ≥' : '跌破 ≤'}</span>
                <span class="st-num" style="font-size:12px;font-weight:600;">${formatPrice(Number(a.target_price))}</span>
              </div>
              <div class="st-rule-desc">${a.status === 'triggered' ? `已触发 · ${fmtTime(a.triggered_ms)}` : '监控中（主图可直接拖拽改价）'}${a.note ? ` · ${esc(a.note)}` : ''}</div>
            </div>
          </button>
          <button type="button" class="st-sp-icon-btn" data-act="delete-price-alert" data-id="${esc(a.id)}" title="删除">${ICONS.trash}</button>
        </div>
      `;

      const hasAny = store.customConditionAlerts.length || configuredPrice.length || triggeredPrice.length;
      bodyHTML = `
        <div class="st-list-scroll">
          ${!hasAny ? `
            <div class="st-empty" style="padding:36px 16px;">
              暂无价格或条件报警
              <div style="margin-top:10px;display:flex;gap:6px;justify-content:center;">
                <button type="button" class="st-btn sm primary" data-act="open-create-alert">＋ 添加价格报警</button>
                <button type="button" class="st-btn sm" data-act="open-create-cond-alert">＋ 添加条件报警</button>
              </div>
            </div>
          ` : `
            ${condCards ? `<div class="st-rule-group-hdr"><span>条件信号报警</span><span class="st-num">${store.customConditionAlerts.length}</span></div>${condCards}` : ''}
            ${configuredPrice.length ? `<div class="st-rule-group-hdr"><span>价格涨跌破</span><span class="st-num">${configuredPrice.length} 活跃</span></div>${configuredPrice.map(renderPriceRow).join('')}` : ''}
            ${triggeredPrice.length ? `<div class="st-rule-group-hdr"><span>已触发价格报警</span><span class="st-num">${triggeredPrice.length}</span></div>${triggeredPrice.map(renderPriceRow).join('')}` : ''}
          `}
        </div>
      `;
    } else {
      const filters = [['all', '全部'], ['fanshen', '勾叉'], ['order_v3', 'V3'], ['spike', '共振'], ['other', '策略/价格']];
      const logs = store.alertTriggerLogs.filter(lg => {
        if (store.alarmTriggerFilter === 'all') return true;
        const cat = String(lg.category || lg.rule_id || '').toLowerCase();
        if (store.alarmTriggerFilter === 'fanshen') return cat === 'fanshen' || cat.includes('fanshen');
        if (store.alarmTriggerFilter === 'order_v3') return cat === 'order_v3' || cat.includes('order');
        if (store.alarmTriggerFilter === 'spike') return cat === 'spike' || cat.includes('spike');
        return cat !== 'fanshen' && cat !== 'order_v3' && cat !== 'spike';
      });
      bodyHTML = `
        <div style="padding:6px 10px;border-bottom:1px solid var(--st-hairline);">
          <div class="st-seg-track">
            ${filters.map(([id, label]) => `<button type="button" class="st-seg-track-btn ${store.alarmTriggerFilter === id ? 'is-active' : ''}" data-act="set-alarm-log-filter" data-filter="${id}">${label}</button>`).join('')}
          </div>
        </div>
        <div class="st-list-scroll">
          ${logs.length ? logs.slice(0, 120).map(lg => {
            const dir = lg.direction;
            const tone = dir === 'long' ? 'bull' : dir === 'short' ? 'bear' : 'accent';
            const tMs = lg.event_ms || lg.triggered_ms || lg.ts_ms;
            return `
              <div class="st-wl-row" data-act="pick-trigger-log" data-symbol="${esc(lg.symbol || '')}" data-tf="${esc(lg.timeframe || '')}" data-ms="${esc(tMs || 0)}" data-cat="${esc(lg.category || '')}">
                ${lg.symbol ? coinAvatarHTML(lg.symbol, 'sm') : ''}
                <div class="st-wl-main">
                  <div class="st-wl-sym-line">
                    <span class="st-wl-sym">${esc(lg.symbol ? shortSym(lg.symbol) : (lg.rule_title || '系统'))}</span>
                    <span class="st-tag ${tone}">${esc(lg.rule_title || lg.rule_id || '提醒')}</span>
                  </div>
                  <div class="st-wl-sub">${esc(lg.summary || lg.message || '')}</div>
                </div>
                <div class="st-wl-right">
                  <span class="st-muted st-num" style="font-size:10px;">${fmtTime(tMs)}</span>
                </div>
              </div>
            `;
          }).join('') : '<div class="st-empty">暂无报警触发记录</div>'}
        </div>
      `;
    }

    const activeCount = store.activeGlobalAlerts.length;
    const footerHTML = `
      <div class="st-global-alarm-bar">
        <span class="st-status-dot ${store.sseState === 'live' ? '' : 'warn'}"></span>
        <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
          ${activeCount > 0 ? `<button type="button" class="st-dn" data-act="reopen-global-alarm">全局报警中 (${activeCount})</button>` : `全局报警 · ${store.sseState === 'live' ? '在线' : '重连中'}`}
        </span>
        <button type="button" class="st-sp-icon-btn ${store.alarmSoundEnabled ? 'is-active' : ''}" data-act="toggle-alarm-sound" title="开关报警提示音">
          ${store.alarmSoundEnabled ? ICONS.soundOn : ICONS.soundOff}
        </button>
        <button type="button" class="st-btn sm" data-act="test-global-alarm">测试全屏</button>
      </div>
    `;

    return `${tabsHTML}${bodyHTML}${footerHTML}`;
  }

  // ---- Paper Trading Comparison Panel (supports funded_closed + stats + all 18 accounts) ----

  function renderPaperPanel(store) {
    const tr = store.paperTracks[store.selectedPaperTrack] || null;
    const startEq = Number(tr?.start_equity || 1000);
    const curEq = Number(tr?.equity ?? startEq);
    const retPct = startEq > 0 ? ((curEq / startEq) - 1) * 100 : 0;
    const openRows = (tr?.open || []).filter(p => store.showUnfundedPaper || p.taken !== 0);
    const rawClosed = store.showUnfundedPaper
      ? [...(tr?.closed || []), ...(tr?.funded_closed || [])]
      : [...(tr?.funded_closed || []), ...(tr?.closed || []).filter(p => p.taken !== 0)];
    const extra = store.paperExtraClosed[store.selectedPaperTrack];
    const closedMap = new Map();
    for (const r of [...rawClosed, ...(extra?.rows || [])]) {
      if (r && (r.id != null || r.fill_ms != null)) {
        const k = r.id ?? `${r.symbol}-${r.fill_ms}`;
        if (!closedMap.has(k)) closedMap.set(k, r);
      }
    }
    const closedRows = Array.from(closedMap.values()).sort((a, b) => Number(b.exit_ms || b.fill_ms || 0) - Number(a.exit_ms || a.fill_ms || 0));
    const stats = tr?.stats || null;
    const winRateText = (stats && Number(stats.taken_closed) > 0)
      ? `${((Number(stats.wins || 0) / Number(stats.taken_closed)) * 100).toFixed(0)}% (${stats.wins}/${stats.taken_closed})`
      : `${closedRows.length} 笔`;
    const trackMeta = STRATEGY_TRACKS.find(t => t.key === store.selectedPaperTrack);

    const renderPosRow = (p, isOpen) => {
      const sym = p.symbol || 'BTC-USDT-SWAP';
      const isLong = Number(p.side) === 1 || p.side === 'long';
      const pnl = Number(p.pnl ?? p.realized_pnl ?? p.unrealized_pnl);
      const uBp = Number(p.unrealized_bp);
      const selected = store.selectedPaperPositionId === p.id;
      const rightTop = Number.isFinite(pnl) && (p.taken !== 0 || pnl !== 0)
        ? `${pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}U`
        : (isOpen && Number.isFinite(uBp) ? `${uBp >= 0 ? '+' : ''}${(uBp / 100).toFixed(2)}%` : (isOpen ? '持仓中' : '影子单'));
      const rightTone = (Number.isFinite(pnl) && (p.taken !== 0 || pnl !== 0))
        ? (pnl >= 0 ? 'st-up' : 'st-dn')
        : (isOpen && Number.isFinite(uBp) ? (uBp >= 0 ? 'st-up' : 'st-dn') : 'st-muted');
      return `
        <div class="st-wl-row ${selected ? 'is-selected' : ''}" data-act="pick-paper-pos" data-id="${esc(p.id)}" data-symbol="${esc(sym)}">
          ${coinAvatarHTML(sym)}
          <div class="st-wl-main">
            <div class="st-wl-sym-line">
              <span class="st-wl-sym">${esc(shortSym(sym))}</span>
              <span class="st-tag ${isLong ? 'bull' : 'bear'}">${isLong ? '多' : '空'}</span>
              ${p.taken === 0 ? '<span class="st-tag neutral">未开</span>' : ''}
            </div>
            <div class="st-wl-sub st-num">入 ${formatPrice(Number(p.entry))} · ${fmtTime(p.fill_ms)}</div>
          </div>
          <div class="st-wl-right">
            <span class="st-wl-price st-num ${rightTone}">${rightTop}</span>
            <span class="st-wl-sub st-num">${p.exit_price ? `平 ${formatPrice(Number(p.exit_price))}` : (p.notional ? `仓 ${Math.round(p.notional)}U` : '')}</span>
          </div>
        </div>
      `;
    };

    return `
      <div class="st-sp-header" style="border-bottom:1px solid var(--st-hairline);">
        <strong style="font-size:13.5px;">模拟盘对照</strong>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-btn sm ${store.overlayConfig.showPaperTrades ? 'primary' : ''}" data-act="toggle-paper-overlay" title="在主图叠加买卖点">图上标注</button>
        <button type="button" class="st-btn sm" data-act="open-booklet-modal" title="查看策略说明小册">${ICONS.book} 小册</button>
      </div>
      <div class="st-paper-summary">
        <select class="st-select" data-act="select-paper-track">
          ${STRATEGY_TRACKS.map(t => `<option value="${esc(t.key)}" ${t.key === store.selectedPaperTrack ? 'selected' : ''}>${esc(t.label)}</option>`).join('')}
        </select>
        <div class="st-kv-grid">
          <div class="st-kv-card"><span>当前净值</span><strong class="st-num">${curEq.toFixed(2)} U</strong></div>
          <div class="st-kv-card"><span>累计收益</span><strong class="st-num ${retPct >= 0 ? 'st-up' : 'st-dn'}">${retPct >= 0 ? '+' : ''}${retPct.toFixed(2)}%</strong></div>
          <div class="st-kv-card"><span>当前持仓</span><strong class="st-num">${openRows.length} 笔</strong></div>
          <div class="st-kv-card"><span>资金胜率/已平</span><strong class="st-num">${winRateText}</strong></div>
        </div>
        <div class="st-btn-row" style="justify-content:space-between;">
          <div style="display:inline-flex;align-items:center;gap:6px;font-size:11.5px;color:var(--st-text-2);">
            <button type="button" class="st-switch ${store.showUnfundedPaper ? 'is-on' : ''}" data-act="toggle-unfunded-paper-btn" aria-label="含满仓未开"></button>
            <span>含满仓/影子单</span>
          </div>
          <button type="button" class="st-btn sm" data-act="refresh-paper">刷新</button>
        </div>
      </div>
      <div class="st-list-scroll">
        <div class="st-rule-group-hdr"><span>当前持仓</span><span class="st-num">${openRows.length}</span></div>
        ${openRows.length ? openRows.map(p => renderPosRow(p, true)).join('') : '<div class="st-empty" style="padding:14px;">当前空仓</div>'}
        <div class="st-rule-group-hdr"><span>最近已平仓</span><span class="st-num">${closedRows.length}</span></div>
        ${closedRows.length ? closedRows.map(p => renderPosRow(p, false)).join('') : '<div class="st-empty" style="padding:14px;">暂无已结清记录</div>'}
        ${trackMeta?.historyApi && (!extra || extra.hasMore) ? `
          <div style="padding:10px;text-align:center;">
            <button type="button" class="st-btn sm" data-act="load-more-paper" ${extra?.loading ? 'disabled' : ''}>
              ${extra?.loading ? '读取中…' : '加载更多历史平仓'}
            </button>
          </div>
        ` : ''}
      </div>
    `;
  }

  // ---- Strategy Booklet & Historical Backtest Replay Panel (real accounts[track] & trade_id) ----

  function renderBookletPanel(store) {
    const track = store.selectedPaperTrack;
    const page = store.backtestPages[track];
    const rows = page?.rows || [];
    const acct = store.bookletResearch?.accounts?.[track] || null;
    const histSum = store.bookletHistory[track]?.summary || null;

    return `
      <div class="st-sp-header" style="border-bottom:1px solid var(--st-hairline);">
        <strong style="font-size:13.5px;">历史开仓回放</strong>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-btn sm primary" data-act="open-booklet-modal">${ICONS.book} 完整小册</button>
      </div>
      <div class="st-paper-summary">
        <select class="st-select" data-act="select-booklet-track">
          ${STRATEGY_TRACKS.map(t => `<option value="${esc(t.key)}" ${t.key === track ? 'selected' : ''}>${esc(t.label)}</option>`).join('')}
        </select>
        ${histSum ? `
          <div class="st-kv-grid">
            <div class="st-kv-card"><span>历史期末</span><strong class="st-num ${Number(histSum.pnl) >= 0 ? 'st-up' : 'st-dn'}">${Number(histSum.end || 0).toLocaleString('en-US', { maximumFractionDigits: 0 })} U</strong></div>
            <div class="st-kv-card"><span>胜率 / 回撤</span><strong class="st-num">${Number(histSum.win_pct || 0).toFixed(1)}% / −${Math.abs(Number(histSum.max_drawdown_pct || 0)).toFixed(1)}%</strong></div>
          </div>
        ` : ''}
        <div class="st-rule-desc" style="line-height:1.45;">
          ${esc(acct?.status ? `${acct.status} · 点击下方任意历史单在主图回放 K 线` : '点击下方历史回测单，直接在主图加载当时的 K 线与止盈止损框。')}
        </div>
      </div>
      <div class="st-col-head" style="padding:5px 12px;"><span>历史回测交易 (${page?.total || rows.length})</span><div class="st-tb-spacer"></div><span>盈亏 / 收益</span></div>
      <div class="st-list-scroll">
        ${page?.loading ? '<div class="st-empty">正在加载历史回测单…</div>'
          : rows.length ? rows.map((r, idx) => {
            const sym = r.symbol || 'BTCUSDT';
            const pnl = Number(r.pnl);
            const retPct = Number(r.return_pct);
            const isLong = Number(r.side) === 1 || r.side === 'long';
            const sc = Number(r.entry_rules?.score);
            const isActive = store.activeTab.replayPayload?.tradeId === r.id && store.activeTab.replayPayload?.track === track;
            return `
              <div class="st-wl-row ${isActive ? 'is-selected' : ''}" data-act="open-backtest-replay" data-track="${esc(track)}" data-idx="${idx}">
                ${coinAvatarHTML(sym)}
                <div class="st-wl-main">
                  <div class="st-wl-sym-line">
                    <span class="st-wl-sym">#${r.id ?? (idx + 1)} ${esc(shortSym(sym))}</span>
                    <span class="st-tag ${isLong ? 'bull' : 'bear'}">${isLong ? '多' : '空'}</span>
                    ${Number.isFinite(sc) ? `<span class="st-tag neutral st-num">${sc.toFixed(2)}</span>` : ''}
                  </div>
                  <div class="st-wl-sub st-num">${fmtTime(r.entry_ms || r.entry_start_ms)}</div>
                </div>
                <div class="st-wl-right">
                  <span class="st-wl-price st-num ${Number.isFinite(pnl) ? (pnl >= 0 ? 'st-up' : 'st-dn') : ''}">${Number.isFinite(pnl) ? `${pnl >= 0 ? '+' : ''}${pnl.toFixed(1)}U` : '回放 →'}</span>
                  ${Number.isFinite(retPct) ? `<span class="st-wl-sub st-num ${retPct >= 0 ? 'st-up' : 'st-dn'}">${retPct >= 0 ? '+' : ''}${retPct.toFixed(2)}%</span>` : ''}
                </div>
              </div>
            `;
          }).join('') : '<div class="st-empty">该策略暂无历史回测逐笔记录</div>'}
      </div>
    `;
  }

  function renderSidebarPanel(store, uiState) {
    if (store.activeDockTab === 'alarms') return renderAlarmsPanel(store);
    if (store.activeDockTab === 'paper') return renderPaperPanel(store);
    if (store.activeDockTab === 'booklet') return renderBookletPanel(store);
    return renderWatchlistAndSignals(store, uiState);
  }

  function renderGlobalAlarmOverlay(store) {
    if (!store.globalAlarmOverlayOpen || !store.activeGlobalAlerts.length) return '';
    const a = store.activeGlobalAlerts[0];
    const isUp = a.side === 'upper';
    const syms = Array.isArray(a.symbols) ? a.symbols : [];
    return `
      <div class="st-alarm-overlay ${isUp ? 'is-upper' : ''}">
        <div class="st-alarm-box">
          <div style="font-size:12px;letter-spacing:1.2px;font-weight:700;color:${isUp ? '#F23645' : '#10B981'};">
            ${a.test ? 'TEST ALARM · 测试全屏报警' : 'SPIKE 全市场 1.618 共振报警'}
          </div>
          <h2 style="margin:0;font-size:24px;font-weight:800;">
            ${isUp ? '上轨共振触发' : '下轨共振触发'} · ${a.n ?? a.trigger_n ?? syms.length} 个永续合约
          </h2>
          <div style="font-size:12.5px;color:#B2B5BE;">
            最近触发：${fmtTime(a.last_ms || a.first_ms)} · 点击下方任意币种立即跳转主图
          </div>
          <div class="st-alarm-chips">
            ${syms.slice(0, 18).map(s => `<button type="button" class="st-alarm-sym" data-act="alarm-jump-symbol" data-symbol="${esc(s)}">${esc(shortSym(s))}</button>`).join('')}
          </div>
          <div style="display:flex;justify-content:center;gap:10px;margin-top:6px;">
            <button type="button" class="st-btn" data-act="dismiss-alarm-overlay">稍后查看</button>
            <button type="button" class="st-btn primary" data-act="ack-global-alarm" data-id="${esc(a.id)}">已知晓并确认</button>
          </div>
        </div>
      </div>
    `;
  }

  window.SpikeTerminalPanels = {
    ICONS, esc, fmtTime, coinAvatarHTML, flagRibbonSVG, priceWithDiffHTML,
    renderSidebarPanel, renderGlobalAlarmOverlay,
  };
})();
