/* Main Controller for SPIKE Unified Web Terminal (Pixel-Crafted 1:1 macOS SpikeDesktop + Native-Grade Mobile).
 * Preserves persistent high-DPI canvas across state updates; cleanly mounts/unmounts with legacy routes. */
(() => {
  'use strict';

  const themesMod = window.SpikeTerminalThemes;
  const storeMod = window.SpikeTerminalStore;
  const canvasMod = window.SpikeTerminalCanvas;
  const panelsMod = window.SpikeTerminalPanels;
  const modalsMod = window.SpikeTerminalModals;

  const { SpikeTerminalStore, PERIODS, SIGNAL_SOURCES, shortSym } = storeMod;
  const { SpikeTerminalCanvas, formatPrice } = canvasMod;
  const { esc, coinAvatarHTML, renderSidebarPanel, renderGlobalAlarmOverlay, priceWithDiffHTML } = panelsMod;

  const TOOL_GROUPS = [
    {
      id: 'cursor', title: '光标与漫游',
      tools: [{ id: 'select', title: '十字光标 / 选择', shortcut: 'Esc' }],
      icon: '<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><path d="M11 3v16M3 11h16" stroke-dasharray="2.5 2.5"/><circle cx="11" cy="11" r="1.4" fill="currentColor"/></svg>',
    },
    {
      id: 'trendLines', title: '趋势线与射线',
      tools: [
        { id: 'trend', title: '趋势线', shortcut: 'Alt+T' },
        { id: 'ray', title: '射线' },
        { id: 'hline', title: '水平线', shortcut: 'Alt+H' },
        { id: 'hray', title: '水平射线' },
        { id: 'vline', title: '垂直线', shortcut: 'Alt+V' },
      ],
      icon: '<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M4.5 17.5 17.5 4.5"/><circle cx="4.5" cy="17.5" r="2" fill="var(--st-chrome)"/><circle cx="17.5" cy="4.5" r="2" fill="var(--st-chrome)"/></svg>',
    },
    {
      id: 'fib', title: '斐波那契工具',
      tools: [{ id: 'fib', title: '斐波那契回撤', shortcut: 'Alt+F' }],
      icon: '<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><path d="M3 5h16M3 10h16M3 14.5h16M3 18h16"/><circle cx="7" cy="5" r="1.5" fill="currentColor"/><circle cx="15" cy="18" r="1.5" fill="currentColor"/></svg>',
    },
    {
      id: 'projection', title: '盈亏比预测',
      tools: [
        { id: 'long', title: '多头仓位 (Long)' },
        { id: 'short', title: '空头仓位 (Short)' },
      ],
      icon: '<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><rect x="4" y="4" width="14" height="6" rx="1"/><rect x="4" y="12" width="14" height="6" rx="1" stroke-dasharray="2 2"/></svg>',
    },
    {
      id: 'shapes', title: '几何形态',
      tools: [{ id: 'rect', title: '矩形区域' }],
      icon: '<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><rect x="4" y="6" width="14" height="10" rx="1"/><circle cx="4" cy="6" r="1.4" fill="currentColor"/><circle cx="18" cy="16" r="1.4" fill="currentColor"/></svg>',
    },
    {
      id: 'annotation', title: '文字标注',
      tools: [{ id: 'text', title: '文本注释 (T)' }],
      icon: '<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.35"><path d="M5 6h12M11 6v11M8.5 17h5"/></svg>',
    },
  ];

  const ALL_TOOLS = [
    ...TOOL_GROUPS.flatMap(g => g.tools),
    { id: 'measure', title: '测距尺' },
    { id: 'zoomIn', title: '框选放大' },
  ];

  const QUICK_RANGES = [
    { label: '1天', sec: 86400 },
    { label: '5天', sec: 5 * 86400 },
    { label: '1个月', sec: 30 * 86400 },
    { label: '3个月', sec: 90 * 86400 },
    { label: '1年', sec: 365 * 86400 },
    { label: '全部', sec: 0 },
  ];

  const DRAWING_SWATCHES = ['#2962FF', '#F23645', '#089981', '#F59E0B', '#A855F7', '#E6E9F0', '#131722'];

  // 1:1 TradingView Precision Hollow SVG Icons (matching TopToolbar.swift)
  const TV_ICONS = {
    candles: (hollow) => `<svg width="14" height="14" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round"><path d="M5.5 2v2.8M5.5 13.4V16"/><rect x="3.3" y="4.8" width="4.4" height="8.6" rx="0.7"/><path d="M12.5 3v2.8M12.5 11.4v3.1"/><rect x="10.3" y="5.8" width="4.4" height="5.6" rx="0.7" fill="${hollow ? 'none' : 'currentColor'}" fill-opacity="${hollow ? '0' : '0.26'}"/></svg>`,
    indicators: '<svg width="17" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round"><path d="M2.2 8.2 6.4 4.2 10 6.8 15.6 2.4"/><rect x="2.2" y="12.2" width="3.2" height="3.6" rx="0.5"/><rect x="7.4" y="10.2" width="3.2" height="5.6" rx="0.5"/><rect x="12.6" y="7.8" width="3.2" height="8" rx="0.5"/></svg>',
    replay: '<svg width="17" height="15" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round"><path d="M2.2 9 8.4 4v10L2.2 9zM9.4 9l6.2-5v10L9.4 9z"/></svg>',
    eye: '<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35"><path d="M1.8 8s2.4-4 6.2-4 6.2 4 6.2 4-2.4 4-6.2 4-6.2-4-6.2-4z"/><circle cx="8" cy="8" r="1.7"/></svg>',
    gear: '<svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35"><circle cx="8" cy="8" r="2.1"/><path d="M8 2.2v1.4M8 12.4v1.4M2.2 8h1.4M12.4 8h1.4M3.9 3.9l1 1M11.1 11.1l1 1M12.1 3.9l-1 1M4.9 11.1l-1 1"/></svg>',
    chevUp: '<svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 7.5 6 4.5 9 7.5"/></svg>',
    chevDown: '<svg width="10" height="10" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 4.5 6 7.5 9 4.5"/></svg>',
  };

  class SpikeTerminalController {
    constructor() {
      this.root = null;
      this.store = new SpikeTerminalStore();
      this.canvas = null;
      this.active = false;
      this.mounted = false;

      this.ui = {
        showSearch: false,
        wlRenderLimit: 200,
        modal: null,
        popover: null,
        menu: null,
        selectedDrawingId: null,
        hoverCandle: null,
        isHoveringCanvas: false,
        clockText: '',
        dragSymbol: null,
      };
      this._clockTimer = null;
      this._boundKeydown = (e) => this._onKeydown(e);
      this._boundResize = () => { if (this.active && this.canvas) this.canvas.resize(); };

      this.store.subscribe((scope) => this._onStoreChange(scope));
    }

    isActive() {
      return this.active;
    }

    setActive(flag, routeParams = null) {
      const next = Boolean(flag);
      if (next) {
        if (!this.mounted) this._mount();
        this.active = true;
        document.body.classList.add('spike-terminal-active');
        if (this.root) this.root.hidden = false;
        this._applyRouteParams(routeParams);
        this.store.start();
        this._applyTheme();
        this._renderAll();
        requestAnimationFrame(() => this.canvas?.resize());
        window.addEventListener('keydown', this._boundKeydown);
        window.addEventListener('resize', this._boundResize);
        this._startClock();
      } else {
        if (!this.active) return;
        this.active = false;
        document.body.classList.remove('spike-terminal-active');
        if (this.root) this.root.hidden = true;
        this.store.stop();
        window.removeEventListener('keydown', this._boundKeydown);
        window.removeEventListener('resize', this._boundResize);
        clearInterval(this._clockTimer);
        this._clockTimer = null;
      }
    }

    _applyRouteParams(params) {
      if (!params) return;
      const sym = params.get('symbol');
      const per = params.get('period');
      const src = params.get('source');
      const track = params.get('track');
      if (track && storeMod.STRATEGY_TRACKS.some(t => t.key === track)) this.store.selectedPaperTrack = track;
      if (src && SIGNAL_SOURCES.some(s => s.id === src)) this.store.selectedSource = src;
      if (sym && /^[A-Z0-9]{1,32}-USDT-SWAP$/i.test(sym)) {
        this.store.setSymbol(sym.toUpperCase(), { period: PERIODS.includes(per) ? per : null });
      } else if (per && PERIODS.includes(per)) {
        this.store.setPeriod(per);
      }
    }

    _startClock() {
      clearInterval(this._clockTimer);
      const tick = () => {
        const s = new Intl.DateTimeFormat('zh-CN', {
          timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
        }).format(Date.now());
        this.ui.clockText = `${s} UTC+8`;
        const el = this.root?.querySelector('#st-clock');
        if (el) el.textContent = this.ui.clockText;
      };
      tick();
      this._clockTimer = setInterval(tick, 1000);
    }

    _mount() {
      this.root = document.getElementById('spike-terminal-root');
      if (!this.root) {
        this.root = document.createElement('div');
        this.root.id = 'spike-terminal-root';
        document.body.prepend(this.root);
      }

      this.root.innerHTML = `
        <div class="st-shell">
          <header class="st-topbar st-panel" id="st-topbar"></header>
          <div class="st-tabbar st-panel" id="st-tabbar" hidden></div>
          <header class="st-mobile-topbar" id="st-mobile-topbar"></header>
          <div class="st-body">
            <aside class="st-draw-rail st-panel" id="st-draw-rail" aria-label="画图工具栏"></aside>
            <section class="st-stage">
              <div class="st-canvas-wrap">
                <div class="st-loading-hairline" id="st-loading-hairline" hidden></div>
                <div id="st-canvas-host" style="position:absolute;inset:0;"></div>
                <div class="st-legend" id="st-legend"></div>
                <div id="st-stage-overlays"></div>
                <div class="st-axis-corner" id="st-axis-corner"></div>
                <button type="button" class="st-jump-latest" id="st-jump-latest" title="回到最新 K 线" hidden>»</button>
              </div>
              <div class="st-mobile-chart-bar" id="st-mobile-chart-bar"></div>
              <footer class="st-bottom-bar st-panel" id="st-bottom-bar"></footer>
            </section>
            <div class="st-right-wrap">
              <div class="st-resizer" id="st-resizer" title="拖拽调整右侧栏宽度"></div>
              <aside class="st-sidebar st-panel" id="st-sidebar"></aside>
              <nav class="st-dock st-panel" id="st-dock" aria-label="右侧功能切换"></nav>
            </div>
            <section class="st-mobile-more" id="st-mobile-more"></section>
          </div>
          <nav class="st-mobile-tabbar" id="st-mobile-tabbar" aria-label="移动端主导航"></nav>
        </div>
        <div id="st-overlay-layer"></div>
        <div id="st-alarm-layer"></div>
        <div id="st-toast-layer"></div>
      `;

      const canvasHost = this.root.querySelector('#st-canvas-host');
      canvasHost.addEventListener('pointerenter', () => { this.ui.isHoveringCanvas = true; });
      canvasHost.addEventListener('pointerleave', () => {
        this.ui.isHoveringCanvas = false;
        this.ui.hoverCandle = null;
        this._renderLegend();
      });

      this.canvas = new SpikeTerminalCanvas(canvasHost, {
        onHoverBar: (inspected) => {
          if (!this.ui.isHoveringCanvas) return;
          const prevT = this.ui.hoverCandle?.time;
          if (inspected?.time === prevT && inspected?.close === this.ui.hoverCandle?.close) return;
          this.ui.hoverCandle = inspected || null;
          this._renderLegend();
        },
        onSelectDrawing: (id) => {
          this.ui.selectedDrawingId = id;
          this._renderStageOverlays();
        },
        onCommitDrawing: (item) => {
          this.store.addDrawing(item);
          this.ui.selectedDrawingId = item.id;
          this._renderRail();
          this._renderStageOverlays();
        },
        onRequestTextAnnotation: (pt) => {
          this.ui.menu = null;
          this.ui.popover = null;
          this.ui.modal = { kind: 'textAnnotation', point: pt, text: '' };
          this._renderOverlayLayer();
        },
        onUpdateDrawing: (item, persist) => this.store.updateDrawing(item, persist),
        onPersistDrawings: () => this.store._saveDrawings(this.store.activeTab),
        onLoadMoreHistory: () => this.store.loadOlderHistory(this.store.activeTab),
        onUpdatePriceAlert: (id, price) => this.store.updatePriceAlert(id, price),
        onPickReplayCutIndex: (idx) => this.store.commitBarReplayCut(idx),
        onFinishTransientTool: () => {
          this.store.activeDrawingTool = 'select';
          this._pushCanvasState();
          this._renderRail();
        },
        onContextMenu: ({ clientX, clientY, price, isLogScale }) => {
          this.ui.popover = null;
          this.ui.menu = { kind: 'chartContext', price, isLogScale, anchor: { left: clientX, top: clientY, width: 220, height: 240 } };
          this._renderOverlayLayer();
        },
        onViewportChange: ({ scrolledBack }) => {
          const btn = this.root?.querySelector('#st-jump-latest');
          if (btn) btn.hidden = !scrolledBack;
        },
      });

      this._bindDelegatedEvents();
      this._bindSidebarResizer();
      this.mounted = true;
    }

    _applyTheme() {
      if (!this.root) return;
      themesMod.applyPaletteToElement(this.root, this.store.palette, this.store.glassMode, this.store.solidCanvasGuard);
      this.root.dataset.mobileTab = this.store.mobileTab;
      document.title = `${shortSym(this.store.activeTab.symbol)} · ${this.store.activeTab.period} · SPIKE`;
    }

    _onStoreChange(scope) {
      if (!this.active) return;
      if (scope === 'theme') {
        this._applyTheme();
        this._pushCanvasState();
        this._renderTopbar();
        if (this.ui.popover?.kind === 'appearance') this._renderOverlayLayer();
        return;
      }
      if (scope === 'toast') {
        this._renderToast();
        return;
      }
      if (scope === 'tabs') {
        this._applyTheme();
        this._renderTopbar();
        this._renderTabbar();
        this._renderMobileTopbar();
        this._renderLegend();
        return;
      }
      if (scope === 'toolbar') {
        this._renderRail();
        this._renderStageOverlays();
        return;
      }
      if (scope === 'status') {
        this._renderBottomBar();
        return;
      }
      if (scope === 'focus') {
        const tab = this.store.activeTab;
        if (tab && Number.isFinite(tab.pendingFocusTime) && tab.candles.length) {
          const t = tab.pendingFocusTime;
          tab.pendingFocusTime = null;
          this.canvas?.focusTimestamp(t);
        }
        return;
      }
      if (scope === 'ticker') {
        this._patchLivePricesInPlace();
        return;
      }
      if (scope === 'chart') {
        this._pushCanvasState();
        const tab = this.store.activeTab;
        if (tab && Number.isFinite(tab.pendingFocusTime) && (tab.replayPayload?.candles?.length || tab.candles.length)) {
          const t = tab.pendingFocusTime;
          tab.pendingFocusTime = null;
          this.canvas?.focusTimestamp(t, true);
        }
        this._renderLoadingHairline();
        this._renderTopbar();
        this._renderMobileTopbar();
        this._renderLegend();
        this._renderStageOverlays();
        this._renderAxisCorner();
        this._renderBottomBar();
        if (this.ui.popover?.kind === 'indicators' || this.ui.modal?.kind === 'indSettings' || this.ui.modal?.kind === 'chartSettings') {
          this._renderOverlayLayer();
        }
        return;
      }
      if (scope === 'sidebar' || scope === 'alarms' || scope === 'paper') {
        this._renderSidebar();
        this._renderDock();
        this._renderMobileTabbar();
        this._renderAlarmLayer();
        if (this.ui.popover?.kind === 'wlFilter' || this.ui.modal?.kind === 'symbolPicker' || this.ui.modal?.kind === 'booklet') {
          this._renderOverlayLayer();
        }
        return;
      }
      this._renderAll();
    }

    // Zero-reflow in-place price & 24h% patch for live WebSocket & polling ticks (no innerHTML rebuild!)
    _patchLivePricesInPlace() {
      const sb = this.root?.querySelector('#st-sidebar');
      if (!sb || this.store.activeDockTab !== 'signals') return;
      const pxEls = sb.querySelectorAll('[data-live-px]');
      for (const el of pxEls) {
        const sym = el.dataset.livePx;
        const q = this.store.quotesBySymbol[sym];
        const px = Number(q?.last);
        if (!Number.isFinite(px) || px <= 0) continue;
        const html = priceWithDiffHTML(px, this.store.priceTickDiff[sym]);
        if (el.innerHTML !== html) {
          el.innerHTML = html;
          const plain = formatPrice(px);
          el.classList.toggle('compact', plain.length > 9);
        }
      }
      const chgEls = sb.querySelectorAll('[data-live-chg]');
      for (const el of chgEls) {
        const sym = el.dataset.liveChg;
        const chg = Number(this.store.quotesBySymbol[sym]?.change_24h_percent);
        if (!Number.isFinite(chg)) continue;
        const txt = `${chg >= 0 ? '' : '−'}${Math.abs(chg).toFixed(2)}%`;
        if (el.textContent !== txt) {
          el.textContent = txt;
          el.classList.toggle('st-up', chg >= 0);
          el.classList.toggle('st-dn', chg < 0);
          el.classList.remove('st-muted');
        }
      }
    }

    _pushCanvasState() {
      if (!this.canvas) return;
      const tab = this.store.activeTab;
      const visCandles = this.store.visibleCandlesFor(tab);
      const symAlerts = this.store.priceAlerts.filter(a => a.symbol === tab.symbol && a.status !== 'triggered');
      this.canvas.setState({
        symbol: tab.symbol,
        period: tab.replayPayload?.bar || tab.period,
        candles: visCandles,
        indicators: tab.indicators,
        cloudV19: tab.cloudV19,
        orderSignalV3: tab.orderSignalV3,
        mondayLevels: tab.mondayLevels,
        historicalMondays: tab.historicalMondays,
        monthRanges: tab.mergedMonthRanges,
        activeTrendline: tab.eventTrendline || tab.backendTrendline,
        isTrendlineFocusMode: tab.isTrendlineFocusMode,
        eventMarkers: tab.eventMarkers,
        paperTrades: this.store.paperOverlaysFor(tab.symbol),
        priceAlerts: symAlerts,
        replayPayload: tab.replayPayload,
        drawings: tab.drawings || [],
        overlayConfig: this.store.overlayConfig,
        indicatorSettings: this.store.indicatorSettings,
        candleStyle: this.store.candleStyle,
        fibSettings: this.store.fibSettings,
        palette: this.store.palette,
        activeTool: this.store.activeDrawingTool,
        magnetMode: this.store.magnetMode,
        drawingsLocked: this.store.drawingsLocked,
        isBarReplayActive: tab.barReplayActive,
        isReplayPicking: tab.barReplayPicking,
        replayCutoffTime: this.store.replayCutoffFor(tab),
        isLoading: tab.loading,
      });
    }

    _renderLoadingHairline() {
      const el = this.root?.querySelector('#st-loading-hairline');
      if (!el) return;
      const tab = this.store.activeTab;
      el.hidden = !(tab.loading || tab.loadingMore);
    }

    _renderAll() {
      this._applyTheme();
      this._pushCanvasState();
      this._renderLoadingHairline();
      this._renderTopbar();
      this._renderTabbar();
      this._renderMobileTopbar();
      this._renderRail();
      this._renderLegend();
      this._renderStageOverlays();
      this._renderAxisCorner();
      this._renderMobileChartBar();
      this._renderBottomBar();
      this._renderSidebar();
      this._renderDock();
      this._renderMobileMore();
      this._renderMobileTabbar();
      this._renderOverlayLayer();
      this._renderAlarmLayer();
      this._renderToast();
    }

    _renderTopbar() {
      const el = this.root?.querySelector('#st-topbar');
      if (!el) return;
      const tab = this.store.activeTab;
      const curBar = tab.replayPayload?.bar || tab.period;
      const hollow = this.store.overlayConfig.hollowBullCandles;
      const darkCanvas = this.store.palette.darkCanvas;
      el.innerHTML = `
        <button type="button" class="st-brand" data-act="open-legacy-menu" title="SPIKE 终端 · 点击切换研究/旧版工作区">
          <span class="st-brand-mark">$</span>
          <span class="st-brand-name">SPIKE</span>
        </button>
        <div class="st-vdiv"></div>
        <div class="st-sym-group">
          <div class="st-sym-pill">
            <button type="button" class="st-sym-btn" data-act="open-symbol-picker" title="切换合约 (⌘K 或直接打字)">${esc(shortSym(tab.symbol))}USDT</button>
            <button type="button" class="st-hollow-btn" data-act="toggle-hollow" title="${hollow ? '当前空心阳线（点击切实心阳线）' : '当前实心阳线（点击切空心阳线）'}">
              ${TV_ICONS.candles(hollow)}
            </button>
          </div>
          <button type="button" class="st-circle-plus" data-act="open-add-symbol" title="添加合约到自选列表">
            <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.25"><circle cx="10" cy="10" r="8"/><path d="M10 6.2v7.6M6.2 10h7.6"/></svg>
          </button>
        </div>
        <div class="st-vdiv"></div>
        <div class="st-periods" role="tablist" aria-label="K 线周期">
          ${PERIODS.map(p => `<button type="button" class="st-period-btn st-num ${curBar === p ? 'is-active' : ''}" data-act="select-period" data-period="${p}">${p}</button>`).join('')}
        </div>
        <div class="st-vdiv"></div>
        <button type="button" class="st-tb-btn ${this.ui.popover?.kind === 'indicators' ? 'is-active' : ''}" data-act="open-indicators" title="指标与参数">
          ${TV_ICONS.indicators}
          ${TV_ICONS.chevDown}
        </button>
        <button type="button" class="st-tb-btn st-icon-only ${tab.barReplayActive ? 'is-solid-active' : ''}" data-act="toggle-bar-replay" title="K 线回放 (TradingView 同款复盘)">
          ${TV_ICONS.replay}
        </button>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-tb-btn st-icon-only" data-act="save-screenshot" title="保存当前图表截图 (PNG)">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="2" y="4" width="12" height="9" rx="1.8"/><path d="M5.5 4 6.5 2.5h3L10.5 4"/><circle cx="8" cy="8.5" r="2.2"/></svg>
        </button>
        <button type="button" class="st-tb-btn st-icon-only" data-act="new-tab" title="新建标签页">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="2.2" y="4.5" width="9" height="9" rx="1.5"/><path d="M5.2 4.5V3.4A1.2 1.2 0 0 1 6.4 2.2h6.2a1.2 1.2 0 0 1 1.2 1.2v6.2a1.2 1.2 0 0 1-1.2 1.2h-1.4M6.7 7v4M4.7 9h4"/></svg>
        </button>
        <button type="button" class="st-tb-btn st-icon-only ${this.ui.popover?.kind === 'appearance' ? 'is-active' : ''}" data-act="open-appearance" title="外观主题与玻璃态 (⌘D)">
          ${darkCanvas
            ? '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M12.5 10A5 5 0 0 1 6 3.5a5.2 5.2 0 1 0 6.5 6.5z"/></svg>'
            : '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><circle cx="8" cy="8" r="3"/><path d="M8 1.8v1.6M8 12.6v1.6M1.8 8h1.6M12.6 8h1.6M3.6 3.6l1.1 1.1M11.3 11.3l1.1 1.1M12.4 3.6l-1.1 1.1M4.7 11.3l-1.1 1.1"/></svg>'}
        </button>
        <button type="button" class="st-tb-btn st-icon-only" data-act="open-chart-settings" title="图表与 K 线设置">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><circle cx="8" cy="8" r="2.2"/><path d="M8 2v1.6M8 12.4V14M2 8h1.6M12.4 8H14M3.7 3.7l1.1 1.1M11.2 11.2l1.1 1.1M12.3 3.7l-1.1 1.1M4.8 11.2l-1.1 1.1"/></svg>
        </button>
        <button type="button" class="st-tb-btn st-icon-only" data-act="open-legacy-menu" title="工作台（研究 / 巡检 / 手动模拟 / 旧页面）">
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="2.2" y="2.2" width="4.6" height="4.6" rx="1"/><rect x="9.2" y="2.2" width="4.6" height="4.6" rx="1"/><rect x="2.2" y="9.2" width="4.6" height="4.6" rx="1"/><rect x="9.2" y="9.2" width="4.6" height="4.6" rx="1"/></svg>
        </button>
      `;
    }

    _renderTabbar() {
      const el = this.root?.querySelector('#st-tabbar');
      if (!el) return;
      if (this.store.tabs.length <= 1) { el.hidden = true; return; }
      el.hidden = false;
      el.innerHTML = this.store.tabs.map(t => `
        <div class="st-tab-item ${t.id === this.store.activeTabId ? 'is-active' : ''}" data-act="select-tab" data-tab-id="${esc(t.id)}">
          <span>${esc(shortSym(t.symbol))} · ${esc(t.period)}</span>
          <button type="button" class="st-tab-close" data-act="close-tab" data-tab-id="${esc(t.id)}" title="关闭标签页">×</button>
        </div>
      `).join('') + `<button type="button" class="st-tab-item" data-act="new-tab">＋</button>`;
    }

    _renderMobileTopbar() {
      const el = this.root?.querySelector('#st-mobile-topbar');
      if (!el) return;
      const tab = this.store.activeTab;
      const curBar = tab.replayPayload?.bar || tab.period;
      el.innerHTML = `
        <button type="button" class="st-mobile-sym-btn" data-act="open-symbol-picker">
          <span class="st-brand-mark" style="width:20px;height:20px;font-size:12px;">$</span>
          <span>${esc(shortSym(tab.symbol))}USDT</span>
          <span class="st-muted" style="font-size:10px;">▾</span>
        </button>
        <button type="button" class="st-mobile-per-btn st-num" data-act="open-mobile-period">${esc(curBar)} ▾</button>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-sp-icon-btn" data-act="open-indicators" title="指标">
          ${TV_ICONS.indicators}
        </button>
        <button type="button" class="st-sp-icon-btn" data-act="open-appearance" title="主题外观">
          <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4"><circle cx="8" cy="8" r="5.5"/><path d="M8 2.5v11a5.5 5.5 0 0 0 0-11z" fill="currentColor"/></svg>
        </button>
      `;
    }

    _renderRail() {
      const el = this.root?.querySelector('#st-draw-rail');
      if (!el) return;
      const cur = this.store.activeDrawingTool;
      const mag = this.store.magnetMode;
      const groupsHTML = TOOL_GROUPS.map(g => {
        const active = g.tools.some(t => t.id === cur);
        const primary = g.tools.find(t => t.id === cur) || g.tools[0];
        return `
          <div class="st-rail-row">
            <button type="button" class="st-rail-btn ${active ? 'is-active' : ''}" data-act="select-draw-tool" data-tool="${primary.id}" title="${esc(primary.title)}">${g.icon}</button>
            ${g.tools.length > 1 ? `<button type="button" class="st-rail-chevron" data-act="open-tool-group" data-group="${g.id}" title="更多${esc(g.title)}">›</button>` : ''}
          </div>
        `;
      }).join('');

      el.innerHTML = `
        ${groupsHTML}
        <div class="st-rail-sep"></div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${cur === 'measure' ? 'is-active' : ''}" data-act="select-draw-tool" data-tool="measure" title="测距尺">
            <svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><path d="M4 15 15 4l3 3-11 11-3-3zM8 11l1.5 1.5M11 8l1.5 1.5"/></svg>
          </button>
        </div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${cur === 'zoomIn' ? 'is-active' : ''}" data-act="select-draw-tool" data-tool="zoomIn" title="框选放大">
            <svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><circle cx="10" cy="10" r="5.5"/><path d="m14.2 14.2 4 4M8 10h4M10 8v4"/></svg>
          </button>
        </div>
        <div class="st-rail-sep"></div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${mag !== 'off' ? 'is-solid-active' : ''}" data-act="cycle-magnet" title="磁吸模式：${mag === 'strong' ? '强磁吸' : mag === 'weak' ? '弱磁吸' : '关闭'}">
            <svg width="16" height="16" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.45"><path d="M6 5v7a5 5 0 0 0 10 0V5M6 8h3M13 8h3"/></svg>
          </button>
        </div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${this.store.stayInDrawingMode ? 'is-active' : ''}" data-act="toggle-stay-draw" title="保持连续绘图模式">
            <svg width="16" height="16" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><path d="m4 17 1.5-4.5L14 4l3 3-8.5 8.5L4 17z"/></svg>
          </button>
        </div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${this.store.drawingsLocked ? 'is-active' : ''}" data-act="toggle-lock-draw" title="${this.store.drawingsLocked ? '解锁所有绘图' : '锁定所有绘图'}">
            <svg width="16" height="16" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><rect x="5" y="10" width="12" height="8" rx="1.8"/><path d="M8 10V7.5a3 3 0 0 1 6 0V10"/></svg>
          </button>
        </div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${!this.store.overlayConfig.showDrawings ? 'is-active' : ''}" data-act="toggle-overlay" data-key="showDrawings" title="显示 / 隐藏所有绘图">
            <svg width="16" height="16" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><path d="M2.5 11s3.2-5.5 8.5-5.5S19.5 11 19.5 11s-3.2 5.5-8.5 5.5S2.5 11 2.5 11z"/><circle cx="11" cy="11" r="2.2"/></svg>
          </button>
        </div>
        <div class="st-rail-sep"></div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn" data-act="clear-drawings" title="清除本币全部绘图">
            <svg width="16" height="16" viewBox="0 0 22 22" fill="none" stroke="currentColor" stroke-width="1.25"><path d="M5 6.5h12M8.5 6.5V4.8h5v1.7M7 6.5l.8 11h6.4l.8-11"/></svg>
          </button>
        </div>
        <div class="st-rail-spacer"></div>
        <div class="st-rail-row">
          <button type="button" class="st-rail-btn ${this.store.showFavoritesToolbar ? 'is-active' : ''}" data-act="toggle-fav-bar" title="显示 / 隐藏收藏绘图浮条">
            <svg width="16" height="16" viewBox="0 0 22 22" fill="${this.store.showFavoritesToolbar ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.25"><path d="m11 3.5 2.3 4.7 5.2.8-3.8 3.6.9 5.2L11 15.3 6.4 17.8l.9-5.2-3.8-3.6 5.2-.8L11 3.5z"/></svg>
          </button>
        </div>
      `;
    }

    // 1:1 macOS DesktopCandleCanvas+Interaction.swift Ultra-Clean Transparent Legend HUD
    _renderLegend() {
      const el = this.root?.querySelector('#st-legend');
      if (!el) return;
      const tab = this.store.activeTab;
      const ov = this.store.overlayConfig;
      const isMobile = window.innerWidth <= 768;
      const symTitle = isMobile
        ? `${shortSym(tab.symbol)}USDT · ${tab.replayPayload?.bar || tab.period} · OKX`
        : `${shortSym(tab.symbol)}USDT Perpetual Swap Contract · ${tab.replayPayload?.bar || tab.period} · OKX`;

      // Show crisp single-line OHLC only while hovering on canvas (zero clutter at rest, 1:1 macOS)
      const hoverBar = this.ui.isHoveringCanvas ? this.ui.hoverCandle : null;
      let ohlcHTML = '';
      if (hoverBar) {
        const up = hoverBar.close >= hoverBar.open;
        const chg = hoverBar.open > 0 ? ((hoverBar.close - hoverBar.open) / hoverBar.open) * 100 : null;
        const c = up ? 'up' : 'dn';
        ohlcHTML = `
          <span class="st-legend-ohlc st-num">
            <span>开<b class="${c}"> ${formatPrice(hoverBar.open)}</b></span>
            <span>高<b class="${c}"> ${formatPrice(hoverBar.high)}</b></span>
            <span>低<b class="${c}"> ${formatPrice(hoverBar.low)}</b></span>
            <span>收<b class="${c}"> ${formatPrice(hoverBar.close)}</b></span>
            ${chg !== null ? `<b class="${c}">${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%</b>` : ''}
          </span>
        `;
      }

      const cloudGroupOn = ov.showCloud || ov.showMondayFib || ov.showTrendline;
      const c19 = this.store.indicatorSettings.cloudV19;
      const cloudTitle = c19.planTimeframe === '12H'
        ? 'SPIKE 云带 V1.9'
        : (c19.lock12HCloudDirection ? `SPIKE 云带 V1.9 · 12H/${c19.planTimeframe}` : `SPIKE 云带 V1.9 · 纯${c19.planTimeframe}`);

      const rows = [];
      rows.push({ title: cloudTitle, active: cloudGroupOn, act: 'toggle-cloud-group', key: '', ind: 'cloudV19' });
      if (ov.showAverages) rows.push({ title: '双均线 V1.1', active: true, act: 'toggle-overlay', key: 'showAverages', ind: 'dualMA' });
      if (ov.showOrderSignalV3) rows.push({ title: '做单指标 V3.0 (正式版)', active: true, act: 'toggle-overlay', key: 'showOrderSignalV3', ind: 'orderSignalV3' });

      const expanded = ov.indicatorsExpanded !== false;
      el.innerHTML = `
        <div class="st-legend-head">
          <span class="st-legend-title">
            ${coinAvatarHTML(tab.symbol, 'sm')}
            <span>${esc(symTitle)}</span>
          </span>
          ${ohlcHTML}
        </div>
        ${expanded ? `
          <div class="st-ind-list">
            ${rows.map(r => `
              <div class="st-ind-line ${r.active ? '' : 'is-off'}">
                <button type="button" class="st-ind-line-name" data-act="${r.act}" data-key="${r.key}">${esc(r.title)}</button>
                <span class="st-ind-line-acts">
                  <button type="button" class="st-ind-act" data-act="${r.act}" data-key="${r.key}" title="显示 / 隐藏">${TV_ICONS.eye}</button>
                  <button type="button" class="st-ind-act" data-act="open-ind-settings" data-ind="${r.ind}" title="参数与视觉设置">${TV_ICONS.gear}</button>
                </span>
              </div>
            `).join('')}
          </div>
        ` : ''}
        <button type="button" class="st-legend-toggle" data-act="toggle-legend-expand" title="${expanded ? '收起指标图例' : '展开指标图例'}">
          ${expanded ? TV_ICONS.chevUp : `${TV_ICONS.chevDown}<span>${rows.length}</span>`}
        </button>
      `;
    }

    _renderAxisCorner() {
      const el = this.root?.querySelector('#st-axis-corner');
      if (!el) return;
      el.innerHTML = `
        <button type="button" class="st-corner-btn ${this.canvas?.isLogScale ? 'is-active' : ''}" data-act="canvas-toggle-log" title="对数价格坐标">L</button>
        <button type="button" class="st-corner-btn ${this.canvas?.autoScale !== false ? 'is-active' : ''}" data-act="canvas-reset-view" title="自动适配纵轴">自动</button>
      `;
    }

    _renderStageOverlays() {
      const el = this.root?.querySelector('#st-stage-overlays');
      if (!el) return;
      const tab = this.store.activeTab;
      let html = '';

      if (tab.replayPayload) {
        const rp = tab.replayPayload;
        html += `
          <div class="st-replay-banner">
            <span>历史回放 · ${esc(rp.title || tab.symbol)}</span>
            <div style="display:inline-flex;gap:3px;">
              ${['5m', '15m', '1H', '4H'].map(b => `<button type="button" class="${rp.bar === b ? 'is-on' : ''}" data-act="switch-replay-bar" data-bar="${b}">${b}</button>`).join('')}
            </div>
            <button type="button" data-act="exit-strategy-replay">退出回放</button>
          </div>
        `;
      }

      if (this.store.showFavoritesToolbar && this.store.favoriteDrawingTools.length) {
        html += `
          <div class="st-fav-bar">
            ${this.store.favoriteDrawingTools.map(tid => {
              const t = ALL_TOOLS.find(x => x.id === tid);
              if (!t) return '';
              return `<button type="button" class="st-btn sm ${this.store.activeDrawingTool === tid ? 'primary' : ''}" data-act="select-draw-tool" data-tool="${tid}">${esc(t.title.split(' ')[0])}</button>`;
            }).join('')}
          </div>
        `;
      }

      const selDrw = this.ui.selectedDrawingId ? (tab.drawings || []).find(d => d.id === this.ui.selectedDrawingId) : null;
      if (selDrw) {
        html += `
          <div class="st-drawing-bar">
            ${DRAWING_SWATCHES.map(hex => `<button type="button" class="st-swatch ${selDrw.color === hex ? 'is-active' : ''}" style="background:${hex};" data-act="drw-color" data-id="${esc(selDrw.id)}" data-color="${hex}"></button>`).join('')}
            <div class="st-vdiv"></div>
            ${[1, 1.5, 2.5].map(w => `<button type="button" class="st-btn sm ${Math.abs((selDrw.lineWidth || 1.4) - w) < 0.3 ? 'primary' : ''}" data-act="drw-width" data-id="${esc(selDrw.id)}" data-w="${w}">${w}px</button>`).join('')}
            <button type="button" class="st-btn sm ${selDrw.lineStyle === 'dashed' ? 'primary' : ''}" data-act="drw-style" data-id="${esc(selDrw.id)}">${selDrw.lineStyle === 'dashed' ? '虚线' : '实线'}</button>
            <button type="button" class="st-btn sm danger" data-act="drw-delete" data-id="${esc(selDrw.id)}">删除</button>
          </div>
        `;
      }

      if (tab.barReplayActive) {
        html += `
          <div class="st-bar-replay-ctrl">
            <span style="font-size:11px;font-weight:700;color:var(--st-accent);">${tab.barReplayPicking ? '点击图上任意 K 线设为回放起点' : 'K 线回放中'}</span>
            ${!tab.barReplayPicking ? `
              <button type="button" class="st-br-btn" data-act="br-step" data-delta="-1">◀ 上根</button>
              <button type="button" class="st-br-btn primary" data-act="br-play">${tab.barReplayPlaying ? '⏸ 暂停' : '▶ 播放'}</button>
              <button type="button" class="st-br-btn" data-act="br-step" data-delta="1">下根 ▶</button>
              <select style="width:auto;height:26px;" data-act="br-speed">
                ${[1, 2, 3, 5, 10].map(sp => `<option value="${sp}" ${tab.barReplaySpeed === sp ? 'selected' : ''}>${sp}x</option>`).join('')}
              </select>
              <button type="button" class="st-br-btn" data-act="br-repick">重选起点</button>
            ` : ''}
            <button type="button" class="st-br-btn" data-act="open-replay-date">选日期…</button>
            <button type="button" class="st-br-btn danger" data-act="br-exit">退出</button>
          </div>
        `;
      }

      el.innerHTML = html;
    }

    _renderMobileChartBar() {
      const el = this.root?.querySelector('#st-mobile-chart-bar');
      if (!el) return;
      const tab = this.store.activeTab;
      el.innerHTML = `
        <button type="button" class="st-mcb-btn" data-act="open-symbol-picker">切币</button>
        <button type="button" class="st-mcb-btn" data-act="open-mobile-period">周期 ${esc(tab.period)}</button>
        <button type="button" class="st-mcb-btn" data-act="open-indicators">指标</button>
        <button type="button" class="st-mcb-btn ${this.store.activeDrawingTool !== 'select' ? 'is-active' : ''}" data-act="open-mobile-draw">画图</button>
        <button type="button" class="st-mcb-btn ${tab.barReplayActive ? 'is-active' : ''}" data-act="toggle-bar-replay">回放</button>
        <button type="button" class="st-mcb-btn" data-act="open-create-alert">提醒</button>
        <button type="button" class="st-mcb-btn" data-act="canvas-reset-view">重置</button>
      `;
    }

    _renderBottomBar() {
      const el = this.root?.querySelector('#st-bottom-bar');
      if (!el) return;
      const tab = this.store.activeTab;
      const lat = this.store.connectionLatencyMs;
      const wsTag = this.store.wsState === 'live' ? 'OKX WS 实时' : 'OKX 本地实时';
      const statusText = tab.replayPayload ? '策略历史回放' : tab.barReplayActive ? 'K 线回放中' : (lat != null ? `${wsTag} · ${lat}ms` : wsTag);
      el.innerHTML = `
        <div style="display:inline-flex;align-items:center;gap:2px;">
          ${QUICK_RANGES.map(r => `<button type="button" class="st-range-btn" data-act="quick-range" data-sec="${r.sec}">${r.label}</button>`).join('')}
        </div>
        <div class="st-tb-spacer"></div>
        <span class="st-status-pill">
          <span class="st-status-dot ${this.store.connectionHealthy ? '' : 'warn'}" style="${tab.barReplayActive ? 'background:var(--st-accent);' : ''}"></span>
          <span class="st-num">${esc(statusText)}</span>
        </span>
        <div class="st-vdiv" style="height:12px;"></div>
        <span id="st-clock" class="st-num">${esc(this.ui.clockText)}</span>
      `;
    }

    _renderSidebar() {
      const el = this.root?.querySelector('#st-sidebar');
      if (!el) return;
      el.hidden = !this.store.rightSidebarVisible;
      el.style.width = `${this.store.rightSidebarWidth}px`;
      const prevScroll = el.querySelector('.st-list-scroll')?.scrollTop || 0;
      const hadSearchFocus = document.activeElement?.matches?.('[data-act="signal-search-input"]');
      const selPos = hadSearchFocus ? document.activeElement.selectionStart : null;

      el.innerHTML = renderSidebarPanel(this.store, this.ui);

      const listEl = el.querySelector('.st-list-scroll');
      if (listEl && prevScroll > 0) listEl.scrollTop = prevScroll;
      if (hadSearchFocus) {
        const inp = el.querySelector('[data-act="signal-search-input"]');
        if (inp) { inp.focus(); if (selPos != null) inp.setSelectionRange(selPos, selPos); }
      }
    }

    _renderDock() {
      const el = this.root?.querySelector('#st-dock');
      if (!el) return;
      const cur = this.store.activeDockTab;
      const vis = this.store.rightSidebarVisible;
      const hasAlarm = this.store.activeGlobalAlerts.length > 0;
      const hasCustomNotify = Boolean(this.store.notifyProfile?.customBarkEnabled || this.store.notifyProfile?.customTelegramEnabled);
      const items = [
        { id: 'signals', title: 'Watchlist 与信号列表', icon: '<svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M4.2 2.8h9.6v12.4L9 11.8l-4.8 3.4V2.8z"/></svg>' },
        { id: 'alarms', title: '报警中心：策略开关、勾叉条件与价格报警', badge: hasAlarm, icon: '<svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><circle cx="9" cy="9.8" r="5.6"/><path d="M9 6.6v3.2l2.1 1.3M3.6 3.8 5.6 2.2M14.4 3.8 12.4 2.2"/></svg>' },
        { id: 'paper', title: '模拟盘账户对照', icon: '<svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M9 2.5 15.5 6 9 9.5 2.5 6 9 2.5ZM2.5 9.2 9 12.7l6.5-3.5M2.5 12.4 9 15.9l6.5-3.5"/></svg>' },
        { id: 'booklet', title: '历史开仓回放', icon: '<svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M3.2 9a5.8 5.8 0 1 0 1.7-4.1L3.2 6.5M3.2 3.2v3.3h3.3M9 6v3.2l2.2 1.3"/></svg>' },
      ];
      el.innerHTML = items.map(it => `
        <button type="button" class="st-dock-btn ${vis && cur === it.id ? 'is-active' : ''}" data-act="select-dock" data-dock="${it.id}" title="${it.title}">
          ${it.icon}${it.badge ? '<span class="st-dock-badge"></span>' : ''}
        </button>
      `).join('') + `
        <button type="button" class="st-dock-btn ${this.ui.modal?.kind === 'booklet' ? 'is-active' : ''}" data-act="open-booklet-modal" title="策略小册 (收益曲线与研究对照)">
          <svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M3 4c2-.8 4-.6 6 .6 2-1.2 4-1.4 6-.6v10.5c-2-.8-4-.6-6 .6-2-1.2-4-1.4-6-.6V4ZM9 4.6v10.5"/></svg>
        </button>
        <div class="st-tb-spacer"></div>
        <button type="button" class="st-dock-btn ${this.ui.modal?.kind === 'notifyProfile' ? 'is-active' : ''}" data-act="open-notify-profile" title="自定义通知配置 (Bark / Telegram)">
          <svg width="15.5" height="15.5" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="M4.5 13h9l-1.1-1.8V7.6a3.4 3.4 0 1 0-6.8 0v3.6L4.5 13ZM7.4 15.2a1.7 1.7 0 0 0 3.2 0"/></svg>
          ${hasCustomNotify ? '<span class="st-dock-badge" style="background:var(--st-bull);"></span>' : ''}
        </button>
        <button type="button" class="st-dock-btn" data-act="toggle-sidebar-collapse" title="收起 / 展开侧边栏 (⌘/)">
          ${vis
            ? '<svg width="15" height="15" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><rect x="2.5" y="3.2" width="13" height="11.6" rx="2"/><path d="M11.2 3.2v11.6"/></svg>'
            : '<svg width="15" height="15" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round"><path d="m11 5-4 4 4 4M14.5 5l-4 4 4 4"/></svg>'}
        </button>
      `;
    }

    _renderMobileMore() {
      const el = this.root?.querySelector('#st-mobile-more');
      if (!el) return;
      el.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;">
          <strong style="font-size:15px;">SPIKE 设置与工作台</strong>
          <span class="st-muted" style="font-size:11px;">1:1 macOS 统一内核</span>
        </div>
        <div class="st-kv-grid">
          <button type="button" class="st-btn" style="height:40px;" data-act="open-appearance">外观主题与玻璃态</button>
          <button type="button" class="st-btn" style="height:40px;" data-act="open-indicators">统一原生指标</button>
          <button type="button" class="st-btn" style="height:40px;" data-act="open-ind-settings" data-ind="cloudV19">V1.9 / 月首周参数</button>
          <button type="button" class="st-btn" style="height:40px;" data-act="open-notify-profile">个人通知通道</button>
          <button type="button" class="st-btn" style="height:40px;" data-act="open-booklet-modal">策略说明小册</button>
          <button type="button" class="st-btn" style="height:40px;" data-act="open-chart-settings">K 线与画图设置</button>
        </div>
        <div class="st-rule-group-hdr" style="padding-left:0;"><span>其他工作区与旧页面入口</span></div>
        <div style="display:flex;flex-direction:column;gap:6px;">
          ${modalsMod.LEGACY_WORKSPACES.map(w => `
            <a href="${w.hash}" class="st-rule-card" style="margin:0;text-decoration:none;display:block;">
              <div class="st-rule-title">${esc(w.title)}</div>
              <div class="st-rule-desc">${esc(w.desc)}</div>
            </a>
          `).join('')}
        </div>
      `;
    }

    _renderMobileTabbar() {
      const el = this.root?.querySelector('#st-mobile-tabbar');
      if (!el) return;
      const cur = this.store.mobileTab;
      const tabs = [
        { id: 'chart', label: '图表', icon: '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round"><path d="M3 15 8 9.5l3.5 3L17 5.5"/></svg>' },
        { id: 'signals', label: '列表', icon: '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round"><path d="M3.5 5.5h13M3.5 10h13M3.5 14.5h9"/></svg>' },
        { id: 'alarms', label: '报警', icon: '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round"><path d="M5 14.5h10l-1.2-2V8.5a3.8 3.8 0 1 0-7.6 0v4l-1.2 2ZM8.2 17a2 2 0 0 0 3.6 0"/></svg>' },
        { id: 'paper', label: '模拟', icon: '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round"><rect x="3" y="4" width="14" height="12" rx="2"/><path d="M6 12.2 8.8 9.2l2.4 2.2L14 8"/></svg>' },
        { id: 'more', label: '更多', icon: '<svg class="st-svg-fill" width="18" height="18" viewBox="0 0 20 20"><circle cx="5" cy="10" r="1.6"/><circle cx="10" cy="10" r="1.6"/><circle cx="15" cy="10" r="1.6"/></svg>' },
      ];
      el.innerHTML = tabs.map(t => `
        <button type="button" class="st-mtab-btn ${cur === t.id ? 'is-active' : ''}" data-act="select-mobile-tab" data-tab="${t.id}">
          ${t.icon}
          <span>${t.label}</span>
        </button>
      `).join('');
    }

    _renderOverlayLayer() {
      const el = this.root?.querySelector('#st-overlay-layer');
      if (!el) return;
      let html = '';
      if (this.ui.menu) html = modalsMod.renderAnchoredMenu(this.store, this.ui.menu);
      else if (this.ui.popover) {
        const p = this.ui.popover;
        if (p.kind === 'wlFilter') html = modalsMod.renderWatchlistFilterPopover(this.store, p.anchor);
        else if (p.kind === 'indicators') html = modalsMod.renderIndicatorsPopover(this.store, p.anchor);
        else if (p.kind === 'appearance') html = modalsMod.renderAppearancePopover(this.store, p.anchor);
      } else if (this.ui.modal) {
        const m = this.ui.modal;
        if (m.kind === 'symbolPicker') html = modalsMod.renderSymbolPickerModal(this.store, m);
        else if (m.kind === 'quickPeriod') html = modalsMod.renderQuickPeriodModal(m);
        else if (m.kind === 'indSettings') html = modalsMod.renderIndicatorSettingsModal(this.store, m.section);
        else if (m.kind === 'chartSettings') html = modalsMod.renderChartSettingsModal(this.store);
        else if (m.kind === 'alertCreator') html = modalsMod.renderAlertCreatorModal(this.store, m);
        else if (m.kind === 'notifyProfile') html = modalsMod.renderNotifyProfileModal(this.store, m.testNote || '');
        else if (m.kind === 'booklet') html = modalsMod.renderBookletModal(this.store, m);
        else if (m.kind === 'textAnnotation') html = modalsMod.renderTextAnnotationModal(m);
        else if (m.kind === 'replayDate') html = modalsMod.renderReplayDateModal(this.store);
        else if (m.kind === 'createList') html = modalsMod.renderCreateListModal();
      }
      el.innerHTML = html;
      if (this.ui.modal?.kind === 'symbolPicker') {
        const inp = el.querySelector('#st-symbol-picker-input');
        if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
      } else if (this.ui.modal?.kind === 'quickPeriod') {
        const inp = el.querySelector('#st-quick-period-input');
        if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
      } else if (this.ui.modal?.kind === 'createList') {
        el.querySelector('#st-new-list-name')?.focus();
      } else if (this.ui.modal?.kind === 'textAnnotation') {
        el.querySelector('#st-text-ann-input')?.focus();
      }
    }

    _renderAlarmLayer() {
      const el = this.root?.querySelector('#st-alarm-layer');
      if (el) el.innerHTML = renderGlobalAlarmOverlay(this.store);
    }

    _renderToast() {
      const el = this.root?.querySelector('#st-toast-layer');
      if (el) el.innerHTML = this.store.toastMessage ? `<div class="st-toast">${esc(this.store.toastMessage)}</div>` : '';
    }

    _anchorFrom(target, width = 260, height = 380) {
      const r = target?.getBoundingClientRect?.();
      if (!r) return { left: 16, top: 48, width, height };
      return { left: r.left, top: r.bottom + 6, width, height };
    }

    _closeOverlays() {
      this.ui.menu = null;
      this.ui.popover = null;
      this.ui.modal = null;
      this._renderOverlayLayer();
      this._renderTopbar();
    }

    _bindSidebarResizer() {
      const handle = this.root.querySelector('#st-resizer');
      if (!handle) return;
      let startX = 0, startW = 296, dragging = false;
      handle.addEventListener('pointerdown', (e) => {
        dragging = true;
        startX = e.clientX;
        startW = this.store.rightSidebarWidth;
        handle.classList.add('is-dragging');
        handle.setPointerCapture(e.pointerId);
      });
      handle.addEventListener('pointermove', (e) => {
        if (!dragging) return;
        const next = Math.max(248, Math.min(460, Math.round(startW + (startX - e.clientX))));
        this.store.rightSidebarWidth = next;
        const sb = this.root.querySelector('#st-sidebar');
        if (sb) sb.style.width = `${next}px`;
        this.canvas?.resize();
      });
      const done = () => {
        if (!dragging) return;
        dragging = false;
        handle.classList.remove('is-dragging');
        this.store._setStr('spike.web.terminal.sidebarWidth.v1', this.store.rightSidebarWidth);
      };
      handle.addEventListener('pointerup', done);
      handle.addEventListener('pointercancel', done);
    }

    _bindDelegatedEvents() {
      this.root.querySelector('#st-jump-latest')?.addEventListener('click', () => this.canvas?.scrollToLatest());

      // Right-click on watchlist row -> rich flag & action menu
      this.root.addEventListener('contextmenu', (e) => {
        const wlRow = e.target.closest?.('[data-act="pick-wl-symbol"]');
        if (!wlRow) return;
        e.preventDefault();
        this.ui.popover = null;
        this.ui.menu = {
          kind: 'flagContext',
          symbol: wlRow.dataset.symbol,
          anchor: { left: e.clientX, top: e.clientY, width: 226, height: 280 },
        };
        this._renderOverlayLayer();
      });

      // Drag reorder in Watchlist
      this.root.addEventListener('dragstart', (e) => {
        const row = e.target.closest?.('[data-drag-sym]');
        if (row) this.ui.dragSymbol = row.dataset.dragSym;
      });
      this.root.addEventListener('dragover', (e) => {
        if (this.ui.dragSymbol && e.target.closest?.('[data-drag-sym]')) e.preventDefault();
      });
      this.root.addEventListener('drop', (e) => {
        const target = e.target.closest?.('[data-drag-sym]');
        if (!this.ui.dragSymbol || !target) return;
        e.preventDefault();
        const from = this.ui.dragSymbol, to = target.dataset.dragSym;
        this.ui.dragSymbol = null;
        if (from === to) return;
        const list = this.store.allUniverseSymbols.filter(s => s !== from);
        const idx = list.indexOf(to);
        if (idx >= 0) list.splice(idx, 0, from);
        this.store.pinnedWatchlistSymbols = list.slice(0, Math.max(idx + 1, this.store.pinnedWatchlistSymbols.length + 1));
        themesMod.writeJSON(this.store.storage, 'spike.web.terminal.pinnedSymbols.v1', this.store.pinnedWatchlistSymbols);
        this.store.emit('sidebar');
      });

      this.root.addEventListener('click', (e) => {
        const btn = e.target.closest?.('[data-act]');
        if (!btn) return;
        const act = btn.dataset.act;
        if (act === 'close-modal-backdrop' && e.target !== btn) return;
        this._handleAction(act, btn, e);
      });

      this.root.addEventListener('input', (e) => {
        const t = e.target;
        if (t.id === 'st-symbol-picker-input' && this.ui.modal?.kind === 'symbolPicker') {
          this.ui.modal.symbolQuery = t.value;
          this.ui.modal.highlightIdx = 0;
          this._renderOverlayLayer();
          return;
        }
        if (t.id === 'st-quick-period-input' && this.ui.modal?.kind === 'quickPeriod') {
          this.ui.modal.periodQuery = t.value;
          this._renderOverlayLayer();
          return;
        }
        const act = t.dataset?.act;
        if (act === 'signal-search-input') {
          this.store.signalSearch = t.value;
          this._renderSidebar();
        } else if (act === 'set-ind-num') {
          const val = Number(t.value);
          if (Number.isFinite(val)) this.store.updateIndicatorSettings(t.dataset.sec, { [t.dataset.k]: val });
        } else if (act === 'set-ind-str') {
          this.store.updateIndicatorSettings(t.dataset.sec, { [t.dataset.k]: t.value });
        } else if (act === 'set-cs-str') {
          const patch = { [t.dataset.k]: t.value };
          if (t.dataset.k === 'upBodyHex') patch.upWickHex = t.value;
          if (t.dataset.k === 'downBodyHex') patch.downWickHex = t.value;
          this.store.updateCandleStyle(patch);
        } else if (act === 'set-fib-opacity') {
          this.store.updateFibSettings({ fillOpacity: Number(t.value) });
        } else if (act === 'set-fib-level-color') {
          const idx = Number(t.dataset.idx);
          const levels = (this.store.fibSettings.levels || []).map((lv, i) => i === idx ? { ...lv, color: t.value } : lv);
          this.store.updateFibSettings({ levels });
        }
      });

      this.root.addEventListener('change', (e) => {
        const t = e.target;
        const act = t.dataset?.act;
        if (act === 'select-paper-track') {
          this.store.selectPaperTrack(t.value);
        } else if (act === 'select-booklet-track') {
          this.store.loadBookletAndBacktest(t.value);
        } else if (act === 'br-speed') {
          this.store.setBarReplaySpeed(Number(t.value) || 3);
        }
      });
    }

    async _handleAction(act, el, e) {
      const s = this.store;
      const isMobile = window.innerWidth <= 768;

      switch (act) {
        case 'close-modal':
        case 'close-modal-backdrop':
        case 'close-popover':
          this._closeOverlays();
          break;

        // Topbar & Tabs
        case 'open-symbol-picker':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'symbolPicker', symbolQuery: '', addToWatchlist: false, highlightIdx: 0 };
          this._renderOverlayLayer();
          break;
        case 'open-add-symbol':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'symbolPicker', symbolQuery: '', addToWatchlist: true, highlightIdx: 0 };
          this._renderOverlayLayer();
          break;
        case 'symbol-pick-confirm': {
          const sym = el.dataset.symbol;
          const add = el.dataset.add === '1';
          if (add) s.addSymbolToWatchlist(sym);
          else {
            s.setSymbol(sym);
            if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); }
          }
          this._closeOverlays();
          break;
        }
        case 'select-period':
          s.setPeriod(el.dataset.period);
          if (this.ui.menu || this.ui.modal) this._closeOverlays();
          break;
        case 'toggle-hollow':
          s.updateOverlayConfig({ hollowBullCandles: !s.overlayConfig.hollowBullCandles });
          break;
        case 'open-indicators':
          this.ui.menu = null; this.ui.modal = null;
          this.ui.popover = this.ui.popover?.kind === 'indicators' ? null : { kind: 'indicators', anchor: this._anchorFrom(el, 316, 520) };
          this._renderOverlayLayer(); this._renderTopbar();
          break;
        case 'open-appearance':
          this.ui.menu = null; this.ui.modal = null;
          this.ui.popover = this.ui.popover?.kind === 'appearance' ? null : { kind: 'appearance', anchor: this._anchorFrom(el, 336, 440) };
          this._renderOverlayLayer(); this._renderTopbar();
          break;
        case 'open-chart-settings':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'chartSettings' };
          this._renderOverlayLayer();
          break;
        case 'open-ind-settings':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'indSettings', section: el.dataset.ind || 'cloudV19' };
          this._renderOverlayLayer();
          break;
        case 'open-legacy-menu':
          this.ui.popover = null; this.ui.modal = null;
          this.ui.menu = this.ui.menu?.kind === 'legacyWorkspaces' ? null : { kind: 'legacyWorkspaces', anchor: this._anchorFrom(el, 260, 460) };
          this._renderOverlayLayer();
          break;
        case 'open-mobile-period':
          this.ui.menu = { kind: 'mobilePeriod', anchor: { left: 16, top: 52, width: 240, height: 180 } };
          this._renderOverlayLayer();
          break;
        case 'open-mobile-draw':
          this.ui.menu = { kind: 'mobileDraw', anchor: { left: 16, top: Math.max(80, window.innerHeight - 320), width: 260, height: 240 } };
          this._renderOverlayLayer();
          break;
        case 'new-tab': s.openNewTab(); break;
        case 'select-tab': s.selectTab(el.dataset.tabId); break;
        case 'close-tab': e.stopPropagation(); s.closeTab(el.dataset.tabId); break;
        case 'save-screenshot':
          try {
            const url = this.canvas?.canvas?.toDataURL('image/png');
            if (url) {
              const a = document.createElement('a');
              a.href = url;
              a.download = `spike-${shortSym(s.activeTab.symbol)}-${s.activeTab.period}.png`;
              a.click();
              s.showToast('已保存图表 PNG 截图');
            }
          } catch {}
          break;

        // Legend & Indicator Switches
        case 'toggle-legend-expand':
          s.updateOverlayConfig({ indicatorsExpanded: s.overlayConfig.indicatorsExpanded === false });
          break;
        case 'toggle-cloud-group': {
          const on = !(s.overlayConfig.showCloud || s.overlayConfig.showMondayFib || s.overlayConfig.showTrendline);
          s.updateOverlayConfig({ showCloud: on, showMondayFib: on, showTrendline: on });
          break;
        }
        case 'toggle-overlay': {
          const k = el.dataset.key;
          if (k) s.updateOverlayConfig({ [k]: !s.overlayConfig[k] });
          break;
        }
        case 'toggle-ind-bool': {
          const sec = el.dataset.sec, k = el.dataset.k;
          s.updateIndicatorSettings(sec, { [k]: !s.indicatorSettings[sec][k] });
          break;
        }
        case 'toggle-cs-bool':
          s.updateCandleStyle({ [el.dataset.k]: !s.candleStyle[el.dataset.k] });
          break;
        case 'toggle-fib-bool':
          s.updateFibSettings({ [el.dataset.k]: !s.fibSettings[el.dataset.k] });
          break;
        case 'toggle-fib-level': {
          const idx = Number(el.dataset.idx);
          const levels = (s.fibSettings.levels || []).map((lv, i) => i === idx ? { ...lv, enabled: !lv.enabled } : lv);
          s.updateFibSettings({ levels });
          break;
        }
        case 'submit-text-annotation': {
          const txt = this.root.querySelector('#st-text-ann-input')?.value?.trim() || '';
          const m = this.ui.modal;
          if (txt && m?.point) {
            const item = {
              id: `drw-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
              type: 'text', points: [m.point], text: txt,
              color: s.palette.accent, lineWidth: 1.4, lineStyle: 'solid',
            };
            s.addDrawing(item);
            this.ui.selectedDrawingId = item.id;
            this._renderRail();
            this._renderStageOverlays();
          }
          this._closeOverlays();
          break;
        }
        case 'toggle-solid-guard-btn':
          s.setSolidCanvasGuard(!s.solidCanvasGuard);
          break;
        case 'set-theme': s.setTheme(el.dataset.theme); break;
        case 'set-accent': s.setAccent(el.dataset.accent); break;
        case 'set-glass': s.setGlassMode(el.dataset.glass); break;
        case 'set-ind': s.updateIndicatorSettings(el.dataset.sec, { [el.dataset.k]: el.dataset.v }); break;
        case 'reset-ind-section':
          s.updateIndicatorSettings(el.dataset.sec, themesMod.DEFAULT_INDICATOR_SETTINGS[el.dataset.sec]);
          s.showToast('已恢复指标默认参数');
          break;
        case 'reset-chart-settings':
          s.updateCandleStyle(themesMod.DEFAULT_CANDLE_STYLE);
          s.updateFibSettings(themesMod.DEFAULT_FIB_SETTINGS);
          s.showToast('已恢复默认样式');
          break;

        // Drawing Rail
        case 'select-draw-tool':
          s.activeDrawingTool = el.dataset.tool;
          this._pushCanvasState();
          this._renderRail();
          this._renderMobileChartBar();
          if (this.ui.menu) this._closeOverlays();
          break;
        case 'open-tool-group': {
          const g = TOOL_GROUPS.find(x => x.id === el.dataset.group);
          if (!g) break;
          const r = el.getBoundingClientRect();
          this.ui.popover = null;
          this.ui.menu = { kind: 'toolGroup', groupTitle: g.title, tools: g.tools, anchor: { left: r.right + 8, top: r.top, width: 210, height: 240 } };
          this._renderOverlayLayer();
          break;
        }
        case 'toggle-fav-tool':
          s.toggleFavoriteTool(el.dataset.tool);
          this._renderOverlayLayer();
          break;
        case 'cycle-magnet':
          s.magnetMode = s.magnetMode === 'off' ? 'weak' : s.magnetMode === 'weak' ? 'strong' : 'off';
          this._pushCanvasState();
          this._renderRail();
          s.showToast(`磁吸：${s.magnetMode === 'strong' ? '强' : s.magnetMode === 'weak' ? '弱' : '关'}`);
          break;
        case 'toggle-stay-draw': s.stayInDrawingMode = !s.stayInDrawingMode; this._renderRail(); break;
        case 'toggle-lock-draw':
          s.drawingsLocked = !s.drawingsLocked;
          if (s.drawingsLocked) { this.ui.selectedDrawingId = null; this.canvas?.selectDrawing(null); }
          this._pushCanvasState(); this._renderRail(); this._renderStageOverlays();
          break;
        case 'toggle-fav-bar':
          s.showFavoritesToolbar = !s.showFavoritesToolbar;
          this._renderRail(); this._renderStageOverlays();
          break;
        case 'clear-drawings':
          s.clearDrawings();
          this.ui.selectedDrawingId = null;
          this.canvas?.selectDrawing(null);
          this._renderStageOverlays();
          if (this.ui.menu) this._closeOverlays();
          s.showToast('已清除当前合约绘图');
          break;
        case 'drw-color': {
          const d = (s.activeTab.drawings || []).find(x => x.id === el.dataset.id);
          if (d) s.updateDrawing({ ...d, color: el.dataset.color }, true);
          break;
        }
        case 'drw-width': {
          const d = (s.activeTab.drawings || []).find(x => x.id === el.dataset.id);
          if (d) s.updateDrawing({ ...d, lineWidth: Number(el.dataset.w) }, true);
          break;
        }
        case 'drw-style': {
          const d = (s.activeTab.drawings || []).find(x => x.id === el.dataset.id);
          if (d) s.updateDrawing({ ...d, lineStyle: d.lineStyle === 'dashed' ? 'solid' : 'dashed' }, true);
          break;
        }
        case 'drw-delete':
          s.deleteDrawing(el.dataset.id);
          this.ui.selectedDrawingId = null;
          this.canvas?.selectDrawing(null);
          this._renderStageOverlays();
          break;

        // Bar Replay & Strategy Replay
        case 'toggle-bar-replay':
        case 'start-bar-replay':
          if (this.ui.menu) this._closeOverlays();
          if (s.activeTab.barReplayActive) s.exitBarReplay();
          else s.startBarReplayPicking();
          break;
        case 'br-step': s.stepBarReplay(Number(el.dataset.delta) || 1); break;
        case 'br-play': s.toggleBarReplayPlay(); break;
        case 'br-repick': s.startBarReplayPicking(); break;
        case 'br-exit': s.exitBarReplay(); break;
        case 'open-replay-date':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'replayDate' };
          this._renderOverlayLayer();
          break;
        case 'submit-replay-date': {
          const val = this.root.querySelector('#st-replay-date-input')?.value;
          const ms = val ? Date.parse(val) : NaN;
          if (Number.isFinite(ms)) {
            this._closeOverlays();
            await s.jumpBarReplayToDate(Math.floor(ms / 1000));
          }
          break;
        }
        case 'jump-replay-days': {
          const days = Number(el.dataset.days) || 3;
          this._closeOverlays();
          await s.jumpBarReplayToDate(Math.floor((Date.now() - days * 86400_000) / 1000));
          break;
        }
        case 'switch-replay-bar': {
          const rp = s.activeTab.replayPayload;
          if (rp) await s.openBacktestTradeReplay(rp.track, rp.tradeRow || { id: rp.tradeId }, el.dataset.bar);
          break;
        }
        case 'exit-strategy-replay': s.exitStrategyReplay(); break;
        case 'toggle-sidebar-collapse':
          s.rightSidebarVisible = !s.rightSidebarVisible;
          this._renderSidebar(); this._renderDock();
          requestAnimationFrame(() => this.canvas?.resize());
          break;

        // Canvas viewport controls
        case 'quick-range': {
          const sec = Number(el.dataset.sec || 0);
          if (!this.canvas) break;
          if (sec === 0) this.canvas.fitAll();
          else this.canvas.zoomRangeDays(sec / 86400);
          break;
        }
        case 'canvas-toggle-log':
          if (this.canvas) this.canvas.toggleLogScale();
          this._renderAxisCorner();
          if (this.ui.menu) this._closeOverlays();
          break;
        case 'canvas-reset-view':
          if (this.canvas) { this.canvas.fitInitial(); this.canvas.scheduleRender(); }
          this._renderAxisCorner();
          if (this.ui.menu) this._closeOverlays();
          break;
        case 'copy-text':
          try { await navigator.clipboard.writeText(String(el.dataset.text || '')); s.showToast(`已复制 ${el.dataset.text}`); } catch {}
          this._closeOverlays();
          break;

        // Dock & Mobile Nav
        case 'select-dock': {
          const dock = el.dataset.dock;
          if (s.activeDockTab === dock && s.rightSidebarVisible) {
            s.rightSidebarVisible = false;
          } else {
            s.activeDockTab = dock;
            s.rightSidebarVisible = true;
            if (dock === 'booklet') s.loadBookletAndBacktest(s.selectedPaperTrack);
            if (dock === 'paper') s.refreshPaper(s.selectedPaperTrack);
            if (dock === 'alarms') s.refreshAlertsAndRules();
          }
          this._renderSidebar(); this._renderDock();
          requestAnimationFrame(() => this.canvas?.resize());
          break;
        }
        case 'select-mobile-tab': {
          const tab = el.dataset.tab;
          s.mobileTab = tab;
          if (tab === 'signals' || tab === 'alarms' || tab === 'paper') {
            s.activeDockTab = tab;
            s.rightSidebarVisible = true;
            if (tab === 'paper') s.refreshPaper(s.selectedPaperTrack);
            if (tab === 'alarms') s.refreshAlertsAndRules();
          }
          this._applyTheme(); this._renderSidebar(); this._renderMobileTabbar();
          if (tab === 'chart') requestAnimationFrame(() => this.canvas?.resize());
          break;
        }

        // Watchlist & Signals Header / Sort / Filters
        case 'sort-col': {
          const col = el.dataset.col;
          if (s.selectedSource === 'watchlist' || s.selectedSource === 'flagged') s.cycleWatchlistSort(col);
          else s.cycleSignalSort(col);
          break;
        }
        case 'toggle-flag-source':
          s.selectedSource = s.selectedSource === 'flagged' ? 'watchlist' : 'flagged';
          s.activeCustomListId = null;
          this._renderSidebar();
          break;
        case 'open-source-menu':
          this.ui.popover = null;
          this.ui.menu = this.ui.menu?.kind === 'source' ? null : { kind: 'source', anchor: this._anchorFrom(el, 230, 440) };
          this._renderOverlayLayer();
          break;
        case 'open-list-more':
          this.ui.popover = null;
          this.ui.menu = this.ui.menu?.kind === 'listMore' ? null : { kind: 'listMore', anchor: this._anchorFrom(el, 220, 380) };
          this._renderOverlayLayer();
          break;
        case 'open-time-window':
          this.ui.popover = null;
          this.ui.menu = this.ui.menu?.kind === 'timeWindow' ? null : { kind: 'timeWindow', anchor: this._anchorFrom(el, 180, 220) };
          this._renderOverlayLayer();
          break;
        case 'open-wl-filter':
          this.ui.menu = null;
          this.ui.popover = this.ui.popover?.kind === 'wlFilter' ? null : { kind: 'wlFilter', anchor: this._anchorFrom(el, 326, 480) };
          this._renderOverlayLayer();
          break;
        case 'toggle-search':
          this.ui.showSearch = !this.ui.showSearch;
          if (!this.ui.showSearch) s.signalSearch = '';
          this._renderSidebar();
          if (this.ui.showSearch) this.root.querySelector('[data-act="signal-search-input"]')?.focus();
          break;
        case 'clear-signal-search': s.signalSearch = ''; this._renderSidebar(); break;
        case 'select-source':
          s.selectedSource = el.dataset.source;
          s.activeCustomListId = null;
          s.selectedFlagColorFilter = null;
          this.ui.wlRenderLimit = 200;
          this._closeOverlays(); this._renderSidebar();
          break;
        case 'select-custom-list':
          s.selectedSource = 'watchlist';
          s.activeCustomListId = el.dataset.listId;
          this._closeOverlays(); this._renderSidebar();
          break;
        case 'select-flag-list':
          s.selectedSource = 'flagged';
          s.selectedFlagColorFilter = el.dataset.color;
          this._closeOverlays(); this._renderSidebar();
          break;
        case 'filter-flag-color':
          s.selectedFlagColorFilter = el.dataset.color || null;
          this._renderSidebar();
          break;
        case 'clear-flags':
          s.clearFlags(s.selectedFlagColorFilter);
          this._closeOverlays();
          break;
        case 'set-wl-filter': s.setWatchlistFilter({ [el.dataset.field]: el.dataset.val }); break;
        case 'set-wl-filter-num': s.setWatchlistFilter({ [el.dataset.field]: Number(el.dataset.val) }); break;
        case 'toggle-wl-filter-switch':
          s.setWatchlistFilter({ [el.dataset.field]: !s.watchlistFilter[el.dataset.field] });
          break;
        case 'clear-wl-filter-field': {
          const f = el.dataset.field;
          const v = el.dataset.val === 'false' ? false : el.dataset.val;
          s.setWatchlistFilter({ [f]: v });
          break;
        }
        case 'reset-wl-filter': s.resetWatchlistFilter(); break;
        case 'set-wl-sort': s.setWatchlistSort(el.dataset.sort); this._closeOverlays(); break;
        case 'restore-all-wl': s.restoreAllWatchlist(); this._closeOverlays(); break;
        case 'load-more-wl': this.ui.wlRenderLimit = (this.ui.wlRenderLimit || 200) + 260; this._renderSidebar(); break;
        case 'toggle-flag': e.stopPropagation(); s.toggleFlag(el.dataset.symbol); break;
        case 'set-sym-flag': s.setFlag(el.dataset.symbol, el.dataset.color || null); this._closeOverlays(); break;
        case 'pin-wl-symbol': s.pinWatchlistSymbol(el.dataset.symbol); this._closeOverlays(); break;
        case 'toggle-sym-custom-list': s.addSymbolToCustomList(el.dataset.symbol, el.dataset.listId); this._closeOverlays(); break;
        case 'remove-wl-symbol': e.stopPropagation(); s.removeWatchlistSymbol(el.dataset.symbol); if (this.ui.menu) this._closeOverlays(); break;
        case 'open-sym-new-tab': s.openNewTab(el.dataset.symbol); this._closeOverlays(); break;
        case 'open-create-list': this.ui.menu = null; this.ui.modal = { kind: 'createList' }; this._renderOverlayLayer(); break;
        case 'submit-create-list': {
          const name = this.root.querySelector('#st-new-list-name')?.value || '';
          if (name.trim()) s.createCustomList(name.trim());
          this._closeOverlays();
          break;
        }
        case 'delete-custom-list': e.stopPropagation(); s.deleteCustomList(el.dataset.listId); this._renderOverlayLayer(); break;
        case 'pick-wl-symbol':
          s.setSymbol(el.dataset.symbol);
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); requestAnimationFrame(() => this.canvas?.resize()); }
          this._renderSidebar();
          break;
        case 'pick-signal-item': {
          const src = el.dataset.source, id = el.dataset.id;
          const list = s.filteredSignalsFor(src);
          const item = list.find((r, i) => String(r.event_id || r.id || `${r.symbol}-${i}`) === id);
          if (item) {
            if (src === 'week') s.selectMonthOrWeekTouch(item, false);
            else if (src === 'cloud') s.selectCloudSignal(item);
            else if (src === 'trendline') s.selectTrendlineBreak(item);
          }
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); requestAnimationFrame(() => this.canvas?.resize()); }
          this._renderSidebar();
          break;
        }
        case 'dismiss-signal': e.stopPropagation(); s.dismissSignalItem(el.dataset.source, el.dataset.id); break;
        case 'dismiss-all-signals': s.dismissAllVisibleSignals(el.dataset.source); this._closeOverlays(); break;
        case 'restore-hidden-signals': s.restoreHiddenSignals(el.dataset.source || s.selectedSource); this._closeOverlays(); break;
        case 'set-time-window': s.setTimeWindow(el.dataset.source, el.dataset.win); this._closeOverlays(); break;
        case 'toggle-dedupe': s.toggleDedupe(el.dataset.source); this._closeOverlays(); break;
        case 'toggle-hide-stocks-signals': s.toggleHideStocksInSignals(); this._closeOverlays(); break;
        case 'set-side-filter': s.sideFilter = el.dataset.val; this._closeOverlays(); this._renderSidebar(); break;
        case 'set-trend-kind': s.trendKindFilter = el.dataset.kind; this._renderSidebar(); break;
        case 'set-signal-sort': s.signalSortMode = el.dataset.sort; this._closeOverlays(); this._renderSidebar(); break;
        case 'reset-signal-filters': s.sideFilter = 'all'; s.trendKindFilter = 'all'; s.hideStocksInSignals = false; this._renderSidebar(); break;

        // Alarms & Notifications (1:1 real /api/alert-rules params & options)
        case 'alarm-subtab': s.alarmSubTab = Number(el.dataset.tab) || 0; this._renderSidebar(); break;
        case 'toggle-enabled-rules-only-btn': s.onlyShowEnabledRules = !s.onlyShowEnabledRules; this._renderSidebar(); break;
        case 'expand-rule': s.expandedRuleId = s.expandedRuleId === el.dataset.ruleId ? null : el.dataset.ruleId; this._renderSidebar(); break;
        case 'sync-alert-watchlist':
          await s.syncWatchlistToServer().catch(err => s.showToast(`同步失败: ${err.message}`));
          break;
        case 'toggle-rule': {
          const r = s.alertRules.find(x => x.id === el.dataset.ruleId);
          if (r) await s.updateAlertRule(r.id, { enabled: !r.enabled }).catch(err => s.showToast(`保存失败: ${err.message}`));
          break;
        }
        case 'rule-param-toggle': {
          const r = s.alertRules.find(x => x.id === el.dataset.ruleId);
          if (!r) break;
          const key = el.dataset.key, val = el.dataset.val;
          const cur = Array.isArray(r.params?.[key]) ? [...r.params[key]] : [];
          let next;
          if (cur.includes(val)) {
            if (cur.length <= 1) { s.showToast('至少保留一个选项'); break; }
            next = cur.filter(x => x !== val);
          } else {
            next = [...cur, val];
          }
          const nextParams = { ...(r.params || {}), [key]: next };
          try { await s.updateAlertRule(r.id, { params: nextParams }); s.showToast('规则参数已保存'); }
          catch (err) { s.showToast(`保存失败：${err.message}`); }
          break;
        }
        case 'rule-param-set': {
          const r = s.alertRules.find(x => x.id === el.dataset.ruleId);
          if (!r) break;
          const key = el.dataset.key;
          const rawVal = el.dataset.val;
          const val = key === 'min_turnover_musd' ? Number(rawVal) : rawVal;
          const nextParams = { ...(r.params || {}), [key]: val };
          try {
            if (key === 'scope' && val === 'watchlist' && !s.alertWatchlistCount) {
              await s.syncWatchlistToServer();
            }
            await s.updateAlertRule(r.id, { params: nextParams });
            s.showToast('规则参数已保存');
          } catch (err) {
            s.showToast(`保存失败：${err.message}`);
          }
          break;
        }
        case 'open-create-alert':
        case 'open-create-alert-for':
        case 'open-create-alert-at':
        case 'open-create-cond-alert':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = {
            kind: 'alertCreator',
            symbol: el.dataset.symbol || s.activeTab.symbol,
            price: el.dataset.price ? Number(el.dataset.price) : null,
            mode: act === 'open-create-cond-alert' ? 'condition' : 'price',
            targetScope: 'symbol',
            condKind: 'fanshen',
            timeframes: ['1H', '4H'],
            signals: ['agg_perfect', 'spa', 'real'],
            boundary: 'week_1618',
            condDirection: 'both',
            minTurnoverMusd: 5,
            note: '',
          };
          this._renderOverlayLayer();
          break;
        case 'switch-alert-mode':
          if (this.ui.modal?.kind === 'alertCreator') {
            this.ui.modal.note = this.root.querySelector('#st-al-note')?.value || this.ui.modal.note || '';
            this.ui.modal.mode = el.dataset.mode;
            this._renderOverlayLayer();
          }
          break;
        case 'alert-draft-set':
          if (this.ui.modal?.kind === 'alertCreator') {
            const k = el.dataset.k;
            this.ui.modal[k] = k === 'minTurnoverMusd' ? Number(el.dataset.v) : el.dataset.v;
            this._renderOverlayLayer();
          }
          break;
        case 'alert-draft-kind':
          if (this.ui.modal?.kind === 'alertCreator') {
            const k = el.dataset.v;
            this.ui.modal.condKind = k;
            this.ui.modal.timeframes = k === 'order_v3' ? ['5m', '15m']
              : k === 'tl4h_touch' ? ['15m', '1H']
                : k === 'tl4h_break' ? ['1H']
                  : k === 'cloud_12h' ? ['12H']
                    : ['1H', '4H'];
            this._renderOverlayLayer();
          }
          break;
        case 'alert-draft-toggle-arr':
          if (this.ui.modal?.kind === 'alertCreator') {
            const k = el.dataset.k, v = el.dataset.v;
            const cur = Array.isArray(this.ui.modal[k]) ? [...this.ui.modal[k]] : [];
            if (cur.includes(v)) {
              if (cur.length > 1) this.ui.modal[k] = cur.filter(x => x !== v);
            } else {
              this.ui.modal[k] = [...cur, v];
            }
            this._renderOverlayLayer();
          }
          break;
        case 'submit-alert': {
          const mode = el.dataset.mode;
          const m = this.ui.modal || {};
          const sym = this.root.querySelector('#st-al-symbol')?.value || s.activeTab.symbol;
          const refPx = Number(this.root.querySelector('#st-al-ref')?.value);
          const note = this.root.querySelector('#st-al-note')?.value || '';
          try {
            if (mode === 'price') {
              const target_price = Number(this.root.querySelector('#st-al-price')?.value);
              const direction = this.root.querySelector('#st-al-dir')?.value || 'above';
              if (!Number.isFinite(target_price) || target_price <= 0) { s.showToast('请输入有效目标价格'); return; }
              await s.createPriceAlert({ symbol: sym, target_price, reference_price: refPx, direction, note });
            } else {
              if (m.targetScope === 'watchlist' && !s.alertWatchlistCount) await s.syncWatchlistToServer();
              await s.createCustomConditionAlert({
                kind: m.condKind || 'fanshen',
                target_scope: m.targetScope || 'symbol',
                symbol: m.targetScope === 'symbol' ? sym : '',
                timeframes: m.timeframes || ['1H'],
                signals: m.condKind === 'order_v3' ? (m.signals || ['agg_perfect', 'spa', 'real']) : undefined,
                boundary: m.boundary || 'week_1618',
                direction: m.condDirection || 'both',
                min_turnover_musd: m.targetScope === 'all' ? Number(m.minTurnoverMusd || 0) : 0,
                note,
              });
            }
            this._closeOverlays();
          } catch (err) { s.showToast(`创建失败：${err.message}`); }
          break;
        }
        case 'pick-custom-alert': {
          const sym = el.dataset.symbol || s.activeTab.symbol;
          const tf = PERIODS.includes(el.dataset.tf) ? el.dataset.tf : null;
          if (el.dataset.kind === 'order_v3' && !s.overlayConfig.showOrderSignalV3) s.updateOverlayConfig({ showOrderSignalV3: true });
          s.setSymbol(sym, { period: tf });
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); requestAnimationFrame(() => this.canvas?.resize()); }
          break;
        }
        case 'toggle-custom-alert':
          await s.toggleCustomConditionAlert(el.dataset.id, el.dataset.enabled !== '1').catch(err => s.showToast(`更新失败: ${err.message}`));
          break;
        case 'pick-trigger-log': {
          const sym = el.dataset.symbol;
          if (!sym) break;
          const tf = PERIODS.includes(el.dataset.tf) ? el.dataset.tf : null;
          const ms = Number(el.dataset.ms || 0);
          if (el.dataset.cat === 'order_v3' && !s.overlayConfig.showOrderSignalV3) s.updateOverlayConfig({ showOrderSignalV3: true });
          s.setSymbol(sym, { period: tf, focusTime: ms > 0 ? ms / 1000 : null });
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); requestAnimationFrame(() => this.canvas?.resize()); }
          break;
        }
        case 'delete-price-alert': await s.deletePriceAlert(el.dataset.id).catch(() => {}); break;
        case 'delete-custom-alert': await s.deleteCustomConditionAlert(el.dataset.id).catch(() => {}); break;
        case 'set-alarm-log-filter': s.alarmTriggerFilter = el.dataset.filter; this._renderSidebar(); break;
        case 'clear-alarm-logs': await s.clearAlertTriggerHistory('all').catch(() => {}); break;
        case 'toggle-alarm-sound':
          s.alarmSoundEnabled = !s.alarmSoundEnabled;
          s._setStr('spike.web.terminal.alarmSound.v1', s.alarmSoundEnabled ? '1' : '0');
          this._renderSidebar();
          break;
        case 'test-global-alarm': await s.triggerTestGlobalAlert(); break;
        case 'reopen-global-alarm': s.globalAlarmOverlayOpen = true; this._renderAlarmLayer(); break;
        case 'dismiss-alarm-overlay': s.globalAlarmOverlayOpen = false; this._renderAlarmLayer(); break;
        case 'ack-global-alarm': await s.ackGlobalAlert(Number(el.dataset.id)); break;
        case 'alarm-jump-symbol':
          s.globalAlarmOverlayOpen = false;
          s.setSymbol(el.dataset.symbol);
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); }
          this._renderAlarmLayer();
          break;
        case 'open-notify-profile':
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'notifyProfile', testNote: '' };
          this._renderOverlayLayer(); this._renderDock();
          break;
        case 'save-notify-profile':
        case 'test-notify-profile': {
          const prof = {
            displayName: this.root.querySelector('#st-np-name')?.value || '',
            customBarkEnabled: Boolean(this.root.querySelector('#st-np-bark-on')?.checked),
            barkURL: this.root.querySelector('#st-np-bark-url')?.value || '',
            customTelegramEnabled: Boolean(this.root.querySelector('#st-np-tg-on')?.checked),
            telegramBotToken: this.root.querySelector('#st-np-tg-token')?.value || '',
            telegramChatId: this.root.querySelector('#st-np-tg-chat')?.value || '',
          };
          s.saveNotifyProfile(prof);
          if (act === 'test-notify-profile') {
            const msg = await s.sendTestCustomNotification(prof);
            if (this.ui.modal?.kind === 'notifyProfile') { this.ui.modal.testNote = msg; this._renderOverlayLayer(); }
          } else {
            this._closeOverlays();
          }
          break;
        }

        // Paper & Booklet
        case 'toggle-paper-overlay': s.updateOverlayConfig({ showPaperTrades: !s.overlayConfig.showPaperTrades }); this._renderSidebar(); break;
        case 'toggle-unfunded-paper-btn': s.showUnfundedPaper = !s.showUnfundedPaper; this._renderSidebar(); break;
        case 'refresh-paper': s.refreshPaper(s.selectedPaperTrack); break;
        case 'load-more-paper': s.loadMorePaperClosed(s.selectedPaperTrack); break;
        case 'pick-paper-pos': {
          const tr = s.paperTracks[s.selectedPaperTrack];
          const allPos = [...(tr?.open || []), ...(tr?.funded_closed || []), ...(tr?.closed || []), ...(s.paperExtraClosed[s.selectedPaperTrack]?.rows || [])];
          const pos = allPos.find(p => String(p.id) === String(el.dataset.id)) || { id: el.dataset.id, symbol: el.dataset.symbol };
          s.selectPaperPosition(pos);
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); requestAnimationFrame(() => this.canvas?.resize()); }
          this._renderSidebar();
          break;
        }
        case 'open-booklet-modal':
          s.loadBookletAndBacktest(s.selectedPaperTrack);
          this.ui.menu = null; this.ui.popover = null;
          this.ui.modal = { kind: 'booklet', logEquity: false };
          this._renderOverlayLayer(); this._renderDock();
          break;
        case 'select-booklet-track-btn':
          s.loadBookletAndBacktest(el.dataset.track);
          break;
        case 'toggle-booklet-log':
          if (this.ui.modal?.kind === 'booklet') {
            this.ui.modal.logEquity = el.dataset.log === '1';
            this._renderOverlayLayer();
          }
          break;
        case 'open-booklet-replay-tab':
          s.activeDockTab = 'booklet';
          s.rightSidebarVisible = true;
          s.loadBookletAndBacktest(s.selectedPaperTrack);
          this._closeOverlays();
          this._renderSidebar(); this._renderDock();
          break;
        case 'open-backtest-replay': {
          const track = el.dataset.track;
          const idx = Number(el.dataset.idx);
          const row = s.backtestPages[track]?.rows?.[idx];
          await s.openBacktestTradeReplay(track, row);
          if (isMobile) { s.mobileTab = 'chart'; this._applyTheme(); this._renderMobileTabbar(); requestAnimationFrame(() => this.canvas?.resize()); }
          break;
        }
      }
    }

    _onKeydown(e) {
      if (!this.active) return;
      const inInput = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        this.ui.menu = null; this.ui.popover = null;
        this.ui.modal = { kind: 'symbolPicker', symbolQuery: '', addToWatchlist: false, highlightIdx: 0 };
        this._renderOverlayLayer();
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'd') {
        e.preventDefault();
        const btn = this.root?.querySelector('[data-act="open-appearance"]');
        this.ui.menu = null; this.ui.modal = null;
        this.ui.popover = this.ui.popover?.kind === 'appearance' ? null : { kind: 'appearance', anchor: this._anchorFrom(btn, 336, 440) };
        this._renderOverlayLayer(); this._renderTopbar();
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.key === '/') {
        e.preventDefault();
        this.store.rightSidebarVisible = !this.store.rightSidebarVisible;
        this._renderSidebar(); this._renderDock();
        requestAnimationFrame(() => this.canvas?.resize());
        return;
      }

      if (this.ui.modal?.kind === 'textAnnotation' && e.key === 'Enter') {
        e.preventDefault();
        this._handleAction('submit-text-annotation', null, e);
        return;
      }

      if (this.ui.modal?.kind === 'quickPeriod') {
        if (e.key === 'Escape') { e.preventDefault(); this._closeOverlays(); return; }
        if (e.key === 'Enter') {
          e.preventDefault();
          const p = modalsMod.parsePeriodInput(this.ui.modal.periodQuery);
          if (p) this.store.setPeriod(p);
          this._closeOverlays();
          return;
        }
      }

      if (this.ui.modal?.kind === 'symbolPicker') {
        if (e.key === 'Escape') { e.preventDefault(); this._closeOverlays(); return; }
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter') {
          const universe = this.store.allUniverseSymbols.length ? this.store.allUniverseSymbols : ['BTC-USDT-SWAP'];
          const ranked = storeMod.rankSymbolSearch(universe, this.store.quotesBySymbol, this.ui.modal.symbolQuery, 80);
          if (!ranked.length) return;
          if (e.key === 'ArrowDown') {
            e.preventDefault();
            this.ui.modal.highlightIdx = (this.ui.modal.highlightIdx + 1) % ranked.length;
            this._renderOverlayLayer();
          } else if (e.key === 'ArrowUp') {
            e.preventDefault();
            this.ui.modal.highlightIdx = (this.ui.modal.highlightIdx - 1 + ranked.length) % ranked.length;
            this._renderOverlayLayer();
          } else if (e.key === 'Enter') {
            e.preventDefault();
            const sym = ranked[this.ui.modal.highlightIdx] || ranked[0];
            if (this.ui.modal.addToWatchlist) this.store.addSymbolToWatchlist(sym);
            else this.store.setSymbol(sym);
            this._closeOverlays();
          }
          return;
        }
      }

      if (e.key === 'Escape') {
        if (this.ui.modal || this.ui.popover || this.ui.menu) {
          this._closeOverlays();
        } else if (this.store.activeDrawingTool !== 'select') {
          this.store.activeDrawingTool = 'select';
          this._pushCanvasState();
          this._renderRail();
        } else if (this.store.activeTab.barReplayActive) {
          this.store.exitBarReplay();
        }
        return;
      }

      if (inInput) return;

      if (e.altKey && e.key.toLowerCase() === 'a') {
        e.preventDefault();
        this.ui.modal = { kind: 'alertCreator', symbol: this.store.activeTab.symbol, mode: 'price' };
        this._renderOverlayLayer();
        return;
      }

      if ((e.key === 'Delete' || e.key === 'Backspace') && this.ui.selectedDrawingId) {
        e.preventDefault();
        this.store.deleteDrawing(this.ui.selectedDrawingId);
        this.ui.selectedDrawingId = null;
        this.canvas?.selectDrawing(null);
        this._renderStageOverlays();
        return;
      }

      if (e.key === 'ArrowDown') { e.preventDefault(); this.store.stepActiveList(1); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); this.store.stepActiveList(-1); return; }

      // Direct typing digit -> Quick Period Overlay (1:1 TradingView / macOS)
      if (!e.metaKey && !e.ctrlKey && !e.altKey && /^[0-9]$/.test(e.key)) {
        e.preventDefault();
        this.ui.menu = null; this.ui.popover = null;
        this.ui.modal = { kind: 'quickPeriod', periodQuery: e.key };
        this._renderOverlayLayer();
        return;
      }

      // Direct typing letter -> Quick Symbol Picker (1:1 TradingView / macOS)
      if (!e.metaKey && !e.ctrlKey && !e.altKey && /^[a-zA-Z]$/.test(e.key)) {
        e.preventDefault();
        this.ui.menu = null; this.ui.popover = null;
        this.ui.modal = { kind: 'symbolPicker', symbolQuery: e.key.toUpperCase(), addToWatchlist: false, highlightIdx: 0 };
        this._renderOverlayLayer();
      }
    }
  }

  window.SpikeTerminalApp = new SpikeTerminalController();
})();
