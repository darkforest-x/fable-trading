/* Modals, Popovers & Context Menus for SPIKE Unified Web Terminal (1:1 macOS SpikeDesktop refinement).
 * Features: Apple-grade segmented-track WatchlistFilterPopover, QuickPeriodOverlay, unified toggle switches,
 * mobile sheet grabber handles, rich Watchlist context menu, Indicator/Chart/Appearance/Alert/Profile modals. */
(() => {
  'use strict';

  const themesMod = window.SpikeTerminalThemes;
  const storeMod = window.SpikeTerminalStore;
  const canvasMod = window.SpikeTerminalCanvas;
  const panelsMod = window.SpikeTerminalPanels;

  const { THEME_PRESETS, ACCENT_PRESETS, GLASS_MODES, PALETTES } = themesMod;
  const {
    FLAG_COLORS, SIGNAL_SOURCES, WATCHLIST_SORTS, SIGNAL_SORTS, TIME_WINDOWS,
    DEFAULT_TIME_WINDOWS, STRATEGY_TRACKS, PERIODS,
    shortSym, rankSymbolSearch, countActiveWatchlistFilters, matchesWatchlistFilter,
  } = storeMod;
  const { formatPrice, formatCompactVol } = canvasMod;
  const { esc, coinAvatarHTML, flagRibbonSVG } = panelsMod;

  const HOT_SYMBOLS = ['BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP', 'XRP-USDT-SWAP', 'DOGE-USDT-SWAP', 'SUI-USDT-SWAP', 'PEPE-USDT-SWAP', 'HYPE-USDT-SWAP'];

  const LEGACY_WORKSPACES = [
    { hash: '#paper-desk', title: '手动模拟开单', desc: '手动模拟账户开平仓与权益跟踪' },
    { hash: '#signals?pane=reclaim&legacy=1', title: '旧版 1.618 模拟盘页面', desc: '保留旧版界面作为回退对照' },
    { hash: '#signals?pane=records', title: '确认信号与表现', desc: 'V13.1 回踩确认与 12H 云带记录' },
    { hash: '#manual', title: '交易计划与复盘', desc: '个人交易原则与复盘记录' },
    { hash: '#research', title: '研究实验室总览', desc: '实验登记、因子库、模型评估与回测' },
    { hash: '#learning', title: '学习与交易书架', desc: '订单流、Bit浪浪、RektProof 小册' },
    { hash: '#notifications', title: '服务端通知与订阅', desc: '服务端 TG/Bark 渠道状态' },
    { hash: '#system', title: '服务与数据节点', desc: '扫描心跳、K 线共享与诊断信息' },
  ];

  function positionStyle(anchor) {
    if (!anchor) return '';
    const vw = window.innerWidth, vh = window.innerHeight;
    let left = anchor.left ?? 12;
    let top = anchor.top ?? 48;
    const estW = anchor.width || 240;
    const estH = anchor.height || 360;
    if (left + estW > vw - 8) left = Math.max(8, vw - estW - 8);
    if (top + estH > vh - 8) top = Math.max(8, vh - estH - 8);
    return `left:${Math.round(left)}px;top:${Math.round(top)}px;`;
  }

  function switchRow(label, on, attrs) {
    return `
      <div class="st-toggle-row">
        <span>${label}</span>
        <button type="button" class="st-switch ${on ? 'is-on' : ''}" ${attrs} aria-pressed="${on ? 'true' : 'false'}"></button>
      </div>
    `;
  }

  // ---- 1. Symbol Picker Modal (⌘K) ----

  function renderSymbolPickerModal(store, state) {
    const query = state.symbolQuery || '';
    const addMode = Boolean(state.addToWatchlist);
    const universe = store.allUniverseSymbols.length ? store.allUniverseSymbols : HOT_SYMBOLS;
    const ranked = rankSymbolSearch(universe, store.quotesBySymbol, query, 80);
    const hiIdx = Math.max(0, Math.min(ranked.length - 1, state.highlightIdx || 0));

    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal" role="dialog" aria-label="切换合约">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>${addMode ? '添加合约到自选列表' : '切换合约 (按 24h 成交额排序)'}</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div style="padding:10px 14px;border-bottom:1px solid var(--st-hairline);display:flex;flex-direction:column;gap:8px;">
            <input id="st-symbol-picker-input" class="st-input" type="search" autocomplete="off" spellcheck="false"
                   placeholder="输入币名如 BTC、ETH、SOL、ZEC…" value="${esc(query)}"/>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              ${HOT_SYMBOLS.map(s => `<button type="button" class="st-btn sm" data-act="symbol-pick-confirm" data-symbol="${esc(s)}" data-add="${addMode ? '1' : '0'}">${esc(shortSym(s))}</button>`).join('')}
            </div>
          </div>
          <div class="st-list-scroll" style="max-height:54dvh;">
            ${ranked.length ? ranked.map((sym, idx) => {
              const q = store.quotesBySymbol[sym] || {};
              const px = Number(q.last), chg = Number(q.change_24h_percent), vol = Number(q.volume_usdt_24h);
              return `
                <div class="st-wl-row ${idx === hiIdx ? 'is-selected' : ''}" data-act="symbol-pick-confirm" data-symbol="${esc(sym)}" data-add="${addMode ? '1' : '0'}">
                  ${coinAvatarHTML(sym)}
                  <div class="st-wl-main">
                    <div class="st-wl-sym-line">
                      <span class="st-wl-sym">${esc(shortSym(sym))}USDT</span>
                      <span class="st-muted" style="font-size:10.5px;">OKX 永续</span>
                    </div>
                    <div class="st-wl-sub st-num">${Number.isFinite(vol) && vol > 0 ? `24h 额 ${formatCompactVol(vol)}` : 'OKX 永续'}</div>
                  </div>
                  <div class="st-wl-right">
                    <span class="st-wl-price st-num">${Number.isFinite(px) && px > 0 ? formatPrice(px) : '—'}</span>
                    <span class="st-wl-chg st-num ${Number.isFinite(chg) ? (chg >= 0 ? 'st-up' : 'st-dn') : 'st-muted'}">${Number.isFinite(chg) ? `${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%` : '—'}</span>
                  </div>
                </div>
              `;
            }).join('') : '<div class="st-empty">没有找到匹配的永续合约</div>'}
          </div>
        </div>
      </div>
    `;
  }

  // ---- 2. Quick Period Overlay (1:1 QuickPeriodOverlay.swift) ----

  function parsePeriodInput(raw) {
    const t = String(raw || '').trim().toLowerCase();
    const map = {
      '1': '1m', '1m': '1m', '3': '3m', '3m': '3m', '5': '5m', '5m': '5m',
      '15': '15m', '15m': '15m', '30': '30m', '30m': '30m',
      '60': '1H', '1h': '1H', '240': '4H', '4h': '4H',
      '720': '12H', '12': '12H', '12h': '12H', '1d': '1D', 'd': '1D', '1440': '1D',
    };
    return map[t] || null;
  }

  function renderQuickPeriodModal(state) {
    const val = state.periodQuery || '';
    const matched = parsePeriodInput(val);
    return `
      <div class="st-backdrop" data-act="close-modal-backdrop" style="background:rgba(0,0,0,0.30);">
        <div class="st-quick-period" role="dialog" aria-label="快速切换周期">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <strong style="font-size:12.5px;">更改时间周期</strong>
            <span class="st-muted" style="font-size:10.5px;">回车确认</span>
          </div>
          <input id="st-quick-period-input" class="st-input st-num" type="text" autocomplete="off"
                 placeholder="如 5 / 15 / 60 / 4h / 12h / 1d" value="${esc(val)}"/>
          <div style="font-size:11px;color:${matched ? 'var(--st-accent)' : 'var(--st-text-muted)'};font-weight:600;">
            ${matched ? `→ 切换为 ${matched}` : '支持：1m · 3m · 5m · 15m · 30m · 1H · 4H · 12H · 1D'}
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:4px;">
            ${PERIODS.map(p => `<button type="button" class="st-btn sm ${matched === p ? 'primary' : ''}" data-act="select-period" data-period="${p}">${p}</button>`).join('')}
          </div>
        </div>
      </div>
    `;
  }

  // ---- 3. Watchlist Screener Filter Popover (1:1 WatchlistFilterPopover.swift) ----

  function renderWatchlistFilterPopover(store, anchor) {
    const f = store.watchlistFilter;
    const base = store.activeCustomWatchlist ? store.activeCustomWatchlist.symbols : store.allUniverseSymbols;
    const nowMs = Date.now();
    const matched = base.filter(s => matchesWatchlistFilter(s, f, store.screenerItems, store.quotesBySymbol, nowMs)).length;
    const activeCnt = countActiveWatchlistFilters(f);
    const activeTLCount = store.screenerCoverage?.trendlines_active ?? Object.values(store.screenerItems).filter(x => x?.tl).length;

    return `
      <div class="st-popover-backdrop" data-act="close-popover"></div>
      <div class="st-popover" style="${positionStyle(anchor)}width:326px;">
        <div class="st-sheet-grabber" style="margin-bottom:8px;"></div>
        <div style="display:flex;align-items:center;gap:6px;margin-bottom:12px;">
          <strong style="font-size:13px;">Watchlist 筛选</strong>
          <span class="st-filter-chip ${activeCnt > 0 ? '' : 'neutral'} st-num">${matched}/${base.length}</span>
          <div class="st-tb-spacer"></div>
          ${activeCnt > 0 ? '<button type="button" class="st-btn sm" style="color:var(--st-accent);border-color:transparent;background:var(--st-accent-soft);" data-act="reset-wl-filter">重置</button>' : ''}
          <button type="button" class="st-sp-icon-btn" style="width:22px;height:22px;" data-act="close-popover">✕</button>
        </div>

        <div class="st-field" style="margin-bottom:10px;">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <label>市场范围</label>
            <span class="st-muted" style="font-size:10px;">过滤美股/盘前合约</span>
          </div>
          <div class="st-seg-track">
            ${[['all', '全部'], ['hideStocks', '隐藏美股'], ['cryptoOnly', '纯加密']].map(([v, l]) => `
              <button type="button" class="st-seg-track-btn ${f.marketScope === v ? 'is-active tone-accent' : ''}" data-act="set-wl-filter" data-field="marketScope" data-val="${v}">${l}</button>
            `).join('')}
          </div>
        </div>

        <div class="st-menu-sep" style="margin:8px 0;"></div>

        <div class="st-field" style="margin-bottom:10px;">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <div style="display:inline-flex;align-items:center;gap:5px;">
              <label>云带方向</label>
              <span class="st-muted" style="font-size:9.5px;font-family:var(--st-mono);">EMA20/50</span>
            </div>
            <div style="display:inline-flex;gap:2px;">
              ${['12H', '4H', '1H'].map(tf => `<button type="button" class="st-micro-tf ${f.cloudTimeframe === tf ? 'is-active' : ''}" data-act="set-wl-filter" data-field="cloudTimeframe" data-val="${tf}">${tf}</button>`).join('')}
            </div>
          </div>
          <div class="st-seg-track">
            ${[['any', '不限', ''], ['bull', '多头云', 'tone-bull'], ['bear', '空头云', 'tone-bear']].map(([v, l, tone]) => `
              <button type="button" class="st-seg-track-btn ${f.cloudDirection === v ? `is-active ${tone}` : ''}" data-act="set-wl-filter" data-field="cloudDirection" data-val="${v}">
                ${v === 'bull' ? '<span style="width:6px;height:6px;border-radius:50%;background:var(--st-bull);"></span>' : v === 'bear' ? '<span style="width:6px;height:6px;border-radius:50%;background:var(--st-bear);"></span>' : ''}
                <span>${l}</span>
              </button>
            `).join('')}
          </div>
        </div>

        <div class="st-menu-sep" style="margin:8px 0;"></div>

        <div class="st-field" style="margin-bottom:10px;">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <label>4H 趋势线位置</label>
            <span class="st-muted st-num" style="font-size:10px;">${activeTLCount} 币有线</span>
          </div>
          <div class="st-seg-track">
            ${[['any', '不限', ''], ['above', '站上趋势线', 'tone-bull'], ['below', '趋势线下方', 'tone-warn']].map(([v, l, tone]) => `
              <button type="button" class="st-seg-track-btn ${f.trendlinePosition === v ? `is-active ${tone}` : ''}" data-act="set-wl-filter" data-field="trendlinePosition" data-val="${v}">${l}</button>
            `).join('')}
          </div>
          <div style="margin-top:4px;">
            ${switchRow('无趋势线的排在后面', f.sinkNoTrendline, 'data-act="toggle-wl-filter-switch" data-field="sinkNoTrendline"')}
          </div>
        </div>

        <div class="st-menu-sep" style="margin:8px 0;"></div>

        <div class="st-field">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <label>周一 1.618 收回</label>
            <div style="display:inline-flex;gap:2px;">
              ${[1, 2, 3].map(d => `<button type="button" class="st-micro-tf ${Number(f.mondayReclaimDays) === d ? 'is-active' : ''}" data-act="set-wl-filter-num" data-field="mondayReclaimDays" data-val="${d}">${d}天</button>`).join('')}
              <span class="st-muted" style="padding:0 2px;">·</span>
              ${['1H', '4H', '12H'].map(tf => `<button type="button" class="st-micro-tf ${f.mondayReclaimTf === tf ? 'is-active' : ''}" data-act="set-wl-filter" data-field="mondayReclaimTf" data-val="${tf}">${tf}</button>`).join('')}
            </div>
          </div>
          <div class="st-seg-track">
            ${[['any', '不限'], ['reclaimed', '上下轨'], ['upperReclaimed', '上轨'], ['lowerReclaimed', '下轨']].map(([v, l]) => `
              <button type="button" class="st-seg-track-btn ${f.mondayReclaim === v ? 'is-active tone-accent' : ''}" data-act="set-wl-filter" data-field="mondayReclaim" data-val="${v}">${l}</button>
            `).join('')}
          </div>
        </div>
      </div>
    `;
  }

  // ---- 4. Indicators Popover (1:1 TopToolbar.swift) ----

  function renderIndicatorsPopover(store, anchor) {
    const ov = store.overlayConfig;
    const row = (key, title, sub, settingsId = null) => `
      <div class="st-toggle-row" style="padding:5px 2px;">
        <div style="min-width:0;flex:1;">
          <div style="font-weight:500;">${title}</div>
          ${sub ? `<div class="st-muted" style="font-size:10.5px;">${sub}</div>` : ''}
        </div>
        ${settingsId ? `<button type="button" class="st-sp-icon-btn" style="width:22px;height:22px;" data-act="open-ind-settings" data-ind="${settingsId}" title="参数与视觉设置">⚙</button>` : ''}
        <button type="button" class="st-switch ${ov[key] ? 'is-on' : ''}" data-act="toggle-overlay" data-key="${key}"></button>
      </div>
    `;

    return `
      <div class="st-popover-backdrop" data-act="close-popover"></div>
      <div class="st-popover" style="${positionStyle(anchor)}width:316px;">
        <div class="st-sheet-grabber" style="margin-bottom:8px;"></div>
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">
          <strong style="font-size:12.5px;">内置原生指标 (1:1 TradingView)</strong>
          <button type="button" class="st-sp-icon-btn" style="width:22px;height:22px;" data-act="close-popover">✕</button>
        </div>
        ${row('showCloud', 'SPIKE 云带 V1.9 (EMA 20/50)', '', 'cloudV19')}
        ${ov.showCloud ? `
          <div style="padding:2px 4px 4px 12px;margin:2px 0 6px;border-left:2px solid var(--st-hairline);">
            ${row('showV19Plans', 'V1.9 历史交易参考框 & R 数字', '')}
            ${row('showV19Markers', 'V1.9 区间外 Stoch 勾叉 (✓ / ×)', '')}
            ${row('useV19CandlePalette', 'V1.9 灰绿 K 线配色 (周一绿)', '')}
            ${row('showV19KeyCandles', 'V1.9 信号关键 K 蓝标', '')}
          </div>
        ` : ''}
        <div class="st-menu-sep"></div>
        ${row('showMondayFib', '周一 1.618 区间线', '')}
        ${row('showInternalFib', '周一内部线 (0.705 / 0.618 / 0.5)', '')}
        ${row('showTrendline', '4H 主趋势线 (全历史淡线)', '', 'cloudV19')}
        <div class="st-menu-sep"></div>
        ${row('showAverages', '双均线 V1.1 (EMA)', `EMA ${store.indicatorSettings.dualMA.shortPeriod}/${store.indicatorSettings.dualMA.midPeriod}/${store.indicatorSettings.dualMA.longPeriod}`, 'dualMA')}
        ${row('showOrderSignalV3', '做单指标 V3.0 (1:1 正式版)', '', 'orderSignalV3')}
        ${row('showVolume', '成交量柱', '')}
        ${row('showGrid', '背景网格线', '')}
        <div class="st-menu-sep"></div>
        ${row('showPaperTrades', '叠加模拟盘进出场点位', `当前账户: ${store.selectedPaperTrack}`)}
      </div>
    `;
  }

  // ---- 5. Appearance Popover (6 Presets + 5 Accents + 3 Glass) ----

  function renderAppearancePopover(store, anchor) {
    return `
      <div class="st-popover-backdrop" data-act="close-popover"></div>
      <div class="st-popover" style="${positionStyle(anchor)}width:336px;">
        <div class="st-sheet-grabber" style="margin-bottom:8px;"></div>
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px;">
          <strong style="font-size:13px;">外观与主题 (1:1 macOS)</strong>
          <button type="button" class="st-sp-icon-btn" style="width:22px;height:22px;" data-act="close-popover">✕</button>
        </div>

        <div class="st-field" style="margin-bottom:12px;">
          <label>6 款预设主题</label>
          <div class="st-theme-grid">
            ${THEME_PRESETS.map(tp => {
              const p = PALETTES[tp.id];
              const active = store.themeMode === tp.id;
              return `
                <button type="button" class="st-theme-card ${active ? 'is-active' : ''}" data-act="set-theme" data-theme="${tp.id}">
                  <div class="st-theme-preview">
                    <div class="st-theme-preview-chrome" style="background:${p.chromeBg};"></div>
                    <div class="st-theme-preview-canvas" style="background:${p.canvasBg};">
                      <span style="position:absolute;left:5px;top:9px;width:4px;height:14px;background:${p.candleBull};border-radius:1px;"></span>
                      <span style="position:absolute;left:13px;top:12px;width:4px;height:12px;background:${p.candleBear};border-radius:1px;"></span>
                      <span style="position:absolute;left:21px;top:6px;width:4px;height:16px;background:${p.candleBull};border-radius:1px;"></span>
                    </div>
                  </div>
                  <span style="font-size:11px;font-weight:600;">${esc(tp.label || tp.name)}</span>
                </button>
              `;
            }).join('')}
          </div>
          <button type="button" class="st-btn sm ${store.themeMode === 'system' ? 'primary' : ''}" style="margin-top:6px;width:100%;" data-act="set-theme" data-theme="system">跟随系统深浅色</button>
        </div>

        <div class="st-field" style="margin-bottom:12px;">
          <label>强调色</label>
          <div class="st-accent-row">
            ${ACCENT_PRESETS.map(ac => `
              <button type="button" class="st-accent-dot ${store.accentPreset === ac.id ? 'is-active' : ''}"
                      style="background:${ac.dark};" data-act="set-accent" data-accent="${ac.id}" title="${esc(ac.label || ac.name)}"></button>
            `).join('')}
          </div>
        </div>

        <div class="st-field">
          <label>面板材质 (玻璃态)</label>
          <div class="st-seg-track">
            ${GLASS_MODES.map(g => `<button type="button" class="st-seg-track-btn ${store.glassMode === g.id ? 'is-active tone-accent' : ''}" data-act="set-glass" data-glass="${g.id}">${esc(g.label || g.name)}</button>`).join('')}
          </div>
          <div style="margin-top:6px;">
            ${switchRow('壳透底稳（图表画布保持纯实底）', store.solidCanvasGuard, 'data-act="toggle-solid-guard-btn"')}
          </div>
        </div>
      </div>
    `;
  }

  // ---- 6. Indicator Settings Modal (All toggles use .st-switch) ----

  function renderIndicatorSettingsModal(store, section = 'cloudV19') {
    const s = store.indicatorSettings;
    let content = '';
    if (section === 'cloudV19') {
      const c = s.cloudV19;
      content = `
        <div class="st-field">
          <label>参考框计算周期</label>
          <div class="st-seg-track">
            ${['12H', '4H', '1H', '15m'].map(tf => `<button type="button" class="st-seg-track-btn ${c.planTimeframe === tf ? 'is-active tone-accent' : ''}" data-act="set-ind" data-sec="cloudV19" data-k="planTimeframe" data-v="${tf}">${tf}</button>`).join('')}
          </div>
        </div>
        ${switchRow('锁定 12H 云带主方向', c.lock12HCloudDirection, 'data-act="toggle-ind-bool" data-sec="cloudV19" data-k="lock12HCloudDirection"')}
        <div class="st-kv-grid">
          <div class="st-field"><label>BTC/ETH 止损 %</label><input class="st-input" type="number" step="0.1" value="${c.btcEthStopPct}" data-act="set-ind-num" data-sec="cloudV19" data-k="btcEthStopPct"/></div>
          <div class="st-field"><label>山寨止损 %</label><input class="st-input" type="number" step="0.1" value="${c.otherStopPct}" data-act="set-ind-num" data-sec="cloudV19" data-k="otherStopPct"/></div>
        </div>
        <div class="st-field">
          <label>Stoch 勾叉区间边界</label>
          <div class="st-seg-track">
            ${[['mondayBounds', '周一高低点'], ['fib1618', '周一 ±1.618']].map(([v, l]) => `<button type="button" class="st-seg-track-btn ${c.markerBoundary === v ? 'is-active tone-accent' : ''}" data-act="set-ind" data-sec="cloudV19" data-k="markerBoundary" data-v="${v}">${l}</button>`).join('')}
          </div>
        </div>
        ${switchRow('参考框显示 R 盈亏刻度标签', c.showRLabels, 'data-act="toggle-ind-bool" data-sec="cloudV19" data-k="showRLabels"')}
        ${switchRow('4H 主趋势线：显示上升支撑线', c.tlShowSupport, 'data-act="toggle-ind-bool" data-sec="cloudV19" data-k="tlShowSupport"')}
        ${switchRow('4H 主趋势线：显示左侧延伸导引线', c.tlLeftGuide, 'data-act="toggle-ind-bool" data-sec="cloudV19" data-k="tlLeftGuide"')}
        <div class="st-kv-grid">
          <div class="st-field"><label>多头云带颜色</label><input class="st-input" type="color" value="${c.cloudBullHex}" data-act="set-ind-str" data-sec="cloudV19" data-k="cloudBullHex"/></div>
          <div class="st-field"><label>空头云带颜色</label><input class="st-input" type="color" value="${c.cloudBearHex}" data-act="set-ind-str" data-sec="cloudV19" data-k="cloudBearHex"/></div>
          <div class="st-field"><label>云带透明度 (${Math.round(c.cloudOpacity * 100)}%)</label><input type="range" min="0.05" max="0.6" step="0.01" value="${c.cloudOpacity}" data-act="set-ind-num" data-sec="cloudV19" data-k="cloudOpacity"/></div>
          <div class="st-field"><label>参考框透明度 (${Math.round(c.planOpacity * 100)}%)</label><input type="range" min="0.08" max="0.6" step="0.01" value="${c.planOpacity}" data-act="set-ind-num" data-sec="cloudV19" data-k="planOpacity"/></div>
        </div>
      `;
    } else if (section === 'monthFib') {
      const m = s.monthFib;
      content = `
        <div class="st-kv-grid">
          <div class="st-field"><label>上轨 1.618 颜色</label><input class="st-input" type="color" value="${m.upper1618Hex}" data-act="set-ind-str" data-sec="monthFib" data-k="upper1618Hex"/></div>
          <div class="st-field"><label>下轨 1.618 颜色</label><input class="st-input" type="color" value="${m.lower1618Hex}" data-act="set-ind-str" data-sec="monthFib" data-k="lower1618Hex"/></div>
          <div class="st-field"><label>线宽</label><input class="st-input" type="number" step="0.2" min="0.5" max="4" value="${m.lineWidth}" data-act="set-ind-num" data-sec="monthFib" data-k="lineWidth"/></div>
          <div class="st-field"><label>历史透明度</label><input type="range" min="0.15" max="1" step="0.05" value="${m.historyOpacity}" data-act="set-ind-num" data-sec="monthFib" data-k="historyOpacity"/></div>
        </div>
        <div class="st-field">
          <label>线型</label>
          <div class="st-seg-track">
            ${[['solid', '实线'], ['dashed', '虚线']].map(([v, l]) => `<button type="button" class="st-seg-track-btn ${m.lineStyle === v ? 'is-active tone-accent' : ''}" data-act="set-ind" data-sec="monthFib" data-k="lineStyle" data-v="${v}">${l}</button>`).join('')}
          </div>
        </div>
        ${switchRow('显示月首周高低边界线', m.showFirstWeekBounds, 'data-act="toggle-ind-bool" data-sec="monthFib" data-k="showFirstWeekBounds"')}
        ${switchRow('显示月首周底色阴影', m.showFirstWeekShade, 'data-act="toggle-ind-bool" data-sec="monthFib" data-k="showFirstWeekShade"')}
        ${switchRow('线上显示价格标签', m.showPriceLabels, 'data-act="toggle-ind-bool" data-sec="monthFib" data-k="showPriceLabels"')}
      `;
    } else if (section === 'dualMA') {
      const d = s.dualMA;
      content = `
        <div class="st-kv-grid">
          <div class="st-field"><label>短周期 EMA</label><input class="st-input" type="number" min="2" max="500" value="${d.shortPeriod}" data-act="set-ind-num" data-sec="dualMA" data-k="shortPeriod"/></div>
          <div class="st-field"><label>短线颜色</label><input class="st-input" type="color" value="${d.shortHex}" data-act="set-ind-str" data-sec="dualMA" data-k="shortHex"/></div>
          <div class="st-field"><label>中周期 EMA</label><input class="st-input" type="number" min="2" max="500" value="${d.midPeriod}" data-act="set-ind-num" data-sec="dualMA" data-k="midPeriod"/></div>
          <div class="st-field"><label>中线颜色</label><input class="st-input" type="color" value="${d.midHex}" data-act="set-ind-str" data-sec="dualMA" data-k="midHex"/></div>
          <div class="st-field"><label>长周期 EMA</label><input class="st-input" type="number" min="2" max="500" value="${d.longPeriod}" data-act="set-ind-num" data-sec="dualMA" data-k="longPeriod"/></div>
          <div class="st-field"><label>长线颜色</label><input class="st-input" type="color" value="${d.longHex}" data-act="set-ind-str" data-sec="dualMA" data-k="longHex"/></div>
        </div>
      `;
    } else {
      const v = s.orderSignalV3;
      content = `
        <div class="st-kv-grid">
          <div class="st-field"><label>超短线过滤窗口 (小时)</label><input class="st-input" type="number" min="1" max="168" value="${v.ultraShortFilterHours}" data-act="set-ind-num" data-sec="orderSignalV3" data-k="ultraShortFilterHours"/></div>
          <div class="st-field"><label>VWAP 乖离倍数</label><input class="st-input" type="number" step="0.02" min="1" max="3" value="${v.vwapMult}" data-act="set-ind-num" data-sec="orderSignalV3" data-k="vwapMult"/></div>
        </div>
        ${switchRow('显示动态支撑/阻力线', v.showSRLines, 'data-act="toggle-ind-bool" data-sec="orderSignalV3" data-k="showSRLines"')}
        ${switchRow('右上角显示多空震荡徽章', v.showOscBadge, 'data-act="toggle-ind-bool" data-sec="orderSignalV3" data-k="showOscBadge"')}
      `;
    }

    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal" role="dialog" aria-label="指标设置">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>指标参数与视觉设置</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div style="padding:8px 16px;border-bottom:1px solid var(--st-hairline);">
            <div class="st-seg-track">
              ${[
                ['cloudV19', '云带 V1.9'],
                ['dualMA', '双均线'],
                ['orderSignalV3', '做单 V3.0'],
              ].map(([id, label]) => `<button type="button" class="st-seg-track-btn ${section === id ? 'is-active tone-accent' : ''}" data-act="open-ind-settings" data-ind="${id}">${label}</button>`).join('')}
            </div>
          </div>
          <div class="st-modal-body">${content}</div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="reset-ind-section" data-sec="${section}">恢复默认</button>
            <button type="button" class="st-btn primary" data-act="close-modal">完成</button>
          </div>
        </div>
      </div>
    `;
  }

  // ---- 7. Chart & Fib Settings Modal ----

  function renderChartSettingsModal(store) {
    const cs = store.candleStyle;
    const fib = store.fibSettings;
    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal" role="dialog" aria-label="图表设置">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>图表样式与画图设置</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div class="st-modal-body">
            ${switchRow('使用自定义涨跌 K 线颜色', cs.useCustomColors, 'data-act="toggle-cs-bool" data-k="useCustomColors"')}
            ${cs.useCustomColors ? `
              <div class="st-kv-grid">
                <div class="st-field"><label>阳线颜色</label><input class="st-input" type="color" value="${cs.upBodyHex}" data-act="set-cs-str" data-k="upBodyHex"/></div>
                <div class="st-field"><label>阴线颜色</label><input class="st-input" type="color" value="${cs.downBodyHex}" data-act="set-cs-str" data-k="downBodyHex"/></div>
              </div>
            ` : ''}
            ${switchRow('显示最新价虚线', cs.showLastPriceLine, 'data-act="toggle-cs-bool" data-k="showLastPriceLine"')}
            ${switchRow('右轴显示 K 线收盘倒计时', cs.showCountdown, 'data-act="toggle-cs-bool" data-k="showCountdown"')}
            <div class="st-menu-sep"></div>
            <strong style="font-size:12px;">斐波那契回撤绘图</strong>
            ${switchRow('向右无限延伸', fib.extendRight, 'data-act="toggle-fib-bool" data-k="extendRight"')}
            ${switchRow('显示比例标签', fib.showLabels, 'data-act="toggle-fib-bool" data-k="showLabels"')}
            ${switchRow('显示对应价格', fib.showPrices, 'data-act="toggle-fib-bool" data-k="showPrices"')}
            <div class="st-field">
              <label>区间背景透明度 (${Math.round((fib.fillOpacity ?? 0.08) * 100)}%)</label>
              <input type="range" min="0" max="0.4" step="0.02" value="${fib.fillOpacity ?? 0.08}" data-act="set-fib-opacity"/>
            </div>
            <div class="st-fib-grid">
              ${(fib.levels || []).map((lv, idx) => `
                <div class="st-fib-item">
                  <button type="button" class="st-switch ${lv.enabled ? 'is-on' : ''}" data-act="toggle-fib-level" data-idx="${idx}" aria-label="开关比例"></button>
                  <span class="st-num" style="font-size:11.5px;min-width:40px;">${lv.ratio}</span>
                  <input type="color" class="st-fib-color" value="${lv.color || '#787B86'}" data-act="set-fib-level-color" data-idx="${idx}"/>
                </div>
              `).join('')}
            </div>
          </div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="reset-chart-settings">恢复默认</button>
            <button type="button" class="st-btn primary" data-act="close-modal">完成</button>
          </div>
        </div>
      </div>
    `;
  }

  // ---- 8. 1:1 macOS Dual-Mode Alert Creator Modal (Price + Full Condition Builder) ----

  function renderAlertCreatorModal(store, state) {
    const sym = state.symbol || store.activeTab.symbol;
    const mode = state.mode || 'price';
    const q = store.quotesBySymbol[sym];
    const last = Number(q?.last) || (store.activeTab.candles.at(-1)?.close ?? 0);
    const defaultPrice = state.price != null ? state.price : last;

    const targetScope = state.targetScope || 'symbol';
    const condKind = state.condKind || 'fanshen';
    const selTfs = Array.isArray(state.timeframes) && state.timeframes.length ? state.timeframes : (condKind === 'order_v3' ? ['5m', '15m'] : condKind === 'tl4h_touch' ? ['15m', '1H'] : ['1H', '4H']);
    const selSigs = Array.isArray(state.signals) && state.signals.length ? state.signals : ['agg_perfect', 'spa', 'real'];
    const boundary = state.boundary || 'week_1618';
    const condDir = state.condDirection || 'both';
    const minTv = Number(state.minTurnoverMusd ?? 5);

    const tfChoices = condKind === 'order_v3' ? ['5m', '15m']
      : condKind === 'tl4h_touch' ? ['5m', '15m', '1H']
        : condKind === 'tl4h_break' ? ['1H']
          : condKind === 'cloud_12h' ? ['12H']
            : ['15m', '30m', '1H', '4H', '12H', '1D'];

    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal" style="max-width:448px;" role="dialog" aria-label="添加报警">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <div style="display:flex;align-items:center;gap:8px;">
              ${coinAvatarHTML(sym, 'sm')}
              <div>
                <h3 style="margin:0;">添加报警 · ${esc(shortSym(sym))}USDT</h3>
                <div class="st-muted" style="font-size:10.5px;">${mode === 'price' ? `当前参考价 ${last ? formatPrice(last) : '—'} · 实时监控推送` : '24h 后台收盘确认检测 · 推送 TG / Bark'}</div>
              </div>
            </div>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div class="st-modal-body">
            <div class="st-seg-track">
              <button type="button" class="st-seg-track-btn ${mode === 'price' ? 'is-active tone-accent' : ''}" data-act="switch-alert-mode" data-mode="price">价格涨跌破</button>
              <button type="button" class="st-seg-track-btn ${mode === 'condition' ? 'is-active tone-accent' : ''}" data-act="switch-alert-mode" data-mode="condition">条件信号报警</button>
            </div>
            <input type="hidden" id="st-al-symbol" value="${esc(sym)}"/>
            <input type="hidden" id="st-al-ref" value="${last || ''}"/>
            ${mode === 'price' ? `
              <div class="st-field">
                <label>目标价格</label>
                <input id="st-al-price" class="st-input st-num" type="number" step="any" value="${defaultPrice || ''}"/>
              </div>
              <div class="st-field">
                <label>触发方向</label>
                <select id="st-al-dir" class="st-select">
                  <option value="above" ${defaultPrice >= last ? 'selected' : ''}>价格上穿 (≥ 目标价)</option>
                  <option value="below" ${defaultPrice < last ? 'selected' : ''}>价格下破 (≤ 目标价)</option>
                </select>
              </div>
            ` : `
              <div class="st-field">
                <label>监控范围</label>
                <div class="st-seg-track">
                  ${[['symbol', `仅 ${shortSym(sym)}`], ['watchlist', '自选列表'], ['all', '全市场']].map(([k, l]) => `
                    <button type="button" class="st-seg-track-btn ${targetScope === k ? 'is-active tone-accent' : ''}" data-act="alert-draft-set" data-k="targetScope" data-v="${k}">${esc(l)}</button>
                  `).join('')}
                </div>
              </div>
              <div class="st-field">
                <label>信号类型</label>
                <div class="st-rule-chips">
                  ${[
                    ['fanshen', '1.618 勾叉 ✓/×'],
                    ['order_v3', '做单指标 V3.0'],
                    ['tl4h_break', '4H趋势线 1H破'],
                    ['tl4h_touch', '4H趋势线 触达'],
                    ['cloud_12h', '12H 云带收回'],
                  ].map(([k, l]) => `
                    <button type="button" class="st-rule-chip ${condKind === k ? 'is-active' : ''}" data-act="alert-draft-kind" data-v="${k}">${l}</button>
                  `).join('')}
                </div>
              </div>
              <div class="st-field">
                <label>触发周期 (可多选)</label>
                <div class="st-rule-chips">
                  ${tfChoices.map(tf => `
                    <button type="button" class="st-rule-chip st-num ${selTfs.includes(tf) ? 'is-active' : ''}" data-act="alert-draft-toggle-arr" data-k="timeframes" data-v="${tf}">${tf}</button>
                  `).join('')}
                </div>
              </div>
              ${condKind === 'fanshen' ? `
                <div class="st-field">
                  <label>触发边界</label>
                  <div class="st-seg-track">
                    ${[['week_1618', '周 1.618'], ['monday_hl', '周一高低']].map(([k, l]) => `
                      <button type="button" class="st-seg-track-btn ${boundary === k ? 'is-active' : ''}" data-act="alert-draft-set" data-k="boundary" data-v="${k}">${l}</button>
                    `).join('')}
                  </div>
                </div>
              ` : ''}
              ${condKind === 'order_v3' ? `
                <div class="st-field">
                  <label>精选档位</label>
                  <div class="st-rule-chips">
                    ${[['agg_perfect', '⭐聚RR≥3'], ['agg', '🔥聚全'], ['spa', 'SPA'], ['real', 'Real']].map(([k, l]) => `
                      <button type="button" class="st-rule-chip ${selSigs.includes(k) ? 'is-active' : ''}" data-act="alert-draft-toggle-arr" data-k="signals" data-v="${k}">${l}</button>
                    `).join('')}
                  </div>
                </div>
              ` : ''}
              ${['fanshen', 'order_v3', 'cloud_12h'].includes(condKind) ? `
                <div class="st-field">
                  <label>方向过滤</label>
                  <div class="st-seg-track">
                    ${[['both', '双向'], ['long', '仅多'], ['short', '仅空']].map(([k, l]) => `
                      <button type="button" class="st-seg-track-btn ${condDir === k ? 'is-active' : ''}" data-act="alert-draft-set" data-k="condDirection" data-v="${k}">${l}</button>
                    `).join('')}
                  </div>
                </div>
              ` : ''}
              ${targetScope === 'all' ? `
                <div class="st-field">
                  <label>24h 成交额门槛</label>
                  <div class="st-seg-track">
                    ${[[0, '不限'], [2, '≥2M'], [5, '≥5M'], [20, '≥20M']].map(([v, l]) => `
                      <button type="button" class="st-seg-track-btn st-num ${Math.abs(minTv - v) < 0.01 ? 'is-active' : ''}" data-act="alert-draft-set" data-k="minTurnoverMusd" data-v="${v}">${l}</button>
                    `).join('')}
                  </div>
                </div>
              ` : ''}
            `}
            <div class="st-field">
              <label>备注 (可选)</label>
              <input id="st-al-note" class="st-input" type="text" placeholder="${mode === 'price' ? '如：突破前高留意' : '条件满足时推送备注'}" value="${esc(state.note || '')}"/>
            </div>
          </div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="close-modal">取消</button>
            <button type="button" class="st-btn primary" data-act="submit-alert" data-mode="${mode}">创建报警</button>
          </div>
        </div>
      </div>
    `;
  }

  // ---- 9. Personal Notification Profile Modal ----

  function renderNotifyProfileModal(store, testNote = '') {
    const p = store.notifyProfile;
    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal" role="dialog" aria-label="个人通知配置">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>个人通知通道设置 (仅存本机浏览器)</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div class="st-modal-body">
            <div class="st-muted" style="font-size:11.5px;line-height:1.5;">
              与 macOS 客户端一致：此处配置保存在本机浏览器，不上传服务器、不影响系统默认推送渠道。
            </div>
            <div class="st-field">
              <label>设备/个人称呼前缀</label>
              <input id="st-np-name" class="st-input" type="text" placeholder="例如：iPhone / Mac 网页" value="${esc(p.displayName)}"/>
            </div>
            <label class="st-toggle-row" style="cursor:pointer;">
              <span>启用自定义 Bark 推送</span>
              <input id="st-np-bark-on" type="checkbox" ${p.customBarkEnabled ? 'checked' : ''}/>
            </label>
            <div class="st-field">
              <label>Bark URL</label>
              <input id="st-np-bark-url" class="st-input" type="url" placeholder="https://api.day.app/YOUR_KEY/" value="${esc(p.barkURL)}"/>
            </div>
            <label class="st-toggle-row" style="cursor:pointer;">
              <span>启用自定义 Telegram Bot</span>
              <input id="st-np-tg-on" type="checkbox" ${p.customTelegramEnabled ? 'checked' : ''}/>
            </label>
            <div class="st-kv-grid">
              <div class="st-field"><label>Bot Token</label><input id="st-np-tg-token" class="st-input" type="password" value="${esc(p.telegramBotToken)}"/></div>
              <div class="st-field"><label>Chat ID</label><input id="st-np-tg-chat" class="st-input" type="text" value="${esc(p.telegramChatId)}"/></div>
            </div>
            ${testNote ? `<div class="st-filter-chip" style="padding:6px 10px;border-radius:7px;">${esc(testNote)}</div>` : ''}
          </div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="test-notify-profile">发送测试推送</button>
            <button type="button" class="st-btn primary" data-act="save-notify-profile">保存配置</button>
          </div>
        </div>
      </div>
    `;
  }

  // ---- 10. 1:1 macOS Strategy Booklet Tear Sheet + Create List + Text Annotation + Replay Date Modals ----

  function fmtUsdt(v) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '—';
    if (Math.abs(n) >= 10000) return `${(n / 10000).toFixed(2)}万U`;
    return `${n.toLocaleString('en-US', { maximumFractionDigits: 2 })}U`;
  }

  function renderEquityCurveSVG(points, logScale = false) {
    if (!Array.isArray(points) || points.length < 2) return '';
    const W = 720, H = 200, padL = 56, padR = 26, padT = 12, padB = 26;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const vals = points.map(p => Math.max(1, Number(Array.isArray(p) ? p[1] : p.equity) || 1));
    const ts = points.map(p => Number(Array.isArray(p) ? p[0] : p.time_ms) || 0);
    const yVals = logScale ? vals.map(v => Math.log10(v)) : vals;
    let minY = Math.min(...yVals), maxY = Math.max(...yVals);
    if (maxY <= minY) { maxY = minY + 1; }
    const pad = (maxY - minY) * 0.08;
    minY -= pad; maxY += pad;
    const minT = ts[0], maxT = Math.max(ts[ts.length - 1], minT + 1);
    const xOf = (t) => padL + ((t - minT) / (maxT - minT)) * plotW;
    const yOf = (yv) => padT + (1 - (yv - minY) / (maxY - minY)) * plotH;

    const polyPts = points.map((_, i) => `${xOf(ts[i]).toFixed(1)},${yOf(yVals[i]).toFixed(1)}`).join(' ');
    const areaPts = `${xOf(ts[0]).toFixed(1)},${(padT + plotH).toFixed(1)} ${polyPts} ${xOf(ts[ts.length - 1]).toFixed(1)},${(padT + plotH).toFixed(1)}`;
    const isPos = vals[vals.length - 1] >= vals[0];
    const strokeCol = isPos ? '#22AB94' : '#F23645';

    const gridYs = [0, 0.33, 0.66, 1].map(f => {
      const yv = minY + (maxY - minY) * f;
      const realV = logScale ? Math.pow(10, yv) : yv;
      const py = yOf(yv);
      return `<line x1="${padL}" y1="${py.toFixed(1)}" x2="${W - padR}" y2="${py.toFixed(1)}" stroke="var(--st-hairline)" stroke-dasharray="3 3"/><text x="${padL - 6}" y="${(py + 3.5).toFixed(1)}" text-anchor="end" fill="var(--st-text-muted)" font-size="10">${esc(fmtUsdt(realV))}</text>`;
    }).join('');

    const yearTicks = [0, 0.25, 0.5, 0.75, 1].map(f => {
      const t = minT + (maxT - minT) * f;
      const d = new Date(t);
      const lbl = `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}`;
      const anchor = f === 0 ? 'start' : f === 1 ? 'end' : 'middle';
      return `<text x="${xOf(t).toFixed(1)}" y="${H - 6}" text-anchor="${anchor}" fill="var(--st-text-muted)" font-size="10">${lbl}</text>`;
    }).join('');

    return `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;border-radius:8px;background:var(--st-row-hover);border:1px solid var(--st-hairline);">
        <defs>
          <linearGradient id="stEqGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${strokeCol}" stop-opacity="0.28"/>
            <stop offset="100%" stop-color="${strokeCol}" stop-opacity="0.01"/>
          </linearGradient>
        </defs>
        ${gridYs}
        <polygon points="${areaPts}" fill="url(#stEqGrad)"/>
        <polyline points="${polyPts}" fill="none" stroke="${strokeCol}" stroke-width="2" stroke-linejoin="round"/>
        ${yearTicks}
      </svg>
    `;
  }

  function renderBookletModal(store, state = {}) {
    const track = store.selectedPaperTrack;
    const research = store.bookletResearch;
    const acct = research?.accounts?.[track] || null;
    const hist = store.bookletHistory[track] || null;
    const sum = hist?.summary || null;
    const yearly = Array.isArray(hist?.yearly) ? hist.yearly : [];
    const logEq = Boolean(state.logEquity);

    const fmtCell = (v) => {
      if (typeof v === 'number' && Number.isFinite(v)) {
        return Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(2);
      }
      return String(v ?? '—');
    };

    const renderTable = (title, headers, rows) => {
      if (!Array.isArray(headers) || !Array.isArray(rows) || !rows.length) return '';
      return `
        <div class="st-bk-section">
          <h4>${esc(title)}</h4>
          <div class="st-bk-table-wrap">
            <table class="st-bk-table">
              <thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead>
              <tbody>
                ${rows.map(r => `<tr>${r.map((cell, ci) => `<td class="${ci > 0 ? 'st-num' : ''}">${esc(fmtCell(cell))}</td>`).join('')}</tr>`).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;
    };

    const maxYrAbs = yearly.length ? Math.max(10, ...yearly.map(y => Math.abs(Number(y[1]) || 0))) : 100;

    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal xl" role="dialog" aria-label="策略说明小册">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <div style="display:flex;align-items:center;gap:10px;min-width:0;">
              <h3 style="margin:0;font-size:17px;">${esc(track)}</h3>
              ${acct?.status ? `<span class="st-tag neutral">${esc(acct.status)}</span>` : ''}
            </div>
            <div style="display:flex;align-items:center;gap:8px;">
              <button type="button" class="st-btn sm primary" data-act="open-booklet-replay-tab">历史开仓回放</button>
              <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
            </div>
          </div>
          <div class="st-bk-ribbon">
            ${STRATEGY_TRACKS.map(t => `
              <button type="button" class="st-seg-pill ${t.key === track ? 'is-active' : ''}" data-act="select-booklet-track-btn" data-track="${esc(t.key)}">${esc(t.key)}</button>
            `).join('')}
          </div>
          <div class="st-modal-body" style="gap:16px;">
            ${sum ? `
              <div class="st-bk-kpis">
                <div class="st-kv-card"><span>起始资金</span><strong class="st-num">${fmtUsdt(sum.start)}</strong></div>
                <div class="st-kv-card"><span>期末净值</span><strong class="st-num ${Number(sum.pnl) >= 0 ? 'st-up' : 'st-dn'}">${fmtUsdt(sum.end)}</strong></div>
                <div class="st-kv-card"><span>最大回撤</span><strong class="st-num st-dn">−${Math.abs(Number(sum.max_drawdown_pct || 0)).toFixed(2)}%</strong></div>
                <div class="st-kv-card"><span>胜率</span><strong class="st-num">${Number(sum.win_pct || 0).toFixed(1)}%</strong></div>
                <div class="st-kv-card"><span>盈亏比 (PF)</span><strong class="st-num">${Number.isFinite(Number(sum.profit_factor)) ? Number(sum.profit_factor).toFixed(2) : '—'}</strong></div>
                <div class="st-kv-card"><span>成交笔数</span><strong class="st-num">${Number(sum.trades || 0)}</strong></div>
              </div>
            ` : ''}

            ${Array.isArray(hist?.points) && hist.points.length > 1 ? `
              <div class="st-bk-section">
                <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">
                  <h4 style="margin:0;">历史资金净值曲线 (${hist.points.length} 个结算点)</h4>
                  <div class="st-seg-track" style="width:110px;">
                    <button type="button" class="st-seg-track-btn ${!logEq ? 'is-active' : ''}" data-act="toggle-booklet-log" data-log="0">线性</button>
                    <button type="button" class="st-seg-track-btn ${logEq ? 'is-active' : ''}" data-act="toggle-booklet-log" data-log="1">对数</button>
                  </div>
                </div>
                ${renderEquityCurveSVG(hist.points, logEq)}
              </div>
            ` : ''}

            ${yearly.length ? `
              <div class="st-bk-section">
                <h4>年度收益分布</h4>
                <div class="st-bk-bars">
                  ${yearly.map(([yr, pct]) => {
                    const n = Number(pct) || 0;
                    const w = Math.max(4, Math.min(100, (Math.abs(n) / maxYrAbs) * 100));
                    return `
                      <div class="st-bk-barrow">
                        <span class="st-num" style="width:42px;color:var(--st-text-2);">${esc(yr)}</span>
                        <div class="st-bk-bartrack"><div class="st-bk-barfill ${n >= 0 ? 'up' : 'dn'}" style="width:${w.toFixed(1)}%;"></div></div>
                        <span class="st-num ${n >= 0 ? 'st-up' : 'st-dn'}" style="width:68px;text-align:right;font-weight:600;">${n >= 0 ? '+' : ''}${n.toFixed(1)}%</span>
                      </div>
                    `;
                  }).join('')}
                </div>
              </div>
            ` : ''}

            ${acct?.note ? `
              <div class="st-bk-note">${esc(acct.note)}</div>
            ` : ''}

            ${acct ? renderTable('分阶段独立交易统计', acct.headers, acct.rows) : ''}
            ${acct ? renderTable('资金账户阶段统计', acct.capital_headers, acct.capital_rows) : ''}

            ${research ? `
              <div class="st-bk-footnotes">
                ${research.comparison ? `<div><strong>随机对照口径：</strong>${esc(research.comparison)}</div>` : ''}
                ${research.methodology ? `<div><strong>研究方法：</strong>${esc(typeof research.methodology === 'string' ? research.methodology : JSON.stringify(research.methodology))}</div>` : ''}
                ${research.period_note ? `<div><strong>区间说明：</strong>${esc(research.period_note)}</div>` : ''}
              </div>
            ` : '<div class="st-empty">正在读取策略研究小册数据…</div>'}
          </div>
          <div class="st-modal-foot">
            <span class="st-muted" style="margin-right:auto;font-size:11px;">${research?.reviewed_on ? `复核日期 ${esc(research.reviewed_on)}` : '历史研究与前向模拟，不构成实盘准入'}</span>
            <button type="button" class="st-btn primary" data-act="close-modal">关闭</button>
          </div>
        </div>
      </div>
    `;
  }

  function renderTextAnnotationModal(state = {}) {
    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal sm" role="dialog" aria-label="图表文本标注">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>${state.editingId ? '编辑文本标注' : '添加图表文本标注'}</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div class="st-modal-body">
            <div class="st-field">
              <label>标注文字（价格 ${state.point?.price ? formatPrice(state.point.price) : '—'}）</label>
              <input id="st-text-ann-input" class="st-input" type="text" placeholder="输入备注，如：周一下轨假跌破 / 关键阻力" value="${esc(state.text || '')}"/>
            </div>
          </div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="close-modal">取消</button>
            <button type="button" class="st-btn primary" data-act="submit-text-annotation">确认添加</button>
          </div>
        </div>
      </div>
    `;
  }

  function renderReplayDateModal(store) {
    const tab = store.activeTab;
    const defDate = tab.barReplayCursorTime
      ? new Date(tab.barReplayCursorTime * 1000)
      : new Date(Date.now() - 3 * 86400_000);
    const pad = (n) => String(n).padStart(2, '0');
    const localVal = `${defDate.getFullYear()}-${pad(defDate.getMonth() + 1)}-${pad(defDate.getDate())}T${pad(defDate.getHours())}:${pad(defDate.getMinutes())}`;
    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal sm" role="dialog" aria-label="选择回放起始时间">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>跳转到指定日期回放</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div class="st-modal-body">
            <div class="st-field">
              <label>起始时间（本机时区 / 北京时间）</label>
              <input id="st-replay-date-input" class="st-input st-num" type="datetime-local" value="${localVal}"/>
            </div>
            <div class="st-rule-chips">
              ${[['24h', '1天前', 1], ['3d', '3天前', 3], ['7d', '7天前', 7], ['14d', '14天前', 14], ['30d', '30天前', 30]].map(([, lbl, d]) => `
                <button type="button" class="st-rule-chip" data-act="jump-replay-days" data-days="${d}">${lbl}</button>
              `).join('')}
            </div>
          </div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="close-modal">取消</button>
            <button type="button" class="st-btn primary" data-act="submit-replay-date">从此时点回放</button>
          </div>
        </div>
      </div>
    `;
  }

  function renderCreateListModal() {
    return `
      <div class="st-backdrop" data-act="close-modal-backdrop">
        <div class="st-modal sm" role="dialog" aria-label="新建自定义列表">
          <div class="st-sheet-grabber"></div>
          <div class="st-modal-head">
            <h3>新建自选列表</h3>
            <button type="button" class="st-sp-icon-btn" data-act="close-modal">✕</button>
          </div>
          <div class="st-modal-body">
            <div class="st-field">
              <label>列表名称</label>
              <input id="st-new-list-name" class="st-input" type="text" placeholder="例如：主流币 / AI 板块 / 本周重点"/>
            </div>
          </div>
          <div class="st-modal-foot">
            <button type="button" class="st-btn" data-act="close-modal">取消</button>
            <button type="button" class="st-btn primary" data-act="submit-create-list">创建</button>
          </div>
        </div>
      </div>
    `;
  }

  // ---- 11. Anchored Dropdown & Context Menus ----

  function renderAnchoredMenu(store, menu) {
    if (!menu) return '';
    const style = positionStyle(menu.anchor);
    let items = '';

    if (menu.kind === 'source') {
      items = `
        <button type="button" class="st-menu-item" data-act="open-create-list">＋ 创建新列表…</button>
        <div class="st-menu-sep"></div>
        <div class="st-menu-label">内置列表与信号源</div>
        ${SIGNAL_SOURCES.map(s => `
          <button type="button" class="st-menu-item ${store.selectedSource === s.id && !store.activeCustomListId ? 'is-active' : ''}" data-act="select-source" data-source="${s.id}">
            <span>${esc(s.title)}</span><small class="st-muted">${s.glyph}</small>
          </button>
        `).join('')}
        ${store.customWatchlists.length ? `
          <div class="st-menu-sep"></div>
          <div class="st-menu-label">我的列表</div>
          ${store.customWatchlists.map(cl => `
            <div style="display:flex;align-items:center;gap:4px;">
              <button type="button" class="st-menu-item ${store.activeCustomListId === cl.id ? 'is-active' : ''}" data-act="select-custom-list" data-list-id="${esc(cl.id)}" style="flex:1;">
                <span>${esc(cl.name)}</span><small class="st-muted">${cl.symbols.length}</small>
              </button>
              <button type="button" class="st-sp-icon-btn" style="width:22px;height:22px;" data-act="delete-custom-list" data-list-id="${esc(cl.id)}" title="删除列表">✕</button>
            </div>
          `).join('')}
        ` : ''}
        <div class="st-menu-sep"></div>
        <div class="st-menu-label">按标签颜色查看</div>
        ${FLAG_COLORS.map(fc => {
          const n = Object.values(store.symbolFlags).filter(v => v === fc.id).length;
          return `
            <button type="button" class="st-menu-item" data-act="select-flag-list" data-color="${fc.id}">
              <span style="display:inline-flex;align-items:center;gap:6px;">${flagRibbonSVG(fc.hex, 10, 11)}${fc.title}</span>
              <small class="st-muted st-num">${n}</small>
            </button>
          `;
        }).join('')}
      `;
    } else if (menu.kind === 'listMore') {
      const src = store.selectedSource;
      const isWL = src === 'watchlist' || src === 'flagged';
      if (isWL) {
        items = `
          ${src === 'watchlist' ? `<button type="button" class="st-menu-item" data-act="open-wl-filter">筛选条件…</button><div class="st-menu-sep"></div>` : ''}
          <div class="st-menu-label">排序方式</div>
          ${WATCHLIST_SORTS.map(so => `
            <button type="button" class="st-menu-item ${store.watchlistSortMode === so.id ? 'is-active' : ''}" data-act="set-wl-sort" data-sort="${so.id}">${so.label}</button>
          `).join('')}
          <div class="st-menu-sep"></div>
          ${src === 'watchlist'
            ? '<button type="button" class="st-menu-item" data-act="restore-all-wl">恢复全部 OKX 永续列表</button>'
            : '<button type="button" class="st-menu-item danger" data-act="clear-flags">清空当前标签列表</button>'}
        `;
      } else {
        items = `
          <div class="st-menu-label">信号筛选</div>
          <button type="button" class="st-menu-item ${store.dedupeSignalBySymbol[src] ? 'is-active' : ''}" data-act="toggle-dedupe" data-source="${src}">同币仅留最新</button>
          <button type="button" class="st-menu-item ${store.hideStocksInSignals ? 'is-active' : ''}" data-act="toggle-hide-stocks-signals">隐藏美股币种</button>
          ${['week', 'month', 'cloud'].includes(src) ? `
            <div class="st-menu-sep"></div>
            <div class="st-menu-label">方向 / 边界筛选</div>
            ${[['all', '全部'], ['upper', '仅上轨 / 空'], ['lower', '仅下轨 / 多']].map(([v, l]) => `
              <button type="button" class="st-menu-item ${store.sideFilter === v ? 'is-active' : ''}" data-act="set-side-filter" data-val="${v}">${l}</button>
            `).join('')}
          ` : ''}
          <div class="st-menu-sep"></div>
          <div class="st-menu-label">排序方式</div>
          ${SIGNAL_SORTS.map(so => `
            <button type="button" class="st-menu-item ${store.signalSortMode === so.id ? 'is-active' : ''}" data-act="set-signal-sort" data-sort="${so.id}">${so.label}</button>
          `).join('')}
          <div class="st-menu-sep"></div>
          <button type="button" class="st-menu-item danger" data-act="dismiss-all-signals" data-source="${src}">一键清空当前列表</button>
          <button type="button" class="st-menu-item" data-act="restore-hidden-signals" data-source="${src}">恢复已隐藏记录</button>
        `;
      }
    } else if (menu.kind === 'timeWindow') {
      const src = store.selectedSource;
      const cur = store.signalTimeWindows[src] || DEFAULT_TIME_WINDOWS[src] || 'all';
      items = `
        <div class="st-menu-label">时间范围</div>
        ${TIME_WINDOWS.map(w => `
          <button type="button" class="st-menu-item ${cur === w.id ? 'is-active' : ''}" data-act="set-time-window" data-source="${src}" data-win="${w.id}">${w.label}</button>
        `).join('')}
      `;
    } else if (menu.kind === 'legacyWorkspaces') {
      items = `
        <div class="st-menu-label">研究与更多工作区</div>
        ${LEGACY_WORKSPACES.map(w => `
          <a class="st-menu-item" href="${w.hash}" style="text-decoration:none;flex-direction:column;align-items:flex-start;gap:1px;">
            <span style="font-weight:600;">${esc(w.title)}</span>
            <small class="st-muted" style="font-size:10.5px;">${esc(w.desc)}</small>
          </a>
        `).join('')}
      `;
    } else if (menu.kind === 'toolGroup') {
      items = `
        <div class="st-menu-label">${esc(menu.groupTitle || '画图工具')}</div>
        ${(menu.tools || []).map(t => {
          const fav = store.favoriteDrawingTools.includes(t.id);
          return `
            <div style="display:flex;align-items:center;gap:4px;">
              <button type="button" class="st-menu-item ${store.activeDrawingTool === t.id ? 'is-active' : ''}" data-act="select-draw-tool" data-tool="${t.id}" style="flex:1;">
                <span>${esc(t.title)}</span>
                ${t.shortcut ? `<small class="st-muted">${esc(t.shortcut)}</small>` : ''}
              </button>
              <button type="button" class="st-sp-icon-btn" style="width:22px;height:22px;color:${fav ? '#F59E0B' : 'var(--st-text-muted)'};" data-act="toggle-fav-tool" data-tool="${t.id}" title="收藏到浮条">${fav ? '★' : '☆'}</button>
            </div>
          `;
        }).join('')}
      `;
    } else if (menu.kind === 'chartContext') {
      const px = menu.price;
      items = `
        <button type="button" class="st-menu-item" data-act="open-create-alert-at" data-price="${px}">在 ${formatPrice(px)} 添加价格提醒…</button>
        <button type="button" class="st-menu-item" data-act="copy-text" data-text="${px}">复制价格 (${formatPrice(px)})</button>
        <div class="st-menu-sep"></div>
        <button type="button" class="st-menu-item" data-act="canvas-reset-view">重置图表缩放与位置</button>
        <button type="button" class="st-menu-item" data-act="canvas-toggle-log">${menu.isLogScale ? '切换为线性坐标' : '切换为对数坐标'}</button>
        <button type="button" class="st-menu-item" data-act="start-bar-replay">从此进入 K 线回放</button>
        <div class="st-menu-sep"></div>
        <button type="button" class="st-menu-item" data-act="open-chart-settings">图表样式与设置…</button>
      `;
    } else if (menu.kind === 'flagContext') {
      const sym = menu.symbol;
      items = `
        <div class="st-menu-label">${esc(shortSym(sym))}USDT · 标签与操作</div>
        <div style="display:flex;align-items:center;gap:7px;padding:6px 9px;">
          ${FLAG_COLORS.map(fc => `
            <button type="button" style="padding:3px;border-radius:4px;background:${store.symbolFlags[sym] === fc.id ? 'var(--st-accent-soft)' : 'transparent'};"
                    data-act="set-sym-flag" data-symbol="${esc(sym)}" data-color="${fc.id}" title="${fc.title}">${flagRibbonSVG(fc.hex, 12, 13)}</button>
          `).join('')}
          ${store.symbolFlags[sym] ? `<button type="button" class="st-btn sm" style="margin-left:auto;height:20px;font-size:10px;" data-act="set-sym-flag" data-symbol="${esc(sym)}" data-color="">清除</button>` : ''}
        </div>
        <div class="st-menu-sep"></div>
        <button type="button" class="st-menu-item" data-act="open-sym-new-tab" data-symbol="${esc(sym)}">在新标签页打开</button>
        <button type="button" class="st-menu-item" data-act="pin-wl-symbol" data-symbol="${esc(sym)}">置顶到 Watchlist 最前</button>
        <button type="button" class="st-menu-item" data-act="open-create-alert-for" data-symbol="${esc(sym)}">添加价格 / 条件报警…</button>
        <button type="button" class="st-menu-item" data-act="copy-text" data-text="${esc(shortSym(sym))}USDT">复制合约名 (${esc(shortSym(sym))}USDT)</button>
        ${store.customWatchlists.length ? `
          <div class="st-menu-sep"></div>
          <div class="st-menu-label">加入 / 移出我的列表</div>
          ${store.customWatchlists.map(cl => {
            const has = cl.symbols.includes(sym);
            return `<button type="button" class="st-menu-item ${has ? 'is-active' : ''}" data-act="toggle-sym-custom-list" data-symbol="${esc(sym)}" data-list-id="${esc(cl.id)}"><span>${esc(cl.name)}</span><span>${has ? '✓' : '＋'}</span></button>`;
          }).join('')}
        ` : ''}
        <div class="st-menu-sep"></div>
        <button type="button" class="st-menu-item danger" data-act="remove-wl-symbol" data-symbol="${esc(sym)}">从当前列表隐藏</button>
      `;
    } else if (menu.kind === 'mobilePeriod') {
      const cur = store.activeTab.period;
      items = `
        <div class="st-menu-label">选择 K 线周期</div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;padding:4px;">
          ${PERIODS.map(p => `<button type="button" class="st-btn ${cur === p ? 'primary' : ''}" data-act="select-period" data-period="${p}">${p}</button>`).join('')}
        </div>
      `;
    } else if (menu.kind === 'mobileDraw') {
      const quickTools = [
        ['select', '指针/漫游'], ['trend', '趋势线'], ['hline', '水平线'], ['fib', '斐波那契'],
        ['rect', '矩形区'], ['long', '多头仓位'], ['short', '空头仓位'], ['measure', '测距尺'],
      ];
      items = `
        <div class="st-menu-label">画图工具</div>
        <div style="display:grid;grid-template-columns:repeat(2,1fr);gap:6px;padding:4px;">
          ${quickTools.map(([id, label]) => `<button type="button" class="st-btn ${store.activeDrawingTool === id ? 'primary' : ''}" data-act="select-draw-tool" data-tool="${id}">${label}</button>`).join('')}
        </div>
        <div class="st-menu-sep"></div>
        <button type="button" class="st-menu-item danger" data-act="clear-drawings">清除本币全部绘图</button>
      `;
    }

    return `
      <div class="st-popover-backdrop" data-act="close-popover"></div>
      <div class="st-menu" style="${style}">${items}</div>
    `;
  }

  window.SpikeTerminalModals = {
    LEGACY_WORKSPACES,
    parsePeriodInput,
    renderSymbolPickerModal,
    renderQuickPeriodModal,
    renderWatchlistFilterPopover,
    renderIndicatorsPopover,
    renderAppearancePopover,
    renderIndicatorSettingsModal,
    renderChartSettingsModal,
    renderAlertCreatorModal,
    renderNotifyProfileModal,
    renderBookletModal,
    renderTextAnnotationModal,
    renderReplayDateModal,
    renderCreateListModal,
    renderAnchoredMenu,
  };
})();
